"""Agent-specific memory facade that combines Storage + KeywordIndex + SM-2.

Agents interact with this class instead of the lower-level ``Storage``
or ``KeywordIndex`` directly.
"""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from typing import Any

from openfind.memory.keyword_index import KeywordIndex
from openfind.memory.storage import MemoryRecord, Storage


class AgentMemory:
    """Per-agent memory interface.

    Wraps a :class:`Storage` backend and a :class:`KeywordIndex` under a
    single facade so that callers only deal with high-level concepts:
    ``remember``, ``recall``, ``forget``, and ``review``.
    """

    _agent_name: str
    _storage: Storage
    _keyword_index: KeywordIndex

    def __init__(
        self,
        agent_name: str,
        storage: Storage,
        keyword_index: KeywordIndex,
    ) -> None:
        self._agent_name = agent_name
        self._storage = storage
        self._keyword_index = keyword_index

    # ------------------------------------------------------------------
    # Core operations
    # ------------------------------------------------------------------

    async def remember(
        self,
        key: str,
        value: Any,
        memory_type: str = "periodic",
        tags: list[str] | None = None,
        quality: int | None = None,
    ) -> int:
        """Store a memory and optionally apply an immediate SM-2 review.

        *value* is JSON-serialized before storage; it will be
        JSON-deserialized on retrieval so mutable objects round-trip safely.

        When *quality* is provided the SM-2 algorithm is run right after
        saving, seeding the spaced-repetition metadata so the record is
        tracked from the very first access.
        """
        serialised = json.dumps(value, ensure_ascii=False, default=str)
        record_id = await self._storage.save(
            agent_name=self._agent_name,
            key=key,
            value=serialised,
            memory_type=memory_type,
            tags=tags,
        )
        # Index key + value for keyword search
        self._keyword_index.index_record(record_id, f"{key} {serialised}")

        if quality is not None:
            await self._storage.update_sm2(record_id, quality)

        return record_id

    async def recall(
        self,
        query: str,
        memory_type: str = "periodic",
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        """Search memories by keyword relevance.

        Uses the in-memory keyword index to find candidate record IDs,
        fetches the corresponding rows from SQLite, deserialises JSON
        values, and returns a ranked list of dicts.

        Each dict has the keys: ``key``, ``value``, ``confidence``,
        ``tags``, and ``created_at``.
        """
        record_ids = self._keyword_index.search(query, top_k=limit)
        if not record_ids:
            return []

        records = await self._storage.get_by_ids(record_ids)

        # Filter by memory_type and de-duplicate (keyword index may
        # reference soft-deleted or wrong-type records).
        filtered: list[MemoryRecord] = [
            r for r in records if r.memory_type == memory_type
        ]

        # Preserve the keyword-index ordering
        id_order = {rid: i for i, rid in enumerate(record_ids)}
        filtered.sort(key=lambda r: id_order.get(r.id, 999))

        results: list[dict[str, Any]] = []
        for rec in filtered[:limit]:
            try:
                parsed_value = json.loads(rec.value)
            except (json.JSONDecodeError, TypeError):
                parsed_value = rec.value

            results.append(
                {
                    "key": rec.key,
                    "value": parsed_value,
                    "confidence": rec.confidence,
                    "tags": rec.tags.split(",") if rec.tags else [],
                    "created_at": rec.created_at.isoformat(),
                }
            )

        return results

    async def forget(
        self,
        key: str,
        memory_type: str = "periodic",
    ) -> bool:
        """Remove a specific memory from both the index and storage.

        Returns ``True`` if a record was found and deleted.
        """
        record = await self._storage.get(
            self._agent_name, key, memory_type=memory_type
        )
        if record is None:
            return False

        self._keyword_index.remove_record(record.id)
        await self._storage.soft_delete(record.id)
        return True

    # ------------------------------------------------------------------
    # SM-2 spaced repetition
    # ------------------------------------------------------------------

    async def review(self, quality: int, key: str | None = None) -> None:
        """Apply an SM-2 quality rating to a memory record.

        When *key* is given that specific record is updated; otherwise
        the next due review for this agent is processed (if one exists).
        """
        if key is not None:
            record = await self._storage.get(
                self._agent_name, key, memory_type="periodic"
            )
            if record is not None:
                await self._storage.update_sm2(record.id, quality)
        else:
            due = await self._storage.get_due_reviews(
                self._agent_name, limit=1
            )
            if due:
                await self._storage.update_sm2(due[0].id, quality)

    async def get_due_reviews(
        self,
        limit: int = 10,
    ) -> list[dict[str, Any]]:
        """Return due-review items as a list of dicts.

        Each dict contains ``key``, ``value``, ``confidence``, and
        ``due_in_days`` so the caller can present them to a user or
        schedule a review session.
        """
        records = await self._storage.get_due_reviews(
            self._agent_name, limit=limit
        )
        results: list[dict[str, Any]] = []
        for rec in records:
            try:
                parsed_value = json.loads(rec.value)
            except (json.JSONDecodeError, TypeError):
                parsed_value = rec.value

            due_in = (
                (rec.next_review_at - datetime.now(timezone.utc)).days
                if rec.next_review_at is not None
                else 0
            )

            results.append(
                {
                    "key": rec.key,
                    "value": parsed_value,
                    "confidence": rec.confidence,
                    "due_in_days": due_in,
                }
            )
        return results

    # ------------------------------------------------------------------
    # Teachagent integration
    # ------------------------------------------------------------------

    async def save_experience(
        self,
        insight: str,
        prompt_before: str = "",
        prompt_after: str = "",
    ) -> int:
        """Record a teachagent experience (persistent, high-confidence).

        Experiences are stored with ``memory_type="persistent"`` under the
        key ``teachagent:experience:<timestamp>`` and tagged with
        ``experience`` and ``teachagent``.
        """
        value = {
            "insight": insight,
            "prompt_before": prompt_before,
            "prompt_after": prompt_after,
        }
        key = f"teachagent:experience:{int(time.time())}"
        return await self.remember(
            key=key,
            value=value,
            memory_type="persistent",
            tags=["experience", "teachagent"],
            quality=5,
        )

    async def get_experiences(self, limit: int = 20) -> list[dict[str, Any]]:
        """Load previously saved teachagent experiences.

        Filters by ``memory_type="persistent"`` and checks that both
        ``experience`` and ``teachagent`` tags are present.
        """
        records = await self._storage.list_by_agent(
            self._agent_name,
            memory_type="persistent",
            limit=limit * 2,  # Oversample because we filter by tags
        )
        results: list[dict[str, Any]] = []
        for rec in records:
            if rec.tags is None:
                continue
            tag_set = set(rec.tags.split(","))
            if "experience" in tag_set and "teachagent" in tag_set:
                try:
                    parsed_value = json.loads(rec.value)
                except (json.JSONDecodeError, TypeError):
                    parsed_value = rec.value

                results.append(
                    {
                        "key": rec.key,
                        "value": parsed_value,
                        "confidence": rec.confidence,
                        "tags": list(tag_set),
                        "created_at": rec.created_at.isoformat(),
                    }
                )
                if len(results) >= limit:
                    break

        return results

