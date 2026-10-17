"""Verify the generated wire schemas and CDR payloads used by the pipeline."""

import pytest

pytest.importorskip('rclpy')
_serialization = pytest.importorskip('rclpy.serialization')
GuideToDestination = pytest.importorskip('ai_interfaces.action').GuideToDestination
UserRequest = pytest.importorskip('ai_interfaces.msg').UserRequest
IntentResult = pytest.importorskip('ai_interfaces.msg').IntentResult


@pytest.mark.parametrize('message_type,fields,values', [
    (
        UserRequest,
        {'request_id': 'string', 'session_id': 'string', 'text': 'string'},
        {'request_id': 'visitor-1', 'session_id': 'session-trace', 'text': 'พาไปบูธคอม'},
    ),
    (
        IntentResult,
        {
            'stamp': 'builtin_interfaces/Time',
            'request_id': 'string',
            'session_id': 'string',
            'status': 'uint8',
            'destination_id': 'string',
            'message': 'string',
            'error_code': 'string',
        },
        {
            'stamp': pytest.importorskip('builtin_interfaces.msg').Time(sec=42),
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
            'valid_until': 'builtin_interfaces/Time',
        },
        {
            'request_id': 'visitor-1', 'destination_id': 'booth_09',
            'valid_until': pytest.importorskip('builtin_interfaces.msg').Time(
                sec=42, nanosec=123,
            ),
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
def test_generated_fields_and_cdr_round_trip(message_type, fields, values):
    """Round-trip every public Action payload and the accepted input message."""
    assert message_type.get_fields_and_field_types() == fields
    message = message_type(**values)
    encoded = _serialization.serialize_message(message)
    decoded = _serialization.deserialize_message(encoded, message_type)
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
