"""Composer pipeline: reasoner -> writer -> guards -> retry -> template fallback."""
import asyncio

import pytest

from bot.core.composer import compose
from bot.core.context import resolve_for_trigger

GOOD = "Dr. Meera, JIDA Oct 2026 p.14: 2100-patient trial, 38% better. Aap bhi dekhna chahenge?"
BRIEF = {"best_signal": "digest", "signal_source": "category.digest", "lever": "reciprocity",
         "do_not_do": "no urls", "cta_shape": "open_ended", "send_as": "vera", "decision_rationale": "r"}


@pytest.fixture
def ctx(loaded, stores):
    context_store, _ = stores
    # `loaded` pushed through the API into the overridden store
    bundle, reason = resolve_for_trigger(context_store, "trg_001_research_digest_dentists")
    assert bundle, reason
    return bundle


def run(ctx, prev=None):
    return asyncio.run(compose(ctx, prev))


def scripted(fake_llm, writer_outputs, brief=BRIEF):
    calls = {"writer": [], "n": 0}

    def handler(stage, payload):
        if stage == "reasoner":
            return brief
        calls["writer"].append(payload["decision_brief"])
        out = writer_outputs[min(calls["n"], len(writer_outputs) - 1)]
        calls["n"] += 1
        return out

    fake_llm(handler)
    return calls


def msg(body, cta="open_ended"):
    return {"body": body, "cta": cta, "suppression_key": "x", "rationale": "r"}


def test_happy_path(ctx, fake_llm):
    scripted(fake_llm, [msg(GOOD)])
    out = run(ctx)
    assert out["body"] == GOOD and out["_brief"]["lever"] == "reciprocity"


def test_guard_failure_retries_once_with_correction_hint(ctx, fake_llm):
    calls = scripted(fake_llm, [msg("Read more at https://magicpin.com/blog. Want this?"), msg(GOOD)])
    out = run(ctx)
    assert out["body"] == GOOD
    assert "correction_hint" not in calls["writer"][0]
    assert "URL" in calls["writer"][1]["correction_hint"]


def test_two_guard_failures_fall_back_to_template(ctx, fake_llm):
    scripted(fake_llm, [msg("see https://a.com now?")])
    out = run(ctx)
    assert "https://" not in out["body"] and out["suppression_key"]


def test_writer_failure_falls_back_to_template(ctx, fake_llm):
    scripted(fake_llm, [None])
    assert run(ctx)["body"]


def test_reasoner_failure_falls_back_to_template(ctx):
    out = run(ctx)  # autouse no_llm fixture: every LLM call returns None
    assert out["body"] and out["_brief"]["best_signal"] == "template_fallback"


def test_no_send_signal_skips_the_writer(ctx, fake_llm):
    calls = scripted(fake_llm, [msg(GOOD)], brief={**BRIEF, "best_signal": "NO_SEND: nothing worth saying"})
    out = run(ctx)
    assert calls["writer"] == [] and out["body"] != GOOD


def test_repeat_of_previously_sent_body_is_rejected(ctx, fake_llm):
    scripted(fake_llm, [msg(GOOD)])
    out = run(ctx, prev=[GOOD])
    assert out["body"] != GOOD  # retry returned the same text, so the template took over
