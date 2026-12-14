"""Resolve the four context layers (category, merchant, trigger, customer).

This logic used to be copy-pasted in the tick, reply and debug handlers.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from .conversation import Conversation
from .store import ContextStore


@dataclass
class ContextBundle:
    category: dict
    merchant: dict
    trigger: dict
    customer: Optional[dict] = None


def with_id(payload: dict, object_id: str) -> dict:
    """Triggers are sometimes stored without their own ``id`` field."""
    return payload if "id" in payload else {**payload, "id": object_id}


def category_slug_for(trigger: dict, merchant: dict) -> Optional[str]:
    slug = (trigger.get("payload") or {}).get("category")
    if slug:
        return slug
    if merchant.get("category_slug"):
        return merchant["category_slug"]
    identity = merchant.get("identity") or {}
    return identity.get("category") or identity.get("vertical")


def synthesize_customer(customer_id: str) -> dict:
    """Build a minimal customer record when the harness didn't push one.

    Customer ids follow the pattern ``c_NNN_<name>_for_<merchant_id>``.
    """
    parts = customer_id.split("_")
    name = parts[2].capitalize() if len(parts) >= 3 else ""
    return {
        "identity": {"id": customer_id, "name": name or "there"},
        "consent": {"scope": ["recall_reminders", "marketing", "transactional"]},
        "preferences": {},
        "history": {},
    }


def resolve_for_trigger(store: ContextStore, trigger_id: str) -> tuple[Optional[ContextBundle], str]:
    """Strict lookup used when composing a proactive message.

    Returns ``(bundle, "ok")`` or ``(None, reason)`` describing what is missing.
    """
    raw = store.get("trigger", trigger_id)
    if not raw:
        return None, "trigger_not_pushed"
    trigger = with_id(raw, trigger_id)

    merchant_id = trigger.get("merchant_id")
    if not merchant_id:
        return None, "trigger_without_merchant"
    merchant = store.get("merchant", merchant_id)
    if not merchant:
        return None, f"merchant_not_in_store:{merchant_id}"

    customer = None
    customer_id = trigger.get("customer_id")
    if customer_id:
        customer = store.get("customer", customer_id) or synthesize_customer(customer_id)

    slug = category_slug_for(trigger, merchant)
    category = store.get("category", slug) if slug else None
    if not category:
        return None, f"category_not_in_store:{slug}"

    return ContextBundle(category, merchant, trigger, customer), "ok"


def resolve_for_conversation(store: ContextStore, conv: Conversation) -> ContextBundle:
    """Lenient lookup used while replying: missing pieces become empty dicts."""
    trigger = with_id(store.get("trigger", conv.trigger_id) or {}, conv.trigger_id)
    merchant = store.get("merchant", conv.merchant_id) or {}
    slug = category_slug_for(trigger, merchant)
    category = (store.get("category", slug) if slug else None) or {}
    customer = store.get("customer", conv.customer_id) if conv.customer_id else None
    return ContextBundle(category, merchant, trigger, customer)
