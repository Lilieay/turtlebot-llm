"""Drive the real node methods with an offline boundary double, never live sockets."""

import ast
from pathlib import Path
from types import SimpleNamespace
from threading import Event

import pytest

from agent_pkg.catalog import settings
from agent_pkg.catalog.subtitles import (
    DIALOGUE_FALLBACK_MESSAGES, FRIENDLY_DIALOGUE_FALLBACK, REQUEST_FAILURE_MESSAGES,
)
from agent_pkg.intent_logic.policy import NANOSECONDS, timestamp_ns
from agent_pkg.subtitle_logic.composer import SubtitleComposer
from agent_pkg.subtitle_logic.dialogue import MAX_INPUT_LENGTH, RequestContexts, WordingJob
from agent_pkg.subtitle_logic.models import Caption, NavigationSnapshot, RequestNotice, SceneSnapshot
from agent_pkg.subtitle_logic.worker import WordingWorker
import math
import re


class Message(SimpleNamespace):
    NAVIGATE, CLARIFY, UNSUPPORTED, FAILED = 1, 2, 3, 4

    def __init__(self, **kwargs):
        super().__init__(stamp=SimpleNamespace(sec=0, nanosec=0),
                         ttl=SimpleNamespace(sec=0, nanosec=0))
        self.__dict__.update(kwargs)


class BoundaryNode:
    def __init__(self, *args, **kwargs):
        self.now = 500_000_000
        self.captions = []
        self.subscriptions = []
        self.parameters = {}

    def create_publisher(self, message, topic, depth):
        assert topic == settings.SUBTITLE_TOPIC
        return SimpleNamespace(publish=self.captions.append)

    def create_subscription(self, message, topic, callback, depth):
        self.subscriptions.append((topic, depth))

    def create_timer(self, interval, callback):
        return callback

    def declare_parameter(self, name, default):
        self.parameters[name] = SimpleNamespace(value=default)
        return self.parameters[name]

    def get_parameter(self, name):
        return self.parameters[name]

    def add_on_set_parameters_callback(self, callback):
        self.parameter_callback = callback

    def get_clock(self):
        return SimpleNamespace(now=lambda: SimpleNamespace(nanoseconds=self.now))

    def get_logger(self):
        return SimpleNamespace(info=lambda _: None, warning=lambda _: None)

    def destroy_node(self):
        return True


@pytest.fixture
def bridge():
    # Compile the actual class unchanged while substituting only its WebSocket boundary.
    path = Path(__file__).parents[1] / 'agent_pkg/subtitle_node.py'
    tree = ast.parse(path.read_text())
    cls = next(item for item in tree.body if isinstance(item, ast.ClassDef))
    namespace = dict(globals())
    namespace.update(vars(settings))
    namespace.update(SetParametersResult=SimpleNamespace, WsNode=BoundaryNode, IntentResult=Message, NavigationState=Message,
                     SceneObservation=Message, Subtitle=Message, UserRequest=Message)
    exec(compile(ast.Module(body=[cls], type_ignores=[]), str(path), 'exec'), namespace)
    release, started = Event(), Event()

    class Model:
        def __init__(self):
            self.jobs = []
            self.closed = False

        def complete(self, job):
            self.jobs.append(job)
            started.set()
            assert release.wait(2)
            return 'ไปจุด B กันครับ'

        def close(self):
            self.closed = True

    model = Model()
    node = namespace['SubtitleNode'](subtitle_model=model)
    try:
        yield node, model, release, started
    finally:
        release.set()
        node.destroy_node()
        assert model.closed


def intent(node, status, **kwargs):
    return Message(stamp=SimpleNamespace(sec=0, nanosec=node.now), status=status,
                   request_id='r', session_id='s', destination_id=kwargs.pop('destination', 'B'),
                   error_code=kwargs.pop('error', ''), message=kwargs.pop('text', ''), **kwargs)


def navigation(node, phase):
    return Message(stamp=SimpleNamespace(sec=0, nanosec=node.now), phase=phase,
                   destination_id='B', request_id='r', error_code=0)


@pytest.mark.parametrize('status,raw', [
    (Message.CLARIFY, 'คำถามภาษาไทย'),
    (Message.UNSUPPORTED, 'คำอธิบายภาษาไทย'),
    (Message.UNSUPPORTED, 'คำถามนี้ไม่เกี่ยวกับการนำทาง'),
    (Message.CLARIFY, 'ถึงจุด C แล้วครับ'),
])
@pytest.mark.parametrize('mode', ['standard', 'friendly'])
def test_intent_diagnostic_text_never_becomes_dialogue_fallback(bridge, status, raw, mode):
    node, _, _, started = bridge
    node.parameters['subtitle_mode'].value = mode
    node._on_user_request(Message(session_id='s', request_id='r', text='ไม่รู้ นายหิวมั้ย'))
    node._on_intent_result(intent(node, status, text=raw))
    assert started.wait(1)
    if mode == 'friendly':
        assert not node.captions
        event = node.composer.wording_event(now_ns=node.now)
        node._worker.take = lambda: (event, None)
        node._on_timer()
    assert len(node.captions) == 1
    assert node.captions[0].text != raw
    assert len(node.captions[0].text) <= 80
    assert node.captions[0].request_id == 'r'
    assert not any(word in node.captions[0].text for word in ('คำถามภาษาไทย', 'คำอธิบายภาษาไทย', 'ถึงจุด'))


def test_friendly_failed_wording_does_not_refuse_ordinary_small_talk(bridge):
    node, _, _, started = bridge
    node.parameters['subtitle_mode'].value = 'friendly'
    node._on_user_request(Message(session_id='s', request_id='r', text='นายชื่อไร'))
    node._on_intent_result(intent(node, Message.UNSUPPORTED, text='คำถามนี้ไม่เกี่ยวกับการนำทาง'))
    assert started.wait(1)
    event = node.composer.wording_event(now_ns=node.now)
    node._worker.take = lambda: (event, None)
    node._on_timer()
    assert 'ไม่เกี่ยวกับการนำทาง' not in node.captions[-1].text
    assert 'ทำแบบนั้นไม่ได้' not in node.captions[-1].text


@pytest.mark.parametrize('reply,expected', [
    ('คำอธิบายภาษาไทย', FRIENDLY_DIALOGUE_FALLBACK),
    ('คำถามนี้ไม่เกี่ยวกับการนำทาง', FRIENDLY_DIALOGUE_FALLBACK),
    ('', FRIENDLY_DIALOGUE_FALLBACK),
    (None, FRIENDLY_DIALOGUE_FALLBACK),
    ('ผมชื่อ TurtleBot3 รุ่น Burger ครับ', 'ผมชื่อ TurtleBot3 รุ่น Burger ครับ'),
    ('ผมยังเต้นไม่ได้ครับ', 'ผมยังเต้นไม่ได้ครับ'),
])
def test_real_wording_worker_falls_back_safely_or_keeps_valid_friendly_answer(bridge, reply, expected):
    import time
    node, model, _, _ = bridge

    def complete(job):
        if reply is None:
            raise TimeoutError('offline provider failure')
        return reply

    model.complete = complete
    node.parameters['subtitle_mode'].value = 'friendly'
    node._on_user_request(Message(session_id='s', request_id='r', text='นายชื่อไร'))
    node._on_intent_result(intent(node, Message.UNSUPPORTED, text='คำอธิบายภาษาไทย'))
    deadline = time.monotonic() + 1
    while not node.captions and time.monotonic() < deadline:
        node._on_timer()
        time.sleep(0.001)
    assert [caption.text for caption in node.captions] == [expected]
    assert node.captions[0].request_id == 'r'


def test_robot_transition_ahead_by_observed_vm_skew_is_published(bridge):
    node, _, _, _ = bridge
    message = navigation(node, 'NAVIGATING')
    message.stamp.nanosec += 342_000_000
    node._on_navigation(message)
    assert node.captions[-1].text == 'กำลังพาไปจุด B (โซนการแพทย์)ครับ'
    assert timestamp_ns(node.captions[-1].stamp) == node.now
    assert timestamp_ns(node.captions[-1].ttl) <= 2 * NANOSECONDS


def test_no_motion_from_intent_and_exact_subscription(bridge):
    node, model, _, _ = bridge
    assert (settings.USER_REQUEST_TOPIC, 10) in node.subscriptions
    node._on_intent_result(intent(node, Message.NAVIGATE))
    node._on_timer()
    assert not node.captions and not model.jobs
    node._on_user_request(Message(session_id='s', request_id='r', text='x'*5000))
    assert len(node._contexts.entries[('s', 'r')]['text']) == MAX_INPUT_LENGTH


@pytest.mark.parametrize('status', [Message.CLARIFY, Message.UNSUPPORTED])
@pytest.mark.parametrize('text', ['', 'ข้อความเดิม'])
def test_dialogue_fallback_immediate_without_user(bridge, status, text):
    node, model, _, started = bridge
    message = intent(node, status, text=text)
    node._on_intent_result(message)
    status_name = 'CLARIFY' if status == Message.CLARIFY else 'UNSUPPORTED'
    assert node.captions[-1].text == DIALOGUE_FALLBACK_MESSAGES[status_name]
    assert started.wait(1)
    for _ in range(100):
        node._on_intent_result(message)
        node._on_timer()
    assert len(model.jobs) == 1 and len(node.captions) == 1


def test_blocked_model_does_not_block_callbacks_and_old_result_discarded(bridge):
    node, model, release, started = bridge
    node._on_intent_result(intent(node, Message.NAVIGATE))
    node._on_navigation(navigation(node, 'NAVIGATING'))
    assert node.captions[-1].text == 'กำลังพาไปจุด B (โซนการแพทย์)ครับ'
    assert started.wait(1)
    node.now += 10
    node._on_navigation(navigation(node, 'ARRIVED'))
    assert node.captions[-1].text == 'ถึงจุด B (โซนการแพทย์)แล้วครับ'
    for _ in range(100):
        node._on_timer()
    release.set()
    node._worker.close()
    node._on_timer()
    assert all(caption.text != 'ไปจุด B กันครับ' for caption in node.captions)


def test_failed_whitelist_never_calls_model(bridge):
    node, model, _, _ = bridge
    node._on_intent_result(intent(node, Message.FAILED, error='robot_busy', text='untrusted'))
    assert node.captions[-1].text == REQUEST_FAILURE_MESSAGES['robot_busy']
    node._on_timer()
    assert not model.jobs


def test_node_applies_valid_completion_once_with_original_expiry(bridge):
    import time
    node, model, release, started = bridge
    node._on_intent_result(intent(node, Message.NAVIGATE))
    node._on_navigation(navigation(node, 'NAVIGATING'))
    fallback = node.captions[-1]
    assert started.wait(1)
    release.set()
    deadline = time.monotonic() + 1
    while node._worker._result is None and time.monotonic() < deadline:
        time.sleep(0.001)
    assert node._worker._result is not None
    node.now += 500_000_000
    node._on_timer()
    replacement = node.captions[-1]
    assert replacement.text == 'ไปจุด B กันครับ'
    assert timestamp_ns(replacement.stamp) + timestamp_ns(replacement.ttl) == (
        timestamp_ns(fallback.stamp) + timestamp_ns(fallback.ttl))
    for _ in range(100):
        node._on_timer()
    assert len(node.captions) == 2 and len(model.jobs) == 1


def test_new_request_invalidates_visible_navigation_without_resubmission(bridge):
    node, model, _, started = bridge
    node._on_intent_result(intent(node, Message.NAVIGATE))
    node._on_navigation(navigation(node, 'NAVIGATING'))
    assert started.wait(1)
    old = model.jobs[0].event
    node._on_user_request(Message(session_id='s', request_id='next', text='ไป C'))
    assert node.composer.apply_wording(old, 'ไปจุด B กันครับ', now_ns=node.now) is None
    for _ in range(100):
        node._on_timer()
    assert node._worker._pending is None


@pytest.mark.parametrize('text,destination,expected', [
    ('กลับจุดเริ่มต้น', 'D', 'กลับถึงจุด D (ศูนย์บัญชาการ) จุดเริ่มต้นแล้วครับ'),
    ('กลับ start', 'D', 'กลับถึงจุด D (ศูนย์บัญชาการ) จุดเริ่มต้นแล้วครับ'),
    ('ไม่กลับจุดเริ่มต้น ไปจุด A', 'A', 'ถึงจุด A (โซนกู้ภัย)แล้วครับ'),
])
def test_return_start_is_based_on_exact_context_and_explicit_text(bridge, text, destination, expected):
    node, _, _, _ = bridge
    node._on_user_request(Message(session_id='s', request_id='r', text=text))
    node._on_intent_result(intent(node, Message.NAVIGATE, destination=destination))
    message = navigation(node, 'ARRIVED')
    message.destination_id = destination
    node._on_navigation(message)
    assert node.captions[-1].text == expected


def test_stale_and_invalid_intent_sources_do_not_create_dialogue(bridge):
    node, model, _, _ = bridge
    for stamp in [SimpleNamespace(sec=-1, nanosec=0),
                  SimpleNamespace(sec=0, nanosec=1_000_000_000),
                  SimpleNamespace(sec=1, nanosec=0)]:
        message = intent(node, Message.CLARIFY)
        message.stamp = stamp
        node._on_intent_result(message)
    node.now = 10_000_000_000
    message = intent(node, Message.CLARIFY)
    message.stamp = SimpleNamespace(sec=1, nanosec=0)
    node._on_intent_result(message)
    assert not node.captions and not model.jobs and not node._contexts.entries


def test_friendly_compliment_uses_context_and_switch(bridge):
    node, model, release, started = bridge
    node.parameters['subtitle_mode'].value = 'friendly'
    node._on_user_request(Message(session_id='s', request_id='r', text='ชอบนะ'))
    node._on_intent_result(intent(node, Message.UNSUPPORTED, text='ไม่รองรับ'))
    assert not node.captions  # Friendly dialogue waits for provider.
    assert started.wait(1)
    assert model.jobs[0].user_text == 'ชอบนะ'
    assert model.jobs[0].mode == 'friendly'
    node.parameters['subtitle_mode'].value = 'standard'
    node._on_timer()
    assert node._subtitle_mode == 'standard'
    assert not node.parameter_callback([SimpleNamespace(name='subtitle_mode', value='bad')]).successful


@pytest.mark.parametrize('reply', ['ขอบคุณครับ จะให้ผมไปจุดไหนดีครับ', '', FRIENDLY_DIALOGUE_FALLBACK])
def test_friendly_waits_then_emits_generated_or_failure_fallback(bridge, reply):
    node, model, release, started = bridge
    node.parameters['subtitle_mode'].value = 'friendly'
    node._on_user_request(Message(session_id='s', request_id='r', text='ชอบนะ'))
    node._on_intent_result(intent(node, Message.UNSUPPORTED, text='fallback'))
    assert started.wait(1)
    assert not node.captions
    event = model.jobs[0].event
    node._worker.take = lambda: (event, reply or None)
    node.now += 100_000_000
    node._on_timer()
    assert [c.text for c in node.captions] == [reply or FRIENDLY_DIALOGUE_FALLBACK]
    assert node.captions[0].ttl.nanosec or node.captions[0].ttl.sec


def test_friendly_navigation_fallback_preempts_waiting_chat_without_waiting_for_model(bridge):
    node, model, release, started = bridge
    node.parameters['subtitle_mode'].value = 'friendly'
    node._on_user_request(Message(session_id='s', request_id='chat', text='สวัสดี'))
    chat = intent(node, Message.UNSUPPORTED, text='old chat')
    chat.request_id = 'chat'
    node._on_intent_result(chat)
    assert started.wait(1)
    old_event = model.jobs[0].event
    assert not node.captions
    node.now += 100_000_000
    node._on_user_request(Message(session_id='s', request_id='r', text='ไปจุด B'))
    node._on_intent_result(intent(node, Message.NAVIGATE))
    node._on_navigation(navigation(node, 'NAVIGATING'))
    assert node.captions[-1].text == 'กำลังพาไปจุด B (โซนการแพทย์)ครับ'
    assert node.captions[-1].request_id == 'r'
    node._worker.take = lambda: (old_event, 'old generated')
    node._on_timer()
    assert node.captions[-1].text == 'กำลังพาไปจุด B (โซนการแพทย์)ครับ'


def test_friendly_navigation_keeps_catalog_caption_without_model_replacement(bridge):
    node, model, _, started = bridge
    node.parameters['subtitle_mode'].value = 'friendly'
    node._on_intent_result(intent(node, Message.NAVIGATE))
    node._on_navigation(navigation(node, 'NAVIGATING'))
    assert node.captions[-1].text == 'กำลังพาไปจุด B (โซนการแพทย์)ครับ'
    node.now += 100_000_000
    node._on_navigation(navigation(node, 'ARRIVED'))
    assert node.captions[-1].text == 'ถึงจุด B (โซนการแพทย์)แล้วครับ'
    for _ in range(10):
        node._on_timer()
    assert len(node.captions) == 2
    assert not started.is_set()
    assert not model.jobs
