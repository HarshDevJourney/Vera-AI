"""Configuration, identity and secret-hygiene tests."""
import re
from pathlib import Path

from bot.config import DEFAULT_MODEL, Settings

SOURCE_ROOT = Path(__file__).resolve().parent.parent
KEY_PATTERN = re.compile(r"gsk_[A-Za-z0-9]{20,}|AIza[0-9A-Za-z_\-]{30,}|sk-[A-Za-z0-9]{30,}")


def test_no_hardcoded_api_keys_in_repository():
    offenders = []
    for path in SOURCE_ROOT.rglob("*"):
        scannable = path.suffix in {".py", ".yaml", ".yml", ".md", ".example", ".json"} and ".git" not in path.parts
        if scannable and KEY_PATTERN.search(path.read_text(encoding="utf-8", errors="ignore")):
            offenders.append(str(path.relative_to(SOURCE_ROOT)))
    assert not offenders, f"possible API keys committed in: {offenders}"


def test_developer_defaults_to_harsh(monkeypatch):
    for var in ("DEVELOPER_NAME", "TEAM_NAME"):
        monkeypatch.delenv(var, raising=False)
    s = Settings.from_env()
    assert s.developer_name == "Harsh"
    assert s.team_name == "Harsh"


def test_developer_name_overridable(monkeypatch):
    monkeypatch.setenv("DEVELOPER_NAME", "Someone Else")
    monkeypatch.delenv("TEAM_NAME", raising=False)
    assert Settings.from_env().team_name == "Someone Else"


def test_missing_api_key_is_not_replaced_by_a_default(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    s = Settings.from_env()
    assert s.groq_api_key == "" and not s.llm_configured


def test_70b_models_are_coerced_unless_allowed(monkeypatch):
    monkeypatch.setenv("LLM_MODEL", "groq/some-70b-model")
    monkeypatch.delenv("LLM_ALLOW_70B", raising=False)
    assert Settings.from_env().llm_model_writer == DEFAULT_MODEL

    monkeypatch.setenv("LLM_ALLOW_70B", "true")
    assert Settings.from_env().llm_model_writer == "groq/some-70b-model"


def test_retired_models_map_to_default(monkeypatch):
    monkeypatch.setenv("LLM_MODEL", "groq/llama-3.1-8b-instant")
    assert Settings.from_env().llm_model_writer == DEFAULT_MODEL


def test_per_stage_model_override(monkeypatch):
    monkeypatch.delenv("LLM_MODEL", raising=False)
    monkeypatch.setenv("LLM_MODEL_WRITER", "groq/some-other-model")
    s = Settings.from_env()
    assert s.llm_model_writer == "groq/some-other-model"
    assert s.llm_model_reasoner == DEFAULT_MODEL
