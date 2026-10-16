"""Small ROS-independent validation rules for the development intent flow."""

from dataclasses import dataclass

NANOSECONDS = 1_000_000_000


@dataclass(frozen=True)
class Request:
    """Accepted input data, without asserting session authority."""

    request_id: str
    session_id: str
    text: str
    deadline_ns: int


@dataclass(frozen=True)
class RobotState:
    """A snapshot retaining the Robot's source timestamp."""

    stamp_ns: int
    phase: str
    ready_for_goal: bool
    error_code: int


def timestamp_ns(stamp) -> int:
    """Reject malformed ROS timestamps instead of repairing them locally."""
    if stamp.sec < 0 or not 0 <= stamp.nanosec < NANOSECONDS:
        raise ValueError('invalid timestamp')
    return stamp.sec * NANOSECONDS + stamp.nanosec


def valid_identifier(value: str) -> bool:
    """Require a nonblank opaque command ID without changing its spelling."""
    return isinstance(value, str) and bool(value.strip())


def valid_command(request: Request, now_ns: int) -> bool:
    """Require command identity and an unexpired deadline before dispatch."""
    return (
        valid_identifier(request.request_id)
        and request.deadline_ns > now_ns
    )


def robot_ready(
    state: RobotState | None,
    now_ns: int,
    freshness_ns: int,
    after_ns: int = 0,
) -> bool:
    """Only a fresh, coherent idle state permits dispatch."""
    return (
        state is not None
        and state.stamp_ns > after_ns
        and 0 <= now_ns - state.stamp_ns <= freshness_ns
        and state.phase in ('READY', 'HOME')
        and state.ready_for_goal
        and state.error_code == 0
    )
