"""Check caption wording, source clocks, expiry, and strict text deduplication."""

from agent_pkg.catalog.destinations import CATALOG
from agent_pkg.subtitle_logic.composer import SubtitleComposer
from agent_pkg.subtitle_logic.models import (
    Caption, NavigationSnapshot, RequestNotice, SceneSnapshot,
)
import pytest


@pytest.fixture
def composer():
    """Use tiny integer clock units for deterministic freshness boundaries."""
    return SubtitleComposer(
        navigation_freshness_ns=100, scene_freshness_ns=500, max_ttl_ns=300,
    )


@pytest.mark.parametrize('phase', ['NAVIGATING', 'ARRIVED', 'FAILED'])
def test_bounded_robot_clock_skew_emits_immediate_caption_with_local_ttl(phase):
    ns = 1_000_000_000
    now = 100 * ns
    c = SubtitleComposer(navigation_freshness_ns=2 * ns, scene_freshness_ns=10 * ns,
                         max_ttl_ns=ns, navigation_clock_skew_ns=600_000_000)
    value = NavigationSnapshot(now + 342_000_000, phase, 'B', 'trip')
    caption = c.update_navigation(value, now_ns=now)
    assert caption is not None and caption.text
    assert caption.stamp_ns == now
    assert caption.ttl_ns == ns
    assert c.tick(now_ns=now + ns).text == ''


def test_clock_skew_keeps_source_order_and_rejects_unbounded_future():
    c = SubtitleComposer(navigation_freshness_ns=100, scene_freshness_ns=500,
                         max_ttl_ns=100, navigation_clock_skew_ns=60)
    assert c.update_navigation(NavigationSnapshot(1060, 'NAVIGATING', 'B', 'trip'),
                               now_ns=1000).text
    assert c.update_navigation(NavigationSnapshot(1050, 'ARRIVED', 'B', 'trip'),
                               now_ns=1001) is None
    assert c.update_navigation(NavigationSnapshot(1062, 'FAILED', 'B', 'trip'),
                               now_ns=1001) is None
    assert c.update_navigation(NavigationSnapshot(1061, 'ARRIVED', 'B', 'trip'),
                               now_ns=1001).text == 'ถึงจุด B (โซนการแพทย์)แล้วครับ'


def test_robot_clock_tolerance_does_not_accept_future_dialogue_or_scene():
    c = SubtitleComposer(navigation_freshness_ns=100, scene_freshness_ns=500,
                         max_ttl_ns=100, navigation_clock_skew_ns=60)
    assert c.update_notice(RequestNotice(1001, 'r', 'future dialogue'), now_ns=1000) is None
    assert c.update_scene(SceneSnapshot(1001, 'future scene', 'image'), now_ns=1000) is None


def test_future_robot_heartbeat_does_not_extend_caption_or_replay_on_arrival():
    c = SubtitleComposer(navigation_freshness_ns=100, scene_freshness_ns=500,
                         max_ttl_ns=100, navigation_clock_skew_ns=60)
    assert c.update_navigation(NavigationSnapshot(1034, 'NAVIGATING', 'B', 'trip'),
                               now_ns=1000).ttl_ns == 100
    assert c.update_navigation(NavigationSnapshot(1084, 'NAVIGATING', 'B', 'trip'),
                               now_ns=1050) is None
    assert c.tick(now_ns=1100).text == ''
    assert c.update_navigation(NavigationSnapshot(1135, 'ARRIVED', 'B', 'trip'),
                               now_ns=1101).text == 'ถึงจุด B (โซนการแพทย์)แล้วครับ'


@pytest.mark.parametrize('skew', [-1, 0.5, True])
def test_navigation_clock_skew_requires_nonnegative_integer(skew):
    with pytest.raises(ValueError):
        SubtitleComposer(navigation_freshness_ns=100, scene_freshness_ns=500,
                         max_ttl_ns=100, navigation_clock_skew_ns=skew)


def test_home_start_and_heartbeat_are_single_event(composer):
    assert composer.update_navigation(NavigationSnapshot(1000, 'HOME'), now_ns=1000) == Caption(
        1000, 'พร้อมนำทางครับ', 100, request_id='',
    )
    assert composer.update_navigation(NavigationSnapshot(1020, 'HOME'), now_ns=1020) is None


def test_navigation_events_are_single_sentence_and_heartbeat_does_not_extend(composer):
    first = composer.update_navigation(
        NavigationSnapshot(1000, 'NAVIGATING', 'A', 'r1'), now_ns=1000,
    )
    assert first.text == 'กำลังพาไปจุด A (โซนกู้ภัย)ครับ'
    assert first.request_id == 'r1' and first.observation_id == ''
    assert composer.update_navigation(
        NavigationSnapshot(1050, 'NAVIGATING', 'A', 'r1'), now_ns=1050,
    ) is None
    assert composer.tick(now_ns=1100) == Caption(1100, '', 0)


def test_arrived_does_not_repeat_after_source_gap(composer):
    assert composer.update_navigation(NavigationSnapshot(1000, 'ARRIVED', 'A'), now_ns=1000)
    assert composer.update_navigation(NavigationSnapshot(1200, 'ARRIVED', 'A'), now_ns=1200) == Caption(1200, '', 0)


def test_new_request_to_same_destination_is_a_new_event(composer):
    composer.update_navigation(NavigationSnapshot(1000, 'NAVIGATING', 'A', 'one'), now_ns=1000)
    assert composer.update_navigation(
        NavigationSnapshot(1020, 'NAVIGATING', 'A', 'two'), now_ns=1020,
    ).request_id == 'two'


def test_return_home_works_when_robot_clears_ids(composer):
    composer.update_navigation(NavigationSnapshot(1000, 'RETURNING_HOME', 'A', 'r'), now_ns=1000)
    assert composer.update_navigation(NavigationSnapshot(1020, 'HOME'), now_ns=1020) == Caption(
        1020, 'กลับถึงจุดรอแล้วครับ', 100,
    )
    assert composer.update_navigation(NavigationSnapshot(1040, 'HOME'), now_ns=1040) is None


def test_scene_waits_for_navigation_and_never_combines(composer):
    composer.update_navigation(NavigationSnapshot(1000, 'NAVIGATING', 'A', 'r'), now_ns=1000)
    assert composer.update_scene(SceneSnapshot(1010, 'เห็นโต๊ะ', 's1'), now_ns=1010) is None
    assert composer.tick(now_ns=1100) == Caption(1100, 'เห็นโต๊ะ', 300, observation_id='s1')


def test_duplicate_scene_text_is_suppressed_even_with_new_observation_id(composer):
    assert composer.update_scene(SceneSnapshot(1000, '  เห็น  โต๊ะ\n', 's1'), now_ns=1000)
    composer.tick(now_ns=1300)
    assert composer.update_scene(SceneSnapshot(1400, 'เห็น โต๊ะ', 's2'), now_ns=1400) is None


def test_notice_and_fault_priority_do_not_restore_consumed_events(composer):
    composer.update_navigation(NavigationSnapshot(1000, 'NAVIGATING', 'A', 'r'), now_ns=1000)
    assert composer.update_notice(RequestNotice(1010, 'n', 'ปฏิเสธ'), now_ns=1010).request_id == 'n'
    assert composer.update_navigation(NavigationSnapshot(1020, 'FAILED', error_code=1), now_ns=1020)
    assert composer.tick(now_ns=1120) == Caption(1120, '', 0)


def test_empty_scene_clears_scene_only(composer):
    composer.update_scene(SceneSnapshot(1000, 'ภาพ', 's1'), now_ns=1000)
    composer.update_navigation(NavigationSnapshot(1010, 'NAVIGATING', 'A', 'r'), now_ns=1010)
    assert composer.update_scene(SceneSnapshot(1020, ' ', 's2'), now_ns=1020) is None


def test_new_scene_waits_until_current_reading_deadline(composer):
    assert composer.update_scene(SceneSnapshot(1000, 'ภาพแรก', 's1'), now_ns=1000)
    assert composer.update_scene(SceneSnapshot(1010, 'ภาพสอง', 's2'), now_ns=1010) is None
    assert composer.tick(now_ns=1300) == Caption(1300, 'ภาพสอง', 210, observation_id='s2')


def test_notice_duplicate_does_not_extend_expiry(composer):
    assert composer.update_notice(RequestNotice(1000, 'n', 'แจ้ง'), now_ns=1000)
    assert composer.update_notice(RequestNotice(1100, 'n', 'แจ้ง'), now_ns=1100) is None
    assert composer.tick(now_ns=1300) == Caption(1300, '', 0)


@pytest.mark.parametrize('phase,text', [
    ('READY', 'พร้อมนำทางครับ'), ('NAVIGATING', 'กำลังพาไปจุด A (โซนกู้ภัย)ครับ'),
    ('ARRIVED', 'ถึงจุด A (โซนกู้ภัย)แล้วครับ'), ('RETURNING_HOME', 'กำลังกลับจุดรอครับ'),
])
def test_navigation_catalog_wording(composer, phase, text):
    assert composer.update_navigation(NavigationSnapshot(1000, phase, 'A', 'r'), now_ns=1000).text == text

@pytest.mark.parametrize('duration', [0, -1, 1.5, True])
def test_core_requires_positive_integer_nanoseconds(duration):
    with pytest.raises(ValueError):
        SubtitleComposer(
            navigation_freshness_ns=duration, scene_freshness_ns=100, max_ttl_ns=10,
        )


@pytest.mark.parametrize('stamp', [0, -1, 1001, 900, 899])
def test_navigation_rejects_malformed_stale_future_and_duplicate_stamps(composer, stamp):
    accepted = composer.update_navigation(
        NavigationSnapshot(1000, 'NAVIGATING', 'A', 'keep'), now_ns=1000,
    )
    assert accepted is not None
    result = composer.update_navigation(
        NavigationSnapshot(stamp, 'FAILED', error_code=4), now_ns=1000,
    )
    assert result is None
    assert composer._navigation.request_id == 'keep'


def test_latest_waiting_scene_replaces_old_and_keeps_latest_source_id(composer):
    composer.update_scene(SceneSnapshot(1000, 'ภาพแรก', 'first'), now_ns=1000)
    composer.update_scene(SceneSnapshot(1010, 'ภาพสอง', 'second'), now_ns=1010)
    composer.update_scene(SceneSnapshot(1020, 'ภาพสาม', 'latest'), now_ns=1020)
    assert composer.tick(now_ns=1300) == Caption(
        1300, 'ภาพสาม', 220, observation_id='latest',
    )


def test_expired_waiting_scene_is_dropped(composer):
    composer.update_navigation(NavigationSnapshot(1000, 'NAVIGATING', 'A', 'r'), now_ns=1000)
    composer.update_scene(SceneSnapshot(1010, 'ภาพเก่า', 'old'), now_ns=1010)
    composer.update_scene(SceneSnapshot(1050, 'ภาพใหม่', 'new'), now_ns=1050)
    assert composer.tick(now_ns=1100) == Caption(1100, 'ภาพใหม่', 300, observation_id='new')


def test_fault_clears_notice_and_suppresses_scene_until_fault_source_expires(composer):
    c = SubtitleComposer(navigation_freshness_ns=1000, scene_freshness_ns=1000, max_ttl_ns=100)
    c.update_notice(RequestNotice(1000, 'notice', 'ปฏิเสธ'), now_ns=1000)
    assert c.update_navigation(NavigationSnapshot(1000, 'FAILED'), now_ns=1000)
    assert c.update_navigation(NavigationSnapshot(1050, 'FAILED'), now_ns=1050) is None
    c.update_scene(SceneSnapshot(1060, 'ภาพเสี่ยง', 'scene'), now_ns=1060)
    assert c.tick(now_ns=1099) is None
    assert c.tick(now_ns=1100) == Caption(1100, '', 0)
    assert c.tick(now_ns=1101) is None
    assert c.update_navigation(NavigationSnapshot(1110, 'FAILED'), now_ns=1110) is None


def test_notice_rejects_older_stamp_and_keeps_deadline(composer):
    c = SubtitleComposer(navigation_freshness_ns=1000, scene_freshness_ns=1000, max_ttl_ns=100)
    assert c.update_notice(RequestNotice(1050, 'new', 'new notice'), now_ns=1050) == Caption(
        1050, 'new notice', 100, request_id='new',
    )
    assert c.update_notice(RequestNotice(1040, 'old', 'old notice'), now_ns=1060) is None
    assert c.tick(now_ns=1149) is None
    assert c.tick(now_ns=1150) == Caption(1150, '', 0)


def test_empty_scene_clears_but_preserves_last_shown_text_and_other_sources(composer):
    c = SubtitleComposer(navigation_freshness_ns=1000, scene_freshness_ns=1000, max_ttl_ns=100)
    assert c.update_scene(SceneSnapshot(1000, 'same', '1'), now_ns=1000)
    assert c.update_scene(SceneSnapshot(1010, '', '2'), now_ns=1010) == Caption(1010, '', 0)
    assert c.update_scene(SceneSnapshot(1020, ' same  ', '3'), now_ns=1020) is None
    assert c.update_scene(SceneSnapshot(1030, 'different', '4'), now_ns=1030) == Caption(
        1030, 'different', 100, observation_id='4',
    )


def test_empty_scene_does_not_clear_navigation_or_notice(composer):
    c = SubtitleComposer(navigation_freshness_ns=1000, scene_freshness_ns=1000, max_ttl_ns=300)
    assert c.update_navigation(NavigationSnapshot(1000, 'NAVIGATING', 'A', 'r'), now_ns=1000).text == 'กำลังพาไปจุด A (โซนกู้ภัย)ครับ'
    assert c.update_scene(SceneSnapshot(1010, ' ', 'empty'), now_ns=1010) is None
    assert c.tick(now_ns=1020) is None
    assert c.update_notice(RequestNotice(1030, 'notice', 'ปฏิเสธ'), now_ns=1030).text == 'ปฏิเสธ'
    assert c.update_scene(SceneSnapshot(1040, '', 'empty2'), now_ns=1040) is None


def test_waiting_scene_gets_reading_ttl_when_selected_and_is_source_capped():
    c = SubtitleComposer(navigation_freshness_ns=1000, scene_freshness_ns=1000, max_ttl_ns=100)
    c.update_scene(SceneSnapshot(1000, 'first', '1'), now_ns=1000)
    assert c.update_scene(SceneSnapshot(1010, 'second', '2'), now_ns=1010) is None
    assert c.tick(now_ns=1100) == Caption(1100, 'second', 100, observation_id='2')

    c = SubtitleComposer(navigation_freshness_ns=1000, scene_freshness_ns=100, max_ttl_ns=1000)
    c.update_scene(SceneSnapshot(1000, 'first', '1'), now_ns=1000)
    c.update_scene(SceneSnapshot(1010, 'second', '2'), now_ns=1010)
    assert c.tick(now_ns=1110) == Caption(1110, '', 0)

    c = SubtitleComposer(navigation_freshness_ns=1000, scene_freshness_ns=100, max_ttl_ns=300)
    c.update_scene(SceneSnapshot(1000, 'first', '1'), now_ns=1000)
    c.update_scene(SceneSnapshot(1090, 'second', '2'), now_ns=1090)
    assert c.tick(now_ns=1100) == Caption(1100, 'second', 90, observation_id='2')


def test_navigation_after_notice_waits_only_until_original_deadline(composer):
    composer = SubtitleComposer(
        navigation_freshness_ns=1000, scene_freshness_ns=500, max_ttl_ns=300,
    )
    composer.update_navigation(NavigationSnapshot(1000, 'NAVIGATING', 'A', 'old'), now_ns=1000)
    composer.update_notice(RequestNotice(1020, 'notice', 'ปฏิเสธ'), now_ns=1020)
    assert composer.update_navigation(
        NavigationSnapshot(1030, 'ARRIVED', 'A', 'new'), now_ns=1030,
    ) is None
    assert composer.tick(now_ns=1320) == Caption(
        1320, 'ถึงจุด A (โซนกู้ภัย)แล้วครับ', 10, request_id='new',
    )


@pytest.mark.parametrize('terminal', ['ARRIVED', 'CANCELED'])
@pytest.mark.parametrize('arrival_order', ['terminal_first', 'notice_first'])
def test_stale_notice_for_terminal_request_never_overrides(terminal, arrival_order):
    c = SubtitleComposer(navigation_freshness_ns=1000, scene_freshness_ns=500,
                         max_ttl_ns=300)
    terminal_state = NavigationSnapshot(1020, terminal, 'B', 'same-request')
    old_notice = RequestNotice(1010, 'same-request', 'หุ่นยังไม่ว่างครับ')
    if arrival_order == 'terminal_first':
        result = c.update_navigation(terminal_state, now_ns=1020)
        assert result.text in ('ถึงจุด B (โซนการแพทย์)แล้วครับ', 'ยกเลิกการนำทางแล้วครับ')
        assert c.update_notice(old_notice, now_ns=1030) is None
    else:
        c.update_notice(old_notice, now_ns=1010)
        result = c.update_navigation(terminal_state, now_ns=1020)
        assert result.text in ('ถึงจุด B (โซนการแพทย์)แล้วครับ', 'ยกเลิกการนำทางแล้วครับ')
    assert c.tick(now_ns=1030) is None


@pytest.mark.parametrize('phase', ['NAVIGATING', 'ARRIVED'])
def test_new_robot_event_preempts_older_dialogue_instead_of_losing_caption(phase):
    c = SubtitleComposer(navigation_freshness_ns=2_000_000_000,
                         scene_freshness_ns=10_000_000_000, max_ttl_ns=3_000_000_000)
    c.update_notice(RequestNotice(1_000_000_000, 'chat', 'คุยกันครับ', 's', 'UNSUPPORTED'),
                    now_ns=1_000_000_000)
    caption = c.update_navigation(NavigationSnapshot(1_200_000_000, phase, 'B', 'trip'),
                                  now_ns=1_200_000_000)
    assert caption is not None
    assert caption.request_id == 'trip'
    assert 'จุด B' in caption.text


@pytest.mark.parametrize('reason', ['CLARIFY', 'UNSUPPORTED'])
def test_delayed_old_dialogue_does_not_replace_new_navigation(composer, reason):
    composer.update_navigation(NavigationSnapshot(1020, 'NAVIGATING', 'B', 'trip'), now_ns=1020)
    original = composer.wording_event(now_ns=1020)
    assert composer.update_notice(RequestNotice(1010, 'chat', 'old', 's', reason), now_ns=1030) is None
    assert composer.wording_event(now_ns=1030) == original


def test_new_chat_during_existing_trip_is_not_rejected_by_later_heartbeat(composer):
    composer.update_navigation(NavigationSnapshot(1000, 'NAVIGATING', 'B', 'trip'), now_ns=1000)
    composer.update_navigation(NavigationSnapshot(1050, 'NAVIGATING', 'B', 'trip'), now_ns=1050)
    caption = composer.update_notice(RequestNotice(1040, 'chat', 'new chat', 's', 'UNSUPPORTED'), now_ns=1060)
    assert caption.text == 'new chat'


def test_new_navigation_invalidates_previous_dialogue_wording(composer):
    composer.update_notice(RequestNotice(1000, 'chat', 'old', 's', 'CLARIFY'), now_ns=1000)
    previous = composer.wording_event(now_ns=1000)
    composer.update_navigation(NavigationSnapshot(1020, 'NAVIGATING', 'B', 'trip'), now_ns=1020)
    assert composer.apply_wording(previous, 'old generated', now_ns=1030) is None
