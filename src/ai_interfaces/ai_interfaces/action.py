"""Action protocol schemas and status constants for WebSocket transport."""

from dataclasses import dataclass, field
from typing import Any

from ai_interfaces.types import Time


class GoalStatus:
    """Numeric action lifecycle states aligned across client, hub, and robot."""

    STATUS_UNKNOWN = 0
    STATUS_ACCEPTED = 1
    STATUS_EXECUTING = 2
    STATUS_CANCELING = 3
    STATUS_SUCCEEDED = 4
    STATUS_CANCELED = 5
    STATUS_ABORTED = 6


class GoalResponse:
    """Goal admission decision returned by an Action server."""

    REJECT = 1
    ACCEPT = 2


class CancelResponse:
    """Cancellation admission decision returned by an Action server."""

    REJECT = 1
    ACCEPT = 2


class GuideToDestination:
    """Goal, Result, and Feedback wire types for /guide/navigate."""

    @dataclass
    class Goal:
        request_id: str = ''
        destination_id: str = ''
        valid_until: Time = field(default_factory=Time)

        @classmethod
        def get_fields_and_field_types(cls) -> dict[str, str]:
            return {
                'request_id': 'string',
                'destination_id': 'string',
                'valid_until': 'Time',
            }

        def to_dict(self) -> dict[str, Any]:
            return {
                'request_id': self.request_id,
                'destination_id': self.destination_id,
                'valid_until': self.valid_until.to_dict(),
            }

        @classmethod
        def from_dict(cls, data: dict[str, Any]) -> 'GuideToDestination.Goal':
            return cls(
                request_id=str(data.get('request_id', '')),
                destination_id=str(data.get('destination_id', '')),
                valid_until=Time.from_dict(data.get('valid_until')),
            )

    @dataclass
    class Result:
        error_code: int = 0
        error_msg: str = ''

        @classmethod
        def get_fields_and_field_types(cls) -> dict[str, str]:
            return {
                'error_code': 'uint16',
                'error_msg': 'string',
            }

        def to_dict(self) -> dict[str, Any]:
            return {
                'error_code': int(self.error_code),
                'error_msg': self.error_msg,
            }

        @classmethod
        def from_dict(cls, data: dict[str, Any]) -> 'GuideToDestination.Result':
            return cls(
                error_code=int(data.get('error_code', 0)),
                error_msg=str(data.get('error_msg', '')),
            )

    @dataclass
    class Feedback:
        distance_remaining_m: float = 0.0

        @classmethod
        def get_fields_and_field_types(cls) -> dict[str, str]:
            return {'distance_remaining_m': 'float'}

        def to_dict(self) -> dict[str, Any]:
            return {'distance_remaining_m': float(self.distance_remaining_m)}

        @classmethod
        def from_dict(cls, data: dict[str, Any]) -> 'GuideToDestination.Feedback':
            return cls(distance_remaining_m=float(data.get('distance_remaining_m', 0.0)))

    @dataclass
    class GetResultResponse:
        status: int = GoalStatus.STATUS_UNKNOWN
        result: 'GuideToDestination.Result' = field(default_factory=lambda: GuideToDestination.Result())

        def to_dict(self) -> dict[str, Any]:
            return {'status': int(self.status), 'result': self.result.to_dict()}

        @classmethod
        def from_dict(cls, data: dict[str, Any]) -> 'GuideToDestination.GetResultResponse':
            return cls(
                status=int(data.get('status', GoalStatus.STATUS_UNKNOWN)),
                result=GuideToDestination.Result.from_dict(data.get('result', {})),
            )
