"""Translate between intent data and the official navigation Action."""

from dataclasses import dataclass
import math
import json

from action_msgs.msg import GoalStatus
from agent_pkg.catalog.destinations import Destination, DESTINATION_IDS
from agent_pkg.catalog.settings import NAVIGATE_ACTION
from agent_pkg.intent_logic.policy import Request
from ai_interfaces.action import GuideToDestination
from rclpy.action import ActionClient
from rclpy.node import Node
from rclpy.task import Future
from rclpy.qos import QoSProfile
from std_srvs.srv import Trigger


@dataclass(frozen=True)
class ActionOutcome:
    """Decoded status and error data without generated ROS messages."""

    terminal: bool
    status: int
    error_code: int


class NavigationAction:
    """Provide stateless Action encoding and synchronous future decoding."""

    def __init__(self, node: Node, goal_validity_sec: float = 30.0) -> None:
        """Create the official navigation transport with ROS remapping."""
        if not math.isfinite(goal_validity_sec) or goal_validity_sec <= 0:
            raise ValueError('goal_validity_sec must be finite and positive')
        self._node = node
        self._handle = None
        self._cancel_on_accept = False
        self._goal_validity_ns = round(goal_validity_sec * 1_000_000_000)
        self._client = ActionClient(
            node, GuideToDestination, NAVIGATE_ACTION,
            goal_service_qos_profile=QoSProfile(depth=64),
            result_service_qos_profile=QoSProfile(depth=64),
            cancel_service_qos_profile=QoSProfile(depth=64),
        )
        self._outcome_client = (node.create_client(Trigger, '/robot/navigation_outcome')
                                if hasattr(node, 'create_client') else None)

    def lookup_outcome(self):
        if self._outcome_client is None or not self._outcome_client.service_is_ready():
            raise RuntimeError('Robot outcome service unavailable')
        return self._outcome_client.call_async(Trigger.Request())

    def discard_outcome(self, future):
        self._outcome_client.remove_pending_request(future)
        future.cancel()

    def decode_outcome(self, future, request_id):
        response = future.result()
        if not response.success:
            return None
        snapshot = json.loads(response.message)
        if snapshot.get('active_request_id'):
            return None
        for outcome in snapshot.get('outcomes', []):
            if outcome.get('request_id') != request_id:
                continue
            status, code = outcome.get('status'), outcome.get('error_code')
            if type(status) is not int or type(code) is not int:
                return None
            if status in (4, 5, 6) and 0 <= code <= 65535:
                return ActionOutcome(True, status, code)
        return None

    def request_cancel(self):
        """Queue cancellation even when goal acceptance arrives late."""
        self._cancel_on_accept = True
        if self._handle is not None:
            return self._handle.cancel_goal_async()
        return None

    def server_is_ready(self) -> bool:
        """Report whether the Action server is currently available."""
        return self._client.server_is_ready()

    def send(self, request: Request, destination: Destination) -> Future:
        """Send an approved destination and return the Future of a goal handle."""
        self._handle = None
        self._cancel_on_accept = False
        goal = GuideToDestination.Goal()
        goal.request_id = request.request_id
        goal.destination_id = DESTINATION_IDS[destination]
        deadline_ns = self._node.get_clock().now().nanoseconds + self._goal_validity_ns
        goal.valid_until.sec, goal.valid_until.nanosec = divmod(deadline_ns, 1_000_000_000)
        return self._client.send_goal_async(goal)

    def receive_goal(self, future: Future) -> Future | None:
        """
        Read a done goal-handle Future and return its result Future or None.

        Call only after done() is true. Rejection returns None. Acceptance
        requests the result immediately and returns the original ROS Future.
        """
        handle = future.result()
        if not handle.accepted:
            return None
        self._handle = handle
        result = handle.get_result_async()
        if self._cancel_on_accept:
            handle.cancel_goal_async()
        return result

    def receive_result(self, future: Future) -> ActionOutcome:
        """
        Read a done result Future into ActionOutcome, preserving exceptions.

        Call only after done() is true. Terminal is true only for a known
        succeeded, canceled, or aborted status.
        """
        outcome = future.result()
        terminal = outcome.status in (
            GoalStatus.STATUS_SUCCEEDED,
            GoalStatus.STATUS_CANCELED,
            GoalStatus.STATUS_ABORTED,
        )
        return ActionOutcome(
            terminal, outcome.status, outcome.result.error_code if terminal else 0,
        )

    def close(self) -> None:
        """Destroy the Action transport after the controller has drained."""
        self._client.destroy()
