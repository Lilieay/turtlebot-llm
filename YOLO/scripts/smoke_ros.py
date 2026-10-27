"""Send a bundled sample image through the real local model and ROS topics."""

import importlib.util
import json
from pathlib import Path
import time
from uuid import uuid4

import cv2
from cv_bridge import CvBridge
from ai_interfaces.msg import SceneObservation
import rclpy
from rclpy.executors import SingleThreadedExecutor
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import Image
from std_msgs.msg import String

from yolo_pkg.node import YoloNode


def main():
    """Use unique topics; run in an isolated ROS domain as the guide shows."""
    suffix = uuid4().hex
    prefix = f'/yolo_smoke_{suffix}'
    rclpy.init(args=[
        '--ros-args', '-p', f'image_topic:={prefix}/image',
        '-p', f'scene_topic:={prefix}/scene',
        '-p', f'detections_topic:={prefix}/objects', '-p', 'is_demo:=true',
    ])
    yolo = peer = executor = None
    try:
        yolo = YoloNode()
        peer = Node('yolo_model_smoke_peer')
        scenes, objects = [], []
        peer.create_subscription(SceneObservation, f'{prefix}/scene',
                                 scenes.append, 10)
        peer.create_subscription(String, f'{prefix}/objects', objects.append, 10)
        publisher = peer.create_publisher(Image, f'{prefix}/image',
                                           qos_profile_sensor_data)
        executor = SingleThreadedExecutor()
        executor.add_node(yolo)
        executor.add_node(peer)

        def spin_until(predicate):
            deadline = time.monotonic() + 20
            while not predicate() and time.monotonic() < deadline:
                executor.spin_once(timeout_sec=0.05)
            if not predicate():
                raise RuntimeError('Timed out waiting for ROS image/result')

        spin_until(lambda: publisher.get_subscription_count() > 0)
        assets = (Path(importlib.util.find_spec('ultralytics').origin).parent
                  / 'assets')
        frame = cv2.imread(str(assets / 'bus.jpg'))
        image = CvBridge().cv2_to_imgmsg(frame, encoding='bgr8')
        image.header.stamp = peer.get_clock().now().to_msg()
        image.header.frame_id = 'sample_camera'
        publisher.publish(image)
        spin_until(lambda: bool(scenes and objects))
        record = json.loads(objects[0].data)
        people = sum(obj['label'] == 'person' for obj in record['objects'])
        if (people < 1 or scenes[0].header != image.header
                or record['observation_id'] != scenes[0].observation_id
                or record['description'] != scenes[0].description
                or record['is_demo'] is not True):
            raise RuntimeError('Real-model ROS smoke output did not match')
        print(json.dumps({
            'ros_model_smoke': 'passed', 'people_detected': people,
            'inference_ms': record['inference_ms'],
            'description': scenes[0].description,
            'observation_id': scenes[0].observation_id,
        }, ensure_ascii=False))
    finally:
        if executor is not None:
            executor.shutdown()
        if yolo is not None:
            yolo.destroy_node()
        if peer is not None:
            peer.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
