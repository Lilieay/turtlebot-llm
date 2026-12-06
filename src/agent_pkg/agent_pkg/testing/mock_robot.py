"""A nonblocking mock Robot with WebSocket Action and outcome service semantics."""

import argparse
from collections import deque
import json
import math
import time

from agent_pkg.catalog.destinations import DESTINATION_IDS
from agent_pkg.catalog.settings import NAVIGATE_ACTION, NAVIGATION_STATE_TOPIC
from agent_pkg.intent_logic.policy import DEFAULT_DISPATCH_POLICY, valid_identifier
from ai_interfaces import ws_node
from ai_interfaces.action import CancelResponse, GoalResponse, GoalStatus, GuideToDestination
from ai_interfaces.msg import NavigationState
from ai_interfaces.srv import Trigger
from ai_interfaces.types import DurabilityPolicy, ExternalShutdownException, Parameter, QoSProfile, ReliabilityPolicy
from ai_interfaces.ws_node import WsActionServer, WsNode


class MockRobot(WsNode):
    """Keep publishing source-stamped heartbeats while goals execute."""

    def __init__(self, **node_kwargs):
        """Start at READY and expose the official endpoints over WebSocket."""
        super().__init__('mock_robot', **node_kwargs)
        self._trip_duration = self.declare_parameter('trip_duration_sec', 1.5).value
        if (
            isinstance(self._trip_duration, bool)
            or not math.isfinite(self._trip_duration)
            or self._trip_duration <= 0
        ):
            raise ValueError('trip_duration_sec must be finite and positive')
        self._seen_request_ids = deque(maxlen=256)
        self._outcomes = deque(maxlen=64)
        self._reserved_id = None
        self._goal_handle = None
        self._started_at = 0.0
        self._phase = 'READY'
        self._request_id = ''
        self._destination_id = ''
        self._distance = -1.0
        self._closed = False
        self._error_code = 0
        self._error_msg = ''
        self._publisher = self.create_publisher(
            NavigationState, NAVIGATION_STATE_TOPIC,
            QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE,
                       durability=DurabilityPolicy.TRANSIENT_LOCAL),
        )
        self._server = WsActionServer(
            self,
            GuideToDestination,
            NAVIGATE_ACTION,
            execute_callback=self.execute,
            goal_callback=self.accept_goal,
            cancel_callback=self.accept_cancel,
        )
        self._outcome_service = self.create_service(
            Trigger, '/robot/navigation_outcome', self._get_navigation_outcome,
        )
        self._timer = self.create_timer(0.1, self.tick)
        self.get_logger().warning(
            f'Mock Robot on {NAVIGATE_ACTION}. '
            'A/B/C/D only; ARRIVED allows the next goal when ready.'
        )

    def _get_navigation_outcome(self, request, response):
        response.success = True
        response.message = json.dumps({
            'stamp_ns': self.get_clock().now().nanoseconds,
            'active_request_id': self._reserved_id or '',
            'outcomes': list(self._outcomes),
        })
        return response

    def accept_goal(self, goal):
        """Reserve one slot before any accepted execution can be scheduled."""
        if (
            self._reserved_id is not None
            or not valid_identifier(goal.request_id)
            or goal.request_id in self._seen_request_ids
            or goal.destination_id not in DESTINATION_IDS.values()
            or not DEFAULT_DISPATCH_POLICY.permits_phase(
                self._phase,
                self._phase in ('READY', 'ARRIVED') and self._reserved_id is None,
            )
            or goal.valid_until.sec < 0
            or not 0 <= goal.valid_until.nanosec < 1_000_000_000
            or (goal.valid_until.sec * 1_000_000_000 + goal.valid_until.nanosec
                <= self.get_clock().now().nanoseconds)
        ):
            return GoalResponse.REJECT
        self._reserved_id = goal.request_id
        self._seen_request_ids.append(goal.request_id)
        return GoalResponse.ACCEPT

    def accept_cancel(self, goal_handle):
        """Use the standard Action cancel handshake for the active goal."""
        if goal_handle.request.request_id == self._reserved_id:
            return CancelResponse.ACCEPT
        return CancelResponse.REJECT

    def execute(self, goal_handle):
        """Start executing the accepted goal; the heartbeat timer finishes it."""
        self._goal_handle = goal_handle
        self._started_at = time.monotonic()
        self._request_id = goal_handle.request.request_id
        self._destination_id = goal_handle.request.destination_id
        self._phase = 'NAVIGATING'
        self._error_code = 0
        self._error_msg = ''
        self._distance = 2.0
        self._publish_state()

    def _publish_state(self):
        state = NavigationState()
        state.stamp = self.get_clock().now().to_msg()
        state.request_id = self._request_id
        state.destination_id = self._destination_id
        state.phase = self._phase
        state.ready_for_goal = (
            self._phase in ('READY', 'ARRIVED', 'CANCELED')
            and self._reserved_id is None
        )
        state.distance_remaining_m = self._distance
        state.error_code = self._error_code
        state.error_msg = self._error_msg
        self._publisher.publish(state)

    def _finish(self, *, canceled=False):
        handle = self._goal_handle
        if canceled:
            self._phase = 'CANCELED'
            self._distance = -1.0
            self._error_code = 1
            self._error_msg = 'Goal canceled'
            terminal_status = GoalStatus.STATUS_CANCELED
        else:
            self._phase = 'ARRIVED'
            self._error_code = 0
            self._error_msg = ''
            self._distance = 0.0
            terminal_status = GoalStatus.STATUS_SUCCEEDED
        self._outcomes.append({
            'request_id': self._request_id,
            'status': terminal_status,
            'error_code': self._error_code,
        })
        self._reserved_id = None
        self._goal_handle = None
        result = GuideToDestination.Result()
        result.error_code = self._error_code
        result.error_msg = self._error_msg
        self._publish_state()
        if canceled:
            handle.canceled(result)
        else:
            handle.succeed(result)

    def tick(self):
        """Advance simulated distance without blocking Action or state callbacks."""
        if self._goal_handle is not None:
            if self._goal_handle.is_cancel_requested:
                self._finish(canceled=True)
            else:
                elapsed = time.monotonic() - self._started_at
                self._distance = max(0.0, 2.0 * (1 - elapsed / self._trip_duration))
                feedback = GuideToDestination.Feedback()
                feedback.distance_remaining_m = self._distance
                self._goal_handle.publish_feedback(feedback)
                if elapsed >= self._trip_duration:
                    self._finish()
        self._publish_state()

    def close(self):
        """Destroy the mock server after execution has been stopped."""
        if self._closed:
            return
        self._closed = True
        self._timer.cancel()
        if self._goal_handle is not None:
            result = GuideToDestination.Result()
            result.error_code = 99
            result.error_msg = 'Mock shut down before navigation completed'
            self._goal_handle.abort(result)
            self._goal_handle = None
        self._server.destroy()


def main(args=None):
    """Run with a single executor; the timer never sleeps in a callback."""
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument('--trip-duration-sec', type=float, default=None)
    known, remaining = parser.parse_known_args(args)
    overrides = []
    if known.trip_duration_sec is not None:
        overrides.append(Parameter('trip_duration_sec', known.trip_duration_sec))
    ws_node.init(args=remaining)
    node = None
    try:
        node = MockRobot(parameter_overrides=overrides or None)
        ws_node.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        if node is not None:
            node.close()
            node.destroy_node()
        if ws_node.ok():
            ws_node.shutdown()


if __name__ == '__main__':
    main()
