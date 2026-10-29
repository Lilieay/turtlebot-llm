"""Recover a silent ROS reader without restarting the navigation owner."""

from unittest.mock import Mock

import pytest

pytest.importorskip('rclpy')
NavigationState = pytest.importorskip('ai_interfaces.msg').NavigationState

from agent_pkg.input.ros_input import RosInput  # noqa: E402
from agent_pkg.intent_logic.policy import RobotState  # noqa: E402


def make_input():
    now = [0.0]
    node = Mock()
    node.create_subscription.side_effect = lambda *args: object()
    controller = Mock()
    inputs = RosInput(node, controller, monotonic=lambda: now[0])
    return inputs, node, controller, now


def state():
    msg = NavigationState()
    msg.stamp.sec = 100
    msg.phase = 'READY'
    msg.ready_for_goal = True
    return msg


def test_silent_reader_is_recreated_and_only_real_messages_reach_controller():
    inputs, node, controller, now = make_input()
    original = inputs._state_subscription
    now[0] = 6.0
    inputs.check_navigation_subscription()
    assert inputs._state_subscription is not original
    node.destroy_subscription.assert_called_once_with(original)
    controller.receive_navigation_state.assert_not_called()
    inputs.receive_navigation_state(state())
    controller.receive_navigation_state.assert_called_once_with(
        RobotState(100_000_000_000, 'READY', True, 0),
    )
    controller.close.assert_not_called()


def test_live_reader_is_not_recreated_and_outage_retries_are_bounded():
    inputs, node, _, now = make_input()
    now[0] = 4.0
    inputs.receive_navigation_state(state())
    now[0] = 8.0
    inputs.check_navigation_subscription()
    assert node.create_subscription.call_count == 2
    now[0] = 10.0
    inputs.check_navigation_subscription()
    assert node.create_subscription.call_count == 3
    now[0] = 16.0
    inputs.check_navigation_subscription()
    assert node.create_subscription.call_count == 3
    now[0] = 20.0
    inputs.check_navigation_subscription()
    assert node.create_subscription.call_count == 4


def test_reader_failure_keeps_existing_reader_and_close_stops_recovery():
    inputs, node, _, now = make_input()
    original = inputs._state_subscription
    node.create_subscription.side_effect = RuntimeError('reader unavailable')
    now[0] = 6.0
    inputs.check_navigation_subscription()
    assert inputs._state_subscription is original
    node.destroy_subscription.assert_not_called()
    inputs.close()
    node.create_timer.return_value.cancel.assert_called_once()
    now[0] = 30.0
    inputs.check_navigation_subscription()
    assert node.create_subscription.call_count == 3
