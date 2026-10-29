"""Exercise generated ROS messages through the real subtitle bridge."""

from copy import deepcopy
import time

import pytest

rclpy = pytest.importorskip('rclpy')
Context = pytest.importorskip('rclpy.context').Context
SingleThreadedExecutor = pytest.importorskip('rclpy.executors').SingleThreadedExecutor
Node = pytest.importorskip('rclpy.node').Node
Parameter = pytest.importorskip('rclpy.parameter').Parameter
InvalidParameterTypeException = pytest.importorskip(
    'rclpy.exceptions',
).InvalidParameterTypeException
_messages = pytest.importorskip('ai_interfaces.msg')
NavigationState = _messages.NavigationState
SceneObservation = _messages.SceneObservation
Subtitle = _messages.Subtitle
IntentResult = _messages.IntentResult

from agent_pkg.catalog.settings import INTENT_RESULT_TOPIC  # noqa: E402
from agent_pkg.catalog.subtitles import REQUEST_FAILURE_MESSAGES  # noqa: E402
from agent_pkg.intent_logic.policy import NANOSECONDS, timestamp_ns  # noqa: E402, I100
from agent_pkg.subtitle_node import SubtitleNode  # noqa: E402
from agent_pkg.testing.subtitle_input_node import SubtitleInputNode  # noqa: E402


def spin_until(executor, predicate, timeout=5.0):
    """Drive the same context until an observable event arrives."""
    deadline = time.monotonic() + timeout
    while not predicate() and time.monotonic() < deadline:
        executor.spin_once(timeout_sec=0.02)
    assert predicate(), 'ROS event did not complete before the test deadline'


def spin_for(executor, duration):
    """Allow timers and subscriptions to run for a bounded interval."""
    deadline = time.monotonic() + duration
    while time.monotonic() < deadline:
        executor.spin_once(timeout_sec=0.01)


@pytest.fixture
def ros_subtitles():
    """Connect the bridge, sample input, and observer in one real ROS context."""
    context = Context()
    rclpy.init(context=context)
    executor = SingleThreadedExecutor(context=context)
    class OfflineModel:
        def complete(self, job):
            return ''

        def close(self):
            pass

    bridge = SubtitleNode(subtitle_model=OfflineModel(), context=context, parameter_overrides=[
        Parameter('subtitle_navigation_freshness_sec', value=0.3),
        Parameter('subtitle_scene_freshness_sec', value=5.0),
        Parameter('subtitle_max_ttl_sec', value=1.0),
    ])
    sender = SubtitleInputNode(context=context)
    observer = Node('subtitle_test_observer', context=context)
    captions = []
    states = []
    scenes = []
    observer.create_subscription(
        IntentResult, INTENT_RESULT_TOPIC, lambda _: None, 10,
    )
    observer.create_subscription(Subtitle, '/vr/subtitle', captions.append, 10)
    observer.create_subscription(NavigationState, '/robot/navigation_state', states.append, 10)
    observer.create_subscription(SceneObservation, '/vlm/scene', scenes.append, 10)
    nodes = (bridge, sender, observer)
    for node in nodes:
        executor.add_node(node)
    try:
        spin_until(executor, lambda: (
            sender._navigation_publisher.get_subscription_count() >= 2
            and sender._scene_publisher.get_subscription_count() >= 2
            and bridge._publisher.get_subscription_count() >= 1
        ))
        assert sender.publish_navigation('HOME')
        spin_until(executor, lambda: len(captions) == 1)
        assert captions[0].text == 'พร้อมนำทางครับ'
        spin_until(executor, lambda: len(states) == 1)
        captions.clear()
        states.clear()
        yield executor, bridge, sender, captions, states, scenes
    finally:
        for node in nodes:
            executor.remove_node(node)
            node.destroy_node()
        executor.shutdown()
        context.shutdown()


def test_actual_messages_select_one_caption_and_clear(ros_subtitles):
    executor, bridge, sender, captions, states, scenes = ros_subtitles
    assert sender.publish_scene('ภาพเก่า', old=True)
    spin_until(executor, lambda: len(scenes) == 1)
    spin_for(executor, 0.1)
    assert timestamp_ns(scenes[0].generated_at) - timestamp_ns(
        scenes[0].header.stamp,
    ) == 30 * NANOSECONDS
    assert not captions

    assert sender.publish_scene('เห็นคนอยู่ด้านหน้า')
    spin_until(executor, lambda: len(captions) == 1)
    assert captions[-1].text == 'เห็นคนอยู่ด้านหน้า'
    assert captions[-1].request_id == ''
    assert captions[-1].observation_id == scenes[-1].observation_id
    assert 0 < timestamp_ns(captions[-1].ttl) <= 1_000_000_000

    assert sender.publish_navigation('NAVIGATING', 'A')
    spin_until(executor, lambda: len(captions) == 2 and len(states) == 1)
    navigation = captions[-1]
    assert navigation.text == 'กำลังพาไปจุด A (โซนกู้ภัย)ครับ'
    assert navigation.request_id == states[-1].request_id
    assert navigation.observation_id == ''
    expiry_ns = timestamp_ns(navigation.stamp) + timestamp_ns(navigation.ttl)
    assert expiry_ns <= timestamp_ns(states[-1].stamp) + 300_000_000
    assert expiry_ns <= timestamp_ns(scenes[-1].header.stamp) + 1_800_000_000

    heartbeat = deepcopy(states[-1])
    heartbeat.stamp = sender.get_clock().now().to_msg()
    sender._navigation_publisher.publish(heartbeat)
    spin_until(executor, lambda: len(states) == 2)
    spin_for(executor, 0.05)
    assert len(captions) == 2
    assert heartbeat.request_id == states[-1].request_id

    assert len(captions) == 2
    spin_for(executor, 0.2)
    assert sender.publish_navigation('NAVIGATING', 'A')
    assert sender.publish_scene('เห็นคนอยู่ด้านหน้า')
    spin_until(executor, lambda: len(states) == 3 and len(scenes) == 3)
    spin_for(executor, 0.1)
    assert len(captions) == 3
    assert states[0].request_id == states[1].request_id
    assert states[1].request_id != states[2].request_id
    assert timestamp_ns(states[1].stamp) > timestamp_ns(states[0].stamp)
    assert timestamp_ns(states[2].stamp) > timestamp_ns(states[1].stamp)
    assert scenes[1].observation_id != scenes[2].observation_id
    spin_for(executor, 0.4)
    assert captions[-1].text == ''
    assert len(captions) == 4
    assert sender.publish_scene('พบโต๊ะ')
    spin_until(executor, lambda: len(scenes) == 4)
    spin_until(executor, lambda: len(captions) == 5)
    assert captions[-1].text == 'พบโต๊ะ'
    assert captions[-1].request_id == ''
    assert captions[-1].observation_id == scenes[-1].observation_id
    spin_until(executor, lambda: len(captions) == 6)
    assert captions[-1].text == ''
    assert timestamp_ns(captions[-1].ttl) == 0
    assert captions[-1].request_id == captions[-1].observation_id == ''
    spin_for(executor, 0.15)
    assert len(captions) == 6


def test_robot_clock_skew_navigation_and_arrival_reach_ros_subscriber(ros_subtitles):
    executor, bridge, sender, captions, _, _ = ros_subtitles
    for phase, expected in [('NAVIGATING', 'กำลังพาไปจุด B (โซนการแพทย์)ครับ'),
                            ('ARRIVED', 'ถึงจุด B (โซนการแพทย์)แล้วครับ')]:
        message = NavigationState()
        source = sender.get_clock().now().nanoseconds + 342_000_000
        message.stamp.sec, message.stamp.nanosec = divmod(source, NANOSECONDS)
        message.phase, message.destination_id, message.request_id = phase, 'B', 'skew-trip'
        before = len(captions)
        sender._navigation_publisher.publish(message)
        spin_until(executor, lambda: len(captions) > before)
        assert captions[-1].text == expected
        assert 0 < timestamp_ns(captions[-1].ttl) <= 300_000_000
        assert timestamp_ns(captions[-1].stamp) < source


def test_invalid_source_timestamps_do_not_override_real_navigation(ros_subtitles):
    executor, bridge, sender, captions, states, scenes = ros_subtitles
    baseline = len(captions)
    assert sender.publish_navigation('READY')
    spin_until(executor, lambda: len(states) == 1)
    ready_state = states[-1]
    for sec, nanosec in (
        (ready_state.stamp.sec, 1_000_000_000),
        (-1, 0),
        (ready_state.stamp.sec + 100, 0),
        (ready_state.stamp.sec, ready_state.stamp.nanosec),
    ):
        message = NavigationState()
        message.stamp.sec = sec
        message.stamp.nanosec = nanosec
        message.phase = 'FAILED'
        sender._navigation_publisher.publish(message)
    scene = SceneObservation()
    scene.header.stamp.nanosec = 1_000_000_000
    scene.generated_at = sender.get_clock().now().to_msg()
    scene.description = 'ภาพผิด'
    sender._scene_publisher.publish(scene)
    spin_until(executor, lambda: len(states) == 5 and len(scenes) == 1)
    spin_for(executor, 0.1)
    assert captions[baseline].text == 'พร้อมนำทางครับ'
    assert all(caption.text != 'การนำทางขัดข้องครับ' for caption in captions)


def test_failed_intent_result_publishes_fixed_notice_with_rejected_request_id(ros_subtitles):
    executor, bridge, sender, captions, states, scenes = ros_subtitles
    notice_publisher = sender.create_publisher(
        IntentResult, INTENT_RESULT_TOPIC, 10,
    )
    notice = IntentResult()
    notice.stamp = sender.get_clock().now().to_msg()
    notice.request_id = 'rejected-request'
    notice.status = IntentResult.FAILED
    notice.error_code = 'robot_busy'
    notice.message = 'untrusted provider text'
    notice_publisher.publish(notice)
    spin_until(executor, lambda: len(captions) == 1)
    assert captions[0].text == REQUEST_FAILURE_MESSAGES['robot_busy']
    assert captions[0].request_id == 'rejected-request'
    assert captions[0].observation_id == ''


def test_interactive_commands_publish_once_and_validate_inputs(ros_subtitles):
    executor, bridge, sender, captions, states, scenes = ros_subtitles
    assert sender.handle_line('')
    assert sender.handle_line('  ')
    assert sender.handle_line('/help')
    assert sender.handle_line('/nav')
    assert sender.handle_line('/nav UNKNOWN_PHASE')
    assert sender.handle_line('/nav NAVIGATING invented')
    assert sender.handle_line('/nav NAVIGATING')
    assert sender.handle_line('/nav HOME A')
    assert sender.handle_line('/old')
    assert sender.handle_line('/unknown')
    spin_for(executor, 0.1)
    assert states == [] and scenes == []
    assert captions == []
    for command in (
        '/nav NAVIGATING A', '/nav ARRIVED A',
        '/nav RETURNING_HOME', '/nav HOME',
    ):
        assert sender.handle_line(command)
    spin_until(executor, lambda: len(states) == 4)
    assert [state.phase for state in states] == [
        'NAVIGATING', 'ARRIVED', 'RETURNING_HOME', 'HOME',
    ]
    assert len({state.request_id for state in states[:3]}) == 3
    assert states[-1].request_id == states[-1].destination_id == ''
    assert states[-1].ready_for_goal
    spin_for(executor, 0.1)
    assert len(states) == 4
    assert sender.handle_line('เห็นคนอยู่ด้านหน้า')
    assert sender.handle_line('/old ภาพก่อนหน้านี้')
    spin_until(executor, lambda: len(scenes) == 2)
    assert [scene.description for scene in scenes] == ['เห็นคนอยู่ด้านหน้า', 'ภาพก่อนหน้านี้']
    assert scenes[0].observation_id != scenes[1].observation_id
    assert sender.handle_line('/quit') is False


@pytest.mark.parametrize('name', [
    'subtitle_navigation_freshness_sec', 'subtitle_scene_freshness_sec',
    'subtitle_max_ttl_sec',
])
@pytest.mark.parametrize('value', [0.0, -1.0, float('inf'), float('nan'), True, 'invalid'])
def test_subtitle_parameters_reject_nonpositive_nonfinite_and_wrong_types(name, value):
    context = Context()
    rclpy.init(context=context)
    try:
        with pytest.raises((ValueError, InvalidParameterTypeException)):
            SubtitleNode(context=context, parameter_overrides=[Parameter(name, value=value)])
    finally:
        context.shutdown()


@pytest.mark.parametrize('value', [-1.0, float('inf'), float('nan'), True, 'invalid'])
def test_navigation_clock_skew_rejects_invalid_parameter(value):
    context = Context()
    rclpy.init(context=context)
    try:
        with pytest.raises((ValueError, InvalidParameterTypeException)):
            SubtitleNode(context=context, parameter_overrides=[
                Parameter('subtitle_navigation_clock_skew_sec', value=value),
            ])
    finally:
        context.shutdown()


def test_runtime_mode_switch_preserves_default_and_rejects_unknown(ros_subtitles):
    executor, bridge, sender, captions, states, scenes = ros_subtitles
    assert bridge.get_parameter('subtitle_mode').value == 'standard'
    assert bridge.set_parameters([Parameter('subtitle_mode', value='friendly')])[0].successful
    spin_for(executor, 0.05)
    assert bridge._subtitle_mode == 'friendly'
    assert not bridge.set_parameters([Parameter('subtitle_mode', value='unknown')])[0].successful
    assert bridge.get_parameter('subtitle_mode').value == 'friendly'
    assert bridge.set_parameters([Parameter('subtitle_mode', value='standard')])[0].successful
    spin_for(executor, 0.05)
    assert bridge._subtitle_mode == 'standard'
