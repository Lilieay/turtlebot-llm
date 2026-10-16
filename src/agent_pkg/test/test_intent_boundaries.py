"""Fail-closed parser and request-policy behavior without ROS or network calls."""

from types import SimpleNamespace

from agent_pkg.intent_logic.interpreter import Failed, interpret, Navigate, parse_response
from agent_pkg.intent_logic.policy import (
    Request,
    robot_ready,
    RobotState,
    timestamp_ns,
    valid_command,
)
import pytest


@pytest.mark.parametrize('raw', [
    '{"kind":"navigate","destination":"start","destination":"computer_science"}',
    '{"kind":"clarify","kind":"navigate","destination":"computer_science"}',
    '{"kind":"navigate","destination":{"nested":1,"nested":2}}',
])
def test_duplicate_keys_fail(raw):
    assert parse_response(raw) == Failed('invalid_json')


def test_excessive_nesting_fails_without_raising():
    assert isinstance(parse_response('[' * 2000 + '0' + ']' * 2000), Failed)


@pytest.mark.parametrize('raw', [
    '{"kind":{}}',
    '{"kind":[]}',
    '{"kind":null}',
    '{"kind":true}',
    '{"kind":"navigate","destination":[]}',
    '{"kind":"navigate","destination":{}}',
    '{"kind":"navigate","destination":"computer_science","extra":1}',
    '{"kind":"clarify","question":true}',
    '{"kind":"clarify","question":" "}',
    '{"kind":"unsupported","explanation":{}}',
    'null',
    None,
])
def test_invalid_output_never_becomes_navigation(raw):
    assert isinstance(parse_response(raw), Failed)
    assert not isinstance(interpret('พาไปคอม', lambda _: raw), Navigate)


def test_output_and_input_are_bounded_before_model_work():
    assert parse_response('x' * 8193) == Failed('response_too_long')
    assert parse_response(None) == Failed('invalid_model_response')
    calls = []
    assert interpret('x' * 4097, calls.append) == Failed('invalid_input')
    assert interpret(None, calls.append) == Failed('invalid_input')
    assert calls == []


@pytest.mark.parametrize('candidate', [
    Request('', 's', 'คอม', 101),
    Request(' \t\n', 's', 'คอม', 101),
    Request(None, 's', 'คอม', 101),
    Request('id', 's', 'คอม', 100),
])
def test_invalid_command_identity_or_deadline_blocks_dispatch(candidate):
    assert not valid_command(candidate, now_ns=100)


@pytest.mark.parametrize('request_id', [
    ' request', 'request with spaces ', 'request\twith\nspaces', 'x' * 129,
])
def test_command_ids_are_opaque_nonblank_strings(request_id):
    assert valid_command(Request(request_id, 's', 'คอม', 101), now_ns=100)


@pytest.mark.parametrize('text', [' ', 'x' * 4097, None])
def test_command_policy_leaves_text_validation_to_the_interpreter(text):
    assert valid_command(Request('id', 's', text, 101), now_ns=100)


def test_session_metadata_does_not_supply_authority():
    assert valid_command(Request('id', '', 'คอม', 101), now_ns=100)


@pytest.mark.parametrize('stamp', [
    SimpleNamespace(sec=-1, nanosec=0),
    SimpleNamespace(sec=1, nanosec=1_000_000_000),
])
def test_malformed_timestamp_rejected(stamp):
    with pytest.raises(ValueError):
        timestamp_ns(stamp)


@pytest.mark.parametrize('state', [
    None,
    RobotState(1, 'HOME', True, 0),
    RobotState(101, 'HOME', True, 0),
    RobotState(100, 'ARRIVED', True, 0),
    RobotState(100, 'NAVIGATING', True, 0),
    RobotState(100, 'HOME', False, 0),
    RobotState(100, 'READY', True, 1),
])
def test_readiness_uses_source_stamp_and_consistent_idle_phase(state):
    assert not robot_ready(state, now_ns=100, freshness_ns=10)


def test_terminal_requires_a_new_source_readiness_stamp():
    state = RobotState(100, 'HOME', True, 0)
    assert robot_ready(state, now_ns=100, freshness_ns=10)
    assert not robot_ready(state, now_ns=100, freshness_ns=10, after_ns=100)
