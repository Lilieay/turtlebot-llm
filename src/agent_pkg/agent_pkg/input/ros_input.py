"""Convert ROS input messages into controller data."""

from agent_pkg.catalog.settings import NAVIGATION_STATE_TOPIC, USER_REQUEST_TOPIC
from agent_pkg.intent_logic.policy import (
    Request, RobotState, timestamp_ns,
)
from ai_interfaces.msg import NavigationState, UserRequest


class RosInput:
    """Own ROS subscriptions and preserve their source metadata."""

    def __init__(self, node, controller):
        """Connect official inputs to one controller and logger."""
        self._controller = controller
        self._logger = node.get_logger()
        self._subscription = node.create_subscription(
            UserRequest, USER_REQUEST_TOPIC, self.receive_request, 10,
        )
        self._state_subscription = node.create_subscription(
            NavigationState, NAVIGATION_STATE_TOPIC,
            self.receive_navigation_state, 10,
        )

    def receive_navigation_state(self, msg):
        """Translate a well-formed source timestamp without refreshing it."""
        try:
            stamp_ns = timestamp_ns(msg.stamp)
        except ValueError:
            return
        self._controller.receive_navigation_state(RobotState(
            stamp_ns, msg.phase, msg.ready_for_goal, msg.error_code,
        ))

    def receive_request(self, msg):
        """Translate request metadata without granting session authority."""
        self._logger.info(f'Received request {msg.request_id}')
        try:
            request = Request(
                msg.request_id, msg.session_id, msg.text,
                timestamp_ns(msg.valid_until),
            )
        except ValueError:
            self._logger.warning('Rejected malformed request deadline')
            return
        self._controller.receive_request(request)
