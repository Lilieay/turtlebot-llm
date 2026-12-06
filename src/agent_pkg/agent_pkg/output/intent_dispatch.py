"""Publish sender-side Action dispatch evidence for Staff inspection."""

from agent_pkg.catalog.destinations import DESTINATION_IDS
from ai_interfaces.msg import IntentDispatch
from ai_interfaces.types import QoSProfile


class IntentDispatchPublisher:
    """Keep diagnostic delivery independent from navigation control."""

    def __init__(self, node):
        self._node = node
        self._publisher = node.create_publisher(
            IntentDispatch, '/guide/intent_dispatch', QoSProfile(depth=10),
        )

    def publish(self, request, destination, status):
        message = IntentDispatch()
        message.stamp = self._node.get_clock().now().to_msg()
        message.request_id = request.request_id
        message.session_id = request.session_id
        message.destination_id = DESTINATION_IDS[destination]
        message.status = {
            'sent': IntentDispatch.SENT,
            'unknown': IntentDispatch.UNKNOWN,
        }[status]
        self._publisher.publish(message)
