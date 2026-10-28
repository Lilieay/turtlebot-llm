"""Quota-only fallback policy and a bounded Gemini REST boundary, without ROS."""

import asyncio
from dataclasses import dataclass, field
import logging
import math
import os
import re
import time

import httpx

LOGGER = logging.getLogger(__name__)
DEFAULT_GOOGLE_MODEL = 'gemini-3.5-flash-lite'


class FallbackUnavailable(RuntimeError):
    """No permitted fallback call is available for this request."""


class GoogleHTTPError(RuntimeError):
    """Carry only a status code, never a provider body or credentials."""

    def __init__(self, status_code):
        super().__init__(f'Google HTTP {status_code}')
        self.status_code = status_code


def _flag(name, default):
    raw = os.environ.get(name, default).strip().lower()
    if raw not in ('true', 'false', '1', '0'):
        raise ValueError(f'{name} must be true or false')
    return raw in ('true', '1')


def _seconds(name, default, lower, upper):
    try:
        value = float(os.environ.get(name, str(default)))
    except ValueError:
        raise ValueError(f'{name} must be a number') from None
    if not math.isfinite(value) or not lower <= value <= upper:
        raise ValueError(f'{name} must be between {lower} and {upper} seconds')
    return value


@dataclass(frozen=True)
class FallbackSettings:
    enabled: bool = False
    api_key: str = field(default='', repr=False)
    model: str = DEFAULT_GOOGLE_MODEL
    timeout_sec: float = 4.0
    cooldown_sec: float = 60.0
    min_interval_sec: float = 0.0
    json_output: bool = False

    @classmethod
    def from_env(cls, task):
        """Load once after dotenv; invalid settings fail with names only."""
        if task not in ('intent', 'subtitle'):
            raise ValueError('Unknown fallback task')
        prefix = f'GOOGLE_{task.upper()}'
        api_key = os.environ.get('GOOGLE_API_KEY', '').strip()
        enabled = (_flag('GOOGLE_FALLBACK_ENABLED', 'false')
                   and _flag(f'{prefix}_FALLBACK_ENABLED', 'true') and bool(api_key))
        model = os.environ.get(f'{prefix}_MODEL', DEFAULT_GOOGLE_MODEL).strip()
        if not re.fullmatch(r'[a-z0-9][a-z0-9._-]{0,99}', model):
            raise ValueError(f'{prefix}_MODEL must be a model ID, not a URL')
        return cls(
            enabled=enabled, api_key=api_key, model=model,
            timeout_sec=_seconds(f'{prefix}_TIMEOUT_SEC', 4.0 if task == 'intent' else 1.5, 0.1, 10),
            cooldown_sec=_seconds('MODEL_QUOTA_COOLDOWN_SEC', 60, 1, 3600),
            min_interval_sec=(_seconds('GOOGLE_SUBTITLE_MIN_INTERVAL_SEC', 15, 1, 3600)
                              if task == 'subtitle' else 0),
            json_output=task == 'intent',
        )


class GeminiREST:
    """One cancellable HTTP call; no SDK retries, tools, or conversation state."""

    def __init__(self, settings, transport=None):
        self.settings = settings
        self.transport = transport

    def complete(self, system, prompt, timeout):
        return asyncio.run(self._complete(system, prompt, timeout))

    async def _complete(self, system, prompt, timeout):
        generation = {
            'maxOutputTokens': 1024,
            'thinkingConfig': {'thinkingLevel': 'MINIMAL'},
        }
        if self.settings.json_output:
            generation['responseMimeType'] = 'application/json'
        payload = {
            'systemInstruction': {'parts': [{'text': system}]},
            'contents': [{'role': 'user', 'parts': [{'text': prompt}]}],
            'generationConfig': generation,
        }
        url = ('https://generativelanguage.googleapis.com/v1beta/models/'
               f'{self.settings.model}:generateContent')
        async with asyncio.timeout(timeout):
            async with httpx.AsyncClient(transport=self.transport, timeout=timeout,
                                         follow_redirects=False) as client:
                response = await client.post(
                    url, headers={'x-goog-api-key': self.settings.api_key}, json=payload)
                if response.status_code != 200:
                    raise GoogleHTTPError(response.status_code)
                try:
                    data = response.json()
                    candidates = data['candidates']
                    if len(candidates) != 1 or candidates[0]['finishReason'] != 'STOP':
                        raise ValueError
                    parts = candidates[0]['content']['parts']
                    # Never use reasoning text, blocked output, or partial generations.
                    if not isinstance(parts, list) or any(not isinstance(p, dict) for p in parts):
                        raise ValueError
                    text = ''.join(p['text'] for p in parts
                                   if not p.get('thought') and 'text' in p)
                    if not text.strip() or len(text) > 8192:
                        raise ValueError
                except (ValueError, KeyError, TypeError):
                    raise FallbackUnavailable('Google returned no complete usable text') from None
                return text


class QuotaFallback:
    """One owner per provider worker; cooldown state never controls Robot Goals."""

    def __init__(self, settings, *, total_timeout, google=None, clock=time.monotonic):
        self.settings = settings
        self.total_timeout = total_timeout
        self.google = google if google is not None else GeminiREST(settings)
        self.clock = clock
        self._groq_until = 0.0
        self._google_until = 0.0
        self._next_google = 0.0
        self.last_provider = None

    def complete(self, primary, system, prompt):
        """Try Groq once, then Google only for quota exhaustion or its cooldown."""
        self.last_provider = None
        deadline = self.clock() + self.total_timeout
        if self.clock() >= self._groq_until:
            try:
                text = primary(max(0.001, deadline - self.clock()))
            except Exception as exc:
                if getattr(exc, 'status_code', None) != 429 or not self.settings.enabled:
                    raise
                self._groq_until = self.clock() + self.settings.cooldown_sec
                LOGGER.warning('Groq quota exhausted; Google fallback eligible for %s',
                               'intent' if self.settings.json_output else 'subtitle')
            else:
                if self.clock() >= deadline:
                    raise TimeoutError('Model request deadline elapsed')
                self.last_provider = 'groq'
                return text
        now = self.clock()
        remaining = deadline - now
        if (not self.settings.enabled or remaining <= 0
                or now < self._google_until or now < self._next_google):
            raise FallbackUnavailable('Google fallback disabled, cooling down, or deadline elapsed')
        self._next_google = now + self.settings.min_interval_sec
        try:
            text = self.google.complete(system, prompt, min(remaining, self.settings.timeout_sec))
        except Exception as exc:
            if getattr(exc, 'status_code', None) == 429:
                self._google_until = self.clock() + self.settings.cooldown_sec
                LOGGER.warning('Google quota exhausted; fallback cooling down')
            else:
                LOGGER.warning('Google fallback failed: %s', type(exc).__name__)
            raise
        if self.clock() >= deadline:
            raise TimeoutError('Model request deadline elapsed')
        self.last_provider = 'google'
        return text
