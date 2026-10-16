"""Exercise the provider adapter with injected clients and no credentials."""

from types import SimpleNamespace

from agent_pkg.groq import model as groq_model
from agent_pkg.intent_logic.interpreter import Failed, interpret
import pytest


class FakeClient:
    """Record provider calls without accessing the network."""

    def __init__(self, content='{"kind":"clarify","question":"บูธไหน"}'):
        self.content = content
        self.calls = []
        self.close_calls = 0
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if isinstance(self.content, Exception):
            raise self.content
        return SimpleNamespace(choices=[
            SimpleNamespace(message=SimpleNamespace(content=self.content)),
        ])

    def close(self):
        self.close_calls += 1


def test_default_provider_timeout_and_retries(monkeypatch):
    options = []
    client = FakeClient()
    monkeypatch.setattr(groq_model, 'load_dotenv', lambda *_: None)
    monkeypatch.setattr(groq_model, 'find_dotenv', lambda **_: '')
    monkeypatch.setattr(groq_model, 'Groq', lambda **kw: options.append(kw) or client)
    model = groq_model.GroqIntentModel()
    assert options == [{'timeout': 10.0, 'max_retries': 0}]
    assert model.complete('prompt') == client.content
    assert client.calls[0]['model'] == 'openai/gpt-oss-20b'
    assert client.calls[0]['messages'][1] == {'role': 'user', 'content': 'prompt'}
    model.close()
    model.close()
    assert client.close_calls == 1


@pytest.mark.parametrize('error_type', [
    TimeoutError, PermissionError, IndexError, RuntimeError,
])
def test_provider_failure_exposes_only_exception_class(error_type):
    secret = 'api_key=private-provider-token'
    client = FakeClient(error_type(secret))
    model = groq_model.GroqIntentModel(client=client)
    try:
        result = interpret('พาไปคอม', model.complete)
        assert result == Failed('model_error', exception_type=error_type.__name__)
        assert secret not in repr(result)
        assert len(client.calls) == 1
    finally:
        model.close()
    assert client.close_calls == 1


def test_empty_provider_content_is_invalid_json():
    model = groq_model.GroqIntentModel(client=FakeClient(None))
    try:
        assert interpret('คอม', model.complete) == Failed('invalid_json')
    finally:
        model.close()
