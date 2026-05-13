"""SQLite storage layer using SQLAlchemy async for memory persistence.

Supports period and persistent memory types with SM-2 metadata.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone


import sqlalchemy as sa
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class MemoryRecord(Base):
    """A single memory entry stored in SQLite.

    Each row carries the agent-scoped key/value pair, SM-2 spaced-repetition
    metadata, and lifecycle flags.
    """

    __tablename__ = "memory_records"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    agent_name: Mapped[str] = mapped_column(sa.String(255), index=True)
    key: Mapped[str] = mapped_column(sa.String(512), index=True)
    value: Mapped[str] = mapped_column(sa.Text)
    memory_type: Mapped[str] = mapped_column(sa.String(50), default="periodic")

    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime, default=lambda: datetime.now(timezone.utc)
    )
    last_accessed: Mapped[datetime] = mapped_column(
        sa.DateTime, default=lambda: datetime.now(timezone.utc)
    )
    access_count: Mapped[int] = mapped_column(sa.Integer, default=0)

    # SM-2 spaced-repetition fields
    easiness_factor: Mapped[float] = mapped_column(sa.Float, default=2.5)
    interval_days: Mapped[int] = mapped_column(sa.Integer, default=0)
    repetition: Mapped[int] = mapped_column(sa.Integer, default=0)
    next_review_at: Mapped[datetime | None] = mapped_column(
        sa.DateTime, nullable=True, default=None
    )
    confidence: Mapped[float] = mapped_column(sa.Float, default=1.0)

    # Comma-separated tags, NULL when empty
    tags: Mapped[str | None] = mapped_column(
        sa.String(1024), nullable=True, default=None
    )
    is_deleted: Mapped[bool] = mapped_column(sa.Boolean, default=False)


class Storage:
    """Async SQLite storage using SQLAlchemy async engine.

    All write operations go through the async session factory; queries
    are built with the SQLAlchemy 2.0 style ``sa.select()`` / ``sa.update()``.
    """

    def __init__(self, db_path: str = "memory_store/openfind_memory.db") -> None:
        self._engine = create_async_engine(
            f"sqlite+aiosqlite:///{db_path}",
            echo=False,
        )
        self._session_factory = async_sessionmaker(
            self._engine,
            class_=AsyncSession,
            expire_on_commit=False,
        )

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    async def initialize(self) -> None:
        """Create all tables (call once at startup)."""
        async with self._engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    async def close(self) -> None:
        """Dispose the engine and release the database file."""
        await self._engine.dispose()

    # ------------------------------------------------------------------
    # CRUD
    # ------------------------------------------------------------------

    async def save(
        self,
        agent_name: str,
        key: str,
        value: str,
        memory_type: str = "periodic",
        tags: list[str] | None = None,
    ) -> int:
        """Insert *or* update a memory record.

        When a record with the same ``(agent_name, key, memory_type)``
        already exists its ``value`` is overwritten and all SM-2 fields
        are reset to defaults.
        """
        now = datetime.now(timezone.utc)
        tags_str = ",".join(tags) if tags else None

        async with self._session_factory() as session:
            result = await session.execute(
                sa.select(MemoryRecord).where(
                    MemoryRecord.agent_name == agent_name,
                    MemoryRecord.key == key,
                    MemoryRecord.memory_type == memory_type,
                    MemoryRecord.is_deleted == False,
                )
            )
            record: MemoryRecord | None = result.scalar_one_or_none()

            if record is not None:
                record.value = value
                record.tags = tags_str
                record.last_accessed = now
                record.access_count += 1
                # Reset SM-2 metadata on explicit re-save
                record.easiness_factor = 2.5
                record.interval_days = 0
                record.repetition = 0
                record.next_review_at = None
                record.confidence = 1.0
                await session.flush()
                record_id = record.id
            else:
                record = MemoryRecord(
                    agent_name=agent_name,
                    key=key,
                    value=value,
                    memory_type=memory_type,
                    tags=tags_str,
                    created_at=now,
                    last_accessed=now,
                    access_count=1,
                    easiness_factor=2.5,
                    interval_days=0,
                    repetition=0,
                    next_review_at=None,
                    confidence=1.0,
                    is_deleted=False,
                )
                session.add(record)
                await session.flush()
                record_id = record.id

            await session.commit()
            return record_id

    async def get(
        self,
        agent_name: str,
        key: str,
        memory_type: str = "periodic",
    ) -> MemoryRecord | None:
        """Fetch a single record by ``(agent_name, key, memory_type)``.

        Touches ``last_accessed`` and increments ``access_count`` as a
        side-effect so that LRU-aware consumers see accurate recency data.
        """
        now = datetime.now(timezone.utc)
        async with self._session_factory() as session:
            result = await session.execute(
                sa.select(MemoryRecord).where(
                    MemoryRecord.agent_name == agent_name,
                    MemoryRecord.key == key,
                    MemoryRecord.memory_type == memory_type,
                    MemoryRecord.is_deleted == False,
                )
            )
            record = result.scalar_one_or_none()
            if record is not None:
                record.last_accessed = now
                record.access_count += 1
                await session.commit()
            return record

    async def search(
        self,
        agent_name: str,
        query: str,
        memory_type: str = "periodic",
        limit: int = 20,
    ) -> list[MemoryRecord]:
        """Full-text search on the ``value`` column via SQL ``LIKE``."""
        async with self._session_factory() as session:
            stmt = (
                sa.select(MemoryRecord)
                .where(
                    MemoryRecord.agent_name == agent_name,
                    MemoryRecord.memory_type == memory_type,
                    MemoryRecord.is_deleted == False,
                    MemoryRecord.value.like(f"%{query}%"),
                )
                .order_by(MemoryRecord.last_accessed.desc())
                .limit(limit)
            )
            result = await session.execute(stmt)
            return list(result.scalars().all())

    async def list_by_agent(
        self,
        agent_name: str,
        memory_type: str | None = None,
        limit: int = 100,
    ) -> list[MemoryRecord]:
        """List all non-deleted memories for *agent_name*.

        Results are ordered by ``last_accessed`` descending (most recently
        used first).
        """
        async with self._session_factory() as session:
            conditions: list[object] = [
                MemoryRecord.agent_name == agent_name,
                MemoryRecord.is_deleted == False,
            ]
            if memory_type is not None:
                conditions.append(MemoryRecord.memory_type == memory_type)

            stmt = (
                sa.select(MemoryRecord)
                .where(*conditions)
                .order_by(MemoryRecord.last_accessed.desc())
                .limit(limit)
            )
            result = await session.execute(stmt)
            return list(result.scalars().all())

    async def get_by_ids(
        self, record_ids: list[int]
    ) -> list[MemoryRecord]:
        """Fetch multiple records by primary key (used by the keyword index)."""
        if not record_ids:
            return []
        async with self._session_factory() as session:
            result = await session.execute(
                sa.select(MemoryRecord).where(
                    MemoryRecord.id.in_(record_ids),
                    MemoryRecord.is_deleted == False,
                )
            )
            return list(result.scalars().all())

    # ------------------------------------------------------------------
    # SM-2 spaced repetition
    # ------------------------------------------------------------------

    async def update_sm2(self, record_id: int, quality: int) -> None:
        """Apply the SM-2 algorithm to a single record.

        Parameters
        ----------
        quality : int
            Recall quality from 0 (complete blackout) to 5 (perfect response).

        The algorithm follows Anki's implementation:
            - ``quality < 3`` → reset repetition, interval = 1 day
            - ``quality >= 3`` → grow interval by easiness factor
            - Easiness factor is adjusted and floored at 1.3
        """
        quality = max(0, min(5, quality))
        now = datetime.now(timezone.utc)

        async with self._session_factory() as session:
            result = await session.execute(
                sa.select(MemoryRecord).where(MemoryRecord.id == record_id)
            )
            record: MemoryRecord | None = result.scalar_one_or_none()
            if record is None:
                return

            ef = record.easiness_factor
            interval = record.interval_days
            rep = record.repetition

            if quality < 3:
                record.repetition = 0
                record.interval_days = 1
            else:
                if rep == 0:
                    interval = 1
                elif rep == 1:
                    interval = 6
                else:
                    interval = round(interval * ef)
                record.repetition = rep + 1
                record.interval_days = interval

            # Easiness factor delta (Anki-compatible formula)
            new_ef = ef + (0.1 - (5 - quality) * (0.08 + (5 - quality) * 0.02))
            record.easiness_factor = max(1.3, new_ef)

            record.confidence = quality / 5.0
            record.next_review_at = now + timedelta(days=record.interval_days)

            await session.commit()

    async def get_due_reviews(
        self,
        agent_name: str,
        limit: int = 20,
    ) -> list[MemoryRecord]:
        """Return memories that are due for review.

        A memory is considered "due" when ``next_review_at`` is in the past
        **or** has never been set (brand-new records with no SM-2 review
        history).
        """
        now = datetime.now(timezone.utc)
        async with self._session_factory() as session:
            stmt = (
                sa.select(MemoryRecord)
                .where(
                    MemoryRecord.agent_name == agent_name,
                    MemoryRecord.is_deleted == False,
                    sa.or_(
                        MemoryRecord.next_review_at <= now,
                        MemoryRecord.next_review_at.is_(None),
                    ),
                )
                .order_by(MemoryRecord.next_review_at.asc().nullsfirst())
                .limit(limit)
            )
            result = await session.execute(stmt)
            return list(result.scalars().all())

    # ------------------------------------------------------------------
    # Housekeeping
    # ------------------------------------------------------------------

    async def soft_delete(self, record_id: int) -> None:
        """Mark a single record as deleted (soft-delete)."""
        async with self._session_factory() as session:
            result = await session.execute(
                sa.select(MemoryRecord).where(MemoryRecord.id == record_id)
            )
            record: MemoryRecord | None = result.scalar_one_or_none()
            if record is not None:
                record.is_deleted = True
                await session.commit()

    async def cleanup_old(
        self,
        agent_name: str,
        memory_type: str = "periodic",
        max_age_days: int = 90,
    ) -> int:
        """Soft-delete periodic memories older than *max_age_days*.

        Returns the number of rows affected.
        """
        cutoff = datetime.now(timezone.utc) - timedelta(days=max_age_days)
        async with self._session_factory() as session:
            stmt = (
                sa.update(MemoryRecord)
                .where(
                    MemoryRecord.agent_name == agent_name,
                    MemoryRecord.memory_type == memory_type,
                    MemoryRecord.created_at < cutoff,
                    MemoryRecord.is_deleted == False,
                )
                .values(is_deleted=True)
            )
            result = await session.execute(stmt)
            await session.commit()
            return result.rowcount
