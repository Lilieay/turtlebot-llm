"""Publish Qwen Cloud scene descriptions using the team's ROS interfaces."""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import math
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
from std_msgs.msg import Header

from vlm_pkg.cloud import CloudError, describe_frame
from vlm_pkg.config import load_api_key


class VlmNode(Node):
    """Keep the latest camera frame and allow one cloud request at a time."""

    def __init__(self):
        """Configure ROS resources, cleaning up even if startup fails."""
        super().__init__('vlm_node')
        self._timer = None
        self._camera = None
        self._executor = None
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
            'use_webcam': False,
            'camera_index': 0,
            'camera_frame': 'camera_optical_frame',
            'model': 'qwen/qwen3.8-27b',
            'interval_sec': 5.0,
            'max_frame_age_sec': 30.0,
            'env_file': '',
        }
        for name, value in defaults.items():
            self.declare_parameter(name, value)
        self._interval = float(self.get_parameter('interval_sec').value)
        self._max_age = float(self.get_parameter('max_frame_age_sec').value)
        if not math.isfinite(self._interval) or self._interval < 1.0:
            raise ValueError('interval_sec must be finite and at least 1')
        if not math.isfinite(self._max_age) or self._max_age <= 0:
            raise ValueError('max_frame_age_sec must be finite and positive')
        self._key = load_api_key(self.get_parameter('env_file').value)
        self._model = self.get_parameter('model').value
        if not self._model.strip():
            raise ValueError('model must not be empty')
        self._bridge = CvBridge()
        self._latest = None
        self._pending = None
        self._enabled = True
        self._next_request = 0.0
        self._last_camera_warning = float('-inf')
        self._publisher = self.create_publisher(
            SceneObservation, self.get_parameter('scene_topic').value, 10
        )
        if self.get_parameter('use_webcam').value:
            self._camera = cv2.VideoCapture(
                self.get_parameter('camera_index').value
            )
            if not self._camera.isOpened():
                raise RuntimeError('Cannot open webcam')
        else:
            self._subscription = self.create_subscription(
                Image,
                self.get_parameter('image_topic').value,
                self._on_image,
                qos_profile_sensor_data,
            )
        self._executor = ThreadPoolExecutor(max_workers=1)
        self._timer = self.create_timer(0.1, self._tick)
        self.get_logger().info(
            f'Qwen Cloud ready: {self._model} -> '
            f"{self.get_parameter('scene_topic').value}"
        )

    def _on_image(self, message):
        self._latest = (message, deepcopy(message.header), time.monotonic())

    def _describe(self, image):
        if isinstance(image, Image):
            image = self._bridge.imgmsg_to_cv2(image, desired_encoding='bgr8')
        return describe_frame(image, self._key, self._model)

    def _tick(self):
        if not self._enabled:
            return
        now = time.monotonic()
        self._capture_webcam(now)
        if not self._collect_description():
            return
        self._submit_latest_frame()

    def _capture_webcam(self, now):
        """Refresh the latest frame when a local camera is configured."""
        if self._camera is not None:
            ok, frame = self._camera.read()
            if ok and frame is not None:
                header = Header()
                header.stamp = self.get_clock().now().to_msg()
                header.frame_id = self.get_parameter('camera_frame').value
                self._latest = (frame, header, time.monotonic())
            else:
                self._latest = None
                if now - self._last_camera_warning >= 10:
                    self.get_logger().warning('Webcam frame unavailable')
                    self._last_camera_warning = now

    def _collect_description(self):
        """Publish a completed description; report whether scheduling can continue."""
        if self._pending is not None:
            future, header, observation_id, received_at = self._pending
            if not future.done():
                return False
            self._pending = None
            try:
                description = future.result()
            except Exception as error:
                permanent = isinstance(error, CloudError) and error.permanent
                delay = (
                    error.retry_after if isinstance(error, CloudError) else 60
                )
                # Network/conversion exceptions may contain image or key data.
                safe_error = (
                    str(error)
                    if isinstance(error, CloudError)
                    else (type(error).__name__)
                )
                self._enabled = not permanent
                action = (
                    'fix configuration and restart'
                    if permanent
                    else (f'retry in {delay:.0f}s')
                )
                self.get_logger().error(
                    f'Scene unavailable: {safe_error}; {action}'
                )
                self._next_request = time.monotonic() + delay
                return False
            self._next_request = time.monotonic() + self._interval
            if time.monotonic() - received_at > self._max_age:
                self.get_logger().warning('Discarded an outdated cloud result')
                return False
            message = SceneObservation()
            message.header = header
            message.observation_id = observation_id
            message.generated_at = self.get_clock().now().to_msg()
            message.description = description
            self._publisher.publish(message)
            self.get_logger().info(description)
        return True

    def _submit_latest_frame(self):
        """Schedule one fresh frame when the cloud interval permits."""
        if self._latest is None or time.monotonic() < self._next_request:
            return
        image, header, received_at = self._latest
        self._latest = None
        if time.monotonic() - received_at > self._max_age:
            return
        self._pending = (
            self._executor.submit(self._describe, image),
            header,
            f'obs-{uuid4().hex}',
            received_at,
        )

    def destroy_node(self):
        """Release resources once and finish any outstanding cloud request."""
        if self._closed:
            return None
        self._closed = True
        if self._timer is not None:
            self._timer.cancel()
        if self._camera is not None:
            self._camera.release()
        if self._executor is not None:
            self._executor.shutdown(wait=True, cancel_futures=True)
        return super().destroy_node()


def main(args=None):
    """Start the ROS executor and clean up on Control+C or context shutdown."""
    rclpy.init(args=args)
    node = None
    try:
        node = VlmNode()
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        if node is not None:
            node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()
