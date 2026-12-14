"""``POST /v1/tick``: pick eligible triggers, compose messages, return actions.

Flow
----
1. **Select**: walk triggers in priority order; resolve their contexts; apply the
   gates; stop once ``MAX_ACTIONS_PER_TICK`` triggers are selected. Gating happens
   *before* the cap, so blocked high-urgency triggers never crowd out eligible ones.
2. **Compose**: run the LLM pipeline for the selected triggers in parallel, bounded
   by a concurrency limit and an overall time budget.
3. **Commit**: only for messages that actually finished in time, create the
   conversation and update the ledgers. Timed-out work leaves no side effects.
"""
from __future__ import annotations

import asyncio
import logging
from collections import Counter
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends

from ..config import settings
from ..core.composer import compose
from ..core.constants import SEND_AS_MERCHANT, SEND_AS_VERA
from ..core.context import ContextBundle, resolve_for_trigger, with_id
from ..core.conversation import ConversationStore
from ..core.gating import gate_decision, prioritize
from ..core.schemas import Action, TickBody, TickResponse
from ..core.store import ContextStore
from ..core.utils import parse_iso, utcnow
from .deps import get_context_store, get_conversation_store

router = APIRouter(tags=["tick"])
logger = logging.getLogger("vera.tick")


def _conv_id_for(trigger_id: str) -> str:
    return f"conv_{trigger_id}"


def _template_name(trigger: dict) -> str:
    return f"vera_{trigger.get('kind', 'generic')}_v1"


def _split_body(body: str) -> list[str]:
    """Split a body into at most two chunks for ``template_params`` (cosmetic)."""
    parts = [p.strip() for p in body.split(". ") if p.strip()]
    if len(parts) <= 1:
        return [body]
    return [parts[0] + ".", ". ".join(parts[1:])]


def select_candidates(store: ContextStore, conversations: ConversationStore,
                      trigger_ids: list[str], now: datetime) -> list[ContextBundle]:
    """Steps 1: resolve + gate triggers in priority order, up to the per-tick cap."""
    triggers = [with_id(payload, tid) for tid in trigger_ids
                if (payload := store.get("trigger", tid))]

    selected: list[ContextBundle] = []
    picked_per_merchant: Counter[str] = Counter()
    picked_keys: set[str] = set()

    for trigger in prioritize(triggers):
        if len(selected) >= max(0, settings.max_actions_per_tick):
            break
        trigger_id = trigger["id"]

        ctx, reason = resolve_for_trigger(store, trigger_id)
        if ctx is None:
            logger.info("skip %s: %s", trigger_id, reason)
            continue

        decision = gate_decision(ctx.trigger, ctx.merchant, ctx.customer, conversations, now)
        if not decision.allow:
            logger.info("skip %s: gate=%s", trigger_id, decision.reason)
            continue

        merchant_id = ctx.trigger["merchant_id"]
        sent_plus_pending = conversations.outbound_count_24h(merchant_id) + picked_per_merchant[merchant_id]
        if sent_plus_pending >= settings.max_outbound_per_merchant_24h:
            logger.info("skip %s: gate=rate_capped_this_tick", trigger_id)
            continue

        key = ctx.trigger.get("suppression_key") or ""
        if key and key in picked_keys:
            logger.info("skip %s: gate=duplicate_suppression_key_in_tick", trigger_id)
            continue

        selected.append(ctx)
        picked_per_merchant[merchant_id] += 1
        if key:
            picked_keys.add(key)
    return selected


async def compose_all(selected: list[ContextBundle]) -> list[tuple[ContextBundle, dict]]:
    """Step 2: compose in parallel; return only the messages that finished in time."""
    if not selected:
        return []
    semaphore = asyncio.Semaphore(max(1, settings.llm_max_concurrency))

    async def _bounded(ctx: ContextBundle) -> Optional[dict]:
        async with semaphore:
            return await compose(ctx)

    tasks = [asyncio.create_task(_bounded(ctx)) for ctx in selected]
    _, pending = await asyncio.wait(tasks, timeout=max(1.0, settings.tick_budget_s))
    if pending:
        logger.warning("tick budget %.1fs exceeded; dropping %d unfinished compose(s)",
                       settings.tick_budget_s, len(pending))
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)

    results: list[tuple[ContextBundle, dict]] = []
    for ctx, task in zip(selected, tasks, strict=True):
        if task in pending or task.cancelled():
            continue
        if task.exception() is not None:
            logger.warning("compose failed for %s: %r", ctx.trigger.get("id"), task.exception())
            continue
        message = task.result()
        if message:
            results.append((ctx, message))
    return results


def commit_action(ctx: ContextBundle, message: dict, conversations: ConversationStore) -> Action:
    """Step 3: open the conversation, update ledgers, build the API action."""
    trigger = ctx.trigger
    trigger_id, merchant_id = trigger["id"], trigger["merchant_id"]
    customer_id = trigger.get("customer_id")

    brief = message.get("_brief") or {}
    default_send_as = SEND_AS_MERCHANT if trigger.get("scope") == "customer" else SEND_AS_VERA
    send_as = brief.get("send_as") or default_send_as
    suppression_key = message.get("suppression_key") or trigger.get("suppression_key", "")

    conv = conversations.create(_conv_id_for(trigger_id), merchant_id, customer_id, trigger_id, send_as)
    conversations.record_outbound(conv, message["body"])
    conversations.mark_sent(suppression_key)

    return Action(
        conversation_id=conv.conv_id,
        merchant_id=merchant_id,
        customer_id=customer_id,
        send_as=send_as,
        trigger_id=trigger_id,
        template_name=_template_name(trigger),
        template_params=_split_body(message["body"]),
        body=message["body"],
        cta=message.get("cta", "none"),
        suppression_key=suppression_key,
        rationale=message.get("rationale", ""),
    )


@router.post("/v1/tick", response_model=TickResponse)
async def tick(body: TickBody,
               store: ContextStore = Depends(get_context_store),
               conversations: ConversationStore = Depends(get_conversation_store)):
    now = parse_iso(body.now) or utcnow()
    selected = select_candidates(store, conversations, body.available_triggers, now)
    composed = await compose_all(selected)
    return TickResponse(actions=[commit_action(ctx, msg, conversations) for ctx, msg in composed])
