"""Unit-of-work types for the OpenFind framework.

Every unit of work assigned to an agent is represented as a ``TaskUnit``,
and every completed or failed execution yields a ``Result``.
"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class Difficulty(Enum):
    """Classification of task complexity used for routing and TTL assignment."""

    SIMPLE = "simple"
    SPECIAL = "special"
    DIFFICULT = "difficult"


class Status(Enum):
    """Outcome of a ``TaskUnit`` execution."""

    SUCCESS = "success"
    FAILURE = "failure"
    PARTIAL = "partial"


@dataclass
class TaskUnit:
    """A unit of work assigned to an agent.

    Carries all metadata the runtime needs for scheduling, routing, and
    lifecycle management.
    """

    description: str
    """Human-readable description of the work to perform."""

    difficulty: Difficulty = Difficulty.SIMPLE
    """How hard the task is; influences TTL and model selection."""

    context: dict[str, Any] = field(default_factory=dict)
    """Arbitrary metadata the agent may need during execution."""

    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    """Unique identifier (hex-encoded UUID)."""

    created_at: float = field(default_factory=time.time)
    """Unix timestamp of creation."""

    ttl_seconds: int = 300
    """Maximum lifetime in seconds before the task is considered stale."""

    parent_id: str | None = None
    """If set, this task is a subtask of the referenced parent task."""

    priority: int = 0
    """Scheduling priority (higher = more urgent)."""

    @property
    def is_expired(self) -> bool:
        """``True`` when the task has outlived its TTL."""
        return time.time() - self.created_at > self.ttl_seconds


@dataclass
class Result:
    """Outcome of executing a ``TaskUnit``."""

    task_id: str
    """The ``TaskUnit.id`` this result corresponds to."""

    agent_name: str
    """Name of the agent that produced this result."""

    status: Status
    """Execution outcome."""

    output: str = ""
    """Textual output produced by the agent."""

    metadata: dict[str, Any] = field(default_factory=dict)
    """Additional structured data (token counts, tool calls, errors, …)."""

    duration_ms: float = 0.0
    """Wall-clock execution time in milliseconds."""
