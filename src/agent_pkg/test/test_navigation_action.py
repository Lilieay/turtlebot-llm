"""Verify Action encoding and decoding with real generated ROS types."""

from concurrent.futures import Future
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

pytest.importorskip('rclpy')
GoalStatus = pytest.importorskip('action_msgs.msg').GoalStatus
GuideToDestination = pytest.importorskip('ai_interfaces.action').GuideToDestination

from agent_pkg.catalog.destinations import Destination  # noqa: E402, I100
from agent_pkg.commands import navigation_action  # noqa: E402
from agent_pkg.intent_logic.policy import Request  # noqa: E402


@pytest.fixture
def action(monkeypatch):
    client = Mock()
    factory = Mock(return_value=client)
    monkeypatch.setattr(navigation_action, 'ActionClient', factory)
    clock = Mock()
    clock.now.return_value.nanoseconds = 1_234_567_890
    node = SimpleNamespace(get_clock=lambda: clock)
    action = navigation_action.NavigationAction(node, 30.0)
    assert factory.call_count == 1
    assert factory.call_args.args == (node, GuideToDestination, '/guide/navigate')
    assert all(factory.call_args.kwargs[key].depth == 64 for key in (
        'goal_service_qos_profile', 'result_service_qos_profile', 'cancel_service_qos_profile'))
    return action, client


def completed(value):
    future = Future()
    future.set_result(value)
    return future


@pytest.mark.parametrize('destination,destination_id', [
    (Destination.A, 'A'),
    (Destination.B, 'B'),
    (Destination.C, 'C'),
])
def test_send_returns_original_future_for_approved_goal(action, destination, destination_id):
    adapter, client = action
    request = Request('visitor-1', 'metadata-only', 'คอม')
    future = adapter.send(request, destination)
    assert future is client.send_goal_async.return_value
    goal, = client.send_goal_async.call_args.args
    assert isinstance(goal, GuideToDestination.Goal)
    assert goal.request_id == 'visitor-1'
    assert goal.destination_id == destination_id
    assert (goal.valid_until.sec, goal.valid_until.nanosec) == (31, 234_567_890)


def test_each_goal_gets_a_fresh_deadline(action):
    adapter, client = action
    request = Request('visitor-1', 'metadata-only', 'คอม')
    adapter.send(request, Destination.A)
    first, = client.send_goal_async.call_args.args
    first_deadline = (first.valid_until.sec, first.valid_until.nanosec)
    adapter._node.get_clock().now.return_value.nanoseconds = 8_000_000_123
    adapter.send(request, Destination.B)
    second, = client.send_goal_async.call_args.args
    assert (second.valid_until.sec, second.valid_until.nanosec) == (38, 123)
    assert first_deadline == (31, 234_567_890)


def test_server_readiness_and_close_delegate_to_client(action):
    adapter, client = action
    client.server_is_ready.return_value = False
    assert not adapter.server_is_ready()
    client.server_is_ready.return_value = True
    assert adapter.server_is_ready()
    adapter.close()
    client.destroy.assert_called_once_with()


def test_goal_acceptance_returns_original_result_future_synchronously(action):
    adapter, _ = action
    result_future = Future()
    handle = SimpleNamespace(accepted=True, get_result_async=Mock(return_value=result_future))
    assert adapter.receive_goal(completed(handle)) is result_future
    handle.get_result_async.assert_called_once_with()


def test_goal_rejection_does_not_request_a_result(action):
    adapter, _ = action
    handle = SimpleNamespace(accepted=False, get_result_async=Mock())
    assert adapter.receive_goal(completed(handle)) is None
    handle.get_result_async.assert_not_called()


@pytest.mark.parametrize('status', [
    GoalStatus.STATUS_SUCCEEDED,
    GoalStatus.STATUS_CANCELED,
    GoalStatus.STATUS_ABORTED,
])
def test_result_decodes_terminal_status_and_robot_error_code(action, status):
    adapter, _ = action
    response = GuideToDestination.Impl.GetResultService.Response(
        status=status, result=GuideToDestination.Result(error_code=7),
    )
    assert adapter.receive_result(completed(response)) == navigation_action.ActionOutcome(
        terminal=True, status=status, error_code=7,
    )


@pytest.mark.parametrize('status', [
    GoalStatus.STATUS_UNKNOWN,
    GoalStatus.STATUS_ACCEPTED,
    GoalStatus.STATUS_EXECUTING,
    GoalStatus.STATUS_CANCELING,
])
def test_nonterminal_status_does_not_claim_a_known_outcome(action, status):
    adapter, _ = action
    response = GuideToDestination.Impl.GetResultService.Response(status=status)
    assert adapter.receive_result(completed(response)) == navigation_action.ActionOutcome(
        terminal=False, status=status, error_code=0,
    )


@pytest.mark.parametrize('decoder', ['receive_goal', 'receive_result'])
def test_future_failure_propagates_to_workflow_without_wrapping(action, decoder):
    adapter, _ = action
    error = RuntimeError('transport outcome unknown')
    future = Future()
    future.set_exception(error)
    with pytest.raises(RuntimeError) as raised:
        getattr(adapter, decoder)(future)
    assert raised.value is error


def test_result_subscription_failure_propagates_synchronously(action):
    adapter, _ = action
    error = RuntimeError('result subscription failed')
    handle = SimpleNamespace(accepted=True, get_result_async=Mock(side_effect=error))
    with pytest.raises(RuntimeError) as raised:
        adapter.receive_goal(completed(handle))
    assert raised.value is error


def test_send_failure_propagates_without_retry(action):
    adapter, client = action
    error = RuntimeError('acceptance unknown')
    client.send_goal_async.side_effect = error
    with pytest.raises(RuntimeError) as raised:
        adapter.send(Request('id', 's', 'จุด A'), Destination.A)
    assert raised.value is error
    client.send_goal_async.assert_called_once()



def test_cancel_before_acceptance_is_forwarded_once_handle_arrives(action):
    adapter, _ = action
    adapter.send(Request('id', 'session', 'A'), Destination.A)
    assert adapter.request_cancel() is None
    handle = SimpleNamespace(accepted=True, get_result_async=Mock(return_value=Future()), cancel_goal_async=Mock())
    adapter.receive_goal(completed(handle))
    handle.cancel_goal_async.assert_called_once_with()


def test_cancel_after_acceptance_targets_owned_handle(action):
    adapter, _ = action
    handle = SimpleNamespace(accepted=True, get_result_async=Mock(return_value=Future()), cancel_goal_async=Mock())
    adapter.receive_goal(completed(handle))
    assert adapter.request_cancel() is handle.cancel_goal_async.return_value
    handle.cancel_goal_async.assert_called_once_with()


def test_recovery_rejects_other_id_or_active_motion(action):
    import json
    adapter, _ = action
    def snapshot(active, request_id):
        return completed(SimpleNamespace(success=True, message=json.dumps({
            'active_request_id': active,
            'outcomes': [{'request_id': request_id, 'status': 6, 'error_code': 20}]})))
    assert adapter.decode_outcome(snapshot('', 'different'), 'owned') is None
    assert adapter.decode_outcome(snapshot('owned', 'owned'), 'owned') is None
    assert adapter.decode_outcome(snapshot('', 'owned'), 'owned').terminal
