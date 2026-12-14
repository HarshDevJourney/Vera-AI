"""Trigger gates and prioritisation."""
from datetime import UTC, datetime

import pytest

from bot.core.conversation import ConversationStore
from bot.core.gating import gate_decision, prioritize

NOW = datetime(2026, 4, 26, 10, 35, tzinfo=UTC)
MERCHANT = {"merchant_id": "m1", "subscription": {"status": "active"}}


def trig(**over):
    base = {"id": "t1", "merchant_id": "m1", "kind": "perf_dip", "scope": "merchant",
            "suppression_key": "k1", "expires_at": "2026-05-01T00:00:00Z", "urgency": 2}
    return {**base, **over}


def decide(trigger, merchant=MERCHANT, customer=None, store=None):
    return gate_decision(trigger, merchant, customer, store or ConversationStore(), NOW)


def test_allows_clean_trigger():
    assert decide(trig()).allow


def test_blocks_without_merchant():
    assert decide(trig(), merchant=None).reason == "merchant_context_missing"


def test_blocks_expired():
    assert decide(trig(expires_at="2026-04-26T10:00:00Z")).reason == "expired"


def test_blocks_recently_sent_suppression_key():
    store = ConversationStore()
    store.mark_sent("k1")
    assert decide(trig(), store=store).reason == "suppressed"


def test_research_digest_uses_longer_suppression_window(monkeypatch):
    from datetime import timedelta
    store = ConversationStore()
    store.mark_sent("k1")
    store._sent_suppression["k1"] = datetime.now(UTC) - timedelta(hours=100)  # > 48h, < 168h
    assert decide(trig(kind="perf_dip"), store=store).allow
    assert decide(trig(kind="research_digest"), store=store).reason == "suppressed"


def test_blocks_when_merchant_rate_capped():
    store = ConversationStore()
    c = store.create("c", "m1", None, "other", "vera")
    store.record_outbound(c, "a")
    store.record_outbound(c, "b")
    assert decide(trig(), store=store).reason == "rate_capped_24h"


def test_expired_subscription_only_allows_winback_kinds():
    expired = {**MERCHANT, "subscription": {"status": "expired"}}
    assert decide(trig(kind="perf_dip"), merchant=expired).reason == "subscription_expired_non_winback"
    assert decide(trig(kind="winback"), merchant=expired).allow


def test_blocks_quarantined_merchant():
    store = ConversationStore()
    store.quarantine("m1", hours=6)
    assert decide(trig(), store=store).reason == "auto_reply_quarantined"


def test_blocks_when_conversation_already_open():
    store = ConversationStore()
    store.create("conv_t1", "m1", None, "t1", "vera")
    assert decide(trig(), store=store).reason == "open_conv_exists"


@pytest.mark.parametrize("consent,allowed", [
    ({"scope": ["recall_reminders"]}, True),
    ({"scope": ["appointment_reminders"]}, False),
    ({"scope": ["all"]}, True),
    ({"scope": ["promotional"]}, True),
    ({"scope": ["recall_reminders"], "opted_in": False}, False),
])
def test_customer_consent(consent, allowed):
    trigger = trig(kind="recall_due", scope="customer", customer_id="c1")
    assert decide(trigger, customer={"consent": consent}).allow is allowed


def test_customer_scope_requires_customer_context():
    trigger = trig(kind="recall_due", scope="customer", customer_id="c1")
    assert decide(trigger, customer=None).reason == "customer_context_missing"


def test_prioritize_orders_by_urgency_then_expiry_then_id():
    ordered = prioritize([
        trig(id="c", urgency=1, expires_at="2026-05-01T00:00:00Z"),
        trig(id="b", urgency=3, expires_at="2026-05-09T00:00:00Z"),
        trig(id="a", urgency=3, expires_at="2026-05-02T00:00:00Z"),
        trig(id="d", urgency=3, expires_at="2026-05-02T00:00:00Z"),
    ])
    assert [t["id"] for t in ordered] == ["a", "d", "b", "c"]
