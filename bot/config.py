"""Runtime configuration, loaded once from environment variables.

Secrets (API keys) are read from the environment only. They are never given a
default value here, and must never be committed to the repository.
"""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from datetime import UTC, datetime

try:  # optional: load a local .env during development
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # pragma: no cover
    pass

logger = logging.getLogger("vera.config")

DEFAULT_MODEL = "groq/openai/gpt-oss-20b"  # llama-3.1-8b-instant was shut down by Groq on 2026-08-16


def _env_str(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


def _env_int(name: str, default: int) -> int:
    return int(os.getenv(name, str(default)))


def _env_float(name: str, default: float) -> float:
    return float(os.getenv(name, str(default)))


def _env_bool(name: str, default: bool = False) -> bool:
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


def _env_list(name: str, default: str = "") -> tuple[str, ...]:
    return tuple(p.strip() for p in os.getenv(name, default).split(",") if p.strip())


# Groq models that have been shut down; stale .env files still naming them are mapped to DEFAULT_MODEL.
RETIRED_MODELS = frozenset({
    "groq/llama-3.1-8b-instant", "groq/llama-3.3-70b-versatile", "groq/llama-3.1-70b-versatile",
    "groq/gemma2-9b-it", "groq/mixtral-8x7b-32768",
})


def _resolve_model(env_name: str, default: str, allow_70b: bool) -> str:
    """Read a model name from the environment.

    On Groq's free tier the 70b model has a small tokens-per-minute bucket and
    returns HTTP 429 on bursts, so stale "70b" settings are mapped to the 8b
    model unless ``LLM_ALLOW_70B=true``.
    """
    value = _env_str(env_name, default)
    if value in RETIRED_MODELS:
        logger.warning("%s=%s was retired by Groq; using %s instead", env_name, value, DEFAULT_MODEL)
        return DEFAULT_MODEL
    if not allow_70b and "70b" in value.lower():
        logger.warning("%s=%s coerced to %s (set LLM_ALLOW_70B=true to disable)",
                       env_name, value, DEFAULT_MODEL)
        return DEFAULT_MODEL
    return value


@dataclass(frozen=True)
class Settings:
    # --- identity -------------------------------------------------------
    developer_name: str
    team_name: str
    contact_email: str
    submitted_at: str
    bot_version: str

    # --- LLM ------------------------------------------------------------
    llm_provider: str
    llm_model_reasoner: str
    llm_model_writer: str
    llm_model_responder: str
    llm_fallback_models: tuple[str, ...]
    groq_api_key: str
    gemini_api_key: str
    llm_timeout_s: float
    llm_max_concurrency: int

    # --- request budgets / policy ---------------------------------------
    tick_budget_s: float
    max_outbound_per_merchant_24h: int
    suppression_window_hours: int
    research_digest_suppression_hours: int
    auto_reply_quarantine_hours: int
    max_actions_per_tick: int

    # --- ops ------------------------------------------------------------
    log_level: str
    enable_debug_endpoints: bool

    @property
    def llm_configured(self) -> bool:
        return bool(self.groq_api_key or self.gemini_api_key)

    @classmethod
    def from_env(cls) -> Settings:
        allow_70b = _env_bool("LLM_ALLOW_70B", False)
        model = _resolve_model("LLM_MODEL", DEFAULT_MODEL, allow_70b)
        developer = _env_str("DEVELOPER_NAME", "Harsh")
        return cls(
            developer_name=developer,
            team_name=_env_str("TEAM_NAME", developer),
            contact_email=_env_str("CONTACT_EMAIL", ""),
            submitted_at=_env_str("SUBMITTED_AT", "")
            or datetime.now(UTC).isoformat().replace("+00:00", "Z"),
            bot_version=_env_str("BOT_VERSION", "1.0.0"),
            llm_provider=_env_str("LLM_PROVIDER", "groq"),
            llm_model_reasoner=_resolve_model("LLM_MODEL_REASONER", model, allow_70b),
            llm_model_writer=_resolve_model("LLM_MODEL_WRITER", model, allow_70b),
            llm_model_responder=_resolve_model("LLM_MODEL_RESPONDER", model, allow_70b),
            llm_fallback_models=tuple(m for m in _env_list("LLM_FALLBACK_MODELS", "groq/openai/gpt-oss-120b")
                                      if m not in RETIRED_MODELS),
            groq_api_key=_env_str("GROQ_API_KEY"),
            gemini_api_key=_env_str("GEMINI_API_KEY"),
            llm_timeout_s=_env_float("LLM_TIMEOUT_S", 10.0),
            llm_max_concurrency=_env_int("LLM_MAX_CONCURRENCY", 3),
            tick_budget_s=_env_float("TICK_BUDGET_S", 13.0),
            max_outbound_per_merchant_24h=_env_int("MAX_OUTBOUND_PER_MERCHANT_24H", 2),
            suppression_window_hours=_env_int("SUPPRESSION_WINDOW_HOURS", 48),
            research_digest_suppression_hours=_env_int("RESEARCH_DIGEST_SUPPRESSION_HOURS", 168),
            auto_reply_quarantine_hours=_env_int("AUTO_REPLY_QUARANTINE_HOURS", 6),
            max_actions_per_tick=_env_int("MAX_ACTIONS_PER_TICK", 3),
            log_level=_env_str("LOG_LEVEL", "INFO"),
            enable_debug_endpoints=_env_bool("ENABLE_DEBUG_ENDPOINTS", False),
        )


settings = Settings.from_env()
