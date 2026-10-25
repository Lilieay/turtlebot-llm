"""Own the development request workflow without importing ROS."""

from collections import deque
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from enum import auto, Enum
import math
import time

from agent_pkg.catalog.subtitles import REQUEST_FAILURE_MESSAGES
from agent_pkg.intent_logic.interpreter import (
    Decision, Failed, Navigate, interpret,
)
from agent_pkg.intent_logic.policy import (
    DEFAULT_DISPATCH_POLICY, DispatchPolicy, Request, robot_ready, RobotState,
    valid_identifier,
)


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
    goal_future: object | None = None
    result_future: object | None = None
    wait_deadline: float = math.inf


class IntentController:
    """Serialize admission, model work, and navigation future polling."""

    def __init__(
        self, *, model, navigation,
        report_intent: Callable[[Request, Decision], None],
        now_ns: Callable[[], int], logger,
        freshness_ns: int, response_timeout: float, result_timeout: float,
        dispatch_policy: DispatchPolicy = DEFAULT_DISPATCH_POLICY,
        monotonic: Callable[[], float] = time.monotonic,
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
        self._model = model
        self._navigation_action = navigation
        self._report_intent = report_intent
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

    def receive_navigation_state(self, state: RobotState) -> None:
        """Retain only advancing, nonfuture source timestamps."""
        if state.stamp_ns <= 0 or state.stamp_ns > self._now_ns():
            return
        if self._navigation is not None and state.stamp_ns <= self._navigation.stamp_ns:
            return
        self._navigation = state

    def _robot_ready(self) -> bool:
        return robot_ready(
            self._navigation, self._now_ns(), self._freshness_ns,
            self._ready_after_ns,
            self._dispatch_policy,
        )

    def receive_request(self, request: Request) -> None:
        """Reserve one inference worker independently of Robot readiness."""
        if self._closed:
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
            and 0 <= self._now_ns() - state.stamp_ns <= self._freshness_ns
            and state.phase in ('NAVIGATING', 'RETURNING_HOME')
        )

    def _report_failure(self, request: Request, code: str) -> None:
        message = REQUEST_FAILURE_MESSAGES.get(code, '')
        self._report(request, Failed(code, message=message))

    def _release(self, *, require_new_readiness: bool = False) -> None:
        if require_new_readiness:
            self._ready_after_ns = self._now_ns()
        self._active = None

    def _uncertain(self, message: str) -> None:
        active = self._active
        self._logger.error(message + '; blocked, no automatic retry')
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
            state is None or state.stamp_ns > self._now_ns()
            or self._now_ns() - state.stamp_ns > self._freshness_ns
        ):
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
        self._worker.shutdown(wait=True, cancel_futures=True)
        self._model.close()
