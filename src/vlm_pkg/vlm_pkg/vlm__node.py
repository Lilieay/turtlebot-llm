"""Publish Qwen Cloud scene descriptions using the team's ROS interfaces."""

import base64
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import os
from pathlib import Path
import time
from uuid import uuid4

import cv2
import requests
import rclpy
from dotenv import load_dotenv
from ai_interfaces.msg import SceneObservation
from cv_bridge import CvBridge
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import Image
from std_msgs.msg import Header


class VlmNode(Node):
    """Keep the latest camera frame and allow one cloud request at a time."""

    def __init__(self):
        super().__init__('vlm_node')
        self.declare_parameter('image_topic', '/camera/image_raw')
        self.declare_parameter('scene_topic', '/vlm/scene')
        self.declare_parameter('use_webcam', False)
        self.declare_parameter('camera_index', 0)
        self.declare_parameter('camera_frame', 'camera_optical_frame')
        self.declare_parameter('model', 'qwen/qwen3.8-27b')
        self.declare_parameter('interval_sec', 5.0)
        self.declare_parameter('env_file', '')
        env_file = self.get_parameter('env_file').value
        if env_file:
            path = Path(env_file).expanduser()
            if not path.is_file():
                raise ValueError(f'Environment file not found: {path}')
            load_dotenv(path, override=False)
        else:
            # Workspace launch, package-directory launch, or source execution.
            candidates = (
                Path.cwd() / 'src' / 'vlm_pkg' / '.env',
                Path.cwd() / '.env',
                Path(__file__).resolve().parents[1] / '.env',
            )
            for path in candidates:
                if path.is_file():
                    load_dotenv(path, override=False)
                    break
        self._key = os.environ.get('GROQ_API_KEY', '').strip()
        if not self._key:
            raise ValueError('Set GROQ_API_KEY in src/vlm_pkg/.env or the environment')
        self._bridge = CvBridge()
        self._latest = None
        self._pending = None
        self._next_request = 0.0
        self._executor = ThreadPoolExecutor(max_workers=1)
        self._camera = None
        self._publisher = self.create_publisher(
            SceneObservation, self.get_parameter('scene_topic').value, 10)
        if self.get_parameter('use_webcam').value:
            self._camera = cv2.VideoCapture(
                self.get_parameter('camera_index').value)
            if not self._camera.isOpened():
                self._camera.release()
                self._executor.shutdown(wait=False)
                raise RuntimeError('Cannot open webcam')
        else:
            self._subscription = self.create_subscription(
                Image, self.get_parameter('image_topic').value,
                self._on_image, qos_profile_sensor_data)
        self._timer = self.create_timer(0.1, self._tick)
        self.get_logger().info('Qwen Cloud ready; publishing / SceneObservation')

    def _on_image(self, message):
        self._latest = message

    def _describe(self, image):
        if isinstance(image, Image):
            frame = self._bridge.imgmsg_to_cv2(image, desired_encoding='bgr8')
        else:
            frame = image
        height, width = frame.shape[:2]
        scale = min(1.0, 768 / max(height, width))
        if scale < 1.0:
            frame = cv2.resize(frame, (max(1, int(width * scale)),
                                       max(1, int(height * scale))))
        ok, encoded = cv2.imencode('.jpg', frame)
        if not ok:
            raise ValueError('Cannot encode camera image')
        data = base64.b64encode(encoded.tobytes()).decode('ascii')
        response = requests.post(
            'https://api.groq.com/openai/v1/chat/completions',
            headers={'Authorization': f'Bearer {self._key}'},
            json={
                'model': self.get_parameter('model').value,
                'messages': [{'role': 'user', 'content': [
                    {'type': 'text', 'text': (
                        'Describe the visible scene ahead of a mobile robot in '
                        'one or two short Thai sentences for a visitor subtitle. '
                        'Mention visible people and obstacles. Use uncertain '
                        'wording when an object is unclear, such as '
                        '"พบวัตถุคล้ายกล่องด้านหน้า". Describe only what is '
                        'visible; do not claim the robot stopped, changed route, '
                        'arrived, or acted because of an object. Do not claim '
                        'the path is safe or give movement commands. Return only '
                        'the description.')},
                    {'type': 'image_url', 'image_url': {
                        'url': f'data:image/jpeg;base64,{data}'}},
                ]}],
                'temperature': 0.0,
                'reasoning_effort': 'none',
                'max_completion_tokens': 512,
            }, timeout=(10, 60))
        if response.status_code != 200:
            # Avoid logging provider responses that could contain credentials.
            raise RuntimeError(f'Groq HTTP {response.status_code}')
        result = response.json()
        text = result['choices'][0]['message']['content']
        if not isinstance(text, str) or not text.strip():
            raise ValueError('Groq returned an empty description')
        return text.strip()

    def _tick(self):
        if self._camera is not None:
            ok, frame = self._camera.read()
            if ok:
                header = Header()
                header.stamp = self.get_clock().now().to_msg()
                header.frame_id = self.get_parameter('camera_frame').value
                self._latest = (frame, header)
        if self._pending is not None:
            future, header, observation_id = self._pending
            if not future.done():
                return
            self._pending = None
            try:
                description = future.result()
            except Exception as error:
                self.get_logger().error(
                    f'Scene unavailable ({type(error).__name__}: '
                    f'{str(error).replace(self._key, "[REDACTED]")}); retry in 60s')
                self._next_request = time.monotonic() + 60
                return
            message = SceneObservation()
            message.header = header
            message.observation_id = observation_id
            message.generated_at = self.get_clock().now().to_msg()
            message.description = description
            self._publisher.publish(message)
            self.get_logger().info(description)
            self._next_request = time.monotonic() + max(
                1.0, self.get_parameter('interval_sec').value)
        if self._latest is None or time.monotonic() < self._next_request:
            return
        latest = self._latest
        self._latest = None
        if isinstance(latest, tuple):
            image, header = latest
        else:
            image, header = latest, deepcopy(latest.header)
        self._pending = (
            self._executor.submit(self._describe, image),
            header, f'obs-{uuid4().hex}')

    def destroy_node(self):
        """Release camera and let the bounded in-flight request finish."""
        self._timer.cancel()
        if self._camera is not None:
            self._camera.release()
        self._executor.shutdown(wait=True, cancel_futures=True)
        return super().destroy_node()


def main(args=None):
    """Start the ROS executor and clean up on Control+C."""
    rclpy.init(args=args)
    node = None
    try:
        node = VlmNode()
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        if node is not None:
            node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()
