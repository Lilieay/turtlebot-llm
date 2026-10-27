"""Verify the real ROS bridge converts messages and delegates lifecycle."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

rclpy = pytest.importorskip('rclpy')
Context = pytest.importorskip('rclpy.context').Context
Parameter = pytest.importorskip('rclpy.parameter').Parameter
_messages = pytest.importorskip('ai_interfaces.msg')
NavigationState = _messages.NavigationState
UserRequest = _messages.UserRequest

from agent_pkg import intent_node  # noqa: E402, I100
from agent_pkg.intent_logic.policy import Request, RobotState  # noqa: E402


@pytest.fixture
def make_node(monkeypatch):
    context = Context()
    rclpy.init(context=context)
    created = []

    def make(**kwargs):
        calls = []
        model = object()
        navigation = SimpleNamespace(close=lambda: calls.append('navigation'))
        controller = SimpleNamespace(
            receive_request=lambda request: calls.append(request),
            receive_navigation_state=lambda state: calls.append(state),
            poll=lambda: calls.append('poll'),
            close=lambda: calls.append('controller'),
        )

        def make_controller(**config):
            controller.config = config
            return controller

        navigation_factory = Mock(return_value=navigation)
        monkeypatch.setattr(intent_node, 'NavigationAction', navigation_factory)
        monkeypatch.setattr(intent_node, 'IntentController', make_controller)
        node = intent_node.IntentNode.__new__(intent_node.IntentNode)
        created.append(node)
        node.__init__(model=model, context=context, **kwargs)
        node._navigation_factory = navigation_factory
        return node, controller, navigation, calls

    yield make
    for node in created:
        if hasattr(node, 'controller'):
            node.close()
        node.destroy_node()
    context.shutdown()


def test_request_and_state_conversion_keep_ids_text_and_source_stamp(make_node, capfd):
    node, _, _, calls = make_node()
    request = UserRequest()
    request.request_id = 'visitor-1'
    request.session_id = 'metadata-only'
    request.text = 'พาไปบูธคอม'
    node.inputs.receive_request(request)
    state = NavigationState()
    state.stamp.sec = 10
    state.stamp.nanosec = 456
    state.phase = 'HOME'
    state.ready_for_goal = True
    state.error_code = 0
    node.inputs.receive_navigation_state(state)
    assert calls == [
        Request('visitor-1', 'metadata-only', 'พาไปบูธคอม'),
        RobotState(10_000_000_456, 'HOME', True, 0),
    ]
    logged = capfd.readouterr()
    assert 'Received request visitor-1' in logged.out + logged.err
    assert 'Backend manages sessions; session_id is retained for tracing.' in (
        logged.out + logged.err
    )


@pytest.mark.parametrize('sec,nanosec', [(-1, 0), (1, 1_000_000_000)])
def test_malformed_state_timestamps_do_not_reach_controller(make_node, sec, nanosec):
    node, _, _, calls = make_node()
    state = NavigationState()
    state.stamp.sec = sec
    state.stamp.nanosec = nanosec
    node.inputs.receive_navigation_state(state)
    assert calls == []


def test_parameters_clock_logger_and_timer_are_wired_to_controller(make_node, monkeypatch):
    node, controller, navigation, calls = make_node(parameter_overrides=[
        Parameter('state_freshness_sec', value=0.75),
        Parameter('action_response_timeout_sec', value=3.0),
        Parameter('action_result_timeout_sec', value=45.0),
        Parameter('goal_validity_sec', value=12.5),
    ])
    node._navigation_factory.assert_called_once_with(node, 12.5)
    monkeypatch.setattr(node, 'get_clock', lambda: SimpleNamespace(
        now=lambda: SimpleNamespace(nanoseconds=123),
    ))
    assert controller.config['navigation'] is navigation
    assert controller.config['freshness_ns'] == 750_000_000
    assert controller.config['response_timeout'] == 3.0
    assert controller.config['result_timeout'] == 45.0
    assert controller.config['now_ns']() == 123
    assert controller.config['logger'] is node.get_logger()
    assert node._timer.timer_period_ns == 50_000_000
    node._timer.callback()
    assert calls == ['poll']


@pytest.mark.parametrize('name,value', [
    ('state_freshness_sec', 0.0),
    ('state_freshness_sec', float('inf')),
    ('action_response_timeout_sec', -1.0),
    ('action_response_timeout_sec', float('nan')),
    ('action_result_timeout_sec', 0.0),
    ('action_result_timeout_sec', float('inf')),
    ('goal_validity_sec', 0.0),
    ('goal_validity_sec', float('nan')),
    ('goal_validity_sec', float('inf')),
])
def test_invalid_timing_parameters_fail_before_controller_creation(make_node, name, value):
    with pytest.raises(ValueError, match=f'{name} must be finite and positive'):
        make_node(parameter_overrides=[Parameter(name, value=value)])


def test_close_cancels_timer_then_closes_controller_and_action_once(make_node):
    node, controller, _, calls = make_node()

    def close_controller():
        assert node._timer.is_canceled()
        calls.append('controller')

    controller.close = close_controller
    node.close()
    node.close()
    assert calls == ['controller', 'navigation']


def test_action_still_closes_when_controller_close_raises(make_node):
    node, controller, _, calls = make_node()

    def fail_close():
        calls.append('controller')
        raise RuntimeError('model close failed')

    controller.close = fail_close
    with pytest.raises(RuntimeError, match='model close failed'):
        node.close()
    assert node._timer.is_canceled()
    assert calls == ['controller', 'navigation']



def test_clock_option_is_exposed_and_wired_as_read_only(make_node):
    node, c, _, _ = make_node(parameter_overrides=[Parameter('clock_skew_sec', value=0.6)])
    assert c.config['clock_skew_ns'] == 600_000_000
    assert node.describe_parameter('clock_skew_sec').read_only


def test_default_clock_tolerance_remains_150ms(make_node):
    node, c, _, _ = make_node()
    assert c.config['clock_skew_ns'] == 150_000_000


@pytest.mark.parametrize('value', [-0.1, 0.6001, float('nan'), float('inf')])
def test_clock_option_rejects_out_of_bounds_values(make_node, value):
    with pytest.raises(ValueError, match='clock_skew_sec'):
        make_node(parameter_overrides=[Parameter('clock_skew_sec', value=value)])
