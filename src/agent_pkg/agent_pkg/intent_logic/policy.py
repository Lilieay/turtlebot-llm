"""Small ROS-independent validation rules for the development intent flow."""

from dataclasses import dataclass

NANOSECONDS = 1_000_000_000


@dataclass(frozen=True)
class Request:
    """Backend-accepted input with session metadata retained for tracing."""

    request_id: str
    session_id: str
    text: str


@dataclass(frozen=True)
class RobotState:
    """A snapshot retaining the Robot's source timestamp."""

    stamp_ns: int
    phase: str
    ready_for_goal: bool
    error_code: int


@dataclass(frozen=True)
class DispatchPolicy:
    """Decide which authoritative Robot snapshots permit a new booth goal."""

    allow_next_goal_after_arrival: bool = True

    def permits(self, state: RobotState) -> bool:
        return self.permits_phase(state.phase, state.ready_for_goal)

    def permits_phase(self, phase: str, ready_for_goal: bool) -> bool:
        if phase in ('READY', 'HOME'):
            return ready_for_goal
        return (self.allow_next_goal_after_arrival
                and phase == 'ARRIVED' and ready_for_goal)

    def requires_state_after_terminal(self, phase: str) -> bool:
        # A terminal state never bypasses the source-timestamp watermark.
        return True


DEFAULT_DISPATCH_POLICY = DispatchPolicy()


def timestamp_ns(stamp) -> int:
    """Reject malformed ROS timestamps instead of repairing them locally."""
    if stamp.sec < 0 or not 0 <= stamp.nanosec < NANOSECONDS:
        raise ValueError('invalid timestamp')
    return stamp.sec * NANOSECONDS + stamp.nanosec


def valid_identifier(value: str) -> bool:
    """Require a nonblank opaque command ID without changing its spelling."""
    return isinstance(value, str) and bool(value.strip())


def robot_ready(
    state: RobotState | None,
    now_ns: int,
    freshness_ns: int,
    after_ns: int = 0,
    policy: DispatchPolicy = DEFAULT_DISPATCH_POLICY,
    clock_skew_ns: int = 0,
) -> bool:
    """Only a fresh, coherent state accepted by policy permits dispatch."""
    return (
        state is not None
        and (
            state.stamp_ns > after_ns
            or not policy.requires_state_after_terminal(state.phase)
        )
        and -clock_skew_ns <= now_ns - state.stamp_ns <= freshness_ns
        and policy.permits(state)
        and state.error_code == 0
    )
