"""Enumerations and literals shared across the pipeline."""
from __future__ import annotations

from enum import StrEnum

CTA_YES_NO = "yes_no"
CTA_OPEN_ENDED = "open_ended"
CTA_NONE = "none"
VALID_CTA = frozenset({CTA_YES_NO, CTA_OPEN_ENDED, CTA_NONE})

SEND_AS_VERA = "vera"
SEND_AS_MERCHANT = "merchant_on_behalf"
VALID_SEND_AS = frozenset({SEND_AS_VERA, SEND_AS_MERCHANT})

VALID_LEVERS = frozenset({
    "specificity", "loss_aversion", "social_proof", "effort_externalization",
    "curiosity", "reciprocity", "asking_merchant", "loss_aversion_inverted",
})


class Intent(StrEnum):
    """Classification of an inbound merchant/customer reply."""

    AUTO_REPLY = "auto_reply"
    HARD_NO = "hard_no"
    EXPLICIT_YES = "explicit_yes"
    LATER = "later"
    OFF_TOPIC = "off_topic"
    ENGAGED = "engaged"


class ConvState(StrEnum):
    SENT = "SENT"
    ENGAGED = "ENGAGED"
    QUALIFYING = "QUALIFYING"
    ACTION = "ACTION"
    AUTO_REPLY_PROBED = "AUTO_REPLY_PROBED"
    WAITING = "WAITING"
    ENDED = "ENDED"
