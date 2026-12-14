"""Helpers shared by the smoke scripts (no third-party dependencies)."""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))  # so `import bot` works when run as a script

DATASET = ROOT / "dataset"
DEFAULT_BASE_URL = os.getenv("BOT_BASE", "http://127.0.0.1:8080")
NOW = "2026-04-26T10:35:00Z"


def load_seed_dataset() -> dict[str, dict[str, dict]]:
    """Load the small seed dataset (5 categories, 10 merchants, 15 customers, 25 triggers)."""
    def read(name: str, key: str) -> list[dict]:
        return json.loads((DATASET / name).read_text(encoding="utf-8"))[key]

    return {
        "category": {p.stem: json.loads(p.read_text(encoding="utf-8"))
                     for p in (DATASET / "categories").glob("*.json")},
        "merchant": {m["merchant_id"]: m for m in read("merchants_seed.json", "merchants")},
        "customer": {c["customer_id"]: c for c in read("customers_seed.json", "customers")},
        "trigger": {t["id"]: t for t in read("triggers_seed.json", "triggers")},
    }


class Api:
    """Minimal JSON-over-HTTP client for a running bot."""

    def __init__(self, base_url: str = DEFAULT_BASE_URL) -> None:
        self.base_url = base_url.rstrip("/")

    def request(self, method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base_url + path, data=data, method=method,
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                return resp.status, json.loads(resp.read())
        except urllib.error.HTTPError as err:
            return err.code, json.loads(err.read() or b"{}")

    def get(self, path: str) -> tuple[int, dict]:
        return self.request("GET", path)

    def post(self, path: str, body: dict) -> tuple[int, dict]:
        return self.request("POST", path, body)

    def push_context(self, scope: str, context_id: str, payload: dict, version: int = 1) -> int:
        status, _ = self.post("/v1/context", {"scope": scope, "context_id": context_id, "version": version,
                                              "payload": payload, "delivered_at": NOW})
        return status

    def push_dataset(self, dataset: dict[str, dict[str, dict]]) -> None:
        for scope, items in dataset.items():
            for context_id, payload in items.items():
                status = self.push_context(scope, context_id, payload)
                if status not in (200, 409):
                    raise SystemExit(f"pushing {scope}/{context_id} failed with HTTP {status}")
