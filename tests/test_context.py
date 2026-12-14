"""Context resolution helpers and logging."""
import json
import logging

from bot.core.context import (
    category_slug_for,
    resolve_for_conversation,
    resolve_for_trigger,
    synthesize_customer,
    with_id,
)
from bot.core.store import ContextStore
from bot.logging_config import JsonFormatter


def test_with_id_only_adds_missing_ids():
    assert with_id({"a": 1}, "t") == {"a": 1, "id": "t"}
    assert with_id({"id": "orig"}, "t") == {"id": "orig"}


def test_category_slug_resolution_order():
    assert category_slug_for({"payload": {"category": "gyms"}}, {"category_slug": "salons"}) == "gyms"
    assert category_slug_for({}, {"category_slug": "salons"}) == "salons"
    assert category_slug_for({}, {"identity": {"vertical": "dentists"}}) == "dentists"
    assert category_slug_for({}, {}) is None


def test_synthesized_customer_name_comes_from_the_id():
    assert synthesize_customer("c_001_priya_for_m001")["identity"]["name"] == "Priya"
    assert synthesize_customer("weird")["identity"]["name"] == "there"


def test_resolve_for_trigger_reports_what_is_missing():
    s = ContextStore()
    assert resolve_for_trigger(s, "t")[1] == "trigger_not_pushed"
    s.upsert("trigger", "t", 1, {"merchant_id": "m"})
    assert resolve_for_trigger(s, "t")[1] == "merchant_not_in_store:m"
    s.upsert("merchant", "m", 1, {"category_slug": "gyms"})
    assert resolve_for_trigger(s, "t")[1] == "category_not_in_store:gyms"
    s.upsert("category", "gyms", 1, {"slug": "gyms"})
    bundle, reason = resolve_for_trigger(s, "t")
    assert reason == "ok" and bundle.trigger["id"] == "t" and bundle.customer is None


def test_resolve_for_trigger_synthesizes_missing_customer():
    s = ContextStore()
    s.upsert("trigger", "t", 1, {"merchant_id": "m", "customer_id": "c_9_asha_for_m", "scope": "customer"})
    s.upsert("merchant", "m", 1, {"category_slug": "gyms"})
    s.upsert("category", "gyms", 1, {})
    s.upsert("category", "gyms", 2, {"slug": "gyms"})
    bundle, _ = resolve_for_trigger(s, "t")
    assert bundle.customer["identity"]["name"] == "Asha"


def test_resolve_for_conversation_is_lenient(stores):
    from bot.core.conversation import ConversationStore
    conv = ConversationStore().create("c", "m_missing", None, "t_missing", "vera")
    bundle = resolve_for_conversation(ContextStore(), conv)
    assert bundle.merchant == {} and bundle.category == {} and bundle.trigger == {"id": "t_missing"}


def test_json_log_lines_are_valid_json_even_with_quotes():
    record = logging.LogRecord("vera.x", logging.INFO, __file__, 1, 'said "hi" {braces}', None, None)
    parsed = json.loads(JsonFormatter().format(record))
    assert parsed["msg"] == 'said "hi" {braces}' and parsed["lvl"] == "INFO"
