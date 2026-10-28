from agent_pkg.catalog.settings import (
    MODEL_MAX_RETRIES, MODEL_NAME, MODEL_TIMEOUT_SEC,
)
from agent_pkg.groq.prompts import SYSTEM_PROMPT
from agent_pkg.model_fallback import FallbackSettings, QuotaFallback
from dotenv import find_dotenv, load_dotenv
from groq import Groq


class GroqIntentModel:
    """The bounded, single-attempt provider adapter for booth intent."""

    def __init__(self, model: str = MODEL_NAME, client=None, *, fallback=None) -> None:
        """Accept an injected client for offline verification."""
        if client is None:
            load_dotenv(find_dotenv(usecwd=True))
        self._client = client if client is not None else Groq(
            timeout=MODEL_TIMEOUT_SEC,
            max_retries=MODEL_MAX_RETRIES,
        )
        self._fallback = fallback if fallback is not None else QuotaFallback(
            FallbackSettings.from_env('intent'), total_timeout=MODEL_TIMEOUT_SEC)
        self._model = model
        self._closed = False

    def complete(self, prompt: str) -> str:
        """Return provider text for the pure interpreter to validate."""
        return self._fallback.complete(
            lambda timeout: self._complete_groq(prompt, timeout), SYSTEM_PROMPT, prompt)

    def _complete_groq(self, prompt, timeout):
        response = self._client.chat.completions.create(
            model=self._model, timeout=timeout,
            messages=[
                {
                    'role': 'system',
                    'content': SYSTEM_PROMPT,
                },
                {
                    'role': 'user',
                    'content': prompt,
                },
            ],
        )
        return response.choices[0].message.content or ''

    def close(self) -> None:
        """Close the client once, after its outstanding work has finished."""
        if not self._closed:
            self._closed = True
            self._client.close()
