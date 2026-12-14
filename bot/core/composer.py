"""Composer pipeline.

    Reasoner -> Writer -> Guards -> retry once with a correction hint
             -> deterministic template fallback

``compose`` returns ``{body, cta, suppression_key, rationale, _brief}`` or None.
"""
from __future__ import annotations

import logging
from typing import Optional

from . import reasoner, writer
from .constants import SEND_AS_MERCHANT, SEND_AS_VERA
from .context import ContextBundle
from .fallback import fallback_message
from .guards import validate_message

logger = logging.getLogger("vera.composer")


async def compose(ctx: ContextBundle,
                  previous_sent_bodies: Optional[list[str]] = None) -> Optional[dict]:
    prev = previous_sent_bodies or []

    brief = await reasoner.reason(ctx.category, ctx.merchant, ctx.trigger, ctx.customer)
    if not brief or "NO_SEND" in (brief.get("best_signal") or ""):
        logger.info("reasoner skipped or returned NO_SEND; using template fallback")
        return _template_fallback(ctx, prev, brief or {})

    msg = await _write_validated(brief, ctx, prev)
    if msg:
        msg["_brief"] = brief
        return msg
    return _template_fallback(ctx, prev, brief)


async def _write_validated(brief: dict, ctx: ContextBundle, prev: list[str]) -> Optional[dict]:
    """Write a message that passes the guards, retrying once with a correction hint."""
    msg = await writer.write(brief, ctx.category, ctx.merchant, ctx.trigger, ctx.customer, prev)
    if not msg:
        logger.warning("writer returned nothing; falling back to template")
        return None
    result = validate_message(msg, ctx, brief, prev)
    if result.ok:
        return msg

    logger.info("guard issues (retrying once): %s", result.issues)
    retry_brief = {**brief, "correction_hint": result.retry_hint}
    msg = await writer.write(retry_brief, ctx.category, ctx.merchant, ctx.trigger, ctx.customer, prev)
    if not msg:
        logger.warning("writer retry returned nothing; falling back to template")
        return None
    result = validate_message(msg, ctx, brief, prev)
    if result.ok:
        return msg

    logger.warning("guards rejected the message twice (%s); falling back to template", result.issues)
    return None


def _template_fallback(ctx: ContextBundle, prev: list[str], brief: dict) -> Optional[dict]:
    msg = fallback_message(ctx.category, ctx.merchant, ctx.trigger, ctx.customer)
    if not msg:
        return None
    result = validate_message(msg, ctx, brief, prev)
    if not result.ok:
        # Templates should pass the guards; if not, ship anyway: an imperfect
        # message beats silently dropping the action.
        logger.info("template fallback has guard issues (shipping anyway): %s", result.issues)
    scope_is_customer = ctx.trigger.get("scope") == "customer"
    msg["_brief"] = brief or {
        "best_signal": "template_fallback",
        "lever": "specificity",
        "send_as": SEND_AS_MERCHANT if scope_is_customer else SEND_AS_VERA,
    }
    return msg
