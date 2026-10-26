"""Check the Robot team's A/B/C mock contract without opening DDS sockets."""

from collections import deque
from types import SimpleNamespace
from unittest.mock import Mock

from agent_pkg.testing.mock_robot import MockRobot
from ai_interfaces.action import GuideToDestination
from builtin_interfaces.msg import Time
import pytest
from rclpy.action import GoalResponse
from rclpy.task import Future


@pytest.fixture
def robot():
    """Exercise the real mock callbacks with a fixed ROS source clock."""
    node = MockRobot.__new__(MockRobot)
    node._phase = 'READY'
    node._reserved_id = None
    node._seen_request_ids = deque(maxlen=256)
    node._request_id = 'active'
    node._destination_id = 'A'
    node._distance = 1.0
    node._error_code = 0
    node._error_msg = ''
    node._completion = Future()
    node._publisher = Mock()
    node._goal_handle = Mock()
    node.get_clock = lambda: SimpleNamespace(now=lambda: SimpleNamespace(
        nanoseconds=1_000_000_000, to_msg=lambda: Time(sec=1),
    ))
    return node


def goal(destination, *, sec=20, nanosec=0):
    """Build a generated Action goal with an explicit acceptance deadline."""
    value = GuideToDestination.Goal()
    value.request_id = 'request-' + destination
    value.destination_id = destination
    value.valid_until.sec = sec
    value.valid_until.nanosec = nanosec
    return value


@pytest.mark.parametrize('destination', ['A', 'B', 'C', 'start', 'booth_09', 'booth_10'])
def test_only_abc_goals_are_accepted(robot, destination):
    expected = GoalResponse.ACCEPT if destination in ('A', 'B', 'C') else GoalResponse.REJECT
    assert robot.accept_goal(goal(destination)) == expected


@pytest.mark.parametrize('sec,nanosec', [(1, 0), (0, 0), (-1, 0), (20, 1_000_000_000)])
def test_expired_and_malformed_deadlines_do_not_reserve_a_goal(robot, sec, nanosec):
    assert robot.accept_goal(goal('A', sec=sec, nanosec=nanosec)) == GoalResponse.REJECT
    assert robot.accept_goal(goal('A')) == GoalResponse.ACCEPT


def test_arrival_advertises_readiness_and_accepts_the_next_destination(robot):
    robot._reserved_id = 'active'
    completion = robot._completion
    robot._finish()
    state = robot._publisher.publish.call_args.args[0]
    assert (state.phase, state.ready_for_goal, state.error_code) == ('ARRIVED', True, 0)
    assert completion.result().error_code == 0
    assert robot.accept_goal(goal('B')) == GoalResponse.ACCEPT


def test_cancel_reports_nonzero_error_and_does_not_resume_navigation(robot):
    completion = robot._completion
    handle = robot._goal_handle
    robot._finish(canceled=True)
    state = robot._publisher.publish.call_args.args[0]
    assert (state.phase, state.error_code, state.distance_remaining_m) == ('CANCELED', 1, -1.0)
    assert completion.result().error_code == 1
    handle.canceled.assert_called_once()
    handle.succeed.assert_not_called()
    assert robot.accept_goal(goal('B')) == GoalResponse.REJECT


def test_shutdown_aborts_an_active_goal_with_an_error(robot):
    robot._closed = False
    robot._timer = Mock()
    robot._server = Mock()
    completion = robot._completion
    handle = robot._goal_handle
    robot.close()
    assert completion.result().error_code == 99
    handle.abort.assert_called_once()
