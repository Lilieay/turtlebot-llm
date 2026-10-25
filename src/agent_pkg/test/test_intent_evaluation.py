"""Behavior checks for intent evaluation without calling a provider."""

import json

from agent_pkg.testing.intent_evaluation import Case, evaluate, load_cases

import pytest


def test_splits_are_valid_and_disjoint():
    """Keep development and held-out utterances separate."""
    development = load_cases('development')
    held_out = load_cases('held_out')
    assert len(development) == 10
    assert len(held_out) == 16
    development_texts = {case.text for case in development}
    assert not development_texts & {case.text for case in held_out}
    for split in (development, held_out):
        assert {case.kind for case in split} == {
            'navigate', 'clarify', 'unsupported',
        }


def test_unknown_split_is_rejected():
    """Refuse resource paths outside the supported splits."""
    with pytest.raises(ValueError, match='Unknown evaluation split'):
        load_cases('../other')


def test_evaluation_checks_kind_and_destination():
    """Count a wrong destination as a mismatch despite a matching kind."""
    cases = (
        Case('go to A', 'navigate', 'A'),
        Case('go to B', 'navigate', 'B'),
        Case('choose a booth', 'clarify'),
        Case('unsupported place', 'unsupported'),
    )
    answers = iter([
        {'kind': 'navigate', 'destination': 'A'},
        {'kind': 'navigate', 'destination': 'A'},
        {'kind': 'clarify', 'question': 'Which booth?'},
        {'kind': 'unsupported', 'explanation': 'Not supported'},
    ])
    results = evaluate(cases, lambda _: json.dumps(next(answers)))
    assert [row['passed'] for row in results] == [True, False, True, True]
    assert results[1]['actual'] == ('navigate', 'A')
    assert results[1]['expected'] == ('navigate', 'B')


def test_provider_failure_is_a_failed_case():
    """Count provider failures instead of dropping difficult cases."""
    def broken(_):
        raise TimeoutError('simulated')

    results = evaluate((Case('go', 'navigate', 'A'),), broken)
    assert results[0]['actual'] == ('failed', None)
    assert results[0]['passed'] is False


def test_cli_reports_failures_and_closes_model(monkeypatch, capsys):
    """Print failed cases, exit nonzero, and release the provider client."""
    from agent_pkg.testing import intent_evaluation
    from agent_pkg.groq import model as groq_model

    closed = []
    models = []

    class FakeModel:
        def __init__(self, model):
            models.append(model)

        def complete(self, prompt):
            return 'not json'

        def close(self):
            closed.append(True)

    monkeypatch.setattr(groq_model, 'GroqIntentModel', FakeModel)
    monkeypatch.setattr(
        'sys.argv', ['intent_evaluate', '--split', 'development']
    )
    assert intent_evaluation.main() == 1
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 11
    assert all(json.loads(line)['passed'] is False for line in lines[:-1])
    assert lines[-1] == (
        'Matched 0/10 cases; split=development; model=openai/gpt-oss-20b'
    )
    assert models == ['openai/gpt-oss-20b']
    assert closed == [True]
