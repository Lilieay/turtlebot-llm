"""Keep the visitor allowlist, Robot IDs, and model examples in agreement."""

from dataclasses import replace
import json

from agent_pkg.catalog.destinations import CATALOG, Destination, DESTINATION_IDS
from agent_pkg.groq import prompts


def test_catalog_covers_each_destination_with_one_unique_robot_id():
    assert len(CATALOG) == len(Destination)
    assert {booth.destination for booth in CATALOG} == set(Destination)
    assert DESTINATION_IDS == {
        booth.destination: booth.robot_id for booth in CATALOG
    }
    assert len(set(DESTINATION_IDS.values())) == len(CATALOG)
    assert all(booth.robot_id and booth.robot_id != 'start' for booth in CATALOG)


def test_prompt_lists_and_examples_follow_the_current_catalog(monkeypatch):
    booth = replace(CATALOG[1], name='Test booth', aliases=('new alias',))
    monkeypatch.setattr(prompts, 'CATALOG', (booth,))
    prompt = prompts.build_prompt('visitor input')
    assert '- math_statistics: Test booth; aliases: new alias' in prompt
    examples = [
        json.loads(line) for line in prompt.splitlines()
        if line.startswith('{"kind":"navigate"')
    ]
    assert examples == [{'kind': 'navigate', 'destination': booth.destination.value}]
    assert CATALOG[0].destination.value not in prompt
    assert CATALOG[0].name not in prompt
