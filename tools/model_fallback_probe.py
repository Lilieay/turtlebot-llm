#!/usr/bin/env python3
"""Opt-in provider probe using synthetic text; never imports or initializes ROS."""

import argparse
from pathlib import Path
import sys
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src/agent_pkg'))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--task', choices=('intent', 'subtitle', 'both'), default='both')
    parser.add_argument('--simulate-quota', action='store_true',
                        help='Fake Groq HTTP 429; Google request is REAL and uses its quota')
    args = parser.parse_args()
    from dotenv import load_dotenv
    load_dotenv(ROOT / '.env')
    from agent_pkg.groq.model import GroqIntentModel
    from agent_pkg.intent_logic.interpreter import Navigate, interpret
    from agent_pkg.model_fallback import FallbackSettings, QuotaFallback
    from agent_pkg.subtitle_logic.dialogue import WordingJob, validate_wording
    from agent_pkg.subtitle_logic.models import WordingEvent
    from agent_pkg.subtitle_logic.provider import SubtitleModel

    class SimulatedQuota(Exception):
        status_code = 429

    def quota(**kwargs):
        raise SimulatedQuota()

    tasks = ('intent', 'subtitle') if args.task == 'both' else (args.task,)
    ok = True
    for task in tasks:
        model = None
        try:
            settings = FallbackSettings.from_env(task)
            print(f'{task}: fallback_enabled={settings.enabled} google_model={settings.model}')
            if args.simulate_quota and not settings.enabled:
                print(f'{task}: configure GOOGLE_API_KEY and enable fallback first')
                ok = False
                continue
            policy = QuotaFallback(settings, total_timeout=10 if task == 'intent' else 2)
            client = (SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=quota)),
                                      close=lambda: None) if args.simulate_quota else None)
            if task == 'intent':
                model = GroqIntentModel(client=client, fallback=policy)
                result = interpret('ไปจุด B', model.complete)
                passed = isinstance(result, Navigate) and result.destination.value == 'B'
                print(f'intent: result={type(result).__name__} provider={policy.last_provider} passed={passed}')
            else:
                model = SubtitleModel(client=client, fallback=policy)
                job = WordingJob(WordingEvent(1, 3_000_000_000, 'notice', 'UNSUPPORTED', '',
                                              'probe', 'local', 'ข้อความไม่เกี่ยวกับการนำทาง'),
                                 'อยากกินข้าว', 'friendly')
                text = validate_wording(job, model.complete(job))
                passed = text is not None
                print(f'subtitle: provider={policy.last_provider} accepted={passed} caption={text!r}')
            ok = ok and passed
        except Exception as exc:
            # Exception messages can contain request details; print only their type.
            print(f'{task}: error_type={type(exc).__name__}')
            ok = False
        finally:
            if model is not None:
                model.close()
    return 0 if ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
