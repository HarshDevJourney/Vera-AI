"""FastAPI application factory and entry point (``uvicorn bot.app:app``)."""
from __future__ import annotations

import logging

from fastapi import FastAPI

from . import __author__
from .api import context, health, meta, reply, tick
from .config import settings
from .logging_config import setup_logging

logger = logging.getLogger("vera.app")


def create_app() -> FastAPI:
    setup_logging(settings.log_level)

    app = FastAPI(
        title="vera-bot",
        version=settings.bot_version,
        description=f"Vera merchant-assistant backend. Developed by {__author__}.",
    )
    for module in (health, meta, context, tick, reply):
        app.include_router(module.router)

    if settings.enable_debug_endpoints:
        from .api import debug

        app.include_router(debug.router)
        logger.warning("debug endpoints are ENABLED; do not run like this in production")

    if not settings.llm_configured:
        logger.warning("no LLM API key configured (GROQ_API_KEY / GEMINI_API_KEY); "
                       "the bot will use deterministic template fallbacks only")

    @app.get("/", tags=["meta"])
    async def root():
        return {"ok": True, "service": "vera-bot", "developer": settings.developer_name,
                "team": settings.team_name, "version": settings.bot_version}

    return app


app = create_app()
