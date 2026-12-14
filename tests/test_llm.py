"""LLM client: JSON extraction, retries and model fallback (litellm is stubbed)."""
import asyncio

import pytest

from bot.core import llm

pytestmark = pytest.mark.real_llm_client


@pytest.mark.parametrize("raw,expected", [
    ('{"a": 1}', '{"a": 1}'),
    ('```json\n{"a": 1}\n```', '{"a": 1}'),
    ('Sure! Here you go: {"a": {"b": 2}} hope it helps', '{"a": {"b": 2}}'),
    ("no json here", "no json here"),
    ("", ""),
])
def test_extract_json_text(raw, expected):
    assert llm.extract_json_text(raw) == expected


def test_models_to_try_defaults():
    assert llm._models_to_try(llm.DEFAULT_FALLBACK_FROM_70B, None)[0] == llm.DEFAULT_FALLBACK_FROM_70B
    assert llm._models_to_try("groq/some-70b-model", None)[1] == llm.DEFAULT_FALLBACK_FROM_70B
    assert llm._models_to_try("gemini/gemini-2.5-flash", None) == ["gemini/gemini-2.5-flash"]
    assert llm._models_to_try("m1", ["m2", "m1"]) == ["m1", "m2"]


def scripted_transport(monkeypatch, responses):
    """Replace ``llm._complete`` with a queue of ``(text, error)`` results."""
    seen = []

    async def fake(model, messages, **kwargs):
        seen.append((model, [m["role"] for m in messages]))
        return responses.pop(0)

    monkeypatch.setattr(llm, "_complete", fake)
    return seen


def call(**kw):
    return asyncio.run(llm.call_json(model=llm.DEFAULT_FALLBACK_FROM_70B, system="s", user="u", **kw))


def test_returns_parsed_json(monkeypatch):
    scripted_transport(monkeypatch, [('{"ok": true}', None)])
    assert call() == {"ok": True}


def test_invalid_json_triggers_one_repair_attempt(monkeypatch):
    seen = scripted_transport(monkeypatch, [("not json", None), ('{"ok": 1}', None)])
    assert call() == {"ok": 1}
    assert seen[1][1][-2:] == ["assistant", "user"]  # repair turn appended


def test_rate_limit_moves_to_the_fallback_model(monkeypatch):
    seen = scripted_transport(monkeypatch, [(None, "RateLimitError:429"), ('{"ok": 1}', None)])
    assert call(fallback_models=["groq/other"]) == {"ok": 1}
    assert [m for m, _ in seen] == [llm.DEFAULT_FALLBACK_FROM_70B, "groq/other"]


def test_non_retryable_error_stops_immediately(monkeypatch):
    seen = scripted_transport(monkeypatch, [(None, "AuthenticationError:bad key")])
    assert call(fallback_models=["groq/other"]) is None
    assert len(seen) == 1


def test_gives_up_after_repair_fails_everywhere(monkeypatch):
    scripted_transport(monkeypatch, [("bad", None), ("still bad", None)])
    assert call(fallback_models=[]) is None
