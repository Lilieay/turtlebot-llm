from agent_pkg.catalog.destinations import Destination
from agent_pkg.intent_logic.interpreter import (
    Clarify,
    Failed,
    interpret,
    Navigate,
    Unsupported,
)
import pytest


@pytest.mark.parametrize(
    ('response', 'expected'),
    [
        (
            '{"kind":"navigate","destination":"A"}',
            Navigate(Destination.A),
        ),
        (
            '{"kind":"navigate","destination":"B"}',
            Navigate(Destination.B),
        ),
        (
            '{"kind":"navigate","destination":"C"}',
            Navigate(Destination.C),
        ),
        (
            '{"kind":"clarify","question":"ต้องการไปจุดไหนครับ"}',
            Clarify('ต้องการไปจุดไหนครับ'),
        ),
        (
            '{"kind":"unsupported","explanation":"ไม่มีจุดนี้ครับ"}',
            Unsupported('ไม่มีจุดนี้ครับ'),
        ),
        (
            '{"kind":"navigate","destination":"start"}',
            Failed('invalid_destination'),
        ),
        (
            '{"kind":"navigate","destination":"cafeteria"}',
            Failed('invalid_destination'),
        ),
        (
            '{"kind":"navigate","destination":null}',
            Failed('invalid_destination'),
        ),
        ('not json', Failed('invalid_json')),
        ('[]', Failed('invalid_schema')),
        ('{"kind":"stop"}', Failed('invalid_kind')),
    ],
)
def test_interpret_validates_model_response(response, expected):
    result = interpret('ข้อความทดสอบ', lambda _: response)

    assert result == expected


def test_empty_input_does_not_call_model():
    calls = []

    def complete(prompt):
        calls.append(prompt)
        return ''

    result = interpret('   ', complete)

    assert result == Clarify('ต้องการไปจุดไหนครับ')
    assert calls == []


def test_model_timeout_returns_failure():
    def complete(prompt):
        raise TimeoutError('simulated timeout')

    result = interpret('พาไปคอม', complete)

    assert result == Failed('model_error', exception_type='TimeoutError')
