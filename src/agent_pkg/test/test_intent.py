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
            '{"kind":"navigate","destination":"computer_science"}',
            Navigate(Destination.COMPUTER_SCIENCE),
        ),
        (
            '{"kind":"navigate","destination":"math_statistics"}',
            Navigate(Destination.MATH_STATISTICS),
        ),
        (
            '{"kind":"clarify","question":"ต้องการไปบูธไหนครับ"}',
            Clarify('ต้องการไปบูธไหนครับ'),
        ),
        (
            '{"kind":"unsupported","explanation":"ไม่มีบูธนี้ครับ"}',
            Unsupported('ไม่มีบูธนี้ครับ'),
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

    assert result == Clarify('ต้องการไปบูธไหนครับ')
    assert calls == []


def test_model_timeout_returns_failure():
    def complete(prompt):
        raise TimeoutError('simulated timeout')

    result = interpret('พาไปคอม', complete)

    assert result == Failed('model_error', exception_type='TimeoutError')
