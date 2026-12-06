"""Bridge WebSocket messages to the intent controller."""

import argparse
import math

from agent_pkg.catalog.settings import (
    ACTION_RESPONSE_TIMEOUT_SEC, ACTION_RESULT_TIMEOUT_SEC,
    GOAL_VALIDITY_SEC, POLL_INTERVAL_SEC, STATE_FRESHNESS_SEC,
)
from agent_pkg.commands.navigation_action import NavigationAction
from agent_pkg.groq.model import GroqIntentModel
from agent_pkg.input.ws_input import WsInput
from agent_pkg.intent_logic.controller import IntentController
from agent_pkg.intent_logic.policy import NANOSECONDS
from agent_pkg.output.intent_dispatch import IntentDispatchPublisher
from agent_pkg.output.intent_result import IntentResultPublisher

from ai_interfaces import ws_node
from ai_interfaces.srv import Trigger
from ai_interfaces.types import ExternalShutdownException, Parameter, ParameterDescriptor
from ai_interfaces.ws_node import WsNode


class IntentNode(WsNode):
    """Process Backend-accepted requests and retain session tracing metadata."""

    def __init__(self, *, model=None, **node_kwargs):
        """Connect WebSocket transports, clock, and logger to one controller."""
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
        goal_validity = self.declare_parameter(
            'goal_validity_sec', GOAL_VALIDITY_SEC,
        ).value
        clock_skew = self.declare_parameter(
            'clock_skew_sec', 0.15, ParameterDescriptor(read_only=True),
        ).value
        if isinstance(clock_skew, bool) or not math.isfinite(clock_skew) or not 0 <= clock_skew <= 0.6:
            raise ValueError('clock_skew_sec must be finite and between 0 and 0.6')
        for name, value in (
            ('state_freshness_sec', freshness),
            ('action_response_timeout_sec', response_timeout),
            ('action_result_timeout_sec', result_timeout),
            ('goal_validity_sec', goal_validity),
        ):
            if isinstance(value, bool) or not math.isfinite(value) or value <= 0:
                raise ValueError(f'{name} must be finite and positive')
        self._closed = False
        self.navigation = NavigationAction(self, goal_validity)
        self.intent_results = IntentResultPublisher(self)
        self.intent_dispatches = IntentDispatchPublisher(self)
        self.controller = IntentController(
            model=model if model is not None else GroqIntentModel(),
            navigation=self.navigation,
            report_intent=self.intent_results.publish,
            report_dispatch=self.intent_dispatches.publish,
            now_ns=lambda: self.get_clock().now().nanoseconds,
            logger=self.get_logger(),
            freshness_ns=int(freshness * NANOSECONDS),
            response_timeout=response_timeout,
            result_timeout=result_timeout,
            clock_skew_ns=round(clock_skew * NANOSECONDS),
        )
        self.inputs = WsInput(self, self.controller)
        self._cancel_service = self.create_service(
            Trigger, '/guide/cancel_navigation', self._cancel_navigation)
        self._recover_service = self.create_service(
            Trigger, '/guide/recover_navigation', self._recover_navigation)
        self._timer = self.create_timer(
            POLL_INTERVAL_SEC, self.controller.poll,
        )
        self.get_logger().info(
            'Backend manages sessions; session_id is retained for tracing.'
        )
        self.get_logger().info(f'Peer clock skew tolerance: {clock_skew:.3f}s')

    def _cancel_navigation(self, request, response):
        response.success, response.message = self.controller.request_cancel()
        return response

    def _recover_navigation(self, request, response):
        response.success, response.message = self.controller.recover()
        return response

    def close(self):
        """Stop polling, drain the controller, then close the Action client."""
        if self._closed:
            return
        self._closed = True
        self._timer.cancel()
        self.inputs.close()
        try:
            self.controller.close()
        finally:
            self.navigation.close()


def main(args=None):
    """Use the single-threaded WebSocket executor as the sole state owner."""
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument('--clock-skew-sec', type=float, default=None)
    known, remaining = parser.parse_known_args(args)
    overrides = []
    if known.clock_skew_sec is not None:
        overrides.append(Parameter('clock_skew_sec', known.clock_skew_sec))
    ws_node.init(args=remaining)
    node = None
    try:
        node = IntentNode(parameter_overrides=overrides or None)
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
