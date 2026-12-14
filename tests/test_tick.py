"""POST /v1/tick: selection, composition (fallback + scripted LLM), commit."""
import asyncio

from tests.conftest import NOW


def tick(client, ids):
    r = client.post("/v1/tick", json={"now": NOW, "available_triggers": ids})
    assert r.status_code == 200, r.text
    return r.json()["actions"]


def test_tick_with_unavailable_llm_uses_template_fallback(client, loaded):
    actions = tick(client, ["trg_001_research_digest_dentists"])
    assert len(actions) == 1
    a = actions[0]
    assert a["conversation_id"] == "conv_trg_001_research_digest_dentists"
    assert a["send_as"] == "vera"
    assert a["template_name"] == "vera_research_digest_v1"
    assert a["merchant_id"] == "m_001_drmeera_dentist_delhi"
    assert a["body"] and a["suppression_key"] == "research:dentists:2026-W17"


def test_customer_trigger_is_sent_on_behalf_of_merchant(client, loaded):
    (a,) = tick(client, ["trg_003_recall_due_priya"])
    assert a["send_as"] == "merchant_on_behalf"
    assert a["customer_id"] == "c_001_priya_for_m001"
    assert "Priya" in a["body"]


def test_unknown_and_unpushed_triggers_are_ignored(client, loaded):
    assert tick(client, ["trg_does_not_exist"]) == []


def test_same_trigger_is_not_sent_twice(client, loaded):
    assert len(tick(client, ["trg_001_research_digest_dentists"])) == 1
    assert tick(client, ["trg_001_research_digest_dentists"]) == []


def test_per_tick_cap_and_priority_order(client, loaded):
    ids = ["trg_001_research_digest_dentists",   # urgency 2, merchant m_001
           "trg_004_perf_dip_bharat",            # urgency 4, merchant m_002
           "trg_018_supply_atorvastatin_recall", # urgency 5, merchant m_009
           "trg_010_ipl_match_delhi",            # urgency 3, merchant m_005
           "trg_006_festival_diwali"]            # urgency 1, merchant m_003
    actions = tick(client, ids)
    assert [a["trigger_id"] for a in actions] == [
        "trg_018_supply_atorvastatin_recall", "trg_004_perf_dip_bharat", "trg_010_ipl_match_delhi"]


def test_gating_happens_before_the_cap(client, push, loaded, seeds):
    """Expired high-urgency triggers must not use up the per-tick slots."""
    for i in range(3):
        stale = {**seeds["triggers"]["trg_018_supply_atorvastatin_recall"],
                 "id": f"trg_stale_{i}", "expires_at": "2026-04-01T00:00:00Z", "urgency": 5,
                 "suppression_key": f"stale:{i}"}
        push("trigger", stale["id"], stale)
    ids = ["trg_stale_0", "trg_stale_1", "trg_stale_2", "trg_001_research_digest_dentists"]
    assert [a["trigger_id"] for a in tick(client, ids)] == ["trg_001_research_digest_dentists"]


def test_merchant_rate_cap_applies_within_a_single_tick(client, loaded, monkeypatch):
    """m_001 has three eligible triggers; only MAX_OUTBOUND_PER_MERCHANT_24H (2) may go out."""
    ids = ["trg_001_research_digest_dentists", "trg_002_compliance_dci_radiograph",
           "trg_023_competitor_opened_dentist"]
    actions = tick(client, ids)
    assert len(actions) == 2
    assert {a["merchant_id"] for a in actions} == {"m_001_drmeera_dentist_delhi"}


def test_duplicate_suppression_key_in_one_tick_is_sent_once(client, push, loaded, seeds):
    clone = {**seeds["triggers"]["trg_004_perf_dip_bharat"], "id": "trg_clone"}
    push("trigger", "trg_clone", clone)
    actions = tick(client, ["trg_004_perf_dip_bharat", "trg_clone"])
    assert len(actions) == 1


def test_tick_with_scripted_llm_ships_llm_message(client, loaded, fake_llm):
    body = "Dr. Meera, JIDA Oct 2026 p.14: 2100-patient trial, 38% better. Aap bhi dekhna chahenge?"

    def handler(stage, payload):
        if stage == "reasoner":
            return {"best_signal": "digest", "signal_source": "category.digest", "lever": "reciprocity",
                    "do_not_do": "no urls", "cta_shape": "open_ended", "send_as": "vera",
                    "decision_rationale": "fresh research"}
        return {"body": body, "cta": "open_ended", "suppression_key": "ignored", "rationale": "llm"}

    fake_llm(handler)
    (a,) = tick(client, ["trg_001_research_digest_dentists"])
    assert a["body"] == body
    assert a["suppression_key"] == "research:dentists:2026-W17"  # always taken from the trigger


def test_timeout_drops_unfinished_work_without_side_effects(client, loaded, stores, monkeypatch):
    from bot.api import tick as tick_module

    async def slow_compose(_ctx, **_kw):
        await asyncio.sleep(5)

    monkeypatch.setattr(tick_module, "compose", slow_compose)
    monkeypatch.setattr(tick_module, "settings", type(tick_module.settings)(
        **{**tick_module.settings.__dict__, "tick_budget_s": 0.1}))

    assert tick(client, ["trg_001_research_digest_dentists"]) == []
    context_store, conversations = stores
    assert conversations.stats()["conversations"] == 0
    assert not conversations.sent_recently("research:dentists:2026-W17")
