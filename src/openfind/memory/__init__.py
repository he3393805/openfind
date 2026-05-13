"""Memory and persistence layer for the OpenFind framework.

Provides storage backends for agent context, conversation history, and
long-term knowledge retrieval.
"""
from __future__ import annotations

from openfind.memory.agent_memory import AgentMemory
from openfind.memory.keyword_index import KeywordIndex
from openfind.memory.storage import MemoryRecord, Storage

__all__ = [
    "AgentMemory",
    "ChromaMemoryStore",
    "InMemoryStore",
    "KeywordIndex",
    "MemoryRecord",
    "MemoryStore",
    "Storage",
]


def MemoryStore() -> type:
    """Lazy-imported :class:`MemoryStore` base class."""
    from openfind.memory.store import MemoryStore

    return MemoryStore


def ChromaMemoryStore() -> type:
    """Lazy-imported :class:`ChromaMemoryStore`."""
    from openfind.memory.chroma_store import ChromaMemoryStore

    return ChromaMemoryStore


def InMemoryStore() -> type:
    """Lazy-imported :class:`InMemoryStore`."""
    from openfind.memory.in_memory import InMemoryStore

    return InMemoryStore
