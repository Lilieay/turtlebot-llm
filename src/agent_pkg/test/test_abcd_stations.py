"""Station sign mappings, D transport and subtitle grounding without providers."""
import json

import pytest

from agent_pkg.catalog.destinations import CATALOG, Destination
from agent_pkg.groq.prompts import build_prompt
from agent_pkg.intent_logic.interpreter import Navigate, Failed, parse_response
from agent_pkg.subtitle_logic.formatting import format_navigation
from agent_pkg.subtitle_logic.models import NavigationSnapshot
from agent_pkg.subtitle_logic.dialogue import WordingJob, validate_wording
from agent_pkg.subtitle_logic.models import WordingEvent
from agent_pkg.subtitle_logic.provider import SYSTEM_PROMPT


EXPECTED = {
    'A': ('โซนกู้ภัย', 'rescue zone', 'search & rescue'),
    'B': ('โซนการแพทย์', 'medical zone', 'medical aid'),
    'C': ('โซนส่งเสบียง', 'supply zone', 'supply drop-off'),
    'D': ('ศูนย์บัญชาการ', 'command center', 'mission control'),
}


def test_sign_names_and_ids_match_handoff():
    assert {booth.robot_id for booth in CATALOG} == set(EXPECTED)
    prompt = build_prompt('ไปศูนย์บัญชาการ')
    for booth in CATALOG:
        name, english, secondary = EXPECTED[booth.robot_id]
        assert name in booth.name
        assert english in booth.aliases
        assert secondary in booth.aliases
        assert booth.name in prompt
        assert booth.name in SYSTEM_PROMPT
    assert 'กลับจุดเริ่มต้น' in prompt
    assert '"return to start" means D' in prompt


@pytest.mark.parametrize('identifier', list('ABCD'))
def test_model_json_preserves_each_robot_id(identifier):
    result = parse_response(json.dumps({'kind': 'navigate', 'destination': identifier}))
    assert result == Navigate(Destination(identifier))


def test_outside_e_remains_rejected():
    assert isinstance(parse_response('{"kind":"navigate","destination":"E"}'), Failed)


@pytest.mark.parametrize('identifier', list('ABCD'))
def test_canonical_motion_caption_includes_id_and_zone(identifier):
    state = NavigationSnapshot(stamp_ns=1, phase='NAVIGATING', destination_id=identifier,
                               request_id='request')
    caption = format_navigation(state)
    assert f'จุด {identifier}' in caption
    assert EXPECTED[identifier][0] in caption
    assert len(caption) <= 80


@pytest.mark.parametrize('identifier', list('ABCD'))
def test_generated_zone_must_agree_with_robot_destination(identifier):
    event = WordingEvent(1, 100, 'navigation', 'NAVIGATING', identifier, 'r', '', '')
    job = WordingJob(event)
    correct = f'กำลังพาไปจุด {identifier} {EXPECTED[identifier][0]}ครับ'
    assert validate_wording(job, correct) == correct
    for other, values in EXPECTED.items():
        if other != identifier:
            assert validate_wording(job, f'กำลังพาไปจุด {identifier} {values[0]}ครับ') is None
            assert validate_wording(job, f'กำลังพาไปจุด {other}ครับ') is None


def test_return_to_start_names_command_center_d_not_rescue_a():
    caption = format_navigation(NavigationSnapshot(1, 'ARRIVED', 'D', 'return', return_to_start=True))
    assert 'ศูนย์บัญชาการ' in caption
    assert 'จุด D' in caption
    assert 'โซนกู้ภัย' not in caption


def test_named_station_evaluation_split_covers_all_ids_and_non_navigation():
    from agent_pkg.testing.intent_evaluation import load_cases
    cases = load_cases('stations_abcd')
    assert {case.destination for case in cases if case.kind == 'navigate'} == set('ABCD')
    assert any(case.text == 'สวัสดี' and case.kind == 'unsupported' for case in cases)
    assert any(case.text == 'กลับจุดเริ่มต้น' and case.destination == 'D' for case in cases)
    assert any(case.text == 'กลับศูนย์บัญชาการ' and case.destination == 'D' for case in cases)


def test_rescue_caption_cannot_be_called_the_start_point():
    event = WordingEvent(1, 100, 'navigation', 'NAVIGATING', 'A', 'r', '', '')
    assert validate_wording(WordingJob(event), 'กำลังพาไปจุด A จุดเริ่มต้นครับ') is None


def test_start_prompt_follows_catalog_setting(monkeypatch):
    from agent_pkg.groq import prompts
    monkeypatch.setattr(prompts, 'START_DESTINATION_ID', 'B')
    prompt = prompts.build_prompt('return to start')
    assert 'alias "start" as destination B' in prompt
    assert '"return to start" means B (จุด B (โซนการแพทย์))' in prompt
