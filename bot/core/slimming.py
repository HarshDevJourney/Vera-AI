"""Trim the four context objects down to what the LLM prompts actually need."""
from __future__ import annotations

from typing import Optional


def slim_category(c: Optional[dict]) -> dict:
    if not c:
        return {}
    return {
        "slug": c.get("slug"),
        "voice": c.get("voice", {}),
        "offer_catalog": c.get("offer_catalog", []),
        "peer_stats": c.get("peer_stats", {}),
        "digest": c.get("digest", []),
        "seasonal_beats": c.get("seasonal_beats", []),
        "trend_signals": c.get("trend_signals", []),
        "patient_content_library": [
            {"id": p.get("id"), "title": p.get("title")}
            for p in (c.get("patient_content_library") or [])
        ],
    }


def slim_merchant(m: Optional[dict]) -> dict:
    if not m:
        return {}
    return {
        "merchant_id": m.get("merchant_id"),
        "category_slug": m.get("category_slug"),
        "identity": m.get("identity", {}),
        "subscription": m.get("subscription", {}),
        "performance": m.get("performance", {}),
        "offers": m.get("offers", []),
        "conversation_history": (m.get("conversation_history") or [])[-6:],
        "customer_aggregate": m.get("customer_aggregate", {}),
        "signals": m.get("signals", []),
        "review_themes": m.get("review_themes", []),
    }


def slim_trigger(t: Optional[dict]) -> dict:
    if not t:
        return {}
    return {
        "id": t.get("id"),
        "scope": t.get("scope"),
        "kind": t.get("kind"),
        "source": t.get("source"),
        "merchant_id": t.get("merchant_id"),
        "customer_id": t.get("customer_id"),
        "payload": t.get("payload", {}),
        "urgency": t.get("urgency"),
        "suppression_key": t.get("suppression_key"),
        "expires_at": t.get("expires_at"),
    }


def slim_customer(c: Optional[dict]) -> Optional[dict]:
    if not c:
        return None
    return {
        "customer_id": c.get("customer_id"),
        "merchant_id": c.get("merchant_id"),
        "identity": c.get("identity", {}),
        "relationship": c.get("relationship", {}),
        "state": c.get("state"),
        "preferences": c.get("preferences", {}),
        "consent": c.get("consent", {}),
    }
