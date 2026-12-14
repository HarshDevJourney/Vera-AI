"""``GET /v1/healthz``: liveness plus a summary of loaded contexts."""
import time

from fastapi import APIRouter, Depends

from ..config import settings
from ..core.store import ContextStore
from .deps import get_context_store

router = APIRouter(tags=["health"])
_STARTED_AT = time.time()


@router.get("/v1/healthz")
async def healthz(store: ContextStore = Depends(get_context_store)):
    return {
        "status": "ok",
        "uptime_seconds": int(time.time() - _STARTED_AT),
        "contexts_loaded": store.counts(),
        "llm": {
            "provider": settings.llm_provider,
            "model": settings.llm_model_writer,
            "configured": settings.llm_configured,
        },
    }
