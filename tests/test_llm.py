import pytest

from app.core import llm
from app.core.config import settings


class FakeMessage:
    content = "SELECT 1"


class FakeChoice:
    message = FakeMessage()


class FakeResponse:
    choices = [FakeChoice()]


class FakeCompletions:
    async def create(self, **kwargs):
        assert kwargs["model"] == settings.groq_model
        assert kwargs["temperature"] == 0.0
        assert kwargs["messages"][0]["role"] == "system"
        return FakeResponse()


class FakeChat:
    completions = FakeCompletions()


class FakeAsyncGroq:
    def __init__(self, api_key):
        assert api_key == "test-groq-key"
        self.chat = FakeChat()
        self.closed = False

    async def close(self):
        self.closed = True


@pytest.mark.asyncio
async def test_groq_provider_uses_settings(monkeypatch):
    monkeypatch.setattr(settings, "groq_api_key", "test-groq-key")
    monkeypatch.setattr("groq.AsyncGroq", FakeAsyncGroq)

    result = await llm._call_groq("return one row", 0.0)

    assert result == "SELECT 1"


@pytest.mark.asyncio
async def test_groq_missing_key_is_clear(monkeypatch):
    monkeypatch.setattr(settings, "groq_api_key", "")

    with pytest.raises(RuntimeError, match="GROQ_API_KEY is not configured"):
        await llm._call_groq("return one row", 0.0)
