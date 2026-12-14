"""Conversation state machine plus the rate, suppression and quarantine ledgers."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from threading import RLock
from typing import Optional

from .constants import ConvState
from .utils import now_iso, utcnow


@dataclass
class Turn:
    from_role: str  # "vera" | "merchant_on_behalf" | "merchant" | "customer"
    body: str
    ts: str
    turn_number: int = 0


@dataclass
class Conversation:
    conv_id: str
    merchant_id: str
    customer_id: Optional[str]
    trigger_id: str
    send_as: str
    state: ConvState = ConvState.SENT
    turns: list[Turn] = field(default_factory=list)
    sent_bodies: list[str] = field(default_factory=list)  # ordered, de-duplicated
    auto_reply_count: int = 0
    off_topic_redirected: bool = False
    received_bodies_seen: dict[str, int] = field(default_factory=dict)
    last_outbound_ts: Optional[str] = None
    ended_at: Optional[str] = None
    end_reason: str = ""


class ConversationStore:
    """Thread-safe, in-memory. State is lost on restart (run a single worker)."""

    def __init__(self) -> None:
        self._convs: dict[str, Conversation] = {}
        self._open_by_trigger: dict[str, str] = {}
        self._sent_suppression: dict[str, datetime] = {}
        self._outbound_log: dict[str, list[datetime]] = {}
        self._quarantined_until: dict[str, datetime] = {}
        self._lock = RLock()

    # ---- conversation lifecycle -----------------------------------------
    def get(self, conv_id: str) -> Optional[Conversation]:
        with self._lock:
            return self._convs.get(conv_id)

    def create(self, conv_id: str, merchant_id: str, customer_id: Optional[str],
               trigger_id: str, send_as: str) -> Conversation:
        with self._lock:
            conv = Conversation(conv_id=conv_id, merchant_id=merchant_id,
                                customer_id=customer_id, trigger_id=trigger_id,
                                send_as=send_as)
            self._convs[conv_id] = conv
            self._open_by_trigger[trigger_id] = conv_id
            return conv

    def record_outbound(self, conv: Conversation, body: str, ts: Optional[str] = None) -> None:
        ts = ts or now_iso()
        with self._lock:
            conv.turns.append(Turn(conv.send_as, body, ts, turn_number=len(conv.turns) + 1))
            stripped = body.strip()
            if stripped not in conv.sent_bodies:
                conv.sent_bodies.append(stripped)
            conv.last_outbound_ts = ts
            self._outbound_log.setdefault(conv.merchant_id, []).append(utcnow())

    def record_inbound(self, conv: Conversation, from_role: str, body: str,
                       ts: str, turn_number: int) -> None:
        with self._lock:
            conv.turns.append(Turn(from_role, body, ts, turn_number))
            key = body.strip().lower()
            conv.received_bodies_seen[key] = conv.received_bodies_seen.get(key, 0) + 1

    def times_seen(self, conv: Conversation, body: str) -> int:
        """How many times this exact inbound body has already been received."""
        with self._lock:
            return conv.received_bodies_seen.get(body.strip().lower(), 0)

    def end(self, conv: Conversation, reason: str = "") -> None:
        with self._lock:
            conv.state = ConvState.ENDED
            conv.end_reason = reason
            conv.ended_at = now_iso()
            self._open_by_trigger.pop(conv.trigger_id, None)

    def open_conv_for_trigger(self, trigger_id: str) -> Optional[str]:
        with self._lock:
            conv_id = self._open_by_trigger.get(trigger_id)
            if conv_id is None:
                return None
            conv = self._convs.get(conv_id)
            if conv is None or conv.state == ConvState.ENDED:
                self._open_by_trigger.pop(trigger_id, None)
                return None
            return conv_id

    # ---- suppression / rate / quarantine --------------------------------
    def sent_recently(self, suppression_key: str, hours: int = 48) -> bool:
        if not suppression_key:
            return False
        with self._lock:
            sent_at = self._sent_suppression.get(suppression_key)
        return sent_at is not None and (utcnow() - sent_at) < timedelta(hours=hours)

    def mark_sent(self, suppression_key: str) -> None:
        if suppression_key:
            with self._lock:
                self._sent_suppression[suppression_key] = utcnow()

    def outbound_count_24h(self, merchant_id: str) -> int:
        cutoff = utcnow() - timedelta(hours=24)
        with self._lock:
            recent = [t for t in self._outbound_log.get(merchant_id, []) if t >= cutoff]
            self._outbound_log[merchant_id] = recent
            return len(recent)

    def quarantine(self, merchant_id: str, hours: int) -> None:
        with self._lock:
            self._quarantined_until[merchant_id] = utcnow() + timedelta(hours=hours)

    def is_quarantined(self, merchant_id: str) -> bool:
        with self._lock:
            until = self._quarantined_until.get(merchant_id)
            if until is None:
                return False
            if utcnow() >= until:
                del self._quarantined_until[merchant_id]
                return False
            return True

    # ---- introspection / reset ------------------------------------------
    def stats(self) -> dict:
        with self._lock:
            return {
                "conversations": len(self._convs),
                "open_triggers": len(self._open_by_trigger),
                "suppression_keys": len(self._sent_suppression),
                "quarantined_merchants": len(self._quarantined_until),
                "sample_suppression": list(self._sent_suppression)[:5],
            }

    def clear(self) -> None:
        with self._lock:
            self._convs.clear()
            self._open_by_trigger.clear()
            self._sent_suppression.clear()
            self._outbound_log.clear()
            self._quarantined_until.clear()
