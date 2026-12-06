"""Publish intent decisions as the shared WebSocket interface message."""

from agent_pkg.catalog.destinations import DESTINATION_IDS
from agent_pkg.catalog.settings import INTENT_RESULT_TOPIC
from agent_pkg.intent_logic.interpreter import (
    Clarify, Decision, Failed, Navigate, Unsupported,
)
from agent_pkg.intent_logic.policy import Request

from ai_interfaces.msg import IntentResult
from ai_interfaces.types import DurabilityPolicy, QoSProfile, ReliabilityPolicy


class IntentResultPublisher:
    """Convert domain decisions to the public IntentResult message."""

    def __init__(self, node):
        """Create the publisher with reliable volatile delivery."""
        qos = QoSProfile(depth=10)
        qos.reliability = ReliabilityPolicy.RELIABLE
        qos.durability = DurabilityPolicy.VOLATILE
        self._node = node
        self._publisher = node.create_publisher(
            IntentResult, INTENT_RESULT_TOPIC, qos,
        )

    def publish(self, request: Request, decision: Decision) -> None:
        """Publish the interpretation and its source request metadata."""
        message = IntentResult()
        message.stamp = self._node.get_clock().now().to_msg()
        message.request_id = request.request_id
        message.session_id = request.session_id

        if isinstance(decision, Navigate):
            message.status = IntentResult.NAVIGATE
            message.destination_id = DESTINATION_IDS[decision.destination]
        elif isinstance(decision, Clarify):
            message.status = IntentResult.CLARIFY
            message.message = decision.question
        elif isinstance(decision, Unsupported):
            message.status = IntentResult.UNSUPPORTED
            message.message = decision.explanation
        elif isinstance(decision, Failed):
            message.status = IntentResult.FAILED
            message.error_code = decision.code
            message.message = decision.message
        else:
            raise TypeError(
                f'Unsupported intent decision: {type(decision).__name__}',
            )

        self._publisher.publish(message)
