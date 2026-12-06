"""RPC service schemas for WebSocket transport."""

from dataclasses import dataclass
from typing import Any


class Trigger:
    """Zero-argument command service returning success and diagnostic text."""

    @dataclass
    class Request:
        def to_dict(self) -> dict[str, Any]:
            return {}

        @classmethod
        def from_dict(cls, data: dict[str, Any] | None = None) -> 'Trigger.Request':
            return cls()

    @dataclass
    class Response:
        success: bool = False
        message: str = ''

        def to_dict(self) -> dict[str, Any]:
            return {'success': bool(self.success), 'message': str(self.message)}

        @classmethod
        def from_dict(cls, data: dict[str, Any] | None) -> 'Trigger.Response':
            if not isinstance(data, dict):
                return cls()
            return cls(
                success=bool(data.get('success', False)),
                message=str(data.get('message', '')),
            )
