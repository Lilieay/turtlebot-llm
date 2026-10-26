"""Actual ROS pub/sub smoke test, skipped when ROS dependencies are absent."""

import importlib.util
import time
from uuid import uuid4

import numpy as np
import pytest


def test_ros_image_to_scene(monkeypatch):
    """Deliver a synthetic camera message through actual ROS middleware."""
    if importlib.util.find_spec('rclpy') is None:
        pytest.skip('ROS 2 is not installed; middleware integration untested')
    import rclpy
    from ai_interfaces.msg import SceneObservation
    from cv_bridge import CvBridge
    from rclpy.executors import SingleThreadedExecutor
    from rclpy.node import Node
    from rclpy.qos import qos_profile_sensor_data
    from sensor_msgs.msg import Image
    from vlm_pkg import vlm__node

    suffix = uuid4().hex
    image_topic = f'/vlm_qa_{suffix}/image'
    scene_topic = f'/vlm_qa_{suffix}/scene'
    monkeypatch.setattr(vlm__node, 'load_api_key', lambda *args: 'dummy-key')
    monkeypatch.setattr(vlm__node, 'describe_frame', lambda *args: 'เห็นวงกลม')
    rclpy.init(
        args=[
            '--ros-args',
            '-p',
            f'image_topic:={image_topic}',
            '-p',
            f'scene_topic:={scene_topic}',
        ]
    )
    vlm = peer = executor = None
    try:
        vlm = vlm__node.VlmNode()
        peer = Node('vlm_qa_peer')
        received = []
        peer.create_subscription(
            SceneObservation, scene_topic, received.append, 10
        )
        publisher = peer.create_publisher(
            Image, image_topic, qos_profile_sensor_data
        )
        executor = SingleThreadedExecutor()
        executor.add_node(vlm)
        executor.add_node(peer)
        image = CvBridge().cv2_to_imgmsg(
            np.zeros((100, 100, 3), np.uint8), encoding='bgr8'
        )
        image.header.stamp = peer.get_clock().now().to_msg()
        image.header.frame_id = 'qa_camera'
        deadline = time.monotonic() + 10
        while not received and time.monotonic() < deadline:
            publisher.publish(image)
            executor.spin_once(timeout_sec=0.05)
        assert received, 'No SceneObservation received over ROS middleware'
        assert received[0].description == 'เห็นวงกลม'
        assert received[0].header == image.header
        assert received[0].observation_id.startswith('obs-')
    finally:
        if executor is not None:
            executor.shutdown()
        if vlm is not None:
            vlm.destroy_node()
        if peer is not None:
            peer.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()
