"""LLM responder for ``/v1/reply`` (used for ``engaged``, ``off_topic`` and ``explicit_yes``)."""
from __future__ import annotations

import json
import logging
from typing import Optional

from ..config import settings
from . import llm
from .context import ContextBundle
from .conversation import Conversation
from .prompts import load_system_prompt
from .slimming import slim_category, slim_customer, slim_merchant, slim_trigger

logger = logging.getLogger("vera.responder")

MAX_TURNS_IN_PROMPT = 6
MAX_SENT_BODIES_IN_PROMPT = 3


def _slim_conversation(conv: Conversation) -> dict:
    return {
        "state": str(conv.state),
        "send_as": conv.send_as,
        "turns": [
            {"from_role": t.from_role, "body": t.body, "turn_number": t.turn_number}
            for t in conv.turns[-MAX_TURNS_IN_PROMPT:]
        ],
        "sent_bodies": conv.sent_bodies[-MAX_SENT_BODIES_IN_PROMPT:],  # anti-repeat
    }


async def respond(conv: Conversation, intent: str, last_inbound: str,
                  ctx: ContextBundle) -> Optional[dict]:
    payload = {
        "conversation": _slim_conversation(conv),
        "intent": str(intent),
        "last_inbound": last_inbound,
        "category": slim_category(ctx.category),
        "merchant": slim_merchant(ctx.merchant),
        "trigger": slim_trigger(ctx.trigger),
        "customer": slim_customer(ctx.customer),
    }
    out = await llm.call_json(
        model=settings.llm_model_responder,
        system=load_system_prompt("responder"),
        user=json.dumps(payload, ensure_ascii=False),
        timeout_s=settings.llm_timeout_s,
        max_tokens=500,
        temperature=0.0,
    )
    if not out:
        logger.warning("responder LLM returned nothing")
        return None
    out.setdefault("body", "")
    out.setdefault("rationale", "")
    return out
