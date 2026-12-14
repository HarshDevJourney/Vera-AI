"""``POST /v1/reply``: classify an inbound message and decide send / wait / end.

Deterministic paths (no LLM): hard-no, later, auto-reply, orphan conversations.
LLM paths: explicit-yes (action mode), off-topic (one redirect) and engaged freeform.
"""
from __future__ import annotations

import logging
from typing import Optional

from fastapi import APIRouter, Depends

from ..config import settings
from ..core import intent as intent_mod
from ..core.constants import CTA_NONE, CTA_OPEN_ENDED, CTA_YES_NO, VALID_CTA, ConvState, Intent
from ..core.context import resolve_for_conversation
from ..core.conversation import Conversation, ConversationStore
from ..core.guards import validate_message
from ..core.responder import respond
from ..core.schemas import ReplyBody, ReplyEndResponse, ReplySendResponse, ReplyWaitResponse
from ..core.store import ContextStore
from .deps import get_context_store, get_conversation_store

router = APIRouter(tags=["reply"])
logger = logging.getLogger("vera.reply")

# Back-off durations (seconds).
ORPHAN_WAIT_S = 3600
LATER_WAIT_S = 1800
AUTO_REPLY_BACKOFF_S = 4 * 3600
LLM_UNAVAILABLE_WAIT_S = 300

AUTO_REPLY_PROBE = ("{salutation}looks like that was an auto-reply. When you read this yourself, "
                    "reply YES and I will send the one-minute version directly.")
OFF_TOPIC_REDIRECT = ("{salutation}that question is outside my scope, your CA can help there. "
                      "Should we go back and finish what we started?")
ACTION_ACK = "Done. Preparing the next step now, you'll have an update in 1 to 2 minutes."


def _send(body: str, cta: str, rationale: str) -> dict:
    return ReplySendResponse(body=body, cta=cta, rationale=rationale).model_dump()


def _wait(seconds: int, rationale: str) -> dict:
    return ReplyWaitResponse(wait_seconds=seconds, rationale=rationale).model_dump()


def _end(rationale: str) -> dict:
    return ReplyEndResponse(rationale=rationale).model_dump()


def _salutation(merchant: dict) -> str:
    owner = (merchant.get("identity") or {}).get("owner_first_name") or ""
    return f"{owner}, " if owner else ""


@router.post("/v1/reply")
async def reply(body: ReplyBody,
                store: ContextStore = Depends(get_context_store),
                conversations: ConversationStore = Depends(get_conversation_store)):
    conv = conversations.get(body.conversation_id)

    if conv is None and body.merchant_id and store.get("merchant", body.merchant_id):
        # Reply on a conversation we have no record of (e.g. bot restarted, or an external
        # judge opens it): adopt it for a known merchant so the intent logic still applies.
        conv = conversations.create(body.conversation_id, body.merchant_id, body.customer_id,
                                    f"adopted:{body.conversation_id}", "vera")
        logger.info("adopted unknown conversation_id=%s for merchant=%s", body.conversation_id, body.merchant_id)

    if conv is None:  # no record and no known merchant to attach it to: ignore for now
        logger.info("reply on unknown conversation_id=%s; waiting", body.conversation_id)
        return _wait(ORPHAN_WAIT_S, f"No record of conversation {body.conversation_id}; deferring 1h.")
    if conv.state == ConvState.ENDED:
        return _end("Conversation already ended; ignoring further inbound.")

    intent, reason = intent_mod.classify(body.message, repeat_count=conversations.times_seen(conv, body.message))
    logger.info("conv=%s intent=%s (%s)", conv.conv_id, intent, reason)
    conversations.record_inbound(conv, body.from_role, body.message, body.received_at, body.turn_number)

    if intent == Intent.HARD_NO:
        conversations.end(conv, reason="hard_no")
        return _end("Merchant explicitly opted out. Closing conversation.")

    if intent == Intent.LATER:
        conv.state = ConvState.WAITING
        return _wait(LATER_WAIT_S, "Merchant asked to talk later. Backing off 30 minutes.")

    if intent == Intent.AUTO_REPLY:
        return _handle_auto_reply(conv, store, conversations)

    if intent == Intent.OFF_TOPIC:
        return await _handle_off_topic(conv, body, store, conversations)

    if intent == Intent.EXPLICIT_YES:
        conv.state = ConvState.ACTION
        sent = await _llm_reply(conv, intent, body, store, conversations,
                                default_cta=CTA_YES_NO, default_rationale="Explicit yes; delivering next step.")
        return sent or _record_and_send(conversations, conv, ACTION_ACK, CTA_NONE,
                                        "LLM unavailable; sending action-mode acknowledgement.")

    # ENGAGED freeform
    conv.state = ConvState.ENGAGED
    sent = await _llm_reply(conv, intent, body, store, conversations,
                            default_cta=CTA_OPEN_ENDED, default_rationale="Engaged freeform; staying on mission.")
    return sent or _wait(LLM_UNAVAILABLE_WAIT_S,
                         "LLM unavailable for engaged reply; brief 5-min wait then re-engage.")


# --------------------------------------------------------------------------- handlers

def _handle_auto_reply(conv: Conversation, store: ContextStore, conversations: ConversationStore) -> dict:
    conv.auto_reply_count += 1

    if conv.auto_reply_count == 1:  # probe once for a human
        salutation = _salutation(store.get("merchant", conv.merchant_id) or {})
        conv.state = ConvState.AUTO_REPLY_PROBED
        return _record_and_send(conversations, conv, AUTO_REPLY_PROBE.format(salutation=salutation), CTA_YES_NO,
                                "First canned auto-reply detected; sending one human-eyes probe before backing off.")

    if conv.auto_reply_count == 2:
        return _wait(AUTO_REPLY_BACKOFF_S, "Auto-reply observed twice. Backing off 4 hours to wait for owner.")

    conversations.quarantine(conv.merchant_id, hours=settings.auto_reply_quarantine_hours)
    conversations.end(conv, reason="repeated_auto_reply")
    return _end(f"Repeated auto-reply with no owner engagement; closing and quarantining merchant "
                f"for {settings.auto_reply_quarantine_hours}h.")


async def _handle_off_topic(conv: Conversation, body: ReplyBody, store: ContextStore,
                            conversations: ConversationStore) -> dict:
    if conv.off_topic_redirected:  # second off-topic message: stop politely
        conversations.end(conv, reason="off_topic_persistent")
        return _end("Merchant persistently off-topic after a redirect; closing thread.")

    conv.off_topic_redirected = True
    conv.state = ConvState.ENGAGED
    sent = await _llm_reply(conv, Intent.OFF_TOPIC, body, store, conversations,
                            default_cta=CTA_OPEN_ENDED, default_rationale="Off-topic; one redirect.")
    if sent:
        return sent
    ctx = resolve_for_conversation(store, conv)
    return _record_and_send(conversations, conv, OFF_TOPIC_REDIRECT.format(salutation=_salutation(ctx.merchant)),
                            CTA_YES_NO, "Off-topic ask declined; one-line redirect to original trigger.")


# --------------------------------------------------------------------------- helpers

async def _llm_reply(conv: Conversation, intent: Intent, body: ReplyBody, store: ContextStore,
                     conversations: ConversationStore, *, default_cta: str,
                     default_rationale: str) -> Optional[dict]:
    """Ask the LLM responder; validate advisorily; record and return a send response."""
    ctx = resolve_for_conversation(store, conv)
    msg = await respond(conv, intent, body.message, ctx)
    if not msg or not msg.get("body"):
        return None

    cta = msg["cta"] if msg.get("cta") in VALID_CTA else default_cta
    result = validate_message({**msg, "cta": cta}, ctx, None, conv.sent_bodies)
    if not result.ok:  # advisory only: we'd rather answer than freeze the conversation
        logger.info("reply guard issues (sent anyway): %s", result.issues)

    conversations.record_outbound(conv, msg["body"])
    return _send(msg["body"], cta, msg.get("rationale") or default_rationale)


def _record_and_send(conversations: ConversationStore, conv: Conversation,
                     text: str, cta: str, rationale: str) -> dict:
    conversations.record_outbound(conv, text)
    return _send(text, cta, rationale)
