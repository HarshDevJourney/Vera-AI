"""Process-wide singletons exposed as FastAPI dependencies (overridable in tests)."""
from __future__ import annotations

from ..core.conversation import ConversationStore
from ..core.store import ContextStore

_context_store = ContextStore()
_conversation_store = ConversationStore()


def get_context_store() -> ContextStore:
    return _context_store


def get_conversation_store() -> ConversationStore:
    return _conversation_store
