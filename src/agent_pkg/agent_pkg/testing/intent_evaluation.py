"""Evaluate intent decisions against a named, fixed utterance split."""

import argparse
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from importlib.resources import files
import json

from agent_pkg.catalog.destinations import Destination
from agent_pkg.catalog.settings import MODEL_NAME
from agent_pkg.intent_logic.interpreter import (
    Clarify, Decision, Failed, interpret, Navigate, Unsupported,
)


@dataclass(frozen=True)
class Case:
    """Expected intent category and optional destination for one utterance."""

    text: str
    kind: str
    destination: str | None = None


def load_cases(split: str) -> tuple[Case, ...]:
    """Load a fixed split and reject invalid expected outcomes."""
    if split not in {'development', 'held_out', 'stations_abcd'}:
        raise ValueError('Unknown evaluation split')
    resource = files('agent_pkg.testing.evaluation').joinpath(f'{split}.json')
    payload = resource.read_text(encoding='utf-8')
    cases = tuple(Case(**row) for row in json.loads(payload))
    for case in cases:
        if not case.text.strip():
            raise ValueError('Evaluation text must not be empty')
        if case.kind == 'navigate':
            Destination(case.destination)
        elif (
            case.kind not in {'clarify', 'unsupported'}
            or case.destination is not None
        ):
            raise ValueError('Invalid expected decision')
    return cases


def outcome_key(decision: Decision) -> tuple[str, str | None]:
    """Compare semantic outcomes without matching generated wording."""
    if isinstance(decision, Navigate):
        return 'navigate', decision.destination.value
    if isinstance(decision, Clarify):
        return 'clarify', None
    if isinstance(decision, Unsupported):
        return 'unsupported', None
    if isinstance(decision, Failed):
        return 'failed', None
    raise TypeError('Unknown decision type')


def evaluate(
    cases: tuple[Case, ...], complete: Callable[[str], str]
) -> list[dict]:
    """Call the supplied model once per case and report exact matches."""
    results = []
    for case in cases:
        decision = interpret(case.text, complete)
        actual = outcome_key(decision)
        expected = (case.kind, case.destination)
        results.append({
            'text': case.text,
            'expected': expected,
            'actual': actual,
            'passed': actual == expected,
        })
    return results


def main():
    """Run a named split against Groq without saving result files."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        '--split', choices=('development', 'held_out', 'stations_abcd'), required=True
    )
    parser.add_argument('--model', default=MODEL_NAME)
    args = parser.parse_args()

    from agent_pkg.groq.model import GroqIntentModel

    model = GroqIntentModel(model=args.model)
    try:
        results = evaluate(load_cases(args.split), model.complete)
    finally:
        model.close()

    counts = Counter(row['passed'] for row in results)
    for row in results:
        print(json.dumps(row, ensure_ascii=False))
    print(f'Matched {counts[True]}/{len(results)} cases; '
          f'split={args.split}; model={args.model}')
    return 0 if all(row['passed'] for row in results) else 1


if __name__ == '__main__':
    raise SystemExit(main())
