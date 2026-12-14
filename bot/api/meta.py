"""``GET /v1/metadata``: bot identity."""
from fastapi import APIRouter

from ..config import settings

router = APIRouter(tags=["meta"])

APPROACH = (
    "Two-step composer: a Reasoner picks the best signal and lever from the four "
    "contexts, then a Writer drafts a single-CTA Hindi-English message. Deterministic "
    "guards (no URLs, no taboo vocabulary, no repeats, must cite a context fact) gate "
    "every output, with a template fallback when the LLM is unavailable. /v1/reply uses "
    "a regex intent classifier (auto-reply / explicit-yes / hard-no / later / off-topic) "
    "before falling back to an LLM responder."
)


@router.get("/v1/metadata")
async def metadata():
    return {
        "team_name": settings.team_name,
        "team_members": [settings.developer_name],
        "developer": settings.developer_name,
        "model": settings.llm_model_writer,
        "approach": APPROACH,
        "contact_email": settings.contact_email,
        "version": settings.bot_version,
        "submitted_at": settings.submitted_at,
    }
