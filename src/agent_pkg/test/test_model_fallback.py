"""Offline routing/HTTP tests: real adapters, fake clocks and transports, no keys."""

from dataclasses import replace
import json
from types import SimpleNamespace

import httpx
import pytest

from agent_pkg.model_fallback import (
    DEFAULT_GOOGLE_MODEL, FallbackSettings, FallbackUnavailable, GeminiREST,
    GoogleHTTPError, QuotaFallback,
)
from agent_pkg.groq.model import GroqIntentModel
from agent_pkg.intent_logic.interpreter import Failed, Navigate, interpret
from agent_pkg.subtitle_logic.dialogue import WordingJob, validate_wording
from agent_pkg.subtitle_logic.models import WordingEvent
from agent_pkg.subtitle_logic.provider import SubtitleModel


class Clock:
    now = 100.0

    def __call__(self):
        return self.now


class ProviderError(Exception):
    def __init__(self, code):
        self.status_code = code


class Google:
    def __init__(self, text='{"kind":"navigate","destination":"B"}'):
        self.text = text
        self.calls = []

    def complete(self, *args):
        self.calls.append(args)
        if isinstance(self.text, Exception):
            raise self.text
        return self.text


def policy(google=None, **options):
    return QuotaFallback(FallbackSettings(enabled=True, api_key='fake', **options),
                         total_timeout=2, google=google or Google(), clock=Clock())


def quota(timeout):
    raise ProviderError(429)


def test_primary_success_never_spends_google_quota():
    p = policy()
    assert p.complete(lambda _: 'primary', 'system', 'text') == 'primary'
    assert p.google.calls == []
    assert p.last_provider == 'groq'


def test_quota_switch_cooldown_then_primary_recovers():
    p = policy()
    calls = []
    def primary(timeout):
        calls.append(timeout)
        if len(calls) == 1:
            raise ProviderError(429)
        return 'recovered'
    assert p.complete(primary, 'sys', 'user') == p.google.text
    assert p.last_provider == 'google'
    assert p.complete(primary, 'sys2', 'user2') == p.google.text
    assert len(calls) == 1
    p.clock.now += 60
    assert p.complete(primary, 'sys', 'user') == 'recovered'
    assert len(calls) == 2


@pytest.mark.parametrize('error', [ProviderError(400), ProviderError(401), ProviderError(403),
                                  ProviderError(500), TimeoutError(), ConnectionError()])
def test_non_quota_errors_never_switch_accounts(error):
    p = policy()
    def primary(_):
        raise error
    with pytest.raises(type(error)):
        p.complete(primary, 's', 'p')
    assert p.google.calls == []


def test_disabled_fallback_preserves_original_error():
    p = policy()
    p.settings = replace(p.settings, enabled=False)
    with pytest.raises(ProviderError):
        p.complete(quota, 's', 'p')
    assert p.google.calls == []


def test_google_failure_is_not_retried_and_429_cools_down():
    g = Google(GoogleHTTPError(429))
    p = policy(g)
    with pytest.raises(GoogleHTTPError):
        p.complete(quota, 's', 'p')
    with pytest.raises(FallbackUnavailable):
        p.complete(quota, 's', 'p')
    assert len(g.calls) == 1
    p.clock.now += 60
    g.text = 'ok'
    assert p.complete(quota, 's', 'p') == 'ok'


def test_subtitle_rate_cap_does_not_block_intent_instance():
    g = Google('caption')
    sub = policy(g, min_interval_sec=15)
    assert sub.complete(quota, 's', 'p') == 'caption'
    with pytest.raises(FallbackUnavailable):
        sub.complete(quota, 's', 'p')
    intent = policy(g)
    assert intent.complete(quota, 's', 'p') == 'caption'
    assert len(g.calls) == 2
    sub.clock.now += 15
    assert sub.complete(quota, 's', 'p') == 'caption'


def test_primary_and_fallback_share_deadline():
    p = policy()
    def slow_quota(_):
        p.clock.now += 1.25
        raise ProviderError(429)
    p.complete(slow_quota, 's', 'p')
    assert p.google.calls[0][2] == pytest.approx(0.75)
    p = policy()
    def exhausted(_):
        p.clock.now += 2
        raise ProviderError(429)
    with pytest.raises(FallbackUnavailable):
        p.complete(exhausted, 's', 'p')
    assert p.google.calls == []


def test_late_result_is_not_returned():
    p = policy()
    def late(*args):
        p.clock.now += 3
        return 'late'
    p.google.complete = late
    with pytest.raises(TimeoutError):
        p.complete(quota, 's', 'p')


def test_settings_require_key_and_explicit_enable(monkeypatch):
    monkeypatch.delenv('GOOGLE_API_KEY', raising=False)
    monkeypatch.setenv('GOOGLE_FALLBACK_ENABLED', 'true')
    assert not FallbackSettings.from_env('intent').enabled
    monkeypatch.setenv('GOOGLE_API_KEY', 'fake-google-key')
    assert FallbackSettings.from_env('intent').enabled
    assert FallbackSettings.from_env('subtitle').min_interval_sec == 15
    assert FallbackSettings.from_env('intent').json_output
    monkeypatch.setenv('GOOGLE_SUBTITLE_FALLBACK_ENABLED', 'false')
    assert not FallbackSettings.from_env('subtitle').enabled
    assert FallbackSettings.from_env('intent').enabled
    monkeypatch.setenv('GOOGLE_FALLBACK_ENABLED', 'false')
    assert not FallbackSettings.from_env('intent').enabled
    assert 'fake-google-key' not in repr(FallbackSettings.from_env('intent'))


@pytest.mark.parametrize('name,value', [('GOOGLE_INTENT_TIMEOUT_SEC', 'nan'),
                                      ('GOOGLE_SUBTITLE_MIN_INTERVAL_SEC', '0'),
                                      ('MODEL_QUOTA_COOLDOWN_SEC', '-1'),
                                      ('GOOGLE_FALLBACK_ENABLED', 'typo'),
                                      ('GOOGLE_INTENT_MODEL', 'https://bad.example/key')])
def test_invalid_config_fails_with_no_secret_values(monkeypatch, name, value):
    monkeypatch.setenv('GOOGLE_FALLBACK_ENABLED', 'true')
    monkeypatch.setenv(name, value)
    with pytest.raises(ValueError) as exc:
        FallbackSettings.from_env('subtitle' if 'SUBTITLE' in name else 'intent')
    assert value not in str(exc.value) or value in ('0', '-1')


def response(text='ไปจุด B กันครับ', finish='STOP'):
    return {'candidates': [{'finishReason': finish, 'content': {'parts': [
        {'text': 'hidden reasoning', 'thought': True}, {'text': text},
    ]}}]}


def test_rest_request_auth_schema_and_response_excludes_reasoning():
    requests = []
    def handler(request):
        requests.append(request)
        return httpx.Response(200, json=response())
    model = GeminiREST(FallbackSettings(api_key='fake-key', json_output=True),
                       transport=httpx.MockTransport(handler))
    assert model.complete('system', 'quoted user', 1) == 'ไปจุด B กันครับ'
    request = requests[0]
    assert request.url == f'https://generativelanguage.googleapis.com/v1beta/models/{DEFAULT_GOOGLE_MODEL}:generateContent'
    assert 'fake-key' not in str(request.url)
    assert request.headers['x-goog-api-key'] == 'fake-key'
    data = json.loads(request.content)
    assert data['systemInstruction']['parts'][0]['text'] == 'system'
    assert data['contents'][0]['parts'][0]['text'] == 'quoted user'
    assert data['generationConfig']['responseMimeType'] == 'application/json'
    assert data['generationConfig']['thinkingConfig']['thinkingLevel'] == 'MINIMAL'
    assert 'tools' not in data


@pytest.mark.parametrize('data', [response(finish='MAX_TOKENS'), response(''), {},
                                  {'candidates': []}, response(text=123),
                                  {'candidates': [{'finishReason': 'STOP', 'content': {'parts': 'bad'}}]}])
def test_rest_rejects_incomplete_or_invalid_outputs(data):
    model = GeminiREST(FallbackSettings(), transport=httpx.MockTransport(
        lambda _: httpx.Response(200, json=data)))
    with pytest.raises(FallbackUnavailable):
        model.complete('s', 'p', 1)


def test_rest_error_never_exposes_body_or_key():
    model = GeminiREST(FallbackSettings(api_key='private-key'), transport=httpx.MockTransport(
        lambda _: httpx.Response(429, text='private-body')))
    with pytest.raises(GoogleHTTPError) as exc:
        model.complete('s', 'p', 1)
    assert exc.value.status_code == 429
    assert 'private' not in str(exc.value)


def test_rest_total_timeout_cancels_slow_transport():
    import asyncio
    async def slow(_):
        await asyncio.sleep(1)
        return httpx.Response(200, json=response())
    model = GeminiREST(FallbackSettings(), transport=httpx.MockTransport(slow))
    with pytest.raises(TimeoutError):
        model.complete('s', 'p', 0.01)


def groq_client():
    return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(
        create=lambda **kwargs: quota(kwargs.get('timeout')))), close=lambda: None)


def test_intent_google_output_still_passes_existing_interpreter():
    p = policy(json_output=True)
    model = GroqIntentModel(client=groq_client(), fallback=p)
    result = interpret('ไปจุด B', model.complete)
    assert isinstance(result, Navigate) and result.destination.value == 'B'
    assert len(p.google.calls) == 1
    assert p.google.calls[0][0].startswith('Interpret visitor')
    model.close()


def test_invalid_google_destination_does_not_trigger_third_call():
    p = policy(Google('{"kind":"navigate","destination":"OUTSIDE"}'), json_output=True)
    model = GroqIntentModel(client=groq_client(), fallback=p)
    assert interpret('ไปจุด B', model.complete) == Failed('invalid_destination')
    assert len(p.google.calls) == 1
    model.close()


def test_subtitle_google_retains_prompt_and_output_guards():
    p = policy(Google('ขอบคุณครับ จะให้ผมไปจุดไหนดีครับ'))
    model = SubtitleModel(client=groq_client(), fallback=p)
    job = WordingJob(WordingEvent(1, 3000, 'notice', 'UNSUPPORTED', '', 'r', 's', 'fallback'),
                     'ชอบนะ', 'friendly')
    assert validate_wording(job, model.complete(job))
    assert 'TurtleBot3' in p.google.calls[0][0]
    assert 'respond warmly' in p.google.calls[0][0]
    p.google.text = 'ถึงจุด B แล้วครับ จะให้ไปไหนต่อครับ'
    assert validate_wording(job, model.complete(job)) is None
    model.close()


def test_empty_or_malformed_primary_response_does_not_switch():
    for text in ('', 'not-json', '{"kind":"navigate","destination":"OUTSIDE"}'):
        p = policy()
        assert p.complete(lambda _: text, 's', 'p') == text
        assert p.google.calls == []


def test_google_non_quota_error_has_no_retry():
    for status in (400, 401, 403, 500, 503):
        g = Google(GoogleHTTPError(status))
        p = policy(g)
        with pytest.raises(GoogleHTTPError):
            p.complete(quota, 's', 'p')
        assert len(g.calls) == 1


def test_missing_subtitle_key_does_not_borrow_intent_or_google(monkeypatch):
    import sys
    monkeypatch.setenv('GROQ_API_KEY', 'intent-only')
    monkeypatch.setenv('GROQ_SUBTITLE_API_KEY', '')
    monkeypatch.setitem(sys.modules, 'dotenv', SimpleNamespace(
        find_dotenv=lambda **kwargs: '', load_dotenv=lambda path: None))
    p = policy(Google('unused'))
    model = SubtitleModel(fallback=p)
    job = WordingJob(WordingEvent(1, 3000, 'notice', 'UNSUPPORTED', '', 'r', 's', 'fallback'))
    assert model.complete(job) == ''
    assert p.google.calls == []
    model.close()
