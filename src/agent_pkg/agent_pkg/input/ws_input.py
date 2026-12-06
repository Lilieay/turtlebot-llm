"""Convert WebSocket input messages into controller data."""

import time

from agent_pkg.catalog.settings import NAVIGATION_STATE_TOPIC, USER_REQUEST_TOPIC
from agent_pkg.intent_logic.policy import (
    Request, RobotState, timestamp_ns,
)
from ai_interfaces.msg import NavigationState, UserRequest
from ai_interfaces.types import QoSProfile


class WsInput:
    """Own WebSocket topic subscriptions and preserve their source metadata."""

    def __init__(self, node, controller, *, monotonic=time.monotonic):
        """Connect official inputs to one controller and logger."""
        self._controller = controller
        self._node = node
        self._monotonic = monotonic
        self._logger = node.get_logger()
        self._last_state_received = monotonic()
        self._last_reader_retry = -float('inf')
        self._waiting_for_state = False
        self._closed = False
        self._subscription = node.create_subscription(
            UserRequest, USER_REQUEST_TOPIC, self.receive_request, 10,
        )
        self._state_subscription = self._create_state_subscription()
        self._reader_timer = node.create_timer(1.0, self.check_navigation_subscription)

    def _create_state_subscription(self):
        return self._node.create_subscription(
            NavigationState, NAVIGATION_STATE_TOPIC,
            self.receive_navigation_state,
            QoSProfile(depth=1),
        )

    def check_navigation_subscription(self):
        """Rejoin topic subscription after silence without resetting Action ownership."""
        now = self._monotonic()
        silence = now - self._last_state_received
        if self._closed or silence < 5.0 or now - self._last_reader_retry < 10.0:
            return
        self._last_reader_retry = now
        self._logger.warning(
            f'Navigation subscription silent for {silence:.1f}s; '
            'recreating reader; dispatch still requires fresh Robot state'
        )
        try:
            replacement = self._create_state_subscription()
        except RuntimeError as exc:
            self._logger.error(f'Navigation reader recovery failed ({type(exc).__name__})')
            return
        previous = self._state_subscription
        self._state_subscription = replacement
        self._node.destroy_subscription(previous)
        self._waiting_for_state = True

    def close(self):
        """Stop reader recovery before the controller and node close."""
        self._closed = True
        self._reader_timer.cancel()

    def receive_navigation_state(self, msg):
        """Translate a well-formed source timestamp without refreshing it."""
        self._last_state_received = self._monotonic()
        if self._waiting_for_state:
            self._logger.info(
                'Navigation subscription receiving again; validating source timestamp'
            )
            self._waiting_for_state = False
        try:
            stamp_ns = timestamp_ns(msg.stamp)
        except ValueError:
            return
        self._controller.receive_navigation_state(RobotState(
            stamp_ns, msg.phase, msg.ready_for_goal, msg.error_code,
        ))

    def receive_request(self, msg):
        """Translate Backend-accepted input and retain session tracing metadata."""
        self._logger.info(f'Received request {msg.request_id}')
        self._controller.receive_request(Request(
            msg.request_id, msg.session_id, msg.text,
        ))
