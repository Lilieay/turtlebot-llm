"""Actual WebSocket pub/sub smoke test for VlmNode with mocked cloud response."""

import time
from uuid import uuid4

import numpy as np

from ai_interfaces import ws_node
from ai_interfaces.msg import Image, SceneObservation
from ai_interfaces.types import Header, Parameter, qos_profile_sensor_data
from ai_interfaces.ws_node import SingleThreadedWsExecutor, WsContext, WsNode
from vlm_pkg import vlm__node


def test_ws_image_to_scene(monkeypatch):
    """Deliver a synthetic camera message through WebSocket pub/sub."""
    suffix = uuid4().hex
    image_topic = f'/vlm_qa_{suffix}/image'
    scene_topic = f'/vlm_qa_{suffix}/scene'
    monkeypatch.setattr(vlm__node, 'load_api_key', lambda *args: 'dummy-key')
    monkeypatch.setattr(vlm__node, 'describe_frame', lambda *args: 'เห็นวงกลม')

    context = WsContext()
    ws_node.init(context=context)
    vlm = peer = executor = None
    try:
        vlm = vlm__node.VlmNode(
            context=context,
            parameter_overrides=[
                Parameter('image_topic', image_topic),
                Parameter('scene_topic', scene_topic),
            ],
        )
        peer = WsNode('vlm_qa_peer', context=context)
        received = []
        peer.create_subscription(
            SceneObservation, scene_topic, received.append, 10,
        )
        publisher = peer.create_publisher(
            Image, image_topic, qos_profile_sensor_data,
        )
        executor = SingleThreadedWsExecutor(context=context)
        executor.add_node(vlm)
        executor.add_node(peer)

        header = Header(stamp=peer.get_clock().now().to_msg(), frame_id='qa_camera')
        image = Image.from_bgr(np.zeros((100, 100, 3), np.uint8), header=header)

        deadline = time.monotonic() + 10
        while not received and time.monotonic() < deadline:
            publisher.publish(image)
            executor.spin_once(timeout_sec=0.05)
        assert received, 'No SceneObservation received over WebSocket'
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
        context.shutdown()
