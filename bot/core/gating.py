"""Trigger gating: decide whether a trigger may produce an outbound message.

Gates run in order and the first failure wins (reason strings are logged):

1. merchant context present      5. merchant not auto-reply quarantined
2. trigger not expired           6. no open conversation for this trigger
3. suppression-key dedup         7. customer consent (customer-scope triggers)
4. per-merchant 24h send cap     (and the subscription gate between 3 and 5)
"""
from __future__ import annotations

from datetime import UTC, datetime
from typing import NamedTuple, Optional

from ..config import settings
from .conversation import ConversationStore
from .utils import parse_iso

#: Trigger kinds still allowed when a merchant's subscription has expired.
WINBACK_KINDS = frozenset({"winback", "renewal_reminder", "subscription_lapse"})

#: Customer-scope trigger kind -> consent scope the customer must have granted.
REQUIRED_CONSENT_SCOPE = {
    "recall_due": "recall_reminders",
    "chronic_refill_due": "refill_reminders",
    "customer_lapsed_soft": "promotional",
    "wedding_package_followup": "bridal_package_followup",
    "post_visit_followup": "post_visit",
    "appointment_reminder": "appointment_reminders",
}


class GateDecision(NamedTuple):
    allow: bool
    reason: str


ALLOW = GateDecision(True, "allow")


def gate_decision(trigger: dict, merchant: Optional[dict], customer: Optional[dict],
                  conversations: ConversationStore, now: datetime) -> GateDecision:
    trigger_id = trigger.get("id", "")
    merchant_id = trigger.get("merchant_id", "")
    kind = trigger.get("kind", "")

    if not merchant:
        return GateDecision(False, "merchant_context_missing")

    expires_at = parse_iso(trigger.get("expires_at"))
    if expires_at and now >= expires_at:
        return GateDecision(False, "expired")

    window = (settings.research_digest_suppression_hours if kind == "research_digest"
              else settings.suppression_window_hours)
    if conversations.sent_recently(trigger.get("suppression_key", ""), hours=window):
        return GateDecision(False, "suppressed")

    if conversations.outbound_count_24h(merchant_id) >= settings.max_outbound_per_merchant_24h:
        return GateDecision(False, "rate_capped_24h")

    status = ((merchant.get("subscription") or {}).get("status") or "").lower()
    if status == "expired" and kind not in WINBACK_KINDS:
        return GateDecision(False, "subscription_expired_non_winback")

    if conversations.is_quarantined(merchant_id):
        return GateDecision(False, "auto_reply_quarantined")

    if conversations.open_conv_for_trigger(trigger_id):
        return GateDecision(False, "open_conv_exists")  # handled via /v1/reply

    if trigger.get("scope") == "customer":
        return _check_customer_consent(trigger, customer, kind)

    return ALLOW


def _check_customer_consent(trigger: dict, customer: Optional[dict], kind: str) -> GateDecision:
    if not trigger.get("customer_id") or not customer:
        return GateDecision(False, "customer_context_missing")
    consent = customer.get("consent") or {}
    if not consent.get("opted_in", True):
        return GateDecision(False, "customer_opted_out")
    required = REQUIRED_CONSENT_SCOPE.get(kind)
    granted = consent.get("scope") or []
    # A blanket "all" or "promotional" grant satisfies any specific scope.
    if required and not {required, "all", "promotional"} & set(granted):
        return GateDecision(False, f"missing_consent_scope:{required}")
    return ALLOW


def prioritize(triggers: list[dict]) -> list[dict]:
    """Order by urgency (desc), then expiry (soonest first), then id for stability."""
    far_future = datetime.max.replace(tzinfo=UTC)

    def sort_key(t: dict):
        return (-int(t.get("urgency", 0) or 0),
                parse_iso(t.get("expires_at")) or far_future,
                t.get("id", ""))

    return sorted(triggers, key=sort_key)
