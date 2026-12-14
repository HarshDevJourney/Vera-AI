"""``POST /v1/context`` and ``POST /v1/teardown``."""
from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from ..core.conversation import ConversationStore
from ..core.schemas import ContextBody
from ..core.store import ContextStore
from ..core.utils import now_iso
from .deps import get_context_store, get_conversation_store

router = APIRouter(tags=["context"])


@router.post("/v1/context")
async def push_context(body: ContextBody, store: ContextStore = Depends(get_context_store)):
    result = store.upsert(body.scope, body.context_id, body.version, body.payload)
    if not result.accepted:
        return JSONResponse(status_code=409, content={
            "accepted": False,
            "reason": "stale_version",
            "current_version": result.current_version,
        })
    return {"accepted": True, "ack_id": result.ack_id, "stored_at": now_iso()}


@router.post("/v1/teardown")
async def teardown(store: ContextStore = Depends(get_context_store),
                   conversations: ConversationStore = Depends(get_conversation_store)):
    store.clear()
    conversations.clear()
    return {"ok": True}
