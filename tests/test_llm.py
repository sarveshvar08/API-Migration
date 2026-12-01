"""Unit tests for core/llm.py with fake providers (no network)."""

import pytest
from pydantic import BaseModel

from core import llm


class Answer(BaseModel):
    value: int


class RateLimit(Exception):
    status_code = 429


@pytest.fixture(autouse=True)
def fake_env(monkeypatch, tmp_path):
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    monkeypatch.setenv("GROQ_API_KEY", "y")
    waits: list[int] = []
    monkeypatch.setattr(llm, "sleep", waits.append)
    monkeypatch.setattr(llm, "_down", set())
    llm.disable_cache()
    yield waits
    llm.disable_cache()


def providers(monkeypatch, gemini, groq):
    calls = {"gemini": 0, "groq": 0}

    def wrap(name, fn):
        def call(prompt, key):
            calls[name] += 1
            return fn(calls[name])
        return call

    monkeypatch.setattr(llm, "PROVIDERS", [("gemini", "GEMINI_API_KEY", wrap("gemini", gemini)),
                                           ("groq", "GROQ_API_KEY", wrap("groq", groq))])
    return calls


def fail(exc):
    def f(n):
        raise exc
    return f


def test_rate_limit_retried_with_backoff(monkeypatch, fake_env):
    def gemini(n):
        if n < 3:
            raise RateLimit("429 Too Many Requests")
        return '{"value": 7}'
    calls = providers(monkeypatch, gemini, fail(AssertionError("groq not needed")))
    assert llm.call_llm("q", Answer).value == 7
    assert calls == {"gemini": 3, "groq": 0}
    assert fake_env == list(llm.BACKOFF_SECONDS)


def test_falls_back_to_groq_when_gemini_down(monkeypatch, fake_env):
    calls = providers(monkeypatch, fail(RuntimeError("503 UNAVAILABLE high demand")),
                      lambda n: '{"value": 1}')
    assert llm.call_llm("q", Answer).value == 1
    assert calls["gemini"] == len(llm.BACKOFF_SECONDS) + 1 and calls["groq"] == 1
    # Gemini is now marked down: the next call goes straight to Groq.
    llm.call_llm("q2", Answer)
    assert calls["gemini"] == len(llm.BACKOFF_SECONDS) + 1 and calls["groq"] == 2


def test_auth_error_is_not_retried(monkeypatch, fake_env):
    calls = providers(monkeypatch, fail(RuntimeError("401 invalid api key")), lambda n: '{"value": 2}')
    assert llm.call_llm("q", Answer).value == 2
    assert calls["gemini"] == 1 and fake_env == []


def test_cache_answers_without_network(monkeypatch, tmp_path):
    calls = providers(monkeypatch, lambda n: '{"value": 5}', fail(AssertionError))
    llm.enable_cache(tmp_path / ".cache")
    hits = llm.cache_hits
    assert llm.call_llm("same prompt", Answer).value == 5
    assert llm.call_llm("same prompt", Answer).value == 5
    assert calls["gemini"] == 1 and llm.cache_hits == hits + 1
    # With the cache filled, no key is needed.
    monkeypatch.delenv("GEMINI_API_KEY")
    monkeypatch.delenv("GROQ_API_KEY")
    assert llm.call_llm("same prompt", Answer).value == 5


def test_missing_key_message(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY")
    monkeypatch.delenv("GROQ_API_KEY")
    with pytest.raises(llm.LLMError, match="No LLM API key found"):
        llm.call_llm("q", Answer)
