"""Thin async wrapper around litellm that returns parsed JSON.

Behaviour: tries the requested model, then each fallback model on rate-limit /
capacity / timeout errors, with one JSON-repair retry per model.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from typing import Optional

from ..config import settings

logger = logging.getLogger("vera.llm")

# litellm picks provider credentials up from the environment.
if settings.groq_api_key:
    os.environ.setdefault("GROQ_API_KEY", settings.groq_api_key)
if settings.gemini_api_key:
    os.environ.setdefault("GEMINI_API_KEY", settings.gemini_api_key)

logging.getLogger("LiteLLM").setLevel(logging.WARNING)  # its INFO output is very chatty

try:
    import litellm

    litellm.set_verbose = False
    litellm.suppress_debug_info = True
    litellm.drop_params = True  # silently drop params a provider doesn't support
    litellm.num_retries = 0
    litellm.request_timeout = 30
except Exception as exc:  # pragma: no cover
    litellm = None
    logger.error("litellm not importable: %s", exc)

_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL)
_RETRYABLE_MARKERS = ("ratelimit", "429", "overloaded", "capacity", "timeout")
DEFAULT_FALLBACK_FROM_70B = "groq/openai/gpt-oss-20b"
_JSON_REPAIR_PROMPT = ("Your previous response was not valid JSON. Reply with ONLY the "
                       "JSON object, no prose, no code fences.")


def extract_json_text(text: str) -> str:
    """Pull the first JSON object out of a possibly code-fenced model response."""
    if not text:
        return text
    fenced = _JSON_FENCE_RE.search(text)
    if fenced:
        return fenced.group(1)
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        return text[start:end + 1]
    return text


def _models_to_try(model: str, fallbacks: Optional[list[str]]) -> list[str]:
    """The requested model followed by its fallbacks (Groq models only by default)."""
    if fallbacks is None:
        fallbacks = []
        if model.startswith("groq/"):
            if "70b" in model:
                fallbacks.append(DEFAULT_FALLBACK_FROM_70B)
            fallbacks.extend(settings.llm_fallback_models)
    return [model, *[m for m in fallbacks if m != model]]


async def _complete(model: str, messages: list[dict], *, temperature: float,
                    max_tokens: int, timeout_s: float,
                    json_mode: bool = True) -> tuple[Optional[str], Optional[str]]:
    """One LLM call. Returns ``(text, None)`` or ``(None, error_string)``."""
    kwargs = dict(model=model, messages=messages, temperature=temperature,
                  max_tokens=max_tokens, num_retries=0, max_retries=0)
    if "gpt-oss" in model:  # reasoning models: keep thinking short so the JSON isn't truncated
        kwargs["reasoning_effort"] = "low"
        kwargs["max_tokens"] = max(max_tokens, 1500)
    if json_mode:
        kwargs["response_format"] = {"type": "json_object"}
    try:
        resp = await asyncio.wait_for(litellm.acompletion(**kwargs), timeout=timeout_s)
        return resp.choices[0].message.content or "", None
    except TimeoutError:
        return None, "timeout"
    except Exception as exc:
        return None, f"{type(exc).__name__}:{str(exc)[:160]}"


async def call_json(
    *,
    model: str,
    system: str,
    user: str,
    timeout_s: float = 8.0,
    max_tokens: int = 700,
    temperature: float = 0.0,
    fallback_models: Optional[list[str]] = None,
) -> Optional[dict]:
    """Call an LLM expecting a JSON object. Returns the parsed dict, or None."""
    if litellm is None:
        logger.error("litellm not available")
        return None

    messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    opts = dict(temperature=temperature, max_tokens=max_tokens, timeout_s=timeout_s)

    for candidate in _models_to_try(model, fallback_models):
        raw, err = await _complete(candidate, messages, **opts)
        if raw is None and err and "response_format" in err.lower():
            raw, err = await _complete(candidate, messages, json_mode=False, **opts)
        if raw is None:
            logger.warning("LLM %s failed: %s", candidate, err)
            if err and any(marker in err.lower() for marker in _RETRYABLE_MARKERS):
                continue
            return None

        try:
            return json.loads(extract_json_text(raw))
        except json.JSONDecodeError:
            repair = messages + [{"role": "assistant", "content": raw},
                                 {"role": "user", "content": _JSON_REPAIR_PROMPT}]
            raw2, err2 = await _complete(candidate, repair, **opts)
            if raw2 is None:
                logger.warning("LLM %s JSON-repair failed: %s", candidate, err2)
                continue
            try:
                return json.loads(extract_json_text(raw2))
            except json.JSONDecodeError as exc:
                logger.warning("LLM %s JSON parse failed twice: %s; raw=%r", candidate, exc, raw2[:200])
    return None
