"""Diagnostic endpoints. Mounted only when ``ENABLE_DEBUG_ENDPOINTS=true``.

They expose internal state, so keep them off in production.
"""
import time
import traceback

from fastapi import APIRouter, Depends

from ..config import settings
from ..core import llm, reasoner, writer
from ..core.context import resolve_for_trigger
from ..core.conversation import ConversationStore
from ..core.guards import validate_message
from ..core.store import ContextStore
from .deps import get_context_store, get_conversation_store

router = APIRouter(prefix="/v1/debug", tags=["debug"])


@router.get("/llm")
async def debug_llm():
    """Round-trip one tiny LLM call and report latency or the error."""
    out: dict = {"model": settings.llm_model_reasoner, "configured": settings.llm_configured}
    started = time.time()
    try:
        result = await llm.call_json(
            model=settings.llm_model_reasoner,
            system="You are a JSON generator. Reply with only valid JSON.",
            user='Return: {"ok": true, "msg": "hello"}',
            timeout_s=15, max_tokens=50,
        )
        out.update(latency_s=round(time.time() - started, 2), result=result, ok=result is not None)
    except Exception as exc:  # diagnostic endpoint: report, don't raise
        out.update(error=f"{type(exc).__name__}: {str(exc)[:500]}",
                   traceback=traceback.format_exc()[-800:])
    return out


@router.get("/state")
async def debug_state(store: ContextStore = Depends(get_context_store),
                      conversations: ConversationStore = Depends(get_conversation_store)):
    return {"contexts": store.counts(), **conversations.stats()}


@router.post("/reset")
async def debug_reset(conversations: ConversationStore = Depends(get_conversation_store)):
    """Clear conversation + suppression state (contexts are kept)."""
    before = conversations.stats()
    conversations.clear()
    return {"reset": True, "cleared": before}


@router.get("/compose")
async def debug_compose(trigger_id: str, store: ContextStore = Depends(get_context_store)):
    """Run reasoner -> writer -> guards for one trigger and show each stage."""
    out: dict = {"trigger_id": trigger_id}
    ctx, reason = resolve_for_trigger(store, trigger_id)
    if ctx is None:
        return {**out, "error": reason, "available_triggers": store.ids("trigger", limit=10)}
    try:
        t0 = time.time()
        brief = await reasoner.reason(ctx.category, ctx.merchant, ctx.trigger, ctx.customer)
        out.update(reasoner_ms=int((time.time() - t0) * 1000), brief=brief)
        if not brief:
            return {**out, "fail": "reasoner returned None"}

        t1 = time.time()
        msg = await writer.write(brief, ctx.category, ctx.merchant, ctx.trigger, ctx.customer, [])
        out.update(writer_ms=int((time.time() - t1) * 1000), msg=msg)
        if not msg:
            return {**out, "fail": "writer returned None"}

        verdict = validate_message(msg, ctx, brief, [])
        out["guards"] = {"ok": verdict.ok, "issues": [str(i) for i in verdict.issues]}
    except Exception as exc:
        out.update(error=f"{type(exc).__name__}: {str(exc)[:500]}",
                   traceback=traceback.format_exc()[-1000:])
    return out
