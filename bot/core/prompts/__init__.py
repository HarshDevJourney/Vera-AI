"""Prompt assets (system prompts and trigger framings), loaded once and cached."""
from __future__ import annotations

from functools import cache, lru_cache
from pathlib import Path

import yaml

PROMPT_DIR = Path(__file__).parent


@cache
def load_system_prompt(name: str) -> str:
    """Return ``system_<name>.md`` (e.g. ``reasoner``, ``writer``, ``responder``)."""
    return (PROMPT_DIR / f"system_{name}.md").read_text(encoding="utf-8")


@lru_cache(maxsize=1)
def load_framings() -> dict[str, str]:
    """Return the per-trigger-kind framing text from ``trigger_framings.yaml``."""
    data = yaml.safe_load((PROMPT_DIR / "trigger_framings.yaml").read_text(encoding="utf-8")) or {}
    return {k: (v.strip() if isinstance(v, str) else str(v)) for k, v in data.items()}
