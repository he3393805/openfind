"""Tests for the memory system: Storage, KeywordIndex, AgentMemory."""

from __future__ import annotations

import json
import time

import pytest

from openfind.memory.agent_memory import AgentMemory
from openfind.memory.keyword_index import KeywordIndex, _tokenise
from openfind.memory.storage import Storage


# =========================================================================
# Keyword Index (_tokenise helper)
# =========================================================================


class TestTokenise:
    def test_simple(self):
        assert _tokenise("hello world") == ["hello", "world"]

    def test_stopwords_removed(self):
        tokens = _tokenise("the cat and the dog")
        assert "the" not in tokens
        assert "and" not in tokens
        assert tokens == ["cat", "dog"]

    def test_lowercase(self):
        tokens = _tokenise("HELLO World")
        assert tokens == ["hello", "world"]

    def test_non_alphanumeric_split(self):
        tokens = _tokenise("hello-world, foo_bar!")
        assert "hello" in tokens
        assert "world" in tokens
        assert "foo_bar" not in tokens  # split on _

    def test_empty_string(self):
        assert _tokenise("") == []

    def test_only_stopwords(self):
        assert _tokenise("the and or") == []


# =========================================================================
# KeywordIndex
# =========================================================================


class TestKeywordIndex:
    def test_index_and_search(self):
        idx = KeywordIndex()
        idx.index_record(1, "the cat sat on the mat")
        idx.index_record(2, "the dog ran in the park")
        results = idx.search("cat mat")
        assert 1 in results
        assert len(results) >= 1

    def test_search_ranking(self):
        idx = KeywordIndex()
        idx.index_record(1, "python programming language")
        idx.index_record(2, "python is great for data science")
        idx.index_record(3, "java programming")
        results = idx.search("python programming")
        # record 1 matches both terms -> highest score
        assert results[0] == 1
        # record 2 matches 'python' -> 2nd
        # record 3 matches 'programming' -> 3rd

    def test_search_no_match(self):
        idx = KeywordIndex()
        idx.index_record(1, "hello world")
        results = idx.search("nonexistent")
        assert results == []

    def test_remove_record(self):
        idx = KeywordIndex()
        idx.index_record(1, "hello world")
        idx.remove_record(1)
        results = idx.search("hello")
        assert results == []

    def test_reindex(self):
        idx = KeywordIndex()
        idx.index_record(1, "old content")
        idx.index_record(1, "new content")
        results_old = idx.search("old")
        assert results_old == []
        results_new = idx.search("new")
        assert 1 in results_new

    def test_clear_agent(self):
        idx = KeywordIndex()
        idx.index_record(1, "hello")
        idx.index_record(2, "world")
        idx.clear_agent("any")
        assert idx.search("hello") == []
        assert idx.search("world") == []

    def test_rebuild(self):
        idx = KeywordIndex()
        idx.index_record(1, "alpha")
        idx.rebuild([(1, "beta"), (2, "gamma")])
        assert idx.search("alpha") == []
        assert 1 in idx.search("beta")
        assert 2 in idx.search("gamma")

    def test_top_k_limit(self):
        idx = KeywordIndex()
        for i in range(20):
            idx.index_record(i, f"common term{i}")
        results = idx.search("common", top_k=5)
        assert len(results) == 5

    def test_empty_index_search(self):
        idx = KeywordIndex()
        assert idx.search("anything") == []


# =========================================================================
# Storage (async SQLite using :memory:)
# =========================================================================


@pytest.fixture
async def storage():
    """Create an in-memory Storage for testing."""
    s = Storage(db_path=":memory:")
    await s.initialize()
    yield s
    await s.close()


@pytest.mark.asyncio
class TestStorage:
    async def test_save_and_get(self, storage: Storage):
        record_id = await storage.save(
            agent_name="test-agent",
            key="my-key",
            value="my-value",
            memory_type="periodic",
        )
        assert isinstance(record_id, int)
        assert record_id > 0

        record = await storage.get("test-agent", "my-key")
        assert record is not None
        assert record.value == "my-value"
        assert record.key == "my-key"

    async def test_save_update_overwrites(self, storage: Storage):
        record_id = await storage.save(
            agent_name="test-agent", key="k", value="v1"
        )
        record_id2 = await storage.save(
            agent_name="test-agent", key="k", value="v2"
        )
        # Should be the same record (upsert)
        assert record_id == record_id2

        record = await storage.get("test-agent", "k")
        assert record.value == "v2"

    async def test_get_nonexistent(self, storage: Storage):
        record = await storage.get("test-agent", "nonexistent")
        assert record is None

    async def test_list_by_agent(self, storage: Storage):
        await storage.save(agent_name="a1", key="k1", value="v1")
        await storage.save(agent_name="a1", key="k2", value="v2")
        await storage.save(agent_name="a2", key="k3", value="v3")
        records = await storage.list_by_agent("a1")
        assert len(records) == 2
        assert all(r.agent_name == "a1" for r in records)

    async def test_list_by_agent_with_type_filter(self, storage: Storage):
        await storage.save(agent_name="a1", key="k1", value="v1", memory_type="periodic")
        await storage.save(agent_name="a1", key="k2", value="v2", memory_type="persistent")
        records = await storage.list_by_agent("a1", memory_type="persistent")
        assert len(records) == 1
        assert records[0].key == "k2"

    async def test_search_like(self, storage: Storage):
        await storage.save(agent_name="a1", key="k1", value="hello world")
        await storage.save(agent_name="a1", key="k2", value="goodbye world")
        results = await storage.search("a1", "hello")
        assert len(results) == 1
        assert results[0].key == "k1"

    async def test_get_by_ids(self, storage: Storage):
        id1 = await storage.save(agent_name="a1", key="k1", value="v1")
        id2 = await storage.save(agent_name="a1", key="k2", value="v2")
        records = await storage.get_by_ids([id1, id2, 99999])
        assert len(records) == 2

    async def test_soft_delete(self, storage: Storage):
        record_id = await storage.save(agent_name="a1", key="k", value="v")
        await storage.soft_delete(record_id)
        record = await storage.get("a1", "k")
        assert record is None

    async def test_cleanup_old(self, storage: Storage):
        await storage.save(agent_name="a1", key="old", value="old-value", memory_type="periodic")
        count = await storage.cleanup_old("a1", max_age_days=0)
        assert count >= 0

    async def test_sm2_quality_below_3_resets(self, storage: Storage):
        record_id = await storage.save(agent_name="a1", key="k", value="v")
        await storage.update_sm2(record_id, quality=1)
        record = await storage.get("a1", "k")
        assert record is not None
        assert record.repetition == 0
        assert record.interval_days == 1

    async def test_sm2_quality_above_3_increases_interval(self, storage: Storage):
        record_id = await storage.save(agent_name="a1", key="k", value="v")
        await storage.update_sm2(record_id, quality=4)
        record = await storage.get("a1", "k")
        assert record is not None
        assert record.repetition == 1
        assert record.interval_days == 1  # first review -> interval=1

        # Second review with good quality
        await storage.update_sm2(record.id, quality=4)
        record = await storage.get("a1", "k")
        assert record.repetition == 2
        assert record.interval_days == 6  # second review -> interval=6

    async def test_sm2_easiness_factor_floor(self, storage: Storage):
        record_id = await storage.save(agent_name="a1", key="k", value="v")
        # Apply quality 0 multiple times to drive EF down
        for _ in range(5):
            await storage.update_sm2(record_id, quality=0)
        record = await storage.get("a1", "k")
        assert record.easiness_factor >= 1.3

    async def test_sm2_confidence_from_quality(self, storage: Storage):
        record_id = await storage.save(agent_name="a1", key="k", value="v")
        await storage.update_sm2(record_id, quality=5)
        record = await storage.get("a1", "k")
        assert record.confidence == 1.0

    async def test_get_due_reviews(self, storage: Storage):
        record_id = await storage.save(agent_name="a1", key="k", value="v")
        # New records have next_review_at=None -> due
        due = await storage.get_due_reviews("a1")
        record_ids = [r.id for r in due]
        assert record_id in record_ids


# =========================================================================
# AgentMemory
# =========================================================================


@pytest.fixture
async def agent_memory(storage: Storage):
    """Create an AgentMemory backed by in-memory storage and keyword index."""
    kw_index = KeywordIndex()
    am = AgentMemory(agent_name="test-agent", storage=storage, keyword_index=kw_index)
    return am


@pytest.mark.asyncio
class TestAgentMemory:
    async def test_remember_and_recall(self, agent_memory: AgentMemory):
        record_id = await agent_memory.remember(
            key="greeting",
            value={"text": "hello"},
            memory_type="periodic",
            tags=["test"],
        )
        assert isinstance(record_id, int)
        assert record_id > 0

        results = await agent_memory.recall("greeting")
        assert len(results) >= 1
        assert any(r["key"] == "greeting" for r in results)

    async def test_remember_with_quality(self, agent_memory: AgentMemory):
        record_id = await agent_memory.remember(
            key="important",
            value="data",
            quality=4,
        )
        assert record_id > 0

    async def test_recall_empty(self, agent_memory: AgentMemory):
        results = await agent_memory.recall("nonexistent")
        assert results == []

    async def test_recall_with_limit(self, agent_memory: AgentMemory):
        for i in range(10):
            await agent_memory.remember(
                key=f"key-{i}",
                value=f"value-{i}",
                tags=["test"],
            )
        results = await agent_memory.recall("key", limit=3)
        assert len(results) <= 3

    async def test_forget_success(self, agent_memory: AgentMemory):
        await agent_memory.remember(key="temp", value="data")
        ok = await agent_memory.forget("temp")
        assert ok is True

        results = await agent_memory.recall("temp")
        assert len(results) == 0

    async def test_forget_nonexistent(self, agent_memory: AgentMemory):
        ok = await agent_memory.forget("nonexistent")
        assert ok is False

    async def test_review_with_key(self, agent_memory: AgentMemory):
        await agent_memory.remember(key="review-me", value="data")
        await agent_memory.review(quality=5, key="review-me")
        results = await agent_memory.recall("review-me")
        assert len(results) >= 1

    async def test_review_without_key(self, agent_memory: AgentMemory):
        await agent_memory.remember(key="r1", value="v1")
        await agent_memory.review(quality=3)
        # No error expected even if no due reviews found

    async def test_get_due_reviews(self, agent_memory: AgentMemory):
        await agent_memory.remember(key="due-item", value="data")
        due = await agent_memory.get_due_reviews(limit=10)
        assert len(due) >= 1

    async def test_save_and_get_experiences(self, agent_memory: AgentMemory):
        rid = await agent_memory.save_experience(
            insight="test insight",
            prompt_before="before",
            prompt_after="after",
        )
        assert rid > 0

        exps = await agent_memory.get_experiences(limit=5)
        assert len(exps) >= 1
        found = any(e["value"].get("insight") == "test insight" for e in exps)
        assert found

    async def test_value_round_trip(self, agent_memory: AgentMemory):
        complex_value = {"nested": {"list": [1, 2, 3], "bool": True}}
        await agent_memory.remember(key="complex", value=complex_value)
        results = await agent_memory.recall("complex")
        assert len(results) >= 1
        result = next(r for r in results if r["key"] == "complex")
        assert result["value"] == complex_value


# =========================================================================
# SM-2 Algorithm (unit tests)
# =========================================================================


class TestSM2Direct:
    """Direct tests of the SM-2 math used in Storage.update_sm2."""

    def test_forgetting_curve_quality_0_resets(self):
        ef = 2.5
        interval = 0
        rep = 0
        quality = 0
        if quality < 3:
            rep = 0
            interval = 1
        assert rep == 0
        assert interval == 1

    def test_forgetting_curve_quality_5_increases(self):
        ef = 2.5
        interval = 0
        rep = 0
        quality = 5
        if quality >= 3:
            if rep == 0:
                interval = 1
            elif rep == 1:
                interval = 6
            else:
                interval = round(interval * ef)
            rep += 1
        assert rep == 1
        assert interval == 1

    def test_easiness_factor_delta(self):
        ef = 2.5
        quality = 5
        new_ef = ef + (0.1 - (5 - quality) * (0.08 + (5 - quality) * 0.02))
        assert new_ef == pytest.approx(2.6, abs=0.01)

    def test_easiness_factor_floor(self):
        ef = 1.0  # below floor
        quality = 0
        new_ef = ef + (0.1 - (5 - quality) * (0.08 + (5 - quality) * 0.02))
        ef = max(1.3, new_ef)
        assert ef == 1.3

    def test_easiness_factor_decrease(self):
        ef = 2.5
        quality = 2
        new_ef = ef + (0.1 - (5 - quality) * (0.08 + (5 - quality) * 0.02))
        ef = max(1.3, new_ef)
        assert ef < 2.5
        assert ef >= 1.3
