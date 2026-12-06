"""Wire message schemas and JSON serialization for WebSocket transport."""

import base64
from dataclasses import dataclass, field
import json
from typing import Any, TypeVar

from ai_interfaces.types import Duration, Header, Time

T = TypeVar('T')


@dataclass
class UserRequest:
    """Backend-accepted visitor text request."""

    request_id: str = ''
    session_id: str = ''
    text: str = ''

    @classmethod
    def get_fields_and_field_types(cls) -> dict[str, str]:
        return {
            'request_id': 'string',
            'session_id': 'string',
            'text': 'string',
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            'request_id': self.request_id,
            'session_id': self.session_id,
            'text': self.text,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> 'UserRequest':
        return cls(
            request_id=str(data.get('request_id', '')),
            session_id=str(data.get('session_id', '')),
            text=str(data.get('text', '')),
        )


@dataclass
class IntentResult:
    """Interpreted intent status published for Backend and Subtitle consumers."""

    NAVIGATE = 1
    CLARIFY = 2
    UNSUPPORTED = 3
    FAILED = 4

    stamp: Time = field(default_factory=Time)
    request_id: str = ''
    session_id: str = ''
    status: int = 0
    destination_id: str = ''
    message: str = ''
    error_code: str = ''

    @classmethod
    def get_fields_and_field_types(cls) -> dict[str, str]:
        return {
            'stamp': 'Time',
            'request_id': 'string',
            'session_id': 'string',
            'status': 'uint8',
            'destination_id': 'string',
            'message': 'string',
            'error_code': 'string',
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            'stamp': self.stamp.to_dict(),
            'request_id': self.request_id,
            'session_id': self.session_id,
            'status': int(self.status),
            'destination_id': self.destination_id,
            'message': self.message,
            'error_code': self.error_code,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> 'IntentResult':
        return cls(
            stamp=Time.from_dict(data.get('stamp')),
            request_id=str(data.get('request_id', '')),
            session_id=str(data.get('session_id', '')),
            status=int(data.get('status', 0)),
            destination_id=str(data.get('destination_id', '')),
            message=str(data.get('message', '')),
            error_code=str(data.get('error_code', '')),
        )


@dataclass
class IntentDispatch:
    """Sender-side evidence published after dispatching a navigation goal."""

    SENT = 1
    UNKNOWN = 2

    stamp: Time = field(default_factory=Time)
    request_id: str = ''
    session_id: str = ''
    destination_id: str = ''
    status: int = 0

    @classmethod
    def get_fields_and_field_types(cls) -> dict[str, str]:
        return {
            'stamp': 'Time',
            'request_id': 'string',
            'session_id': 'string',
            'destination_id': 'string',
            'status': 'uint8',
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            'stamp': self.stamp.to_dict(),
            'request_id': self.request_id,
            'session_id': self.session_id,
            'destination_id': self.destination_id,
            'status': int(self.status),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> 'IntentDispatch':
        return cls(
            stamp=Time.from_dict(data.get('stamp')),
            request_id=str(data.get('request_id', '')),
            session_id=str(data.get('session_id', '')),
            destination_id=str(data.get('destination_id', '')),
            status=int(data.get('status', 0)),
        )


@dataclass
class NavigationState:
    """Authoritative Robot navigation phase and readiness heartbeat."""

    stamp: Time = field(default_factory=Time)
    request_id: str = ''
    destination_id: str = ''
    phase: str = ''
    ready_for_goal: bool = False
    distance_remaining_m: float = -1.0
    error_code: int = 0
    error_msg: str = ''

    @classmethod
    def get_fields_and_field_types(cls) -> dict[str, str]:
        return {
            'stamp': 'Time',
            'request_id': 'string',
            'destination_id': 'string',
            'phase': 'string',
            'ready_for_goal': 'boolean',
            'distance_remaining_m': 'float',
            'error_code': 'uint16',
            'error_msg': 'string',
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            'stamp': self.stamp.to_dict(),
            'request_id': self.request_id,
            'destination_id': self.destination_id,
            'phase': self.phase,
            'ready_for_goal': bool(self.ready_for_goal),
            'distance_remaining_m': float(self.distance_remaining_m),
            'error_code': int(self.error_code),
            'error_msg': self.error_msg,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> 'NavigationState':
        return cls(
            stamp=Time.from_dict(data.get('stamp')),
            request_id=str(data.get('request_id', '')),
            destination_id=str(data.get('destination_id', '')),
            phase=str(data.get('phase', '')),
            ready_for_goal=bool(data.get('ready_for_goal', False)),
            distance_remaining_m=float(data.get('distance_remaining_m', -1.0)),
            error_code=int(data.get('error_code', 0)),
            error_msg=str(data.get('error_msg', '')),
        )


@dataclass
class SceneObservation:
    """VLM scene description linked to the captured camera header."""

    header: Header = field(default_factory=Header)
    observation_id: str = ''
    generated_at: Time = field(default_factory=Time)
    description: str = ''

    @classmethod
    def get_fields_and_field_types(cls) -> dict[str, str]:
        return {
            'header': 'Header',
            'observation_id': 'string',
            'generated_at': 'Time',
            'description': 'string',
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            'header': self.header.to_dict(),
            'observation_id': self.observation_id,
            'generated_at': self.generated_at.to_dict(),
            'description': self.description,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> 'SceneObservation':
        return cls(
            header=Header.from_dict(data.get('header')),
            observation_id=str(data.get('observation_id', '')),
            generated_at=Time.from_dict(data.get('generated_at')),
            description=str(data.get('description', '')),
        )


@dataclass
class Subtitle:
    """Composed subtitle caption with source attribution and display TTL."""

    stamp: Time = field(default_factory=Time)
    request_id: str = ''
    observation_id: str = ''
    text: str = ''
    ttl: Duration = field(default_factory=Duration)

    @classmethod
    def get_fields_and_field_types(cls) -> dict[str, str]:
        return {
            'stamp': 'Time',
            'request_id': 'string',
            'observation_id': 'string',
            'text': 'string',
            'ttl': 'Duration',
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            'stamp': self.stamp.to_dict(),
            'request_id': self.request_id,
            'observation_id': self.observation_id,
            'text': self.text,
            'ttl': self.ttl.to_dict(),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> 'Subtitle':
        return cls(
            stamp=Time.from_dict(data.get('stamp')),
            request_id=str(data.get('request_id', '')),
            observation_id=str(data.get('observation_id', '')),
            text=str(data.get('text', '')),
            ttl=Duration.from_dict(data.get('ttl')),
        )


@dataclass
class Image:
    """Base64-encoded camera frame transmitted over WebSocket."""

    header: Header = field(default_factory=Header)
    height: int = 0
    width: int = 0
    encoding: str = 'jpeg'
    data_b64: str = ''

    @classmethod
    def get_fields_and_field_types(cls) -> dict[str, str]:
        return {
            'header': 'Header',
            'height': 'uint32',
            'width': 'uint32',
            'encoding': 'string',
            'data_b64': 'string',
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            'header': self.header.to_dict(),
            'height': int(self.height),
            'width': int(self.width),
            'encoding': self.encoding,
            'data_b64': self.data_b64,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> 'Image':
        return cls(
            header=Header.from_dict(data.get('header')),
            height=int(data.get('height', 0)),
            width=int(data.get('width', 0)),
            encoding=str(data.get('encoding', 'jpeg')),
            data_b64=str(data.get('data_b64', '')),
        )

    @classmethod
    def from_bgr(cls, frame, *, header: Header | None = None, encoding: str = 'jpeg') -> 'Image':
        """Encode a uint8 BGR numpy array into a WebSocket Image message."""
        import cv2

        if frame is None or getattr(frame, 'ndim', 0) != 3 or frame.shape[2] != 3:
            raise ValueError('Expected a nonempty BGR image')
        height, width = frame.shape[:2]
        if encoding in ('jpeg', 'jpg'):
            ok, encoded = cv2.imencode('.jpg', frame)
            if not ok:
                raise ValueError('Cannot encode image as JPEG')
            payload = base64.b64encode(encoded.tobytes()).decode('ascii')
        elif encoding == 'png':
            ok, encoded = cv2.imencode('.png', frame)
            if not ok:
                raise ValueError('Cannot encode image as PNG')
            payload = base64.b64encode(encoded.tobytes()).decode('ascii')
        elif encoding == 'bgr8':
            payload = base64.b64encode(frame.tobytes()).decode('ascii')
        else:
            raise ValueError(f'Unsupported image encoding: {encoding}')
        return cls(
            header=header if header is not None else Header(),
            height=int(height),
            width=int(width),
            encoding=encoding,
            data_b64=payload,
        )

    def to_bgr(self):
        """Decode the payload back to a uint8 BGR numpy array."""
        import cv2
        import numpy as np

        if not self.data_b64:
            raise ValueError('Image payload is empty')
        raw = base64.b64decode(self.data_b64.encode('ascii'))
        if self.encoding in ('jpeg', 'jpg', 'png'):
            arr = np.frombuffer(raw, dtype=np.uint8)
            frame = cv2.imdecode(arr, cv2.IMREAD_COLOR)
            if frame is None:
                raise ValueError('Cannot decode compressed image')
            return frame
        if self.encoding == 'bgr8':
            if self.height <= 0 or self.width <= 0:
                raise ValueError('bgr8 encoding requires positive height and width')
            return np.frombuffer(raw, dtype=np.uint8).reshape((self.height, self.width, 3)).copy()
        raise ValueError(f'Unsupported image encoding: {self.encoding}')


def serialize_message(message: Any) -> bytes:
    """Serialize an ai_interfaces message into UTF-8 JSON bytes."""
    return json.dumps(message.to_dict(), ensure_ascii=False, separators=(',', ':')).encode('utf-8')


def deserialize_message(payload: bytes | str, message_type: type[T]) -> T:
    """Deserialize UTF-8 JSON bytes or text into an ai_interfaces message."""
    raw = payload.decode('utf-8') if isinstance(payload, (bytes, bytearray)) else payload
    data = json.loads(raw)
    return message_type.from_dict(data)
