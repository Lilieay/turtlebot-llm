"""Verify intent decisions map to the shared ROS result message."""

from types import SimpleNamespace

import pytest

pytest.importorskip('rclpy')
pytest.importorskip('ai_interfaces.msg')

from agent_pkg.catalog.destinations import Destination  # noqa: E402
from agent_pkg.intent_logic.interpreter import (  # noqa: E402
    Clarify, Failed, Navigate, Unsupported,
)
from agent_pkg.intent_logic.policy import Request  # noqa: E402
from agent_pkg.output.intent_result import IntentResultPublisher  # noqa: E402

IntentResult = pytest.importorskip('ai_interfaces.msg').IntentResult
Time = pytest.importorskip('builtin_interfaces.msg').Time


class FakePublisher:
    """Collect messages published by the adapter."""

    def __init__(self):
        """Initialize the collected message list."""
        self.messages = []

    def publish(self, message):
        """Record one message."""
        self.messages.append(message)


class FakeNode:
    """Provide the ROS methods used to create and timestamp a publisher."""

    def __init__(self):
        """Initialize a fake ROS node."""
        self.publisher = FakePublisher()
        self.created = None

    def create_publisher(self, message_type, topic, qos):
        """Record the publisher contract and return its fake publisher."""
        self.created = message_type, topic, qos
        return self.publisher

    def get_clock(self):
        """Return a stable fake clock."""
        return SimpleNamespace(
            now=lambda: SimpleNamespace(to_msg=lambda: Time(sec=42)),
        )


@pytest.mark.parametrize('decision,status,destination,message,error_code', [
    (
        Navigate(Destination.A), IntentResult.NAVIGATE,
        'A', '', '',
    ),
    (
        Clarify('บูธไหน'), IntentResult.CLARIFY, '', 'บูธไหน', '',
    ),
    (
        Unsupported('นำทางได้เฉพาะบูธ'), IntentResult.UNSUPPORTED, '',
        'นำทางได้เฉพาะบูธ', '',
    ),
    (
        Failed('invalid_json', 'ValueError'), IntentResult.FAILED, '', '',
        'invalid_json',
    ),
    (
        Failed('robot_busy', message='หุ่นยังไม่ว่าง กรุณารอให้จบงานก่อนครับ'),
        IntentResult.FAILED, '', 'หุ่นยังไม่ว่าง กรุณารอให้จบงานก่อนครับ',
        'robot_busy',
    ),
])
def test_publish_maps_decisions_without_leaking_exception_type(
    decision, status, destination, message, error_code,
):
    """Map one domain decision to a sanitized ROS result."""
    node = FakeNode()
    adapter = IntentResultPublisher(node)
    request = Request('request-1', 'session-1', 'พาไปบูธ')
    adapter.publish(request, decision)

    result = node.publisher.messages[0]
    assert result.stamp == Time(sec=42)
    assert result.request_id == 'request-1'
    assert result.session_id == 'session-1'
    assert result.status == status
    assert result.destination_id == destination
    assert result.message == message
    assert result.error_code == error_code
    assert 'ValueError' not in repr(result)
    assert node.created[1] == '/guide/intent_result'
    assert node.created[2].depth == 10
    assert node.created[2].reliability == 1
    assert node.created[2].durability == 2
