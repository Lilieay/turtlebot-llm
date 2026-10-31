"""Exercise request workflow without ROS, generated messages, or providers."""

from concurrent.futures import Future
from threading import Event, Thread
from types import SimpleNamespace

from agent_pkg.intent_logic.controller import IntentController, Phase
from agent_pkg.intent_logic.interpreter import Failed, Navigate
from agent_pkg.intent_logic.policy import DispatchPolicy, Request, RobotState
import pytest


class FakeModel:
    """A deterministic, optionally blocked model call."""

    def __init__(self, response=None, gate=None):
        self.response = response or (
            '{"kind":"navigate","destination":"A"}'
        )
        self.gate = gate
        self.started = Event()
        self.calls = []
        self.closed = 0

    def complete(self, prompt):
        self.calls.append(prompt)
        self.started.set()
        if self.gate is not None:
            assert self.gate.wait(5)
        return self.response

    def close(self):
        self.closed += 1


class FakeNavigation:
    """Expose opaque futures with the controller's transport contract."""

    def __init__(self):
        self.ready = True
        self.sent = []
        self.goal_future = Future()
        self.send_error = None
        self.decoded = []

    def server_is_ready(self):
        return self.ready

    def send(self, request, destination):
        self.sent.append((request, destination))
        if self.send_error is not None:
            raise self.send_error
        return self.goal_future

    def receive_goal(self, future):
        self.decoded.append('goal')
        return future.result()

    def receive_result(self, future):
        self.decoded.append('result')
        return future.result()


class FakeLogger:
    """Record the controller's externally visible outcomes."""

    def __init__(self):
        self.messages = []

    def info(self, message):
        self.messages.append(('info', message))

    def warning(self, message):
        self.messages.append(('warning', message))

    def error(self, message):
        self.messages.append(('error', message))


@pytest.fixture
def make_controller():
    created = []

    def make(model=None, *, ready_state=True, dispatch_policy=None, clock_skew_ns=150_000_000):
        model = model or FakeModel()
        navigation = FakeNavigation()
        reported = []
        dispatches = []

        def report(request, decision):
            reported.append((request, decision))

        clock = SimpleNamespace(now_ns=10_000_000_000, elapsed=100.0)
        controller = IntentController(
            model=model, navigation=navigation, now_ns=lambda: clock.now_ns,
            report_intent=report,
            report_dispatch=lambda *event: dispatches.append(event),
            logger=FakeLogger(), freshness_ns=2_000_000_000,
            response_timeout=5.0, result_timeout=60.0,
            dispatch_policy=dispatch_policy or DispatchPolicy(),
            monotonic=lambda: clock.elapsed,
            clock_skew_ns=clock_skew_ns,
        )
        created.append((controller, model))
        if ready_state:
            publish_ready(controller, clock.now_ns)
        controller.reported = reported
        controller.dispatches = dispatches
        return controller, navigation, clock

    yield make
    for controller, model in created:
        if model.gate is not None:
            model.gate.set()
        controller.close()


def publish_ready(controller, stamp_ns, *, phase='READY', ready=True, error=0):
    controller.receive_navigation_state(RobotState(stamp_ns, phase, ready, error))


def user_request(
    request_id='request-1', *, text='พาไปบูธคอม',
):
    return Request(
        request_id, 'mock-session-metadata-only', text,
    )


def finish_inference(controller):
    controller._active.inference.result(timeout=2)
    controller.poll()


def test_dispatch_evidence_follows_send_without_waiting_for_acceptance(make_controller):
    controller, navigation, _ = make_controller()
    request = user_request()
    controller.receive_request(request)
    assert controller.dispatches == []
    finish_inference(controller)
    assert not navigation.goal_future.done()
    assert controller.dispatches == [(request, navigation.sent[0][1], 'sent')]
    controller.poll()
    assert len(controller.dispatches) == 1


def test_send_exception_reports_unknown_without_retry(make_controller):
    controller, navigation, _ = make_controller()
    navigation.send_error = OSError('transport unavailable')
    controller.receive_request(user_request())
    finish_inference(controller)
    assert controller.dispatches[0][2] == 'unknown'
    controller.poll()
    assert len(navigation.sent) == 1
    assert controller._active.phase is Phase.UNCERTAIN


@pytest.mark.parametrize('response,ready', [
    ('{"kind":"navigate","destination":"A"}', False),
    ('{"kind":"clarify","question":"ไปที่ไหนครับ"}', True),
    ('{"kind":"unsupported","explanation":"สวัสดีครับ"}', True),
])
def test_no_dispatch_evidence_when_action_not_sent(make_controller, response, ready):
    controller, navigation, _ = make_controller(FakeModel(response), ready_state=ready)
    controller.receive_request(user_request())
    finish_inference(controller)
    assert navigation.sent == []
    assert controller.dispatches == []


def test_dispatch_reporting_failure_does_not_change_action_lifecycle(make_controller):
    controller, navigation, _ = make_controller()
    controller._report_dispatch = lambda *_: (_ for _ in ()).throw(OSError('offline'))
    controller.receive_request(user_request())
    finish_inference(controller)
    assert controller._active.phase is Phase.SENDING
    assert controller._active.goal_future is navigation.goal_future
    assert len(navigation.sent) == 1


def test_repeated_clarification_id_is_interpreted_each_time(make_controller):
    """Allow another clarification request after the prior one completes."""
    model = FakeModel('{"kind":"clarify","question":"บูธไหน"}')
    controller, navigation, _ = make_controller(model)
    controller.receive_request(user_request())
    finish_inference(controller)
    assert controller._active is None
    controller.receive_request(user_request())
    finish_inference(controller)
    assert len(model.calls) == 2
    assert len([
        message for level, message in controller._logger.messages
        if message.startswith('Intent outcome: Clarify(')
    ]) == 2
    assert navigation.sent == []


@pytest.mark.parametrize('response,expected_name', [
    ('{"kind":"navigate","destination":"A"}', 'Navigate'),
    ('{"kind":"clarify","question":"บูธไหน"}', 'Clarify'),
    ('{"kind":"unsupported","explanation":"นำทางได้เฉพาะบูธ"}', 'Unsupported'),
    ('not json', 'Failed'),
])
def test_reports_each_interpretation_once(
    make_controller, response, expected_name,
):
    """Report one outcome even when the controller polls again."""
    controller, navigation, _ = make_controller(FakeModel(response))
    request = user_request()
    controller.receive_request(request)
    finish_inference(controller)
    controller.poll()

    assert len(controller.reported) == 1
    reported_request, decision = controller.reported[0]
    assert reported_request == request
    assert type(decision).__name__ == expected_name
    assert len(navigation.sent) == (1 if expected_name == 'Navigate' else 0)


def test_reports_blocked_navigation_as_failure_before_readiness_check(make_controller):
    """Do not report a destination when Robot readiness blocks dispatch."""
    controller, navigation, _ = make_controller(ready_state=False)
    request = user_request()
    controller.receive_request(request)
    finish_inference(controller)

    assert len(controller.reported) == 1
    assert controller.reported[0][1] == Failed(
        'robot_state_unknown',
        message='ยังยืนยันสถานะหุ่นไม่ได้ กรุณาลองใหม่เมื่อหุ่นพร้อมครับ',
    )
    assert navigation.sent == []


def test_worker_future_error_reports_safe_failure_once_and_releases(
    make_controller, monkeypatch,
):
    """Report a generic worker error without exposing provider details."""
    controller, _, _ = make_controller()
    failed_future = Future()
    failed_future.set_exception(RuntimeError('private provider detail'))
    monkeypatch.setattr(controller._worker, 'submit', lambda *_: failed_future)
    request = user_request()
    controller.receive_request(request)
    controller.poll()
    controller.poll()

    assert controller.reported == [(request, Failed('intent_worker_error'))]
    assert controller._active is None
    assert 'private provider detail' not in repr(controller._logger.messages)


def test_reporting_error_does_not_block_navigation_or_release(make_controller):
    """Keep controller progress when the reporting callback raises."""
    controller, navigation, _ = make_controller()
    controller._report_intent = lambda *_: (_ for _ in ()).throw(OSError('offline'))
    controller.receive_request(user_request())
    finish_inference(controller)

    assert len(navigation.sent) == 1
    assert 'Intent result publish failed (OSError)' in repr(
        controller._logger.messages,
    )

    controller, navigation, _ = make_controller(
        FakeModel('{"kind":"clarify","question":"บูธไหน"}'),
    )
    controller._report_intent = lambda *_: (_ for _ in ()).throw(OSError('offline'))
    controller.receive_request(user_request())
    finish_inference(controller)
    assert controller._active is None


def test_long_inference_stays_busy_then_dispatches_with_fresh_robot_state(make_controller):
    gate = Event()
    model = FakeModel(gate=gate)
    controller, navigation, clock = make_controller(model)
    controller.receive_request(user_request())
    assert model.started.wait(2)
    rejected = user_request('busy-id')
    controller.receive_request(rejected)
    assert controller.reported == [(
        rejected, Failed(
            'request_busy',
            message='กำลังประมวลผลคำสั่งก่อนหน้า กรุณารอสักครู่ครับ',
        ),
    )]
    assert controller._active.request == user_request()
    clock.now_ns += 31_000_000_000
    controller.poll()
    controller.receive_request(user_request('busy-id'))
    assert len(model.calls) == 1
    assert 'busy-id' not in controller._sent_request_ids
    assert controller._active.phase is Phase.THINKING
    assert not controller._active.inference.done()
    assert navigation.sent == []
    publish_ready(controller, clock.now_ns)
    gate.set()
    finish_inference(controller)
    assert controller._active.phase is Phase.SENDING
    assert len(navigation.sent) == 1
    assert navigation.sent[0][0] == user_request()
    assert navigation.sent[0][0].request_id == 'request-1'


def test_busy_during_inference_reports_only_failure_and_preserves_active(make_controller):
    gate = Event()
    model = FakeModel(gate=gate)
    controller, navigation, _ = make_controller(model)
    original = user_request('original')
    rejected = user_request('rejected')
    controller.receive_request(original)
    assert model.started.wait(2)
    controller.receive_request(rejected)
    assert controller.reported == [(
        rejected, Failed(
            'request_busy',
            message='กำลังประมวลผลคำสั่งก่อนหน้า กรุณารอสักครู่ครับ',
        ),
    )]
    assert controller._active.request == original
    assert controller._active.phase is Phase.THINKING
    assert len(model.calls) == 1
    assert navigation.sent == []
    gate.set()
    finish_inference(controller)
    assert len(controller.reported) == 2
    assert isinstance(controller.reported[1][1], Navigate)


def test_busy_state_appearing_during_inference_reports_failure_before_navigate(
    make_controller,
):
    gate = Event()
    model = FakeModel(gate=gate)
    controller, navigation, clock = make_controller(model)
    request = user_request('arrived-busy')
    controller.receive_request(request)
    assert model.started.wait(2)
    clock.now_ns += 1
    publish_ready(controller, clock.now_ns, phase='NAVIGATING', ready=False)
    gate.set()
    finish_inference(controller)
    assert controller.reported == [(
        request, Failed('robot_busy', message='หุ่นยังไม่ว่าง กรุณารอให้จบงานก่อนครับ'),
    )]
    assert navigation.sent == []


def test_fresh_navigation_state_rejects_without_model_call(make_controller):
    controller, navigation, clock = make_controller(ready_state=False)
    publish_ready(controller, clock.now_ns, phase='NAVIGATING', ready=False)
    rejected = user_request('busy-state')
    controller.receive_request(rejected)
    assert controller._model.calls == []
    assert navigation.sent == []
    assert controller.reported == [(
        rejected, Failed('robot_busy', message='หุ่นยังไม่ว่าง กรุณารอให้จบงานก่อนครับ'),
    )]


@pytest.mark.parametrize('state', [
    ('HOME', False, 0),
    ('READY', True, 1),
])
def test_incoherent_ready_state_blocks_only_dispatch(make_controller, state):
    controller, navigation, clock = make_controller()
    clock.now_ns += 1
    publish_ready(controller, clock.now_ns, phase=state[0], ready=state[1], error=state[2])
    controller.receive_request(user_request())
    finish_inference(controller)
    assert controller._active is None
    assert len(controller._model.calls) == 1
    assert navigation.sent == []
    assert controller.reported[-1][1].code == 'robot_not_ready'


@pytest.mark.parametrize('ready', [False, True])
def test_arrived_dispatch_requires_robot_ready_flag(make_controller, ready):
    controller, navigation, clock = make_controller(ready_state=False)
    publish_ready(controller, clock.now_ns, phase='ARRIVED', ready=ready)

    controller.receive_request(user_request())
    finish_inference(controller)

    if ready:
        assert len(navigation.sent) == 1
        assert navigation.sent[0][0].request_id == 'request-1'
    else:
        assert navigation.sent == []
        assert controller.reported[-1][1].code == 'robot_not_ready'


def test_home_only_policy_can_be_selected_without_changing_dispatch_flow(make_controller):
    controller, navigation, clock = make_controller(
        ready_state=False,
        dispatch_policy=DispatchPolicy(allow_next_goal_after_arrival=False),
    )
    publish_ready(controller, clock.now_ns, phase='ARRIVED', ready=True)

    controller.receive_request(user_request())
    finish_inference(controller)

    assert navigation.sent == []
    assert controller._active is None
    assert controller.reported[-1][1].code == 'robot_not_ready'


def test_server_unavailable_blocks_only_dispatch(make_controller):
    controller, navigation, _ = make_controller()
    navigation.ready = False
    controller.receive_request(user_request())
    finish_inference(controller)
    assert len(controller._model.calls) == 1
    assert controller._active is None
    assert navigation.sent == []
    assert controller.reported[-1][1].code == 'navigation_unavailable'


def test_no_robot_state_still_interprets_and_logs_navigation(make_controller):
    controller, navigation, _ = make_controller(ready_state=False)
    navigation.ready = False
    controller.receive_request(user_request())
    finish_inference(controller)
    assert len(controller._model.calls) == 1
    assert controller._active is None
    assert navigation.sent == []
    assert controller.reported[-1][1].code == 'robot_state_unknown'


def test_replayed_or_future_readiness_cannot_refresh_source_age(make_controller):
    controller, navigation, clock = make_controller()
    clock.now_ns = 15_000_000_000
    publish_ready(controller, 10_000_000_000)
    publish_ready(controller, 16_000_000_000)
    controller.receive_request(user_request())
    finish_inference(controller)
    assert controller._active is None
    assert len(controller._model.calls) == 1
    assert navigation.sent == []
    assert controller.reported[-1][1].code == 'robot_state_unknown'


def test_robot_becoming_stale_during_model_work_blocks_dispatch(make_controller):
    controller, navigation, clock = make_controller()
    controller.receive_request(user_request())
    clock.now_ns += 3_000_000_000
    finish_inference(controller)
    assert navigation.sent == []
    assert controller._active is None


def test_busy_rejection_does_not_consume_dedup_id(make_controller):
    model = FakeModel('{"kind":"clarify","question":"บูธไหน"}')
    controller, _, _ = make_controller(model)
    controller.receive_request(user_request())
    controller.receive_request(user_request('retry-after-busy'))
    finish_inference(controller)
    controller.receive_request(user_request('retry-after-busy'))
    finish_inference(controller)
    assert len(model.calls) == 2


def test_unknown_send_blocks_without_retry_even_after_new_readiness(make_controller):
    controller, navigation, clock = make_controller()
    navigation.send_error = RuntimeError('acceptance unknown')
    controller.receive_request(user_request())
    finish_inference(controller)
    assert controller._active.phase is Phase.UNCERTAIN
    clock.now_ns += 1
    publish_ready(controller, clock.now_ns)
    controller.receive_request(user_request('another'))
    controller.poll()
    assert len(navigation.sent) == 1
    assert len(controller._model.calls) == 1


def test_watchdog_keeps_slot_then_late_rejection_requires_new_readiness(make_controller):
    controller, navigation, clock = make_controller()
    controller.receive_request(user_request())
    finish_inference(controller)
    clock.elapsed += 6.0
    controller.poll()
    assert controller._active.phase is Phase.UNCERTAIN
    assert controller._logger.messages[-1] == (
        'error', 'Goal acceptance watchdog expired; blocked, no automatic retry',
    )
    clock.now_ns += 1
    publish_ready(controller, clock.now_ns)
    controller.receive_request(user_request('another'))
    assert len(navigation.sent) == 1
    navigation.goal_future.set_result(None)
    controller.poll()
    assert controller._active is None
    controller.receive_request(user_request('another'))
    finish_inference(controller)
    assert len(controller._model.calls) == 2
    assert len(navigation.sent) == 1
    assert controller._active is None
    clock.now_ns += 1
    publish_ready(controller, clock.now_ns)
    navigation.goal_future = Future()
    controller.receive_request(user_request('another'))
    finish_inference(controller)
    assert len(controller._model.calls) == 3
    assert len(navigation.sent) == 2
    assert controller._active.phase is Phase.SENDING


def test_ros_clock_advancing_does_not_end_an_accepted_trip(make_controller):
    controller, navigation, clock = make_controller()
    controller.receive_request(user_request())
    finish_inference(controller)
    result_future = Future()
    navigation.goal_future.set_result(result_future)
    controller.poll()
    clock.now_ns = 30_000_000_000
    controller.poll()
    assert controller._active.phase is Phase.RUNNING
    assert len(navigation.sent) == 1
    result_future.set_result(SimpleNamespace(
        terminal=True, status=4, error_code=0,
    ))
    controller.poll()
    assert controller._active is None


def test_result_watchdog_can_observe_late_known_terminal_without_resend(make_controller):
    controller, navigation, clock = make_controller()
    controller.receive_request(user_request())
    finish_inference(controller)
    result_future = Future()
    navigation.goal_future.set_result(result_future)
    controller.poll()
    clock.elapsed += 61.0
    controller.poll()
    assert controller._active.phase is Phase.UNCERTAIN
    assert controller._logger.messages[-1] == (
        'error', 'Navigation result watchdog expired; blocked, no automatic retry',
    )
    result_future.set_result(SimpleNamespace(
        terminal=True, status=6, error_code=0,
    ))
    controller.poll()
    assert controller._active is None
    assert len(navigation.sent) == 1


@pytest.mark.parametrize('error_type', [TimeoutError, PermissionError, IndexError])
def test_model_exception_logs_class_without_provider_error_text(
    make_controller, monkeypatch, error_type,
):
    model = FakeModel()
    secret = 'api_key=private-provider-token'

    def fail(prompt):
        model.calls.append(prompt)
        raise error_type(secret)

    monkeypatch.setattr(model, 'complete', fail)
    controller, navigation, _ = make_controller(model)
    controller.receive_request(user_request())
    finish_inference(controller)
    assert controller._active is None
    assert navigation.sent == []
    assert len(model.calls) == 1
    assert controller._logger.messages[-1] == (
        'info',
        "Intent outcome: Failed(code='model_error', "
        f"exception_type='{error_type.__name__}', message='')",
    )
    assert secret not in repr(controller._logger.messages)


@pytest.mark.parametrize('stage,expected', [
    ('worker', 'Intent worker failed (IndexError)'),
    ('send', 'Goal send failed with unknown acceptance (IndexError)'),
    ('goal', 'Goal response failed with unknown outcome (IndexError)'),
    ('result', 'Action result failed with unknown outcome (IndexError)'),
])
def test_caught_exception_logs_class_without_transport_error_text(
    make_controller, monkeypatch, stage, expected,
):
    controller, navigation, _ = make_controller()
    secret = 'api_key=private-transport-token'
    error = IndexError(secret)
    if stage == 'worker':
        failed_future = Future()
        failed_future.set_exception(error)
        monkeypatch.setattr(controller._worker, 'submit', lambda *_: failed_future)
    elif stage == 'send':
        navigation.send_error = error
    controller.receive_request(user_request())
    if stage == 'worker':
        controller.poll()
    else:
        finish_inference(controller)
        if stage == 'goal':
            navigation.goal_future.set_exception(error)
            controller.poll()
        elif stage == 'result':
            result_future = Future()
            navigation.goal_future.set_result(result_future)
            controller.poll()
            result_future.set_exception(error)
            controller.poll()
    if stage == 'worker':
        assert controller._active is None
        assert navigation.sent == []
        assert controller._logger.messages[-1] == ('error', expected)
    else:
        assert controller._active.phase is Phase.UNCERTAIN
        assert len(navigation.sent) == 1
        assert controller._logger.messages[-1] == (
            'error', expected + '; blocked, no automatic retry',
        )
    assert secret not in repr(controller._logger.messages)


@pytest.mark.parametrize('stage,wait,expected', [
    ('goal', 6.0, 'Goal response failed with unknown outcome (PermissionError)'),
    ('result', 61.0, 'Action result failed with unknown outcome (PermissionError)'),
])
def test_late_transport_exception_after_watchdog_logs_once(
    make_controller, stage, wait, expected,
):
    controller, navigation, clock = make_controller()
    controller.receive_request(user_request())
    finish_inference(controller)
    failed_future = navigation.goal_future
    if stage == 'result':
        failed_future = Future()
        navigation.goal_future.set_result(failed_future)
        controller.poll()
    clock.elapsed += wait
    controller.poll()
    assert controller._active.phase is Phase.UNCERTAIN
    secret = 'api_key=late-transport-token'
    failed_future.set_exception(PermissionError(secret))
    controller.poll()
    assert controller._active.phase is Phase.UNCERTAIN
    assert controller._logger.messages[-1] == (
        'error', expected + '; blocked, no automatic retry',
    )
    errors = [message for level, message in controller._logger.messages if level == 'error']
    assert len(errors) == 2
    controller.poll()
    controller.poll()
    assert [
        message for level, message in controller._logger.messages if level == 'error'
    ] == errors
    assert len(navigation.sent) == 1
    assert secret not in repr(controller._logger.messages)


@pytest.mark.parametrize('candidate', [
    Request('', 's', 'คอม'),
    Request(' \t', 's', 'คอม'),
])
def test_invalid_request_id_blocks_only_dispatch(make_controller, candidate):
    controller, navigation, _ = make_controller()
    controller.receive_request(candidate)
    finish_inference(controller)
    assert len(controller._model.calls) == 1
    assert controller._active is None
    assert navigation.sent == []
    assert controller.reported[-1][1] == Failed('invalid_request_id')


@pytest.mark.parametrize('response,outcome', [
    ('{"kind":"clarify","question":"บูธไหน"}', 'Clarify'),
    ('{"kind":"unsupported","explanation":"นำทางได้เฉพาะบูธ"}', 'Unsupported'),
    ('not json', 'Failed'),
])
def test_non_navigation_works_without_robot_or_valid_request_id(
    make_controller, response, outcome,
):
    model = FakeModel(response)
    controller, navigation, _ = make_controller(model, ready_state=False)
    navigation.ready = False
    controller.receive_request(user_request(''))
    finish_inference(controller)
    assert len(model.calls) == 1
    assert controller._active is None
    assert navigation.sent == []
    assert controller._logger.messages[-1][1].startswith(f'Intent outcome: {outcome}(')


@pytest.mark.parametrize('text,outcome', [
    (' \t', 'Clarify'),
    ('x' * 4097, 'Failed'),
    (None, 'Failed'),
])
def test_interpreter_handles_invalid_text_without_model_work(
    make_controller, text, outcome,
):
    controller, navigation, _ = make_controller(ready_state=False)
    controller.receive_request(user_request('', text=text))
    finish_inference(controller)
    assert controller._model.calls == []
    assert controller._active is None
    assert navigation.sent == []
    assert controller._logger.messages[-1][1].startswith(f'Intent outcome: {outcome}(')


@pytest.mark.parametrize('request_id', ['x' * 129, ' request with spaces '])
def test_opaque_nonblank_command_ids_are_sent_unchanged(make_controller, request_id):
    controller, navigation, _ = make_controller()
    controller.receive_request(user_request(request_id))
    finish_inference(controller)
    assert len(controller._model.calls) == 1
    assert navigation.sent[0][0].request_id == request_id
    assert controller._logger.messages[-1][1].startswith('Intent outcome: Navigate(')


def test_empty_session_tracing_metadata_does_not_block_dispatch(make_controller):
    controller, navigation, _ = make_controller()
    request = Request('visitor-1', '', 'คอม')
    controller.receive_request(request)
    finish_inference(controller)
    assert controller._active.phase is Phase.SENDING
    assert len(navigation.sent) == 1
    assert navigation.sent[0][0] == request


def test_blocked_navigation_id_can_be_sent_after_robot_becomes_ready(make_controller):
    controller, navigation, clock = make_controller(ready_state=False)
    controller.receive_request(user_request())
    finish_inference(controller)
    assert navigation.sent == []
    publish_ready(controller, clock.now_ns)
    controller.receive_request(user_request())
    finish_inference(controller)
    assert len(controller._model.calls) == 2
    assert len(navigation.sent) == 1


def test_sent_id_is_interpreted_again_without_another_action(make_controller):
    controller, navigation, clock = make_controller()
    controller.receive_request(user_request())
    finish_inference(controller)
    navigation.goal_future.set_result(None)
    controller.poll()
    clock.now_ns += 1
    publish_ready(controller, clock.now_ns)
    controller.receive_request(user_request())
    finish_inference(controller)
    assert len(controller._model.calls) == 2
    assert len(navigation.sent) == 1
    assert controller._active is None
    assert controller.reported[-1][1] == Failed('duplicate_request_id')


def test_server_disappearing_during_inference_prevents_dispatch(make_controller):
    controller, navigation, _ = make_controller()
    controller.receive_request(user_request())
    navigation.ready = False
    finish_inference(controller)
    assert controller._active is None
    assert navigation.sent == []


def test_completed_goal_and_result_advance_one_stage_per_tick_before_watchdog(make_controller):
    controller, navigation, clock = make_controller()
    result_future = Future()
    result_future.set_result(SimpleNamespace(terminal=True, status=4, error_code=0))
    navigation.goal_future.set_result(result_future)
    controller.receive_request(user_request())
    finish_inference(controller)
    assert controller._active.phase is Phase.SENDING
    assert navigation.decoded == []
    clock.elapsed += 1000.0
    controller.poll()
    assert controller._active.phase is Phase.RUNNING
    assert navigation.decoded == ['goal']
    clock.elapsed += 1000.0
    controller.poll()
    assert controller._active is None
    assert navigation.decoded == ['goal', 'result']


def test_late_goal_acceptance_after_watchdog_still_observes_result(make_controller):
    controller, navigation, clock = make_controller()
    controller.receive_request(user_request())
    finish_inference(controller)
    clock.elapsed += 6.0
    controller.poll()
    assert controller._active.phase is Phase.UNCERTAIN
    result_future = Future()
    navigation.goal_future.set_result(result_future)
    controller.poll()
    assert controller._active.phase is Phase.RUNNING
    result_future.set_result(SimpleNamespace(terminal=True, status=4, error_code=7))
    controller.poll()
    assert controller._active is None
    assert len(navigation.sent) == 1
    assert ('info', 'Action terminal status=4 error_code=7') in controller._logger.messages


@pytest.mark.parametrize('failure', ['goal', 'result', 'nonterminal'])
def test_unknown_outcome_keeps_slot_without_automatic_retry(make_controller, failure):
    controller, navigation, clock = make_controller()
    controller.receive_request(user_request())
    finish_inference(controller)
    if failure == 'goal':
        navigation.goal_future.set_exception(RuntimeError('unknown acceptance'))
    else:
        result_future = Future()
        navigation.goal_future.set_result(result_future)
        controller.poll()
        if failure == 'result':
            result_future.set_exception(RuntimeError('unknown result'))
        else:
            result_future.set_result(SimpleNamespace(terminal=False, status=2, error_code=0))
    controller.poll()
    assert controller._active.phase is Phase.UNCERTAIN
    clock.now_ns += 1
    publish_ready(controller, clock.now_ns)
    controller.receive_request(user_request('do-not-retry'))
    controller.poll()
    assert len(controller._model.calls) == 1
    assert len(navigation.sent) == 1


def test_dedup_retains_the_last_256_sent_ids(make_controller):
    controller, navigation, clock = make_controller()
    for index in range(257):
        navigation.goal_future = Future()
        controller.receive_request(user_request(f'request-{index}'))
        finish_inference(controller)
        navigation.goal_future.set_result(None)
        controller.poll()
        clock.now_ns += 1
        publish_ready(controller, clock.now_ns)
    assert len(navigation.sent) == 257
    controller.receive_request(user_request('request-1'))
    finish_inference(controller)
    assert len(navigation.sent) == 257
    navigation.goal_future = Future()
    controller.receive_request(user_request('request-0'))
    finish_inference(controller)
    assert len(controller._model.calls) == 259
    assert len(navigation.sent) == 258


def test_close_drains_worker_before_model_close_and_rejects_more_work(make_controller):
    gate = Event()
    model = FakeModel(gate=gate)
    controller, _, _ = make_controller(model)
    controller.receive_request(user_request())
    assert model.started.wait(2)
    closer = Thread(target=controller.close)
    closer.start()
    try:
        closer.join(timeout=0.05)
        assert closer.is_alive()
        assert model.closed == 0
    finally:
        gate.set()
        closer.join(timeout=2)
    assert not closer.is_alive()
    assert model.closed == 1
    controller.close()
    controller.receive_request(user_request('after-close'))
    assert len(model.calls) == 1
    assert model.closed == 1



def test_small_future_clock_skew_is_accepted_but_large_skew_is_not(make_controller):
    c, nav, clock = make_controller(ready_state=False)
    publish_ready(c, clock.now_ns + 100_000_000)
    assert c._robot_ready()
    publish_ready(c, clock.now_ns + 1_000_000_000)
    assert c._navigation.stamp_ns == clock.now_ns + 100_000_000


def test_monotonic_receipt_age_blocks_frozen_clock_and_replay(make_controller):
    c, nav, clock = make_controller()
    clock.elapsed += 3
    publish_ready(c, clock.now_ns)
    assert not c._robot_ready()
    c.receive_request(user_request())
    finish_inference(c)
    assert nav.sent == []


def test_backward_clock_invalidates_old_ready_and_accepts_new_epoch(make_controller):
    c, nav, clock = make_controller()
    clock.now_ns -= 5_000_000_000
    assert not c._robot_ready()
    assert c._navigation is None
    publish_ready(c, clock.now_ns)
    assert c._robot_ready()


def test_stop_during_thinking_never_dispatches_to_robot(make_controller):
    model = FakeModel(gate=Event())
    c, nav, clock = make_controller(model)
    c.receive_request(user_request())
    assert c.request_cancel()[0]
    model.gate.set()
    finish_inference(c)
    assert nav.sent == []
    assert c._active is None


def test_stop_during_sending_requests_cancel_without_releasing_reservation(make_controller):
    c, nav, clock = make_controller()
    nav.request_cancel = lambda: None
    c.receive_request(user_request())
    finish_inference(c)
    c.receive_request(user_request('stop-1', text='หยุด'))
    assert c._active.cancel_requested
    assert c._active is not None
    assert len(nav.sent) == 1


def test_recovery_requires_matching_terminal_outcome_not_ready_alone(make_controller):
    c, nav, clock = make_controller()
    c.receive_request(user_request())
    finish_inference(c)
    clock.elapsed += 6
    c.poll()
    assert c._active.phase is Phase.UNCERTAIN
    publish_ready(c, clock.now_ns + 1)
    assert c._active is not None
    lookup = Future()
    nav.lookup_outcome = lambda: lookup
    nav.decode_outcome = lambda future, request_id: future.result()
    assert not c.recover()[0]
    lookup.set_result(None)
    c.poll()
    assert c._active is not None
    lookup = Future()
    assert not c.recover()[0]
    lookup.set_result(SimpleNamespace(terminal=True, status=6, error_code=20))
    c.poll()
    assert c._active is None
    assert not c._robot_ready()  # must receive another advancing heartbeat
    clock.now_ns += 2
    publish_ready(c, clock.now_ns)
    assert c._robot_ready()


def test_recovery_query_timeout_does_not_release_or_retry_goal(make_controller):
    c, nav, clock = make_controller()
    c.receive_request(user_request())
    finish_inference(c)
    clock.elapsed += 6
    c.poll()
    nav.lookup_outcome = lambda: Future()
    assert not c.recover()[0]
    clock.elapsed += 6
    c.poll()
    assert c._active.recovery.future is None
    assert c._active.phase is Phase.UNCERTAIN
    assert len(nav.sent) == 1


def test_temporary_600ms_option_dispatches_fresh_550ms_ahead_state(make_controller):
    c, nav, clock = make_controller(ready_state=False, clock_skew_ns=600_000_000)
    publish_ready(c, clock.now_ns + 550_000_000)
    assert c._robot_ready()
    c.receive_request(user_request())
    finish_inference(c)
    assert len(nav.sent) == 1


def test_600ms_boundary_and_beyond_are_distinct(make_controller):
    c, _, clock = make_controller(ready_state=False, clock_skew_ns=600_000_000)
    publish_ready(c, clock.now_ns + 600_000_001)
    assert c._navigation is None
    publish_ready(c, clock.now_ns + 600_000_000)
    assert c._robot_ready()


def test_600ms_option_does_not_accept_old_data_or_refresh_replay(make_controller):
    c, _, clock = make_controller(ready_state=False, clock_skew_ns=600_000_000)
    publish_ready(c, clock.now_ns-2_000_000_001)
    assert c._navigation is None
    publish_ready(c, clock.now_ns + 550_000_000)
    clock.elapsed += 3
    publish_ready(c, clock.now_ns + 550_000_000)
    assert not c._robot_ready()


def test_600ms_option_preserves_150ms_backward_jump_detection(make_controller):
    c, _, clock = make_controller(clock_skew_ns=600_000_000)
    clock.now_ns -= 200_000_000
    assert not c._robot_ready()
    assert c._navigation is None


@pytest.mark.parametrize('value', [-1, 600_000_001, True, 0.6])
def test_invalid_clock_skew_constructor_fails_before_worker(make_controller, value):
    with pytest.raises(ValueError, match='clock_skew_ns'):
        make_controller(clock_skew_ns=value)


def test_uncertain_action_automatically_queries_terminal_outcome_without_resend(make_controller):
    c, nav, clock = make_controller()
    c.receive_request(user_request())
    finish_inference(c)
    lookup = Future()
    queries = []
    nav.lookup_outcome = lambda: queries.append('query') or lookup
    nav.decode_outcome = lambda future, request_id: future.result()
    clock.elapsed += 6
    c.poll()
    assert not queries
    clock.elapsed += 2
    c.poll()
    assert queries == ['query']
    lookup.set_result(SimpleNamespace(terminal=True, status=4, error_code=0))
    c.poll()
    assert c._active is None
    assert len(nav.sent) == 1
    assert not c._robot_ready()
    clock.now_ns += 1
    publish_ready(c, clock.now_ns)
    assert c._robot_ready()


@pytest.mark.parametrize('response', [None, SimpleNamespace(terminal=False)])
def test_automatic_outcome_query_keeps_uncertain_without_terminal_evidence(make_controller, response):
    c, nav, clock = make_controller()
    c.receive_request(user_request())
    finish_inference(c)
    queries = []
    def query():
        future = Future()
        future.set_result(response)
        queries.append(future)
        return future
    nav.lookup_outcome = query
    nav.decode_outcome = lambda future, request_id: future.result()
    clock.elapsed += 6
    c.poll()
    for _ in range(50):
        clock.elapsed += 31
        c.poll()
        c.poll()
    assert len(queries) == 6
    assert c._active.phase is Phase.UNCERTAIN
    assert len(nav.sent) == 1
    # Manual recovery remains available after the automatic budget is exhausted.
    c.recover()
    assert len(queries) == 7


def test_automatic_query_times_out_and_discards_only_its_readonly_future(make_controller):
    c, nav, clock = make_controller()
    c.receive_request(user_request())
    finish_inference(c)
    lookups, discarded = [], []
    def query():
        future = Future()
        lookups.append(future)
        return future
    nav.lookup_outcome = query
    nav.discard_outcome = lambda future: discarded.append(future) or future.cancel()
    clock.elapsed += 6
    c.poll()
    clock.elapsed += 2
    c.poll()
    clock.elapsed += 6
    c.poll()
    assert discarded == lookups
    assert lookups[0].cancelled()
    assert not nav.goal_future.cancelled()
    assert c._active.phase is Phase.UNCERTAIN
    assert len(nav.sent) == 1


def test_unavailable_outcome_service_has_bounded_attempts(make_controller):
    c, nav, clock = make_controller()
    calls = []
    def unavailable():
        calls.append('query')
        raise RuntimeError('not discovered')
    nav.lookup_outcome = unavailable
    c.receive_request(user_request())
    finish_inference(c)
    clock.elapsed += 6
    c.poll()
    for _ in range(50):
        clock.elapsed += 31
        c.poll()
    assert len(calls) == 6
    assert c._active.phase is Phase.UNCERTAIN
    assert len(nav.sent) == 1


def test_late_action_response_discards_pending_outcome_query_without_canceling_goal(make_controller):
    c, nav, clock = make_controller()
    c.receive_request(user_request())
    finish_inference(c)
    lookup = Future()
    nav.lookup_outcome = lambda: lookup
    clock.elapsed += 6
    c.poll()
    clock.elapsed += 2
    c.poll()
    nav.goal_future.set_result(None)  # late rejection is itself terminal evidence
    c.poll()
    assert c._active is None
    assert lookup.cancelled()
    assert not nav.goal_future.cancelled()
    assert len(nav.sent) == 1


def test_automatic_recovery_waits_between_queries_and_shutdown_discards_only_read_query(make_controller):
    c, nav, clock = make_controller()
    c.receive_request(user_request())
    finish_inference(c)
    lookups = []
    def query():
        future = Future()
        lookups.append(future)
        return future
    nav.lookup_outcome = query
    nav.decode_outcome = lambda future, request_id: future.result()
    clock.elapsed += 6
    c.poll()
    clock.elapsed += 2
    c.poll()
    lookups[0].set_result(None)
    c.poll()
    for _ in range(20):
        c.poll()
    assert len(lookups) == 1
    clock.elapsed += 9
    c.poll()
    assert len(lookups) == 1
    clock.elapsed += 1
    c.poll()
    assert len(lookups) == 2
    c.close()
    assert lookups[1].cancelled()
    assert not nav.goal_future.cancelled()
    assert len(nav.sent) == 1


def test_recovery_cleanup_failure_does_not_crash_terminal_release(make_controller):
    c, nav, clock = make_controller()
    c.receive_request(user_request())
    finish_inference(c)
    lookup = Future()
    nav.lookup_outcome = lambda: lookup
    def fail_discard(future):
        raise RuntimeError('transport unavailable')
    nav.discard_outcome = fail_discard
    clock.elapsed += 6
    c.poll()
    clock.elapsed += 2
    c.poll()
    nav.goal_future.set_result(None)
    c.poll()
    assert c._active is None
    assert lookup.cancelled()
    assert len(nav.sent) == 1
