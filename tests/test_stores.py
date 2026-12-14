"""ContextStore and ConversationStore behaviour."""
from datetime import timedelta

from bot.core import conversation as conv_mod
from bot.core.constants import ConvState
from bot.core.conversation import ConversationStore
from bot.core.store import ContextStore
from bot.core.utils import utcnow


def test_context_store_versioning():
    s = ContextStore()
    assert s.upsert("merchant", "m1", 1, {"a": 1}).accepted
    stale = s.upsert("merchant", "m1", 1, {"a": 2})
    assert not stale.accepted and stale.current_version == 1
    newer = s.upsert("merchant", "m1", 2, {"a": 3})
    assert newer.accepted and newer.ack_id == "ack_m1_v2"
    assert s.get("merchant", "m1") == {"a": 3}


def test_context_store_scopes_are_independent_and_counted():
    s = ContextStore()
    s.upsert("merchant", "x", 1, {})
    s.upsert("customer", "x", 1, {})
    assert s.counts() == {"category": 0, "merchant": 1, "customer": 1, "trigger": 0}
    assert s.ids("merchant") == ["x"]
    assert s.get("merchant", None) is None


def test_context_store_clear():
    s = ContextStore()
    s.upsert("trigger", "t", 1, {})
    s.clear()
    assert s.get("trigger", "t") is None


def _conv(store: ConversationStore, trigger_id="t1", merchant_id="m1"):
    return store.create(f"conv_{trigger_id}", merchant_id, None, trigger_id, "vera")


def test_outbound_recording_dedups_bodies_and_counts_rate():
    store = ConversationStore()
    c = _conv(store)
    store.record_outbound(c, "hello")
    store.record_outbound(c, "hello")
    assert c.sent_bodies == ["hello"]
    assert len(c.turns) == 2
    assert store.outbound_count_24h("m1") == 2


def test_outbound_log_expires_after_24h():
    store = ConversationStore()
    c = _conv(store)
    store.record_outbound(c, "hi")
    store._outbound_log["m1"][0] = utcnow() - timedelta(hours=25)
    assert store.outbound_count_24h("m1") == 0


def test_suppression_window():
    store = ConversationStore()
    assert not store.sent_recently("k")
    store.mark_sent("k")
    assert store.sent_recently("k", hours=48)
    store._sent_suppression["k"] = utcnow() - timedelta(hours=49)
    assert not store.sent_recently("k", hours=48)
    assert not store.sent_recently("", hours=48)


def test_quarantine_expires():
    store = ConversationStore()
    store.quarantine("m1", hours=6)
    assert store.is_quarantined("m1")
    store._quarantined_until["m1"] = utcnow() - timedelta(seconds=1)
    assert not store.is_quarantined("m1")


def test_open_conversation_lifecycle():
    store = ConversationStore()
    c = _conv(store)
    assert store.open_conv_for_trigger("t1") == c.conv_id
    store.end(c, reason="done")
    assert c.state == ConvState.ENDED and c.end_reason == "done"
    assert store.open_conv_for_trigger("t1") is None


def test_times_seen_counts_normalised_inbound_bodies():
    store = ConversationStore()
    c = _conv(store)
    assert store.times_seen(c, "Hi") == 0
    store.record_inbound(c, "merchant", " Hi ", "ts", 1)
    assert store.times_seen(c, "hi") == 1


def test_stats_and_clear():
    store = ConversationStore()
    _conv(store)
    store.mark_sent("k")
    assert store.stats()["conversations"] == 1
    store.clear()
    assert store.stats()["conversations"] == 0 and store.stats()["suppression_keys"] == 0


def test_conversation_module_has_no_stray_singleton():
    # State must be injected via bot.api.deps, not a module-level global.
    assert not hasattr(conv_mod, "conv_store")
