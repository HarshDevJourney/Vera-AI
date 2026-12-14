"""Reasoner: picks the best signal, lever and CTA from the four contexts.

Produces a structured *decision brief* that the Writer consumes.
"""
from __future__ import annotations

import json
import logging
from typing import Optional

from ..config import settings
from . import llm
from .constants import CTA_OPEN_ENDED, SEND_AS_MERCHANT, SEND_AS_VERA, VALID_CTA, VALID_LEVERS, VALID_SEND_AS
from .prompts import load_framings, load_system_prompt
from .slimming import slim_category, slim_customer, slim_merchant, slim_trigger

logger = logging.getLogger("vera.reasoner")

REQUIRED_FIELDS = frozenset({
    "best_signal", "signal_source", "lever", "do_not_do",
    "cta_shape", "send_as", "decision_rationale",
})


def build_user_prompt(category: dict, merchant: dict, trigger: dict,
                      customer: Optional[dict]) -> str:
    framings = load_framings()
    payload = {
        "framing": framings.get(trigger.get("kind", ""), framings.get("default", "")),
        "category": slim_category(category),
        "merchant": slim_merchant(merchant),
        "trigger": slim_trigger(trigger),
        "customer": slim_customer(customer),
    }
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def normalize_brief(brief: dict, trigger: dict) -> dict:
    """Coerce the model output into the shape downstream code relies on."""
    out = dict(brief)
    if trigger.get("scope") == "customer":
        out["send_as"] = SEND_AS_MERCHANT
    elif out.get("send_as") not in VALID_SEND_AS:
        out["send_as"] = SEND_AS_VERA
    if out.get("lever") not in VALID_LEVERS:
        out["lever"] = "specificity"
    if out.get("cta_shape") not in VALID_CTA:
        out["cta_shape"] = CTA_OPEN_ENDED
    for key in REQUIRED_FIELDS:
        out.setdefault(key, "")
    return out


async def reason(category: dict, merchant: dict, trigger: dict,
                 customer: Optional[dict] = None) -> Optional[dict]:
    """Return a decision brief, or None if the LLM call fails entirely."""
    brief = await llm.call_json(
        model=settings.llm_model_reasoner,
        system=load_system_prompt("reasoner"),
        user=build_user_prompt(category, merchant, trigger, customer),
        timeout_s=settings.llm_timeout_s,
        max_tokens=500,
        temperature=0.0,
    )
    if not brief:
        return None
    missing = REQUIRED_FIELDS - brief.keys()
    if missing:
        logger.info("Reasoner output missing fields (defaults applied): %s", sorted(missing))
    return normalize_brief(brief, trigger)
