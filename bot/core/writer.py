"""Writer: turns a decision brief plus the four contexts into the WhatsApp message."""
from __future__ import annotations

import json
import logging
from typing import Optional

from ..config import settings
from . import llm
from .constants import CTA_OPEN_ENDED, VALID_CTA
from .prompts import load_system_prompt
from .slimming import slim_category, slim_customer, slim_merchant, slim_trigger

logger = logging.getLogger("vera.writer")

REQUIRED_FIELDS = frozenset({"body", "cta", "suppression_key", "rationale"})


def build_user_prompt(decision_brief: dict, category: dict, merchant: dict, trigger: dict,
                      customer: Optional[dict], previous_sent_bodies: Optional[list[str]] = None) -> str:
    payload = {
        "decision_brief": decision_brief,
        "category": slim_category(category),
        "merchant": slim_merchant(merchant),
        "trigger": slim_trigger(trigger),
        "customer": slim_customer(customer),
        "previous_sent_bodies": previous_sent_bodies or [],
    }
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def normalize_message(out: dict, decision_brief: dict, trigger: dict) -> dict:
    msg = dict(out)
    msg["suppression_key"] = trigger.get("suppression_key", "") or ""
    if msg.get("cta") not in VALID_CTA:
        brief_cta = decision_brief.get("cta_shape")
        msg["cta"] = brief_cta if brief_cta in VALID_CTA else CTA_OPEN_ENDED
    msg.setdefault("rationale", decision_brief.get("decision_rationale", ""))
    msg.setdefault("body", "")
    return msg


async def write(decision_brief: dict, category: dict, merchant: dict, trigger: dict,
                customer: Optional[dict] = None,
                previous_sent_bodies: Optional[list[str]] = None) -> Optional[dict]:
    """Return ``{body, cta, suppression_key, rationale}`` or None on failure."""
    out = await llm.call_json(
        model=settings.llm_model_writer,
        system=load_system_prompt("writer"),
        user=build_user_prompt(decision_brief, category, merchant, trigger,
                               customer, previous_sent_bodies),
        timeout_s=settings.llm_timeout_s,
        max_tokens=600,
        temperature=0.0,
    )
    if not out:
        return None
    missing = REQUIRED_FIELDS - out.keys()
    if missing:
        logger.info("Writer output missing fields (defaults applied): %s", sorted(missing))
    return normalize_message(out, decision_brief, trigger)
