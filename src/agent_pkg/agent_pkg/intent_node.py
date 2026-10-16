"""Bridge official ROS messages to the intent controller."""

import math

from agent_pkg.catalog.settings import (
    ACTION_RESPONSE_TIMEOUT_SEC, ACTION_RESULT_TIMEOUT_SEC,
    POLL_INTERVAL_SEC, STATE_FRESHNESS_SEC,
)
from agent_pkg.commands.navigation_action import NavigationAction
from agent_pkg.groq.model import GroqIntentModel
from agent_pkg.input.ros_input import RosInput
from agent_pkg.intent_logic.controller import IntentController
from agent_pkg.intent_logic.policy import NANOSECONDS
import rclpy
from rclpy.node import Node


class IntentNode(Node):
    """Run against official topics without claiming session authorization."""

    def __init__(self, *, model=None, **node_kwargs):
        """Connect ROS transports, clock, and logger to one controller."""
        super().__init__('intent_node', **node_kwargs)
        freshness = self.declare_parameter(
            'state_freshness_sec', STATE_FRESHNESS_SEC,
        ).value
        response_timeout = self.declare_parameter(
            'action_response_timeout_sec', ACTION_RESPONSE_TIMEOUT_SEC,
        ).value
        result_timeout = self.declare_parameter(
            'action_result_timeout_sec', ACTION_RESULT_TIMEOUT_SEC,
        ).value
        for name, value in (
            ('state_freshness_sec', freshness),
            ('action_response_timeout_sec', response_timeout),
            ('action_result_timeout_sec', result_timeout),
        ):
            if isinstance(value, bool) or not math.isfinite(value) or value <= 0:
                raise ValueError(f'{name} must be finite and positive')
        self._closed = False
        self.navigation = NavigationAction(self)
        self.controller = IntentController(
            model=model if model is not None else GroqIntentModel(),
            navigation=self.navigation,
            now_ns=lambda: self.get_clock().now().nanoseconds,
            logger=self.get_logger(),
            freshness_ns=int(freshness * NANOSECONDS),
            response_timeout=response_timeout,
            result_timeout=result_timeout,
        )
        self.inputs = RosInput(self, self.controller)
        self._timer = self.create_timer(
            POLL_INTERVAL_SEC, self.controller.poll,
        )
        self.get_logger().warning(
            'Session authority and revocation are not implemented; '
            'UserRequest.session_id is metadata, not authorization.'
        )

    def close(self):
        """Stop polling, drain the controller, then close the Action client."""
        if self._closed:
            return
        self._closed = True
        self._timer.cancel()
        try:
            self.controller.close()
        finally:
            self.navigation.close()


def main(args=None):
    """Use the default single-threaded ROS executor as the sole state owner."""
    rclpy.init(args=args)
    node = None
    try:
        node = IntentNode()
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        if node is not None:
            node.close()
            node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()
