"""Verify the wire schemas and JSON payloads used by the pipeline."""

import pytest

from ai_interfaces.action import GuideToDestination
from ai_interfaces.msg import IntentResult, UserRequest, deserialize_message, serialize_message
from ai_interfaces.types import Time


@pytest.mark.parametrize('message_type,fields,values', [
    (
        UserRequest,
        {'request_id': 'string', 'session_id': 'string', 'text': 'string'},
        {'request_id': 'visitor-1', 'session_id': 'session-trace', 'text': 'พาไปบูธคอม'},
    ),
    (
        IntentResult,
        {
            'stamp': 'Time',
            'request_id': 'string',
            'session_id': 'string',
            'status': 'uint8',
            'destination_id': 'string',
            'message': 'string',
            'error_code': 'string',
        },
        {
            'stamp': Time(sec=42),
            'request_id': 'visitor-1',
            'session_id': 'session-trace',
            'status': IntentResult.CLARIFY,
            'destination_id': '',
            'message': 'ต้องการไปบูธไหนครับ?',
            'error_code': '',
        },
    ),
    (
        GuideToDestination.Goal,
        {
            'request_id': 'string', 'destination_id': 'string',
            'valid_until': 'Time',
        },
        {
            'request_id': 'visitor-1', 'destination_id': 'A',
            'valid_until': Time(sec=42, nanosec=123),
        },
    ),
    (
        GuideToDestination.Result,
        {'error_code': 'uint16', 'error_msg': 'string'},
        {'error_code': 7, 'error_msg': 'Robot supplied error'},
    ),
    (
        GuideToDestination.Feedback,
        {'distance_remaining_m': 'float'},
        {'distance_remaining_m': 1.25},
    ),
])
def test_generated_fields_and_json_round_trip(message_type, fields, values):
    """Round-trip every public Action payload and the accepted input message."""
    assert message_type.get_fields_and_field_types() == fields
    message = message_type(**values)
    encoded = serialize_message(message)
    decoded = deserialize_message(encoded, message_type)
    assert type(decoded) is message_type
    assert decoded == message
    for name, value in values.items():
        assert getattr(decoded, name) == value


def test_intent_result_status_constants_are_stable():
    """Keep the public result status constants stable on the wire."""
    assert IntentResult.NAVIGATE == 1
    assert IntentResult.CLARIFY == 2
    assert IntentResult.UNSUPPORTED == 3
    assert IntentResult.FAILED == 4
