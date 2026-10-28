"""Quota fallback through the real intent/Action path, with offline providers."""

import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

rclpy = pytest.importorskip('rclpy')
from rclpy.context import Context
from rclpy.executors import SingleThreadedExecutor
from rclpy.node import Node
from rclpy.parameter import Parameter
from ai_interfaces.msg import NavigationState, UserRequest
from agent_pkg.groq.model import GroqIntentModel
from agent_pkg.intent_node import IntentNode
from agent_pkg.model_fallback import FallbackSettings, QuotaFallback
from agent_pkg.testing.mock_robot import MockRobot


def test_quota_fallback_dispatches_each_request_once_and_reuses_google(monkeypatch):
    context = Context()
    rclpy.init(context=context)
    executor = SingleThreadedExecutor(context=context)
    groq_calls, google_calls = [], []
    class QuotaError(Exception):
        status_code = 429
    def primary(**kwargs):
        groq_calls.append(kwargs)
        raise QuotaError()
    class Google:
        def complete(self, system, prompt, timeout):
            google_calls.append(prompt)
            destination = 'B' if len(google_calls) == 1 else 'C'
            return '{"kind":"navigate","destination":"' + destination + '"}'
    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=primary)),
                             close=lambda: None)
    fallback = QuotaFallback(FallbackSettings(enabled=True, json_output=True),
                             total_timeout=10, google=Google())
    model = GroqIntentModel(client=client, fallback=fallback)
    intent = IntentNode(context=context, model=model)
    send_goal = Mock(wraps=intent.navigation._client.send_goal_async)
    monkeypatch.setattr(intent.navigation._client, 'send_goal_async', send_goal)
    robot = MockRobot(context=context, parameter_overrides=[
        Parameter('trip_duration_sec', value=0.15)])
    observer = Node('google_fallback_test_observer', context=context)
    states = []
    observer.create_subscription(NavigationState, '/robot/navigation_state', states.append, 10)
    publisher = observer.create_publisher(UserRequest, '/guide/user_request', 10)
    nodes = (intent, robot, observer)
    for node in nodes:
        executor.add_node(node)
    def until(predicate):
        deadline = time.monotonic() + 5
        while not predicate() and time.monotonic() < deadline:
            executor.spin_once(timeout_sec=0.01)
        assert predicate(), 'ROS fallback flow did not complete'
    try:
        until(lambda: publisher.get_subscription_count() > 0 and intent.controller._robot_ready())
        for request_id, destination in [('fallback-one', 'B'), ('fallback-two', 'C')]:
            msg = UserRequest(request_id=request_id, session_id='test', text=f'ไปจุด {destination}')
            publisher.publish(msg)
            until(lambda: any(s.request_id == request_id and s.phase == 'ARRIVED' for s in states)
                  and intent.controller._active is None and intent.controller._robot_ready())
        # Heartbeats repeat; only two distinct request identities ever navigate.
        assert {s.request_id for s in states if s.phase == 'NAVIGATING'} == {'fallback-one', 'fallback-two'}
        assert send_goal.call_count == 2
        assert [c.args[0].request_id for c in send_goal.call_args_list] == ['fallback-one', 'fallback-two']
        assert len(groq_calls) == 1
        assert len(google_calls) == 2
        assert fallback.last_provider == 'google'
    finally:
        intent.close()
        for node in nodes:
            executor.remove_node(node)
            node.destroy_node()
        executor.shutdown()
        context.shutdown()
