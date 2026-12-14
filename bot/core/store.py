"""In-memory ContextStore: versioned and idempotent on ``(scope, context_id)``."""
from __future__ import annotations

from dataclasses import dataclass
from threading import RLock
from typing import NamedTuple, Optional

from .utils import now_iso

SCOPES = ("category", "merchant", "customer", "trigger")


@dataclass(frozen=True)
class StoredContext:
    scope: str
    context_id: str
    version: int
    payload: dict
    received_at: str


class UpsertResult(NamedTuple):
    accepted: bool
    current_version: int
    ack_id: Optional[str]


class ContextStore:
    def __init__(self) -> None:
        self._data: dict[tuple[str, str], StoredContext] = {}
        self._lock = RLock()

    def upsert(self, scope: str, context_id: str, version: int, payload: dict) -> UpsertResult:
        """Store ``payload`` if ``version`` is newer than what we hold."""
        with self._lock:
            current = self._data.get((scope, context_id))
            if current is not None and current.version >= version:
                return UpsertResult(False, current.version, None)
            self._data[(scope, context_id)] = StoredContext(
                scope=scope, context_id=context_id, version=version,
                payload=payload, received_at=now_iso(),
            )
            return UpsertResult(True, version, f"ack_{context_id}_v{version}")

    def get(self, scope: str, context_id: Optional[str]) -> Optional[dict]:
        if not context_id:
            return None
        with self._lock:
            ctx = self._data.get((scope, context_id))
            return ctx.payload if ctx else None

    def ids(self, scope: str, limit: Optional[int] = None) -> list[str]:
        with self._lock:
            found = [cid for (s, cid) in self._data if s == scope]
        return found[:limit] if limit else found

    def counts(self) -> dict[str, int]:
        out = dict.fromkeys(SCOPES, 0)
        with self._lock:
            for scope, _ in self._data:
                out[scope] = out.get(scope, 0) + 1
        return out

    def clear(self) -> None:
        with self._lock:
            self._data.clear()
