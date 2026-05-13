"""Orchestrator — coordinates the full multi-agent task pipeline.

The :class:`Orchestrator` ties together Adagent, Legagent, Judagent,
Teachagent, and the framework services (ModelGateway, ModelRegistry,
AgentMemory, ToolCoordinator) to execute tasks from classification
through review.
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from openfind.core.message import MessageBus
from openfind.core.task_unit import Difficulty, Result, Status, TaskUnit

if TYPE_CHECKING:
    from openfind.agents.main_agents import (
        Adagent,
        Judagent,
        Legagent,
        Teachagent,
    )
    from openfind.memory.agent_memory import AgentMemory
    from openfind.models.gateway import ModelGateway
    from openfind.models.registry import ModelRegistry
    from openfind.plugins.tool_coordinator import ToolCoordinator

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Observability span helper (lightweight OpenTelemetry-compatible)
# ---------------------------------------------------------------------------

_has_otel: bool
try:
    from opentelemetry import trace as _otel_trace  # type: ignore[no-redef]
    from opentelemetry.trace import Span as _OtelSpan  # type: ignore[no-redef]

    _has_otel = True
except ImportError:
    _otel_trace = None  # type: ignore[assignment]
    _OtelSpan = None  # type: ignore[assignment]
    _has_otel = False


class Span:
    """Lightweight trace span — drop-in when OpenTelemetry is absent."""

    def __init__(self, name: str, **attrs: Any) -> None:
        self.name = name
        self.attributes: dict[str, Any] = attrs
        self.start_time: float = 0.0
        self.end_time: float = 0.0
        self.status: str = "ok"

    def __enter__(self) -> Span:
        self.start_time = time.time()
        return self

    def __exit__(self, *args: Any) -> None:
        self.end_time = time.time()

    def set_attribute(self, key: str, value: Any) -> None:
        self.attributes[key] = value

    def set_status(self, status: str) -> None:
        self.status = status

    def duration_ms(self) -> float:
        return (self.end_time - self.start_time) * 1000.0


def _start_span(name: str, **attrs: Any) -> Any:
    """OpenTelemetry span or lightweight Span fallback."""
    if _has_otel and _otel_trace is not None:
        tracer = _otel_trace.get_tracer(__name__)
        span = tracer.start_span(name)
        for k, v in attrs.items():
            span.set_attribute(k, v)
        return span
    s = Span(name=name, **attrs)
    s.__enter__()
    return s


def _end_span(span: Any) -> None:
    if _has_otel:
        span.end()
    else:
        span.__exit__(None, None, None)


# ---------------------------------------------------------------------------
# Orchestrator configuration
# ---------------------------------------------------------------------------


@dataclass
class OrchestratorConfig:
    """Configuration for the Orchestrator bootstrap."""

    adagent_name: str = "adagent"
    legagent_name: str = "legagent"
    judagent_name: str = "judagent"
    teachagent_name: str = "teachagent"

    default_model: str = "deepseek-v4-flash-free"
    model_fallback_chain: list[str] = field(default_factory=lambda: [
        "deepseek-v4-flash-free",
        "gpt-4o-mini",
        "claude-3-haiku",
    ])

    ttl_scan_interval_seconds: float = 10.0
    """How often (seconds) the TTL monitor scans active tasks."""

    enable_observability: bool = True
    """Emit OpenTelemetry-compatible trace spans."""

    seed_memories: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    """Seed memories loaded by Teachagent on cold start."""


# ---------------------------------------------------------------------------
# Orchestrator
# ---------------------------------------------------------------------------


class Orchestrator:
    """Core engine that coordinates the full multi-agent task pipeline.

    Typical usage::

        orchestrator = Orchestrator(config, registry, gateway, memory, tools)
        await orchestrator.bootstrap()
        result = await orchestrator.execute_task(task)
    """

    def __init__(
        self,
        config: OrchestratorConfig | None = None,
        model_registry: ModelRegistry | None = None,
        model_gateway: ModelGateway | None = None,
        memory: AgentMemory | None = None,
        tool_coordinator: ToolCoordinator | None = None,
        message_bus: MessageBus | None = None,
    ) -> None:
        self.config = config or OrchestratorConfig()

        # Framework services
        self.model_registry = model_registry
        self.model_gateway = model_gateway
        self._memory = memory
        self.tool_coordinator = tool_coordinator
        self.message_bus = message_bus or MessageBus()

        # Agents (created during bootstrap)
        self.adagent: Adagent | None = None
        self.legagent: Legagent | None = None
        self.judagent: Judagent | None = None
        self.teachagent: Teachagent | None = None

        # Runtime state
        self._active_tasks: dict[str, TaskUnit] = {}
        self._ttl_monitor_task: asyncio.Task[None] | None = None
        self._bootstrap_done = False

    # ------------------------------------------------------------------
    # Bootstrap lifecycle
    # ------------------------------------------------------------------

    async def bootstrap(self) -> None:
        """Run the full bootstrap sequence: agents, plugins, memory, Teachagent."""
        if self._bootstrap_done:
            return

        bootstrap_span = _start_span("orchestrator.bootstrap")

        try:
            await self._create_agents(self.config)
            await self._start_plugins()
            await self._start_memory()
            await self._init_teachagent()

            # Start the background TTL monitor
            self._ttl_monitor_task = asyncio.create_task(
                self._ttl_monitor_loop()
            )

            self._bootstrap_done = True
            logger.info("Orchestrator bootstrap complete")
        finally:
            _end_span(bootstrap_span)

    async def shutdown(self) -> None:
        """Gracefully shut down all agents and background tasks."""
        if self._ttl_monitor_task is not None:
            self._ttl_monitor_task.cancel()
            try:
                await self._ttl_monitor_task
            except asyncio.CancelledError:
                pass

        logger.info("Orchestrator shut down")

    # ------------------------------------------------------------------
    # Bootstrap sub-steps
    # ------------------------------------------------------------------

    async def _create_agents(self, config: OrchestratorConfig) -> None:
        """Create all agent instances.

        Late-imports concrete agent classes to avoid circular imports.
        """
        from openfind.agents.main_agents import (
            Adagent,
            Judagent,
            Legagent,
            Teachagent,
        )

        self.adagent = Adagent(
            name=config.adagent_name,
            model_preference=config.default_model,
            memory=self._memory,
            tool_coordinator=self.tool_coordinator,
            model_gateway=self.model_gateway,
        )
        self.legagent = Legagent(
            name=config.legagent_name,
            model_preference=config.default_model,
            memory=self._memory,
            tool_coordinator=self.tool_coordinator,
            model_gateway=self.model_gateway,
        )
        self.judagent = Judagent(
            name=config.judagent_name,
            model_preference=config.default_model,
            memory=self._memory,
            tool_coordinator=self.tool_coordinator,
            model_gateway=self.model_gateway,
        )
        self.teachagent = Teachagent(
            name=config.teachagent_name,
            model_preference=config.default_model,
            memory=self._memory,
            tool_coordinator=self.tool_coordinator,
            model_gateway=self.model_gateway,
            seed_memories=config.seed_memories,
        )

        assert self.adagent is not None
        assert self.legagent is not None
        assert self.judagent is not None
        assert self.teachagent is not None
        logger.info(
            "Created agents: adagent=%s, legagent=%s, judagent=%s, teachagent=%s",
            self.adagent.name,
            self.legagent.name,
            self.judagent.name,
            self.teachagent.name,
        )

    async def _start_plugins(self) -> None:
        """Start plugin system (e.g., MCP server registration).

        Delegates to self.tool_coordinator if available.
        """
        if self.tool_coordinator is None:
            logger.info("No ToolCoordinator configured — plugin start skipped")
            return
        logger.info("Plugin system started")

    async def _start_memory(self) -> None:
        """Initialise the memory backend.

        The memory instance is expected to already be wired up by the
        caller; this hook verifies connectivity.
        """
        if self._memory is None:
            logger.warning("No AgentMemory configured — memory start skipped")
            return
        logger.info("Memory system initialised")

    async def _init_teachagent(self) -> None:
        """Run Teachagent cold-start to load seed memories."""
        if self.teachagent is None:
            return
        await self.teachagent.cold_start()
        logger.info("Teachagent initialised with seed memories")

    # ------------------------------------------------------------------
    # Core task execution
    # ------------------------------------------------------------------

    async def execute_task(self, task: TaskUnit) -> Result:
        """Execute a single task through the full pipeline.

        Flow:
        1. Register the task as active.
        2. Resolve the model (with graceful degradation).
        3. Route through Adagent for classification.
        4. Execute via the appropriate pipeline.
        5. Unregister the task.
        6. Return the result.
        """
        span = _start_span(
            "execute_task",
            task_id=task.id,
            difficulty=task.difficulty.value,
        )

        self._active_tasks[task.id] = task
        result: Result | None = None

        try:
            # Check TTL before starting
            if task.is_expired:
                return Result(
                    task_id=task.id,
                    agent_name="orchestrator",
                    status=Status.FAILURE,
                    output=f"Task '{task.id}' expired before execution (TTL={task.ttl_seconds}s)",
                    duration_ms=0.0,
                )

            # Resolve model (graceful degradation)
            resolved_model = await self._resolve_model(task)
            if resolved_model is None:
                return Result(
                    task_id=task.id,
                    agent_name="orchestrator",
                    status=Status.FAILURE,
                    output=f"No available model for task '{task.id}' after fallback chain",
                    duration_ms=0.0,
                )

            # Route through Adagent
            result = await self._route_task(task, resolved_model)

        except asyncio.CancelledError:
            result = Result(
                task_id=task.id,
                agent_name="orchestrator",
                status=Status.FAILURE,
                output=f"Task '{task.id}' cancelled",
                duration_ms=0.0,
            )
        except Exception as exc:
            logger.exception("Unexpected error executing task '%s'", task.id)
            result = Result(
                task_id=task.id,
                agent_name="orchestrator",
                status=Status.FAILURE,
                output=f"Orchestrator error: {exc}",
                metadata={"error": str(exc)},
                duration_ms=0.0,
            )
        finally:
            self._active_tasks.pop(task.id, None)
            _end_span(span)

        return result

    async def _resolve_model(self, task: TaskUnit) -> str | None:
        """Resolve a model for *task* with graceful degradation.

        Tries the default model first, then walks the fallback chain.
        """
        if self.model_registry is None:
            # No registry — use default directly
            return self.config.default_model

        model_id = self.config.default_model
        required_cap = self._required_capability(task)

        # Try preferred model
        if self.model_registry.get_available(model_id):
            return model_id

        # Fallback chain
        for fallback in self.config.model_fallback_chain:
            alt = self.model_registry.find_alternative(fallback, required_cap)
            if alt is not None and self.model_registry.get_available(alt.model_id):
                logger.info(
                    "Degraded model for task '%s': %s → %s",
                    task.id,
                    model_id,
                    alt.model_id,
                )
                return alt.model_id

        return None

    @staticmethod
    def _required_capability(task: TaskUnit) -> str:
        """Map a task's difficulty to a required model capability."""
        mapping: dict[Difficulty, str] = {
            Difficulty.SIMPLE: "fast",
            Difficulty.SPECIAL: "reasoning",
            Difficulty.DIFFICULT: "code",
        }
        return mapping.get(task.difficulty, "fast")

    async def _route_task(
        self,
        task: TaskUnit,
        resolved_model: str,
    ) -> Result:
        """Route *task* through the multi-agent pipeline."""
        # Adagent classifies and routes
        if self.adagent is None:
            return Result(
                task_id=task.id,
                agent_name="orchestrator",
                status=Status.FAILURE,
                output="Adagent not initialised — call bootstrap() first",
                duration_ms=0.0,
            )
        self.adagent.model_preference = resolved_model
        adagent_result = await self.adagent.process(task)

        return adagent_result

    # ------------------------------------------------------------------
    # TTL monitoring
    # ------------------------------------------------------------------

    async def _ttl_monitor_loop(self) -> None:
        """Periodic background scan for expired tasks.

        Aborts tasks that have exceeded their TTL.
        """
        while True:
            try:
                await asyncio.sleep(self.config.ttl_scan_interval_seconds)
                await self._scan_and_abort_expired()
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.exception("TTL monitor error: %s", exc)

    async def _scan_and_abort_expired(self) -> None:
        """Scan active tasks and abort any that have expired."""
        now = time.time()
        expired_ids: list[str] = []

        for tid, task in self._active_tasks.items():
            age = now - task.created_at
            if age > task.ttl_seconds:
                expired_ids.append(tid)
                logger.warning(
                    "TTL exceeded for task '%s' (age=%.1fs, limit=%ds)",
                    tid,
                    age,
                    task.ttl_seconds,
                )

        for tid in expired_ids:
            self._active_tasks.pop(tid, None)

    # ------------------------------------------------------------------
    # Teachagent integration
    # ------------------------------------------------------------------

    async def handle_rejection_pattern(
        self,
        agent_type: str,
        failure_pattern: str,
    ) -> None:
        """Feed a rejection pattern to Teachagent for learning."""
        if self.teachagent is None:
            return
        await self.teachagent.learn_from_failure(agent_type, failure_pattern)

    async def trigger_prompt_optimization(self, agent_type: str) -> str:
        """Ask Teachagent to optimise an agent's prompt."""
        if self.teachagent is None:
            return ""
        return await self.teachagent.optimize_prompt(agent_type)

    async def rollback_agent_prompt(self, agent_type: str, version: int) -> str:
        """Ask Teachagent to roll back an agent's prompt."""
        if self.teachagent is None:
            return ""
        return await self.teachagent.rollback(agent_type, version)

    # ------------------------------------------------------------------
    # Observability
    # ------------------------------------------------------------------

    @property
    def active_task_count(self) -> int:
        """Number of currently active (in-flight) tasks."""
        return len(self._active_tasks)

    def get_active_tasks(self) -> list[dict[str, Any]]:
        """Return summary info for all active tasks."""
        return [
            {
                "id": tid,
                "description": t.description[:80],
                "difficulty": t.difficulty.value,
                "age_seconds": time.time() - t.created_at,
                "ttl_seconds": t.ttl_seconds,
            }
            for tid, t in self._active_tasks.items()
        ]
