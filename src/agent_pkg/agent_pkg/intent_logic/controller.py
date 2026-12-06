"""Own the development request workflow without importing ROS."""

from collections import deque
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from enum import auto, Enum
import math
import time

from agent_pkg.catalog.subtitles import REQUEST_FAILURE_MESSAGES
from agent_pkg.catalog.destinations import Destination
from agent_pkg.intent_logic.contracts import IntentModel, NavigationTransport, TransportFuture
from agent_pkg.intent_logic.interpreter import (
    Decision, Failed, Navigate, interpret, is_cancel_request,
)
from agent_pkg.intent_logic.recovery import RecoveryPolicy, RecoveryState
from agent_pkg.intent_logic.policy import (
    DEFAULT_DISPATCH_POLICY, DispatchPolicy, Request, robot_ready, RobotState,
    valid_identifier,
)


LOCAL_CLOCK_BACKWARD_TOLERANCE_NS = 150_000_000


class Phase(Enum):
    """The locally known stage, including unresolved Robot outcomes."""

    THINKING = auto()
    SENDING = auto()
    RUNNING = auto()
    UNCERTAIN = auto()


@dataclass
class ActiveRequest:
    """Keep worker and transport futures in the executor-owned request record."""

    request: Request
    phase: Phase
    inference: Future[Decision] | None = None
    goal_future: TransportFuture | None = None
    result_future: TransportFuture | None = None
    wait_deadline: float = math.inf
    cancel_requested: bool = False
    recovery: RecoveryState = field(default_factory=RecoveryState)


class IntentController:
    """Serialize admission, model work, and navigation future polling."""

    def __init__(
        self, *, model: IntentModel, navigation: NavigationTransport,
        report_intent: Callable[[Request, Decision], None],
        now_ns: Callable[[], int], logger,
        freshness_ns: int, response_timeout: float, result_timeout: float,
        dispatch_policy: DispatchPolicy = DEFAULT_DISPATCH_POLICY,
        monotonic: Callable[[], float] = time.monotonic,
        clock_skew_ns: int = 150_000_000,
        recovery_policy: RecoveryPolicy = RecoveryPolicy(),
        report_dispatch: Callable[[Request, Destination, str], None] | None = None,
    ) -> None:
        """
        Receive collaborators and positive, finite timing configuration.

        The model supplies complete(str) -> str and close() -> None.
        Navigation supplies server_is_ready() -> bool, send(request,
        destination) -> goal future, receive_goal(done future) -> result
        future or None on rejection, and receive_result(done future) ->
        an outcome with terminal, status, and error_code fields.
        Transport futures supply done() and result(). The logger supplies
        info(), warning(), and error(). Only complete() runs in the worker.
        All other calls and request-state changes belong to the executor.
        """
        if type(clock_skew_ns) is not int or not 0 <= clock_skew_ns <= 600_000_000:
            raise ValueError('clock_skew_ns must be an integer in 0..600000000')
        self._model = model
        self._navigation_action = navigation
        self._report_intent = report_intent
        self._report_dispatch = report_dispatch
        self._now_ns = now_ns
        self._logger = logger
        self._freshness_ns = freshness_ns
        self._dispatch_policy = dispatch_policy
        self._response_timeout = response_timeout
        self._result_timeout = result_timeout
        self._monotonic = monotonic
        self._worker = ThreadPoolExecutor(max_workers=1)
        self._active: ActiveRequest | None = None
        self._sent_request_ids = deque(maxlen=256)
        self._navigation: RobotState | None = None
        self._ready_after_ns = 0
        self._closed = False
        self._clock_skew_ns = clock_skew_ns
        self._last_clock_ns = self._now_ns()
        self._state_received_at = -math.inf
        self._recovery_policy = recovery_policy

    def _check_clock(self) -> bool:
        now = self._now_ns()
        # Peer-clock tolerance must not weaken local backward-jump detection.
        jumped = now < self._last_clock_ns - LOCAL_CLOCK_BACKWARD_TOLERANCE_NS
        self._last_clock_ns = now
        if jumped:
            self._navigation = None
            self._state_received_at = -math.inf
            self._ready_after_ns = 0
            self._logger.warning('System clock moved backward; waiting for fresh Robot state')
        return not jumped

    def receive_navigation_state(self, state: RobotState) -> None:
        """Accept bounded skew; replay never refreshes receive freshness."""
        if not self._check_clock():
            return
        age = self._now_ns() - state.stamp_ns
        if state.stamp_ns <= 0 or not -self._clock_skew_ns <= age <= self._freshness_ns:
            return
        if (self._navigation is not None
                and self._navigation.stamp_ns > self._now_ns() + self._clock_skew_ns):
            self._navigation = state
            self._state_received_at = -math.inf
            self._ready_after_ns = state.stamp_ns
            return
        if self._navigation is not None and state.stamp_ns <= self._navigation.stamp_ns:
            return
        if self._navigation is None:
            self._logger.info(
                f'First fresh Robot state: phase={state.phase}, '
                f'ready={state.ready_for_goal}, source_age_sec={age / 1e9:.3f}'
            )
        self._navigation = state
        self._state_received_at = self._monotonic()

    def _robot_ready(self) -> bool:
        if not self._check_clock() or self._monotonic() - self._state_received_at > self._freshness_ns / 1e9:
            return False
        return robot_ready(
            self._navigation, self._now_ns(), self._freshness_ns,
            self._ready_after_ns,
            self._dispatch_policy,
            self._clock_skew_ns,
        )

    def receive_request(self, request: Request) -> None:
        """Reserve one inference worker independently of Robot readiness."""
        if self._closed:
            return
        self._check_clock()
        if is_cancel_request(request.text):
            ok, message = self.request_cancel()
            self._report(request, Failed('navigation_cancel_requested' if ok else 'navigation_cancel_unavailable', message=message))
            return
        if self._active is not None:
            active = self._active
            if (
                active.request.request_id == request.request_id
                and active.request.session_id == request.session_id
            ):
                return
            if request.request_id in self._sent_request_ids:
                self._report_failure(request, 'duplicate_request_id')
                return
            code = {
                Phase.THINKING: 'request_busy',
                Phase.SENDING: 'robot_busy',
                Phase.RUNNING: 'robot_busy',
                Phase.UNCERTAIN: 'request_uncertain',
            }[active.phase]
            self._report_failure(request, code)
            return
        if self._navigation_busy():
            self._report_failure(request, 'robot_busy')
            return
        inference = self._worker.submit(
            interpret, request.text, self._model.complete,
        )
        self._active = ActiveRequest(request, Phase.THINKING, inference=inference)
        self._logger.info(f'Accepted request {request.request_id}')

    def _navigation_busy(self) -> bool:
        state = self._navigation
        return (
            state is not None
            and -self._clock_skew_ns <= self._now_ns() - state.stamp_ns <= self._freshness_ns
            and self._monotonic() - self._state_received_at <= self._freshness_ns / 1e9
            and state.phase in ('NAVIGATING', 'RETURNING_HOME')
        )

    def _report_failure(self, request: Request, code: str) -> None:
        message = REQUEST_FAILURE_MESSAGES.get(code, '')
        self._report(request, Failed(code, message=message))

    def _release(self, *, require_new_readiness: bool = False) -> None:
        if require_new_readiness:
            self._ready_after_ns = max(self._now_ns(), self._navigation.stamp_ns if self._navigation else 0)
        self._discard_recovery_query()
        self._active = None

    def request_cancel(self) -> tuple[bool, str]:
        """Cancel this client's request; terminal confirmation is still required."""
        if self._active is None:
            return False, 'No owned navigation request to cancel'
        self._active.cancel_requested = True
        if self._active.phase is Phase.THINKING:
            return True, 'Dispatch suppressed; waiting for model worker to finish'
        cancel = getattr(self._navigation_action, 'request_cancel', None)
        if cancel is None:
            return False, 'Navigation transport has no cancel operation'
        try:
            cancel()
            return True, 'Cancellation requested; waiting for Action terminal result'
        except Exception as exc:
            self._uncertain(f'Cancellation transport failed ({type(exc).__name__})')
            return False, 'Cancellation unconfirmed; inspect Robot before recovery'

    def recover(self) -> tuple[bool, str]:
        """Release only a known terminal outcome, never READY alone."""
        self.poll()
        if self._active is None:
            return True, 'No unresolved Action; fresh readiness is still required'
        if self._active.phase is not Phase.UNCERTAIN:
            return False, 'Action is still in progress; cancel it and await terminal confirmation'
        if self._active.recovery.future is not None:
            return False, 'Outcome query pending; do not resend'
        self._active.recovery.next_at = self._monotonic() + self._recovery_policy.manual_delay_sec
        return self._begin_outcome_query()

    def _begin_outcome_query(self):
        return self._active.recovery.begin(
            self._navigation_action, self._monotonic, self._logger, self._recovery_policy,
        )

    def _auto_recover(self):
        # Read the existing request's outcome; never retry send() or cancel it.
        recovery = self._active.recovery
        policy = self._recovery_policy
        if (recovery.future is not None or recovery.attempts >= policy.max_attempts
                or self._monotonic() < recovery.next_at):
            return
        recovery.attempts += 1
        recovery.next_at = self._monotonic() + min(
            policy.max_delay_sec, policy.backoff_base_sec * 2 ** recovery.attempts,
        )
        self._logger.info(
            f'Querying unresolved Action outcome request_id={self._active.request.request_id} '
            f'attempt={self._active.recovery.attempts}/{self._recovery_policy.max_attempts}; no Goal resend')
        self._begin_outcome_query()

    def _discard_recovery_query(self):
        if self._active is not None:
            self._active.recovery.discard(self._navigation_action, self._logger)

    def _poll_recovery(self, active):
        if active.recovery.poll(
            self._navigation_action, self._monotonic, self._logger, active.request.request_id,
        ):
            self._release(require_new_readiness=True)
            return True
        return False

    def _uncertain(self, message: str) -> None:
        active = self._active
        self._logger.error(message + '; blocked, no automatic retry')
        if active.phase is not Phase.UNCERTAIN:
            self._active.recovery.attempts = 0
            self._active.recovery.next_at = self._monotonic() + self._recovery_policy.initial_delay_sec
        active.phase = Phase.UNCERTAIN
        active.wait_deadline = math.inf

    def _report(self, request: Request, decision: Decision) -> None:
        """Report one interpretation without changing request handling."""
        try:
            self._report_intent(request, decision)
        except Exception as exc:
            self._logger.error(
                f'Intent result publish failed ({type(exc).__name__})',
            )

    def poll(self) -> None:
        """Advance one completed future before checking its stage watchdog."""
        active = self._active
        if active is None or self._closed:
            return
        self._check_clock()
        if self._poll_recovery(active):
            return
        if active.inference is not None:
            if active.inference.done():
                self._finish_inference(active)
            return
        if active.goal_future is not None and active.goal_future.done():
            self._finish_goal_response(active)
            return
        if active.result_future is not None and active.result_future.done():
            self._finish_action_result(active)
            return
        if active.phase is Phase.UNCERTAIN:
            self._auto_recover()
            return
        if self._monotonic() >= active.wait_deadline:
            if active.phase is Phase.SENDING:
                self._uncertain('Goal acceptance watchdog expired')
            else:
                self._uncertain('Navigation result watchdog expired')

    def _finish_inference(self, active: ActiveRequest) -> None:
        future, active.inference = active.inference, None
        try:
            decision = future.result()
        except Exception as exc:
            self._logger.error(f'Intent worker failed ({type(exc).__name__})')
            self._report(active.request, Failed('intent_worker_error'))
            self._release()
            return
        self._logger.info(f'Intent outcome: {decision}')
        if self._active.cancel_requested:
            self._report(active.request, Failed('navigation_canceled_before_dispatch', message='ยกเลิกคำสั่งก่อนเริ่มนำทางแล้วครับ'))
            self._release()
            return
        if not isinstance(decision, Navigate):
            self._report(active.request, decision)
            self._release()
            return
        if not valid_identifier(active.request.request_id):
            self._logger.warning('Dispatch blocked by invalid request ID')
            self._report_failure(active.request, 'invalid_request_id')
            self._release()
            return
        if active.request.request_id in self._sent_request_ids:
            self._logger.warning('Dispatch blocked by duplicate request ID')
            self._report_failure(active.request, 'duplicate_request_id')
            self._release()
            return
        if self._navigation_busy():
            self._report_failure(active.request, 'robot_busy')
            self._release()
            return
        state = self._navigation
        if (
            state is None or state.stamp_ns > self._now_ns() + self._clock_skew_ns
            or self._now_ns() - state.stamp_ns > self._freshness_ns
            or self._monotonic() - self._state_received_at > self._freshness_ns / 1e9
        ):
            source_age = (self._now_ns() - state.stamp_ns) / 1e9 if state else None
            receive_age = self._monotonic() - self._state_received_at
            self._logger.warning(
                f'Dispatch blocked: robot_state_unknown; '
                f'source_age_sec={source_age}, receive_age_sec={receive_age}'
            )
            self._report_failure(active.request, 'robot_state_unknown')
            self._release()
            return
        if not self._robot_ready():
            self._report_failure(active.request, 'robot_not_ready')
            self._release()
            return
        if not self._navigation_action.server_is_ready():
            self._report_failure(active.request, 'navigation_unavailable')
            self._release()
            return
        self._report(active.request, decision)
        active.phase = Phase.SENDING
        active.wait_deadline = self._monotonic() + self._response_timeout
        self._sent_request_ids.append(active.request.request_id)
        try:
            active.goal_future = self._navigation_action.send(
                active.request, decision.destination,
            )
        except Exception as exc:
            self._uncertain(
                f'Goal send failed with unknown acceptance ({type(exc).__name__})',
            )
            self._report_action_dispatch(active.request, decision.destination, 'unknown')
        else:
            self._report_action_dispatch(active.request, decision.destination, 'sent')

    def _report_action_dispatch(self, request, destination, status):
        if self._report_dispatch is None:
            return
        try:
            self._report_dispatch(request, destination, status)
        except Exception as exc:
            self._logger.error(f'Intent dispatch publish failed ({type(exc).__name__})')

    def _finish_goal_response(self, active: ActiveRequest) -> None:
        future, active.goal_future = active.goal_future, None
        try:
            result_future = self._navigation_action.receive_goal(future)
            if result_future is None:
                self._logger.warning('Robot rejected goal')
                self._release(require_new_readiness=True)
                return
            active.result_future = result_future
            active.phase = Phase.RUNNING
            active.wait_deadline = self._monotonic() + self._result_timeout
        except Exception as exc:
            self._uncertain(
                f'Goal response failed with unknown outcome ({type(exc).__name__})',
            )

    def _finish_action_result(self, active: ActiveRequest) -> None:
        future, active.result_future = active.result_future, None
        try:
            outcome = self._navigation_action.receive_result(future)
            if not outcome.terminal:
                self._uncertain('Action result did not contain a terminal status')
                return
            self._logger.info(
                f'Action terminal status={outcome.status} '
                f'error_code={outcome.error_code}',
            )
            self._release(require_new_readiness=True)
        except Exception as exc:
            self._uncertain(
                f'Action result failed with unknown outcome ({type(exc).__name__})',
            )

    def close(self) -> None:
        """Drain the single model call before closing its client."""
        if self._closed:
            return
        self._closed = True
        self._discard_recovery_query()
        self._worker.shutdown(wait=True, cancel_futures=True)
        self._model.close()
