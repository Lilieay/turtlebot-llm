"""Publish local detections using the existing SceneObservation contract."""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
import time
from uuid import uuid4

from ai_interfaces.msg import SceneObservation
import cv2
from cv_bridge import CvBridge
import rclpy
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import Image
from std_msgs.msg import Header, String

from yolo_pkg.detector import Detector, payload
from yolo_pkg.settings import FrameGate, Settings


def stamp_dict(stamp):
    """Keep the original ROS clock domain, including simulation time."""
    return {'sec': stamp.sec, 'nanosec': stamp.nanosec}


class YoloNode(Node):
    """Keep only the newest image and allow one local inference at a time."""

    def __init__(self):
        """Configure publishers, detector, and camera with cleanup on error."""
        super().__init__('yolo_node')
        self._timer = self._camera = self._worker = None
        self._closed = False
        try:
            self._configure()
        except Exception:
            self.destroy_node()
            raise

    def _configure(self):
        defaults = {
            'image_topic': '/camera/image_raw',
            'scene_topic': '/vlm/scene',
            'detections_topic': '/yolo/detections',
            'use_webcam': False,
            'camera_index': 0,
            'camera_frame': 'camera_optical_frame',
            'is_demo': False,
        }
        configuration = Settings()
        defaults.update(vars(configuration))
        for name, value in defaults.items():
            self.declare_parameter(name, value)
        self._settings = Settings(**{
            name: self.get_parameter(name).value
            for name in vars(configuration)
        })
        self._gate = FrameGate(self._settings)
        self._bridge = CvBridge()
        self._detector = Detector(self._settings)
        self._latest = self._pending = None
        self._camera_warning_at = float('-inf')
        self._publisher = self.create_publisher(
            SceneObservation, self.get_parameter('scene_topic').value, 10
        )
        self._objects = self.create_publisher(
            String, self.get_parameter('detections_topic').value, 10
        )
        if self.get_parameter('use_webcam').value:
            self._camera = cv2.VideoCapture(
                self.get_parameter('camera_index').value
            )
            if not self._camera.isOpened():
                raise RuntimeError('Cannot open webcam')
        else:
            self._subscription = self.create_subscription(
                Image, self.get_parameter('image_topic').value,
                self._on_image, qos_profile_sensor_data,
            )
        self._worker = ThreadPoolExecutor(max_workers=1)
        self._timer = self.create_timer(0.01, self._tick)
        self.get_logger().info(
            'Local YOLOE ready; no cloud API. Do not run vlm_node on the '
            'same scene_topic concurrently.'
        )

    def _on_image(self, message):
        self._latest = (message, deepcopy(message.header), time.monotonic())

    def _predict(self, image):
        if isinstance(image, Image):
            image = self._bridge.imgmsg_to_cv2(image, desired_encoding='bgr8')
        return self._detector.predict(image)

    def _capture_fresh(self, header):
        stamp = header.stamp.sec + header.stamp.nanosec / 1e9
        if stamp == 0:
            return True  # Unknown source time; receipt age still applies.
        now = self.get_clock().now().nanoseconds / 1e9
        return -1.0 <= now - stamp <= self._settings.max_frame_age_sec

    def _tick(self):
        now = time.monotonic()
        if self._camera is not None:
            ok, frame = self._camera.read()
            if ok and frame is not None:
                header = Header()
                header.stamp = self.get_clock().now().to_msg()
                header.frame_id = self.get_parameter('camera_frame').value
                self._latest = (frame, header, time.monotonic())
            else:
                self._latest = None
                if now - self._camera_warning_at >= 10:
                    self.get_logger().warning('Webcam frame unavailable')
                    self._camera_warning_at = now
        if self._pending is not None:
            future, header, observation_id, received = self._pending
            if not future.done():
                return
            self._pending = None
            fresh = self._gate.finish(time.monotonic(), received)
            try:
                observation = future.result()
            except Exception as error:
                # Continuous mode must not spin on a broken frame/model.
                self._gate.next_at = max(
                    self._gate.next_at, time.monotonic() + 1.0
                )
                self.get_logger().error(
                    f'Local inference failed: {type(error).__name__}: {error}'
                )
                return
            if not fresh or not self._capture_fresh(header):
                self.get_logger().warning('Discarded an outdated result')
                return
            generated_at = self.get_clock().now().to_msg()
            record = payload(
                observation, observation_id, stamp_dict(header.stamp),
                stamp_dict(generated_at), header.frame_id, self._settings.model,
                self.get_parameter('is_demo').value,
            )
            scene = SceneObservation()
            scene.header = header
            scene.observation_id = observation_id
            scene.generated_at = generated_at
            scene.description = observation.description
            objects = String()
            objects.data = json.dumps(record, ensure_ascii=False,
                                      allow_nan=False)
            self._publisher.publish(scene)
            self._objects.publish(objects)
            self.get_logger().info(observation.description)
        if self._latest is None:
            return
        image, header, received = self._latest
        if not self._capture_fresh(header):
            self._latest = None
            return
        if self._gate.start(time.monotonic(), received):
            self._latest = None
            self._pending = (
                self._worker.submit(self._predict, image), header,
                f'obs-{uuid4().hex}', received,
            )

    def destroy_node(self):
        """Finish local inference and release camera resources once."""
        if self._closed:
            return None
        self._closed = True
        if self._timer is not None:
            self._timer.cancel()
        if self._worker is not None:
            self._worker.shutdown(wait=True, cancel_futures=True)
        if self._camera is not None:
            self._camera.release()
        return super().destroy_node()


def main(args=None):
    """Run until Ctrl+C or ROS shutdown."""
    rclpy.init(args=args)
    node = None
    try:
        node = YoloNode()
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        if node is not None:
            node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()
