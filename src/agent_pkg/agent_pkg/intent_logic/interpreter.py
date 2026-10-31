"""Interpret visitor requests without importing ROS or controlling motion."""

from collections.abc import Callable
from dataclasses import dataclass
import json

from agent_pkg.catalog.destinations import Destination
from agent_pkg.groq.prompts import build_prompt


MAX_INPUT_LENGTH = 4096
MAX_RESPONSE_LENGTH = 8192


@dataclass(frozen=True)
class Navigate:
    """One unambiguous destination from the visitor allowlist."""

    destination: Destination


@dataclass(frozen=True)
class Clarify:
    """A question to resolve missing or ambiguous intent."""

    question: str


@dataclass(frozen=True)
class Unsupported:
    """An explanation for a request outside booth navigation."""

    explanation: str


@dataclass(frozen=True)
class Failed:
    """A failure code and optional exception class, never provider error text."""

    code: str
    exception_type: str | None = None
    message: str = ''


Decision = Navigate | Clarify | Unsupported | Failed


def _unique_object(pairs):
    payload = {}
    for key, value in pairs:
        if key in payload:
            raise ValueError('duplicate JSON key')
        payload[key] = value
    return payload


def parse_response(raw: str) -> Decision:
    """Accept only one exact JSON schema and an allowlisted destination."""
    if not isinstance(raw, str):
        return Failed('invalid_model_response')
    if len(raw) > MAX_RESPONSE_LENGTH:
        return Failed('response_too_long')
    try:
        payload = json.loads(raw, object_pairs_hook=_unique_object)
    except (ValueError, RecursionError):
        return Failed('invalid_json')

    if not isinstance(payload, dict):
        return Failed('invalid_schema')

    kind = payload.get('kind')
    if not isinstance(kind, str):
        return Failed('invalid_kind')

    if kind == 'navigate':
        if set(payload) != {'kind', 'destination'}:
            return Failed('invalid_schema')

        try:
            destination = Destination(payload['destination'])
        except (ValueError, TypeError):
            return Failed('invalid_destination')

        return Navigate(destination)

    if kind in ('clarify', 'unsupported'):
        if kind == 'clarify':
            field = 'question'
        else:
            field = 'explanation'

        if set(payload) != {'kind', field}:
            return Failed('invalid_schema')

        text = payload[field]
        if not isinstance(text, str) or not text.strip():
            return Failed('invalid_schema')

        if kind == 'clarify':
            return Clarify(text.strip())

        return Unsupported(text.strip())

    return Failed('invalid_kind')


def interpret(
    text: str,
    complete: Callable[[str], str],
) -> Decision:
    """Call the supplied model once and fail closed on malformed output."""
    if not isinstance(text, str) or len(text) > MAX_INPUT_LENGTH:
        return Failed('invalid_input')
    if not text.strip():
        return Clarify('ต้องการไปจุดไหนครับ')

    try:
        raw = complete(build_prompt(text))
    except Exception as exc:
        return Failed('model_error', exception_type=type(exc).__name__)

    return parse_response(raw)


def is_cancel_request(text: str) -> bool:
    """Recognize immediate cancellation before scheduling model work."""
    return isinstance(text, str) and text.strip().lower() in {
        'หยุด', 'หยุดก่อน', 'หยุดหุ่น', 'stop', 'cancel', 'ยกเลิก',
    }
