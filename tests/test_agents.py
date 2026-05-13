"""Tests for the agent system: imports, AbstractAgent, main agents, orchestrator."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from openfind.core.message import AgentMessage, MessageBus, MessageType
from openfind.core.task_unit import Difficulty, Result, Status, TaskUnit
from openfind.models.gateway import ModelGateway
from openfind.models.registry import ModelRegistry


# =========================================================================
# All 10 agent imports
# =========================================================================


class TestAllAgentImports:
    """Verify all 10 agent classes import correctly."""

    def test_import_main_agents(self):
        from openfind.agents.main_agents import (
            Adagent,
            ClassificationResult,
            Judagent,
            Legagent,
            ReviewVerdict,
            Teachagent,
        )
        assert Adagent is not None
        assert Judagent is not None
        assert Legagent is not None
        assert Teachagent is not None
        assert ClassificationResult is not None
        assert ReviewVerdict is not None

    def test_import_sub_agents(self):
        from openfind.agents.sub_agents import (
            CoderAgent,
            DeeperAgent,
            FronterAgent,
            LiberAgent,
            ManagerAgent,
            QuickerAgent,
        )
        assert ManagerAgent is not None
        assert CoderAgent is not None
        assert DeeperAgent is not None
        assert QuickerAgent is not None
        assert FronterAgent is not None
        assert LiberAgent is not None

    def test_import_base(self):
        from openfind.agents.base import AbstractAgent
        assert AbstractAgent is not None

    def test_import_orchestrator(self):
        from openfind.agents.orchestrator import Orchestrator, OrchestratorConfig, Span
        assert Orchestrator is not None
        assert OrchestratorConfig is not None
        assert Span is not None

    def test_import_from_init(self):
        import openfind.agents as agents

        assert hasattr(agents, "Adagent")
        assert hasattr(agents, "Legagent")
        assert hasattr(agents, "Judagent")
        assert hasattr(agents, "Teachagent")
        assert hasattr(agents, "ManagerAgent")
        assert hasattr(agents, "CoderAgent")
        assert hasattr(agents, "DeeperAgent")
        assert hasattr(agents, "QuickerAgent")
        assert hasattr(agents, "FronterAgent")
        assert hasattr(agents, "LiberAgent")
        assert hasattr(agents, "Orchestrator")


# =========================================================================
# AbstractAgent (base class)
# =========================================================================


class TestAbstractAgent:
    """Test AbstractAgent using a mock subclass."""

    def test_cannot_instantiate_abc(self):
        from openfind.agents.base import AbstractAgent

        with pytest.raises(TypeError):
            AbstractAgent(  # type: ignore[abstract]
                name="test",
                personality="friendly",
                model_preference="test-model",
            )

    def test_mock_subclass_creation(self):
        agent = _make_mock_agent(name="mock-agent")
        assert agent.name == "mock-agent"
        assert agent.personality == "test personality"
        assert agent.model_preference == "test-model"
        assert agent.max_retries == 3
        assert agent.total_input_tokens == 0
        assert agent.total_output_tokens == 0
        assert agent.accumulated_cost == 0.0

    def test_mock_subclass_custom_params(self):
        memory = MagicMock()
        coord = MagicMock()
        gateway = MagicMock()
        agent = _make_mock_agent(
            name="custom",
            personality="bold",
            model_preference="gpt-4",
            memory=memory,
            tool_coordinator=coord,
            model_gateway=gateway,
            max_retries=5,
        )
        assert agent.memory is memory
        assert agent.tool_coordinator is coord
        assert agent.model_gateway is gateway
        assert agent.max_retries == 5

    @pytest.mark.asyncio
    async def test_track_llm_call_under_budget(self):
        agent = _make_mock_agent(name="budget-agent")
        agent.task_budget = 10.0
        ok = await agent.track_llm_call(input_tokens=100, output_tokens=50, cost=1.0)
        assert ok is True
        assert agent.total_input_tokens == 100
        assert agent.total_output_tokens == 50
        assert agent.accumulated_cost == 1.0

    @pytest.mark.asyncio
    async def test_track_llm_call_over_budget(self):
        agent = _make_mock_agent(name="over-budget")
        agent.task_budget = 1.0
        ok = await agent.track_llm_call(input_tokens=0, output_tokens=0, cost=2.0)
        assert ok is False
        assert agent.accumulated_cost == 2.0

    @pytest.mark.asyncio
    async def test_track_llm_call_accumulates(self):
        agent = _make_mock_agent(name="accumulate")
        agent.task_budget = 100.0
        await agent.track_llm_call(10, 20, 0.5)
        await agent.track_llm_call(30, 40, 1.5)
        assert agent.total_input_tokens == 40
        assert agent.total_output_tokens == 60
        assert agent.accumulated_cost == 2.0

    @pytest.mark.asyncio
    async def test_save_memory_with_backend(self):
        memory = MagicMock()
        memory.remember = AsyncMock(return_value=42)
        agent = _make_mock_agent(name="mem-agent", memory=memory)
        rid = await agent.save_memory(key="k", value="v")
        assert rid == 42
        memory.remember.assert_called_once_with(key="k", value="v", memory_type="periodic")

    @pytest.mark.asyncio
    async def test_save_memory_without_backend(self):
        agent = _make_mock_agent(name="no-mem")
        rid = await agent.save_memory(key="k", value="v")
        assert rid == 0

    @pytest.mark.asyncio
    async def test_recall_memory_with_backend(self):
        memory = MagicMock()
        memory.recall = AsyncMock(return_value=[{"key": "k", "value": "v"}])
        agent = _make_mock_agent(name="recall-agent", memory=memory)
        results = await agent.recall_memory(query="test")
        assert len(results) == 1
        assert results[0]["key"] == "k"

    @pytest.mark.asyncio
    async def test_recall_memory_without_backend(self):
        agent = _make_mock_agent(name="no-recall")
        results = await agent.recall_memory(query="test")
        assert results == []

    @pytest.mark.asyncio
    async def test_call_tool_with_coordinator(self):
        coord = MagicMock()
        coord.execute = AsyncMock(return_value={"result": "done"})
        agent = _make_mock_agent(name="tool-user", tool_coordinator=coord)
        result = await agent.call_tool("some-tool", param1="value")
        assert result == {"result": "done"}
        coord.execute.assert_called_once()

    @pytest.mark.asyncio
    async def test_call_tool_without_coordinator(self):
        agent = _make_mock_agent(name="no-tools")
        with pytest.raises(RuntimeError, match="no ToolCoordinator configured"):
            await agent.call_tool("any-tool")

    def test_get_available_tools_without_coordinator(self):
        agent = _make_mock_agent(name="no-tools")
        assert agent.get_available_tools() == []

    def test_get_available_tools_with_coordinator_no_registry(self):
        coord = MagicMock()
        coord._registry = None
        agent = _make_mock_agent(name="no-reg", tool_coordinator=coord)
        tools = agent.get_available_tools()
        assert tools == []


# =========================================================================
# Adagent
# =========================================================================


class TestAdagent:
    def test_init_defaults(self):
        from openfind.agents.main_agents import Adagent

        agent = Adagent()
        assert agent.name == "adagent"
        assert agent.model_preference == "deepseek-v4-flash-free"
        assert agent.max_retries == 3

    def test_init_custom(self):
        from openfind.agents.main_agents import Adagent

        gateway = MagicMock(spec=ModelGateway)
        agent = Adagent(
            name="custom-adagent",
            model_preference="gpt-4",
            model_gateway=gateway,
            confidence_threshold=0.8,
        )
        assert agent.name == "custom-adagent"
        assert agent.model_preference == "gpt-4"
        assert agent._confidence_threshold == 0.8

    @pytest.mark.asyncio
    async def test_classify_heuristic_simple(self):
        from openfind.agents.main_agents import Adagent

        agent = Adagent()
        task = TaskUnit(
            description="print hello world",
            difficulty=Difficulty.SIMPLE,
        )
        result = agent._classify_heuristic(task)
        assert result.difficulty == "simple"
        assert result.confidence >= 0.7

    @pytest.mark.asyncio
    async def test_classify_heuristic_difficult_keyword(self):
        from openfind.agents.main_agents import Adagent

        agent = Adagent()
        task = TaskUnit(
            description="Design and architect a complex multi-step pipeline",
            difficulty=Difficulty.SIMPLE,
        )
        result = agent._classify_heuristic(task)
        assert result.difficulty == "difficult"

    @pytest.mark.asyncio
    async def test_classify_heuristic_special_keyword(self):
        from openfind.agents.main_agents import Adagent

        agent = Adagent()
        task = TaskUnit(
            description="Use the mcp plugin for database migration",
            difficulty=Difficulty.SIMPLE,
        )
        result = agent._classify_heuristic(task)
        assert result.difficulty == "special"

    @pytest.mark.asyncio
    async def test_classify_with_mock_gateway(self, mock_gateway):
        from openfind.agents.main_agents import Adagent

        agent = Adagent(model_gateway=mock_gateway)
        task = TaskUnit(description="test task", difficulty=Difficulty.SIMPLE)
        result = await agent.classify(task)
        assert result.difficulty == "simple"
        assert result.confidence == 0.95

    @pytest.mark.asyncio
    async def test_classify_without_gateway_fallsback(self):
        from openfind.agents.main_agents import Adagent

        agent = Adagent()
        task = TaskUnit(description="hello", difficulty=Difficulty.SIMPLE)
        result = await agent.classify(task)
        assert result is not None
        assert result.difficulty is not None

    @pytest.mark.asyncio
    async def test_classify_with_llm_failure_fallsback(self):
        from openfind.agents.main_agents import Adagent

        gateway = MagicMock(spec=ModelGateway)
        gateway.complete = AsyncMock(side_effect=RuntimeError("LLM down"))
        agent = Adagent(model_gateway=gateway)
        task = TaskUnit(description="test", difficulty=Difficulty.SIMPLE)
        result = await agent._classify_with_llm(task)
        # Falls back to heuristic
        assert result.difficulty is not None


# =========================================================================
# ClassificationResult
# =========================================================================


class TestClassificationResult:
    def test_defaults(self):
        from openfind.agents.main_agents import ClassificationResult

        cr = ClassificationResult()
        assert cr.difficulty == "simple"
        assert cr.confidence == 0.0
        assert cr.should_escalate() is True

    def test_should_not_escalate(self):
        from openfind.agents.main_agents import ClassificationResult

        cr = ClassificationResult(confidence=0.85)
        assert cr.should_escalate() is False

    def test_fallback_to_simple(self):
        from openfind.agents.main_agents import ClassificationResult

        cr = ClassificationResult(difficulty="simple")
        assert cr.fallback_to() == "special"

    def test_fallback_to_special(self):
        from openfind.agents.main_agents import ClassificationResult

        cr = ClassificationResult(difficulty="special")
        assert cr.fallback_to() == "difficult"


# =========================================================================
# Legagent
# =========================================================================


class TestLegagent:
    def test_init(self):
        from openfind.agents.main_agents import Legagent

        agent = Legagent()
        assert agent.name == "legagent"
        assert agent.model_preference == "deepseek-v4-flash-free"

    @pytest.mark.asyncio
    async def test_plan_with_mock_gateway(self, mock_gateway):
        from openfind.agents.main_agents import Legagent

        agent = Legagent(model_gateway=mock_gateway)
        task = TaskUnit(
            description="Build a web app",
            difficulty=Difficulty.SIMPLE,
        )
        result = await agent.process(task)
        assert result is not None
        assert isinstance(result, Result)

    @pytest.mark.asyncio
    async def test_fan_out_creates_sub_tasks(self):
        from openfind.agents.main_agents import Legagent

        sub_agents = {
            "quickeragent": MagicMock(),
            "coderagent": MagicMock(),
        }
        agent = Legagent()
        task = TaskUnit(
            description="Implement login page",
            difficulty=Difficulty.SPECIAL,
            context={"sub_agents": sub_agents},
            priority=1,
            ttl_seconds=120,
        )
        # Legagent should accept the task and produce a result even without gateway
        result = await agent.process(task)
        assert result is not None
        assert isinstance(result, Result)


# =========================================================================
# Judagent / Teachagent
# =========================================================================


class TestJudagent:
    def test_init(self):
        from openfind.agents.main_agents import Judagent

        agent = Judagent()
        assert agent.name == "judagent"
        assert agent.model_preference == "deepseek-v4-flash-free"

    @pytest.mark.asyncio
    async def test_process_returns_result(self):
        from openfind.agents.main_agents import Judagent

        agent = Judagent()
        task = TaskUnit(description="review this", difficulty=Difficulty.SIMPLE)
        result = await agent.process(task)
        assert result is not None
        assert isinstance(result, Result)


class TestTeachagent:
    def test_init(self):
        from openfind.agents.main_agents import Teachagent

        agent = Teachagent()
        assert agent.name == "teachagent"
        assert agent.model_preference == "deepseek-v4-flash-free"

    @pytest.mark.asyncio
    async def test_process_returns_result(self):
        from openfind.agents.main_agents import Teachagent

        agent = Teachagent()
        task = TaskUnit(description="teach something", difficulty=Difficulty.SPECIAL)
        result = await agent.process(task)
        assert result is not None
        assert isinstance(result, Result)

    @pytest.mark.asyncio
    async def test_cold_start_without_memory(self):
        from openfind.agents.main_agents import Teachagent

        agent = Teachagent()
        # Should not raise
        await agent.cold_start()

    @pytest.mark.asyncio
    async def test_cold_start_with_memory(self):
        from openfind.agents.main_agents import Teachagent

        memory = MagicMock()
        memory.remember = AsyncMock(return_value=1)
        agent = Teachagent(
            memory=memory,
            seed_memories={
                "agent1": [{"principle": "test", "category": "test"}],
            },
        )
        await agent.cold_start()
        memory.remember.assert_called()


# =========================================================================
# Sub-agents
# =========================================================================


class TestSubAgentImportsAndConstruction:
    def test_manager_agent(self):
        from openfind.agents.sub_agents import ManagerAgent

        memory = MagicMock()
        model_registry = MagicMock()
        agent = ManagerAgent(memory=memory, model_registry=model_registry)
        assert agent.name == "ManagerAgent"

    def test_coder_agent(self):
        from openfind.agents.sub_agents import CoderAgent

        memory = MagicMock()
        agent = CoderAgent(memory=memory)
        assert agent.name == "CoderAgent"

    def test_deeper_agent(self):
        from openfind.agents.sub_agents import DeeperAgent

        memory = MagicMock()
        agent = DeeperAgent(memory=memory)
        assert agent.name == "DeeperAgent"

    def test_quicker_agent(self):
        from openfind.agents.sub_agents import QuickerAgent

        memory = MagicMock()
        agent = QuickerAgent(memory=memory)
        assert agent.name == "QuickerAgent"

    def test_fronter_agent(self):
        from openfind.agents.sub_agents import FronterAgent

        memory = MagicMock()
        agent = FronterAgent(memory=memory)
        assert agent.name == "FronterAgent"

    def test_liber_agent(self):
        from openfind.agents.sub_agents import LiberAgent

        memory = MagicMock()
        agent = LiberAgent(memory=memory)
        assert agent.name == "LiberAgent"


# =========================================================================
# Orchestrator
# =========================================================================


class TestOrchestratorConfig:
    def test_defaults(self):
        from openfind.agents.orchestrator import OrchestratorConfig

        cfg = OrchestratorConfig()
        assert cfg.adagent_name == "adagent"
        assert cfg.legagent_name == "legagent"
        assert cfg.judagent_name == "judagent"
        assert cfg.teachagent_name == "teachagent"
        assert cfg.default_model == "deepseek-v4-flash-free"
        assert len(cfg.model_fallback_chain) == 3
        assert cfg.ttl_scan_interval_seconds == 10.0
        assert cfg.enable_observability is True


class TestOrchestrator:
    def test_init(self):
        from openfind.agents.orchestrator import Orchestrator

        orch = Orchestrator()
        assert orch.config is not None
        assert orch.adagent is None
        assert orch.legagent is None
        assert orch.judagent is None
        assert orch.teachagent is None
        assert orch._bootstrap_done is False
        assert orch.message_bus is not None

    def test_init_with_custom_config(self):
        from openfind.agents.orchestrator import Orchestrator, OrchestratorConfig

        cfg = OrchestratorConfig(default_model="gpt-4")
        orch = Orchestrator(config=cfg)
        assert orch.config.default_model == "gpt-4"

    def test_init_with_dependencies(self, model_registry, mock_gateway):
        from openfind.agents.orchestrator import Orchestrator

        orch = Orchestrator(
            model_registry=model_registry,
            model_gateway=mock_gateway,
        )
        assert orch.model_registry is model_registry
        assert orch.model_gateway is mock_gateway

    @pytest.mark.asyncio
    async def test_bootstrap_creates_agents(self):
        from openfind.agents.orchestrator import Orchestrator

        orch = Orchestrator()
        await orch.bootstrap()
        assert orch.adagent is not None
        assert orch.legagent is not None
        assert orch.judagent is not None
        assert orch.teachagent is not None
        assert orch._bootstrap_done is True

    @pytest.mark.asyncio
    async def test_bootstrap_idempotent(self):
        from openfind.agents.orchestrator import Orchestrator

        orch = Orchestrator()
        await orch.bootstrap()
        await orch.bootstrap()  # second call should be no-op
        assert orch._bootstrap_done is True

    @pytest.mark.asyncio
    async def test_execute_task_expired(self):
        from openfind.agents.orchestrator import Orchestrator

        orch = Orchestrator()
        task = TaskUnit(description="old task", ttl_seconds=0)
        import time

        time.sleep(0.01)
        result = await orch.execute_task(task)
        assert result.status == Status.FAILURE
        assert "expired" in result.output

    @pytest.mark.asyncio
    async def test_execute_task_no_model(self):
        from openfind.agents.orchestrator import Orchestrator

        registry = ModelRegistry()
        # No models registered, no fallback available
        orch = Orchestrator(model_registry=registry)
        # Set a model that won't be available
        orch.config.default_model = "nonexistent"
        task = TaskUnit(description="test", difficulty=Difficulty.SIMPLE)
        result = await orch.execute_task(task)
        assert result.status == Status.FAILURE
        assert "No available model" in result.output

    @pytest.mark.asyncio
    async def test_shutdown(self):
        from openfind.agents.orchestrator import Orchestrator

        orch = Orchestrator()
        await orch.bootstrap()
        await orch.shutdown()
        # After shutdown the TTL monitor task is cancelled
        assert orch._ttl_monitor_task is not None
        assert orch._ttl_monitor_task.cancelled()

    @pytest.mark.asyncio
    async def test_execute_task_with_bootstrap(self, model_registry, mock_gateway):
        from openfind.agents.orchestrator import Orchestrator

        orch = Orchestrator(
            model_registry=model_registry,
            model_gateway=mock_gateway,
        )
        await orch.bootstrap()
        task = TaskUnit(
            description="simple task",
            difficulty=Difficulty.SIMPLE,
            ttl_seconds=60,
        )
        result = await orch.execute_task(task)
        assert result is not None
        assert isinstance(result, Result)

    def test_required_capability_mapping(self):
        from openfind.agents.orchestrator import Orchestrator

        simple_task = TaskUnit(description="simple", difficulty=Difficulty.SIMPLE)
        special_task = TaskUnit(description="special", difficulty=Difficulty.SPECIAL)
        difficult_task = TaskUnit(description="hard", difficulty=Difficulty.DIFFICULT)

        assert Orchestrator._required_capability(simple_task) == "fast"
        assert Orchestrator._required_capability(special_task) == "reasoning"
        assert Orchestrator._required_capability(difficult_task) == "code"


# =========================================================================
# Span (observability)
# =========================================================================


class TestSpan:
    def test_span_lifecycle(self):
        from openfind.agents.orchestrator import Span

        span = Span("test-span", key="value")
        assert span.name == "test-span"
        assert span.attributes["key"] == "value"
        assert span.status == "ok"

        with span:
            assert span.start_time > 0

        assert span.end_time > 0
        assert span.duration_ms() > 0

    def test_span_set_attribute(self):
        from openfind.agents.orchestrator import Span

        span = Span("test")
        span.set_attribute("color", "blue")
        assert span.attributes["color"] == "blue"

    def test_span_set_status(self):
        from openfind.agents.orchestrator import Span

        span = Span("test")
        span.set_status("error")
        assert span.status == "error"


# =========================================================================
# Helpers
# =========================================================================


def _make_mock_agent(
    name: str = "mock-agent",
    personality: str = "test personality",
    model_preference: str = "test-model",
    memory: Any = None,
    tool_coordinator: Any = None,
    model_gateway: Any = None,
    max_retries: int = 3,
) -> "AbstractAgent":
    """Create a concrete mock subclass of AbstractAgent for testing."""
    from openfind.agents.base import AbstractAgent

    class _MockAgent(AbstractAgent):
        async def process(self, task: TaskUnit) -> Result:
            return Result(
                task_id=task.id,
                agent_name=self.name,
                status=Status.SUCCESS,
                output=f"processed {task.description}",
            )

    return _MockAgent(
        name=name,
        personality=personality,
        model_preference=model_preference,
        memory=memory,
        tool_coordinator=tool_coordinator,
        model_gateway=model_gateway,
        max_retries=max_retries,
    )
