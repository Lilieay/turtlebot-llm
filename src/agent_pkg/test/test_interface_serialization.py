"""Verify the generated wire schemas and CDR payloads used by the pipeline."""

import pytest

pytest.importorskip('rclpy')
_serialization = pytest.importorskip('rclpy.serialization')
GuideToDestination = pytest.importorskip('ai_interfaces.action').GuideToDestination
UserRequest = pytest.importorskip('ai_interfaces.msg').UserRequest


@pytest.mark.parametrize('message_type,fields,values', [
    (
        UserRequest,
        {'request_id': 'string', 'session_id': 'string', 'text': 'string'},
        {'request_id': 'visitor-1', 'session_id': 'session-trace', 'text': 'พาไปบูธคอม'},
    ),
    (
        GuideToDestination.Goal,
        {'request_id': 'string', 'destination_id': 'string'},
        {'request_id': 'visitor-1', 'destination_id': 'booth_09'},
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
