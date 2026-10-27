"""Translate between intent data and the official navigation Action."""

from dataclasses import dataclass
import math

from action_msgs.msg import GoalStatus
from agent_pkg.catalog.destinations import Destination, DESTINATION_IDS
from agent_pkg.catalog.settings import NAVIGATE_ACTION
from agent_pkg.intent_logic.policy import Request
from ai_interfaces.action import GuideToDestination
from rclpy.action import ActionClient
from rclpy.node import Node
from rclpy.task import Future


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
        self._goal_validity_ns = round(goal_validity_sec * 1_000_000_000)
        self._client = ActionClient(
            node, GuideToDestination, NAVIGATE_ACTION,
        )

    def server_is_ready(self) -> bool:
        """Report whether the Action server is currently available."""
        return self._client.server_is_ready()

    def send(self, request: Request, destination: Destination) -> Future:
        """Send an approved destination and return the Future of a goal handle."""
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
        return handle.get_result_async() if handle.accepted else None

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
