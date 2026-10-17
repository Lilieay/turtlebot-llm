"""Run real generated messages and Actions against the heartbeat mock."""

import re
import time
from unittest.mock import Mock

import pytest

rclpy = pytest.importorskip('rclpy')
GoalStatus = pytest.importorskip('action_msgs.msg').GoalStatus
ActionClient = pytest.importorskip('rclpy.action').ActionClient
Context = pytest.importorskip('rclpy.context').Context
SingleThreadedExecutor = pytest.importorskip('rclpy.executors').SingleThreadedExecutor
Node = pytest.importorskip('rclpy.node').Node
Parameter = pytest.importorskip('rclpy.parameter').Parameter
GuideToDestination = pytest.importorskip('ai_interfaces.action').GuideToDestination
_messages = pytest.importorskip('ai_interfaces.msg')
NavigationState = _messages.NavigationState
UserRequest = _messages.UserRequest
IntentResult = _messages.IntentResult

from agent_pkg.intent_node import IntentNode  # noqa: E402, I100
from agent_pkg.testing.mock_robot import MockRobot  # noqa: E402
from agent_pkg.testing.text_input_node import TextInputNode  # noqa: E402


class OfflineModel:
    """Return one fixed interpretation without provider access."""

    def __init__(self, response=None):
        self.responses = response if isinstance(response, list) else [response or (
            '{"kind":"navigate","destination":"computer_science"}'
        )]
        self.calls = 0
        self.prompts = []
        self.closed = False

    def complete(self, prompt):
        self.calls += 1
        self.prompts.append(prompt)
        return self.responses[min(self.calls - 1, len(self.responses) - 1)]

    def close(self):
        self.closed = True


def spin_until(executor, predicate, timeout=5.0):
    deadline = time.monotonic() + timeout
    while not predicate() and time.monotonic() < deadline:
        executor.spin_once(timeout_sec=0.02)
    assert predicate(), 'ROS event did not complete before the test deadline'


def action_goal(request_id, destination):
    goal = GuideToDestination.Goal()
    goal.request_id = request_id
    goal.destination_id = destination
    deadline_ns = time.time_ns() + 60_000_000_000
    goal.valid_until.sec, goal.valid_until.nanosec = divmod(deadline_ns, 1_000_000_000)
    return goal


def test_official_text_request_action_heartbeat_home_and_cancel():
    context = Context()
    rclpy.init(context=context)
    executor = SingleThreadedExecutor(context=context)
    model = OfflineModel([
        '{"kind":"navigate","destination":"computer_science"}',
        '{"kind":"navigate","destination":"math_statistics"}',
    ])
    intent = IntentNode(model=model, context=context)
    robot = MockRobot(context=context, parameter_overrides=[
        Parameter('trip_duration_sec', value=0.5),
    ])
    sender = TextInputNode(context=context)
    observer = Node('intent_integration_observer', context=context)
    client = ActionClient(observer, GuideToDestination, '/guide/navigate')
    states = []
    subscription = observer.create_subscription(
        NavigationState, '/robot/navigation_state', states.append, 10,
    )
    requests = []
    request_subscription = observer.create_subscription(
        UserRequest, '/guide/user_request', requests.append, 10,
    )
    intent_results = []
    result_subscription = observer.create_subscription(
        IntentResult, '/guide/intent_result', intent_results.append, 10,
    )
    for node in (intent, robot, sender, observer):
        executor.add_node(node)
    try:
        spin_until(executor, lambda: intent.controller._robot_ready() and client.server_is_ready())
        assert sender.publish_text('พาไปบูธคอม') is True
        spin_until(executor, lambda: (
            model.calls == 1
            and intent.controller._active is None
            and any(state.phase == 'ARRIVED' for state in states)
            and len(requests) == 1
            and len(intent_results) == 1
        ))
        assert len(model.prompts) == 1
        assert 'พาไปบูธคอม' in model.prompts[0]
        assert requests[0].text == 'พาไปบูธคอม'
        assert intent_results[0].request_id == requests[0].request_id
        assert intent_results[0].status == IntentResult.NAVIGATE
        assert intent_results[0].destination_id == 'booth_09'
        navigating = [state for state in states if state.phase == 'NAVIGATING']
        assert len(navigating) >= 2
        assert all(not state.ready_for_goal for state in navigating)
        assert len({(s.stamp.sec, s.stamp.nanosec) for s in navigating}) >= 2
        assert states[-1].phase == 'ARRIVED'
        assert not states[-1].ready_for_goal
        assert states[-1].destination_id == 'booth_09'
        assert states[-1].request_id == requests[0].request_id
        assert sender.publish_text('พาไปบูธคณิต') is True
        spin_until(executor, lambda: (
            len(requests) == 2
            and len(intent_results) == 2
            and model.calls == 2
            and intent.controller._active is None
            and any(
                state.phase == 'ARRIVED'
                and state.destination_id == 'booth_10'
                and state.request_id == requests[1].request_id
                for state in states
            )
        ))
        assert intent_results[1].request_id == requests[1].request_id
        assert intent_results[1].status == IntentResult.NAVIGATE
        assert intent_results[1].destination_id == 'booth_10'
        assert len(robot._seen_request_ids) == 2
        assert robot._phase == 'ARRIVED'

        for request_id, destination in (
            (requests[0].request_id, 'booth_09'),
            ('', 'booth_09'),
            ('unknown', 'unknown'),
        ):
            rejected = client.send_goal_async(action_goal(
                request_id, destination,
            ))
            spin_until(executor, rejected.done)
            assert not rejected.result().accepted

        feedback = []
        home = client.send_goal_async(
            action_goal('explicit-home', 'start'),
            feedback_callback=lambda msg: feedback.append(msg.feedback.distance_remaining_m),
        )
        spin_until(executor, home.done)
        assert home.result().accepted
        busy = client.send_goal_async(action_goal('busy-retry', 'booth_10'))
        spin_until(executor, busy.done)
        assert not busy.result().accepted
        home_result = home.result().get_result_async()
        spin_until(executor, home_result.done)
        assert home_result.result().status == GoalStatus.STATUS_SUCCEEDED
        assert home_result.result().result.error_code == 0
        assert len(feedback) >= 2
        spin_until(executor, lambda: states[-1].phase == 'HOME' and states[-1].ready_for_goal)

        trip = client.send_goal_async(action_goal('busy-retry', 'booth_10'))
        spin_until(executor, trip.done)
        assert trip.result().accepted
        trip_result = trip.result().get_result_async()
        cancel = trip.result().cancel_goal_async()
        spin_until(executor, cancel.done)
        assert len(cancel.result().goals_canceling) == 1
        spin_until(executor, trip_result.done)
        assert trip_result.result().status == GoalStatus.STATUS_CANCELED
        assert trip_result.result().result.error_code == 0
        spin_until(executor, lambda: states[-1].phase == 'CANCELED')
        assert not states[-1].ready_for_goal
    finally:
        observer.destroy_subscription(request_subscription)
        observer.destroy_subscription(result_subscription)
        observer.destroy_subscription(subscription)
        client.destroy()
        intent.close()
        robot.close()
        for node in (intent, robot, sender, observer):
            executor.remove_node(node)
            node.destroy_node()
        executor.shutdown()
        context.shutdown()
    assert model.closed


@pytest.mark.parametrize('response,outcome', [
    ('{"kind":"navigate","destination":"computer_science"}', 'Navigate'),
    ('{"kind":"clarify","question":"บูธไหน"}', 'Clarify'),
    ('{"kind":"unsupported","explanation":"นำทางได้เฉพาะบูธ"}', 'Unsupported'),
])
def test_official_text_input_interprets_repeated_requests_without_robot(
    response, outcome, monkeypatch, capfd,
):
    context = Context()
    rclpy.init(context=context)
    executor = SingleThreadedExecutor(context=context)
    model = OfflineModel(response)
    intent = IntentNode(model=model, context=context)
    sender = TextInputNode(context=context)
    send = Mock(side_effect=AssertionError('no Action may be sent without a Robot'))
    monkeypatch.setattr(intent.navigation, 'send', send)
    for node in (intent, sender):
        executor.add_node(node)
    try:
        assert intent.controller._navigation is None
        assert not intent.navigation.server_is_ready()
        for index, text in enumerate(('พาไปบูธคอม', 'คำขออีกครั้ง'), start=1):
            assert sender.publish_text(text) is True
            spin_until(executor, lambda: (
                model.calls == index and intent.controller._active is None
            ))
            assert text in model.prompts[-1]
            logged = capfd.readouterr()
            messages = logged.out + logged.err
            published = re.search(r'Published (\S+) on ', messages)
            assert published is not None
            assert f'[intent_node]: Received request {published[1]}' in messages
            assert f'Intent outcome: {outcome}(' in messages
            if outcome == 'Navigate':
                assert 'Dispatch blocked by Robot readiness or server' in messages
            assert intent.controller._navigation is None
            send.assert_not_called()
    finally:
        intent.close()
        for node in (intent, sender):
            executor.remove_node(node)
            node.destroy_node()
        executor.shutdown()
        context.shutdown()
    assert model.closed


@pytest.mark.parametrize('response,status,destination,message,error_code', [
    (
        '{"kind":"navigate","destination":"computer_science"}',
        IntentResult.NAVIGATE, 'booth_09', '', '',
    ),
    (
        '{"kind":"clarify","question":"บูธไหน"}',
        IntentResult.CLARIFY, '', 'บูธไหน', '',
    ),
    (
        '{"kind":"unsupported","explanation":"นำทางได้เฉพาะบูธ"}',
        IntentResult.UNSUPPORTED, '', 'นำทางได้เฉพาะบูธ', '',
    ),
    ('not json', IntentResult.FAILED, '', '', 'invalid_json'),
])
def test_intent_result_topic_reports_model_decision(
    response, status, destination, message, error_code,
):
    """Publish each decision through ROS and retain its request metadata."""
    context = Context()
    rclpy.init(context=context)
    executor = SingleThreadedExecutor(context=context)
    model = OfflineModel(response)
    intent = IntentNode(model=model, context=context)
    sender = TextInputNode(context=context)
    observer = Node('intent_result_observer', context=context)
    results = []
    requests = []
    subscription = observer.create_subscription(
        IntentResult, '/guide/intent_result', results.append, 10,
    )
    request_subscription = observer.create_subscription(
        UserRequest, '/guide/user_request', requests.append, 10,
    )
    for node in (intent, sender, observer):
        executor.add_node(node)
    try:
        spin_until(executor, lambda: (
            sender._publisher.get_subscription_count() > 0
        ))
        assert sender.publish_text('คำขอทดสอบ') is True
        spin_until(executor, lambda: len(results) == 1 and len(requests) == 1)
        result = results[0]
        assert result.request_id == requests[0].request_id
        assert result.session_id == requests[0].session_id
        assert result.status == status
        assert result.destination_id == destination
        assert result.message == message
        assert result.error_code == error_code
        assert intent.controller._active is None
        assert len(model.prompts) == 1
        if status == IntentResult.NAVIGATE:
            assert not intent.navigation.server_is_ready()
    finally:
        observer.destroy_subscription(subscription)
        observer.destroy_subscription(request_subscription)
        intent.close()
        for node in (intent, sender, observer):
            executor.remove_node(node)
            node.destroy_node()
        executor.shutdown()
        context.shutdown()
    assert model.closed
