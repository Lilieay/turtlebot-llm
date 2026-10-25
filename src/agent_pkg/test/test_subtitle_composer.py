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


@pytest.mark.parametrize('phase,text', [
    ('NOT_READY', 'หุ่นยนต์ยังไม่พร้อมนำทาง'),
    ('READY', 'พร้อมนำทาง'),
    ('NAVIGATING', 'กำลังนำทางไปจุด A'),
    ('ARRIVED', 'ถึงจุด Aแล้ว'),
    ('RETURNING_HOME', 'กำลังกลับจุดรอ'),
    ('HOME', 'กลับถึงจุดรอแล้ว'),
    ('CANCELED', 'ยกเลิกการนำทางแล้ว'),
    ('FAILED', 'การนำทางขัดข้อง'),
    ('UNKNOWN', 'ยังไม่ทราบสถานะหุ่นยนต์'),
    ('unexpected', 'ยังไม่ทราบสถานะหุ่นยนต์'),
])
def test_every_phase_has_explicit_neutral_or_status_text(composer, phase, text):
    caption = composer.update_navigation(
        NavigationSnapshot(1000, phase, 'A', 'request'), now_ns=1000,
    )
    assert caption == Caption(1000, text, 100, request_id='request')


@pytest.mark.parametrize('booth', CATALOG)
def test_destination_names_come_from_shared_catalog(composer, booth):
    caption = composer.update_navigation(
        NavigationSnapshot(1000, 'ARRIVED', booth.robot_id), now_ns=1000,
    )
    assert caption.text == f'ถึง{booth.name}แล้ว'


def test_unknown_destination_uses_generic_point(composer):
    caption = composer.update_navigation(
        NavigationSnapshot(1000, 'NAVIGATING', 'invented-booth'), now_ns=1000,
    )
    assert caption.text == 'กำลังนำทางไปจุดหมาย'


@pytest.mark.parametrize('phase', ['READY', 'NAVIGATING', 'ARRIVED', 'RETURNING_HOME'])
def test_error_prevents_false_motion_or_success(composer, phase):
    caption = composer.update_navigation(
        NavigationSnapshot(1000, phase, 'A', error_code=7), now_ns=1000,
    )
    assert caption.text == 'การนำทางขัดข้อง'


def test_scene_only_caps_ttl_and_uses_only_scene_reference(composer):
    caption = composer.update_scene(
        SceneSnapshot(1000, 'เห็นคนอยู่ด้านหน้า', 'image'), now_ns=1100,
    )
    assert caption == Caption(1100, 'เห็นคนอยู่ด้านหน้า', 300, observation_id='image')
    assert composer.tick(now_ns=1400) is None
    assert composer.tick(now_ns=1499) is None
    assert composer.tick(now_ns=1500) == Caption(1500, '', 0)
    assert composer.tick(now_ns=1501) is None


def test_combined_ttl_uses_shortest_used_source_and_falls_back(composer):
    composer.update_scene(SceneSnapshot(1000, 'เห็นคน', 'image'), now_ns=1000)
    combined = composer.update_navigation(
        NavigationSnapshot(1020, 'READY', request_id='request'), now_ns=1080,
    )
    assert combined == Caption(1080, 'พร้อมนำทาง · เห็นคน', 40, 'request', 'image')
    assert composer.tick(now_ns=1119) is None
    assert composer.tick(now_ns=1120) == Caption(
        1120, 'เห็นคน', 300, observation_id='image',
    )
    assert composer.tick(now_ns=1500) == Caption(1500, '', 0)
    assert composer.tick(now_ns=1600) is None


def test_short_scene_ttl_then_navigation_fallback():
    composer = SubtitleComposer(
        navigation_freshness_ns=500, scene_freshness_ns=100, max_ttl_ns=300,
    )
    composer.update_navigation(
        NavigationSnapshot(1000, 'HOME', request_id='home'), now_ns=1000,
    )
    caption = composer.update_scene(SceneSnapshot(1000, 'ภาพ', 'image'), now_ns=1090)
    assert caption == Caption(1090, 'กลับถึงจุดรอแล้ว · ภาพ', 10, 'home', 'image')
    assert composer.tick(now_ns=1100) == Caption(
        1100, 'กลับถึงจุดรอแล้ว', 300, request_id='home',
    )


@pytest.mark.parametrize('description', ['', '  \n '])
def test_empty_scene_does_not_constrain_navigation_or_leak_reference(composer, description):
    composer.update_scene(SceneSnapshot(600, description, 'unused'), now_ns=1000)
    caption = composer.update_navigation(NavigationSnapshot(1000, 'READY'), now_ns=1000)
    assert caption == Caption(1000, 'พร้อมนำทาง', 100)


def test_fresh_empty_scene_replaces_previous_description(composer):
    composer.update_scene(SceneSnapshot(1000, 'ภาพเดิม', 'old'), now_ns=1000)
    assert composer.update_scene(
        SceneSnapshot(1001, ' ', 'new'), now_ns=1001,
    ) == Caption(1001, '', 0)


@pytest.mark.parametrize('source', ['navigation', 'scene'])
@pytest.mark.parametrize('stamp', [0, -1, 1001, 900, 899])
def test_invalid_future_and_exact_boundary_sources_are_not_used(source, stamp):
    composer = SubtitleComposer(
        navigation_freshness_ns=100, scene_freshness_ns=100, max_ttl_ns=50,
    )
    if source == 'navigation':
        result = composer.update_navigation(NavigationSnapshot(stamp, 'READY'), now_ns=1000)
    else:
        result = composer.update_scene(SceneSnapshot(stamp, 'ภาพ'), now_ns=1000)
    assert result is None
    assert composer.tick(now_ns=1001) is None


@pytest.mark.parametrize('source', ['navigation', 'scene'])
@pytest.mark.parametrize('stamp', [999, 1000, 1002, 0])
def test_ignored_packets_do_not_replace_latest_valid_snapshot(composer, source, stamp):
    if source == 'navigation':
        update = composer.update_navigation
        first = NavigationSnapshot(1000, 'READY', request_id='kept')
        rejected = NavigationSnapshot(stamp, 'FAILED', request_id='rejected')
    else:
        update = composer.update_scene
        first = SceneSnapshot(1000, 'ภาพเดิม', 'kept')
        rejected = SceneSnapshot(stamp, 'ภาพผิด', 'rejected')
    accepted = update(first, now_ns=1000)
    assert accepted is not None
    assert update(rejected, now_ns=1001) is None
    assert composer.tick(now_ns=1002) is None


def test_stale_input_cannot_replace_recent_snapshot(composer):
    composer.update_navigation(NavigationSnapshot(1000, 'READY'), now_ns=1000)
    assert composer.update_navigation(
        NavigationSnapshot(800, 'FAILED'), now_ns=1010,
    ) is None
    assert composer.tick(now_ns=1099) is None
    assert composer.tick(now_ns=1100) == Caption(1100, '', 0)


def test_heartbeat_new_ids_and_caption_expiry_never_republish_same_text():
    composer = SubtitleComposer(
        navigation_freshness_ns=100, scene_freshness_ns=500, max_ttl_ns=10,
    )
    first = composer.update_navigation(
        NavigationSnapshot(1000, 'READY', request_id='first'), now_ns=1000,
    )
    assert first.ttl_ns == 10
    assert composer.tick(now_ns=1010) is None
    assert composer.update_navigation(
        NavigationSnapshot(1050, 'READY', request_id='second'), now_ns=1050,
    ) == Caption(1050, 'พร้อมนำทาง', 10, request_id='second')
    assert composer.tick(now_ns=1100) is None
    assert composer.tick(now_ns=1150) == Caption(1150, '', 0)
    assert composer.tick(now_ns=1160) is None
    assert composer.update_navigation(
        NavigationSnapshot(1170, 'READY', request_id='third'), now_ns=1170,
    ) == Caption(1170, 'พร้อมนำทาง', 10, request_id='third')


def test_scene_ids_alone_do_not_change_text(composer):
    composer.update_scene(SceneSnapshot(1000, 'ภาพ', 'one'), now_ns=1000)
    assert composer.update_scene(SceneSnapshot(1100, 'ภาพ', 'two'), now_ns=1100) == Caption(
        1100, 'ภาพ', 300, observation_id='two',
    )
    assert composer.tick(now_ns=1500) is None
    assert composer.tick(now_ns=1600) == Caption(1600, '', 0)


def test_no_unsolicited_clear(composer):
    assert composer.tick(now_ns=1000) is None


def test_request_notice_expires_to_live_sources_then_clears(composer):
    composer.update_scene(SceneSnapshot(1000, 'เห็นคน', 'image'), now_ns=1000)
    assert composer.update_notice(
        RequestNotice(1010, 'rejected', 'หุ่นยังไม่ว่าง'), now_ns=1010,
    ) == Caption(1010, 'หุ่นยังไม่ว่าง', 300, request_id='rejected')
    assert composer.tick(now_ns=1309) is None
    assert composer.tick(now_ns=1310) == Caption(
        1310, 'เห็นคน', 190, observation_id='image',
    )


def test_fault_clears_notice_and_has_priority(composer):
    composer.update_notice(
        RequestNotice(1010, 'rejected', 'หุ่นยังไม่ว่าง'), now_ns=1010,
    )
    assert composer.update_navigation(
        NavigationSnapshot(1020, 'NOT_READY'), now_ns=1020,
    ) == Caption(1020, 'หุ่นยนต์ยังไม่พร้อมนำทาง', 100)
    assert composer.tick(now_ns=1050) is None


@pytest.mark.parametrize('phase', ['NAVIGATING', 'RETURNING_HOME'])
def test_request_notice_overlays_normal_robot_motion_and_survives_heartbeat(
    composer, phase,
):
    assert composer.update_navigation(
        NavigationSnapshot(1000, phase, 'A', 'robot-request'), now_ns=1000,
    ) is not None
    notice = RequestNotice(1010, 'rejected-request', 'หุ่นยังไม่ว่าง')
    assert composer.update_notice(notice, now_ns=1010) == Caption(
        1010, 'หุ่นยังไม่ว่าง', 300, request_id='rejected-request',
    )
    assert composer.update_navigation(
        NavigationSnapshot(1020, phase, 'A', 'robot-request'), now_ns=1020,
    ) is None
    assert composer.update_navigation(
        NavigationSnapshot(1300, phase, 'A', 'robot-request'), now_ns=1300,
    ) is None
    assert composer.tick(now_ns=1310) == Caption(
        1310,
        'กำลังนำทางไปจุด A' if phase == 'NAVIGATING' else 'กำลังกลับจุดรอ',
        90, request_id='robot-request',
    )


def test_repeated_request_with_new_publish_stamp_keeps_original_notice_deadline(composer):
    composer = SubtitleComposer(
        navigation_freshness_ns=1000, scene_freshness_ns=1000, max_ttl_ns=300,
    )
    composer.update_scene(SceneSnapshot(1000, 'ภาพสด', 'image'), now_ns=1000)
    first = RequestNotice(1010, 'same-request', 'กำลังประมวลผล')
    assert composer.update_notice(first, now_ns=1010) == Caption(
        1010, 'กำลังประมวลผล', 300, request_id='same-request',
    )
    assert composer.update_notice(
        RequestNotice(1200, 'same-request', 'กำลังประมวลผล'), now_ns=1200,
    ) is None
    assert composer.tick(now_ns=1309) is None
    assert composer.tick(now_ns=1310) == Caption(
        1310, 'ภาพสด', 300, observation_id='image',
    )


def test_notice_dedup_preserves_age_and_request_identity(composer):
    notice = RequestNotice(1010, 'first', 'กำลังประมวลผล')
    assert composer.update_notice(notice, now_ns=1010).request_id == 'first'
    assert composer.update_notice(notice, now_ns=1020) is None
    assert composer.update_notice(
        RequestNotice(1020, 'second', 'กำลังประมวลผล'), now_ns=1020,
    ) == Caption(1020, 'กำลังประมวลผล', 300, request_id='second')
    assert composer.update_notice(
        RequestNotice(1015, 'old', 'เก่า'), now_ns=1030,
    ) is None


@pytest.mark.parametrize('duration', [0, -1, 1.5, True])
def test_core_requires_positive_integer_nanoseconds(duration):
    with pytest.raises(ValueError):
        SubtitleComposer(
            navigation_freshness_ns=duration, scene_freshness_ns=100, max_ttl_ns=10,
        )
