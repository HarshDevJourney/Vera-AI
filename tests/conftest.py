"""Shared fixtures. All LLM/network access is blocked unless a test opts in."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from bot.api import deps
from bot.app import create_app
from bot.core import llm
from bot.core.conversation import ConversationStore
from bot.core.store import ContextStore

DATASET = Path(__file__).resolve().parent.parent / "dataset"
NOW = "2026-04-26T10:35:00Z"


def _load(name: str, key: str) -> list[dict]:
    return json.loads((DATASET / name).read_text(encoding="utf-8"))[key]


@pytest.fixture(scope="session")
def seeds() -> dict:
    categories = {p.stem: json.loads(p.read_text(encoding="utf-8"))
                  for p in (DATASET / "categories").glob("*.json")}
    return {
        "categories": categories,
        "merchants": {m["merchant_id"]: m for m in _load("merchants_seed.json", "merchants")},
        "customers": {c["customer_id"]: c for c in _load("customers_seed.json", "customers")},
        "triggers": {t["id"]: t for t in _load("triggers_seed.json", "triggers")},
    }


@pytest.fixture(autouse=True)
def no_llm(request, monkeypatch):
    """Default: the LLM is unavailable, so the deterministic fallbacks are exercised.

    Modules that test the client itself opt out with ``pytestmark = pytest.mark.real_llm_client``
    (they stub the transport layer instead, so there is still no network access).
    """
    if request.node.get_closest_marker("real_llm_client"):
        return

    async def _unavailable(**_kwargs):
        return None
    monkeypatch.setattr(llm, "call_json", _unavailable)


@pytest.fixture
def fake_llm(monkeypatch):
    """Install a scripted LLM. ``handler(stage, user_payload) -> dict | None``.

    ``stage`` is "reasoner", "writer" or "responder", inferred from the prompt payload.
    """
    def install(handler):
        async def _call_json(*, user: str, **_kwargs):
            payload = json.loads(user)
            if "decision_brief" in payload:
                stage = "writer"
            elif "framing" in payload:
                stage = "reasoner"
            else:
                stage = "responder"
            return handler(stage, payload)
        monkeypatch.setattr(llm, "call_json", _call_json)
    return install


@pytest.fixture
def stores() -> tuple[ContextStore, ConversationStore]:
    return ContextStore(), ConversationStore()


@pytest.fixture
def client(stores) -> TestClient:
    context_store, conversation_store = stores
    app = create_app()
    app.dependency_overrides[deps.get_context_store] = lambda: context_store
    app.dependency_overrides[deps.get_conversation_store] = lambda: conversation_store
    return TestClient(app)


@pytest.fixture
def push(client):
    def _push(scope: str, context_id: str, payload: dict, version: int = 1):
        return client.post("/v1/context", json={
            "scope": scope, "context_id": context_id, "version": version,
            "payload": payload, "delivered_at": NOW,
        })
    return _push


@pytest.fixture
def loaded(push, seeds):
    """Push every seed category, merchant, customer and trigger through the API."""
    for slug, payload in seeds["categories"].items():
        push("category", slug, payload)
    for mid, payload in seeds["merchants"].items():
        push("merchant", mid, payload)
    for cid, payload in seeds["customers"].items():
        push("customer", cid, payload)
    for tid, payload in seeds["triggers"].items():
        push("trigger", tid, payload)
    return seeds


@pytest.fixture
def conv_id(client, loaded) -> str:
    """Open a real conversation (research digest for Dr. Meera) and return its id."""
    resp = client.post("/v1/tick", json={"now": NOW, "available_triggers": ["trg_001_research_digest_dentists"]})
    actions = resp.json()["actions"]
    assert actions, "tick should have produced an action"
    return actions[0]["conversation_id"]
