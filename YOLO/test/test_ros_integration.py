"""Exercise real ROS middleware with deterministic local detector results."""

import importlib.util
import json
import time
from uuid import uuid4

import numpy as np
import pytest

from yolo_pkg.detector import Detection, Observation


@pytest.mark.skipif(importlib.util.find_spec('rclpy') is None,
                    reason='Requires Ubuntu with ROS 2 and ai_interfaces')
@pytest.mark.parametrize('interval', [0.0, 5.0])
def test_image_to_scene_and_objects(monkeypatch, interval):
    """Preserve metadata, correlate outputs, and avoid processing one frame twice."""
    import rclpy
    from ai_interfaces.msg import SceneObservation
    from cv_bridge import CvBridge
    from rclpy.executors import SingleThreadedExecutor
    from rclpy.node import Node
    from rclpy.qos import qos_profile_sensor_data
    from sensor_msgs.msg import Image
    from std_msgs.msg import String
    from yolo_pkg import node as module

    class FakeDetector:
        def __init__(self, settings):
            self.frames = []

        def predict(self, frame):
            self.frames.append(frame)
            objects = (Detection('person', 'คน', 0.8,
                                 (0.1, 0.2, 0.3, 0.9), 'left', False),)
            return Observation('ในภาพ: พบคน 1 รายการ', objects,
                               frame.shape[1], frame.shape[0], 1.0)

    monkeypatch.setattr(module, 'Detector', FakeDetector)
    suffix = uuid4().hex
    image_topic = f'/yolo_test_{suffix}/image'
    scene_topic = f'/yolo_test_{suffix}/scene'
    objects_topic = f'/yolo_test_{suffix}/objects'
    rclpy.init(args=['--ros-args',
                    '-p', f'image_topic:={image_topic}',
                    '-p', f'scene_topic:={scene_topic}',
                    '-p', f'detections_topic:={objects_topic}',
                    '-p', f'interval_sec:={interval}',
                    '-p', 'is_demo:=true'])
    yolo = peer = executor = None
    try:
        yolo = module.YoloNode()
        peer = Node('yolo_test_peer')
        scenes, objects = [], []
        peer.create_subscription(SceneObservation, scene_topic, scenes.append, 10)
        peer.create_subscription(String, objects_topic, objects.append, 10)
        publisher = peer.create_publisher(Image, image_topic, qos_profile_sensor_data)
        executor = SingleThreadedExecutor()
        executor.add_node(yolo)
        executor.add_node(peer)

        def spin_until(predicate, seconds=10):
            deadline = time.monotonic() + seconds
            while not predicate() and time.monotonic() < deadline:
                executor.spin_once(timeout_sec=0.02)
            assert predicate()

        spin_until(lambda: publisher.get_subscription_count() > 0)
        image = CvBridge().cv2_to_imgmsg(np.zeros((100, 120, 3), np.uint8),
                                       encoding='bgr8')
        image.header.stamp = peer.get_clock().now().to_msg()
        image.header.frame_id = 'test_camera'
        publisher.publish(image)
        spin_until(lambda: len(scenes) == len(objects) == 1)
        decoded = json.loads(objects[0].data)
        assert scenes[0].header == image.header
        assert scenes[0].observation_id == decoded['observation_id']
        assert scenes[0].description == decoded['description']
        assert decoded['is_demo'] is True
        assert decoded['objects'][0]['confidence'] == 0.8
        assert decoded['header']['stamp'] == module.stamp_dict(image.header.stamp)
        assert decoded['generated_at'] == module.stamp_dict(scenes[0].generated_at)
        assert len(yolo._detector.frames) == 1

        # Continuous mode processes the next frame without the optional rest.
        image.header.stamp = peer.get_clock().now().to_msg()
        publisher.publish(image)
        if interval:
            until = time.monotonic() + 1
            while time.monotonic() < until:
                executor.spin_once(timeout_sec=0.02)
            assert len(yolo._detector.frames) == 1
        spin_until(lambda: len(scenes) == len(objects) == 2,
                   seconds=7 if interval else 2)
        assert len(yolo._detector.frames) == 2
        assert scenes[0].observation_id != scenes[1].observation_id

        # Old source timestamps are rejected even if just received.
        image.header.stamp.sec -= 60
        publisher.publish(image)
        until = time.monotonic() + 0.5
        while time.monotonic() < until:
            executor.spin_once(timeout_sec=0.02)
        assert yolo._latest is None
        assert len(scenes) == 2
    finally:
        if executor is not None:
            executor.shutdown()
        if yolo is not None:
            yolo.destroy_node()
        if peer is not None:
            peer.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()
