"""Shared fixtures for OpenFind tests.

Provides pytest fixtures for Config, ModelRegistry, TaskUnit instances,
AgentMessage, and MockModelGateway that all test modules can reuse.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from openfind.core.agent_types import AgentType
from openfind.core.message import AgentMessage, MessageType
from openfind.core.task_unit import Difficulty, TaskUnit
from openfind.models.gateway import ModelGateway
from openfind.models.registry import ModelInfo, ModelRegistry


# ---------------------------------------------------------------------------
# Fixtures: Config
# ---------------------------------------------------------------------------


@pytest.fixture(scope="session")
def config_dir() -> Path:
    """Return the absolute path to the project's config directory."""
    return Path(__file__).resolve().parent.parent / "config"


# ---------------------------------------------------------------------------
# Fixtures: ModelRegistry + ModelInfo
# ---------------------------------------------------------------------------


@pytest.fixture
def sample_model_info() -> ModelInfo:
    """A default ModelInfo instance for testing."""
    return ModelInfo(
        model_id="test-model",
        capabilities=["code", "reasoning", "chat"],
        context_window=16384,
        latency_ms=500,
        cost_per_1k_input=0.0,
        cost_per_1k_output=0.0,
        fallback_models=["fallback-model"],
        provider="test",
        max_output_tokens=4096,
    )


@pytest.fixture
def fallback_model_info() -> ModelInfo:
    """A fallback ModelInfo for fallback-chain testing."""
    return ModelInfo(
        model_id="fallback-model",
        capabilities=["chat", "reasoning"],
        context_window=8192,
        latency_ms=1000,
        cost_per_1k_input=0.0,
        cost_per_1k_output=0.0,
        provider="test",
        max_output_tokens=2048,
    )


@pytest.fixture
def model_registry(
    sample_model_info: ModelInfo,
    fallback_model_info: ModelInfo,
) -> ModelRegistry:
    """Pre-populated ModelRegistry with two models."""
    registry = ModelRegistry()
    registry.register_model(sample_model_info)
    registry.register_model(fallback_model_info)
    return registry


# ---------------------------------------------------------------------------
# Fixtures: TaskUnit instances
# ---------------------------------------------------------------------------


@pytest.fixture
def simple_task() -> TaskUnit:
    """A simple task with low difficulty."""
    return TaskUnit(
        description="Print hello world",
        difficulty=Difficulty.SIMPLE,
        context={"task_type": "greeting"},
        priority=0,
        ttl_seconds=60,
    )


@pytest.fixture
def special_task() -> TaskUnit:
    """A special task requiring specialised tools."""
    return TaskUnit(
        description="Create a database migration for the user model",
        difficulty=Difficulty.SPECIAL,
        context={"task_type": "migration", "language": "python"},
        priority=1,
        ttl_seconds=120,
    )


@pytest.fixture
def difficult_task() -> TaskUnit:
    """A difficult multi-step task."""
    return TaskUnit(
        description="Design and implement a microservice architecture with 5 services",
        difficulty=Difficulty.DIFFICULT,
        context={"task_type": "architecture", "stack": "python"},
        priority=2,
        ttl_seconds=600,
    )


# ---------------------------------------------------------------------------
# Fixtures: AgentMessage
# ---------------------------------------------------------------------------


@pytest.fixture
def sample_message() -> AgentMessage:
    """A basic AgentMessage for testing serialization and routing."""
    return AgentMessage(
        sender="test-agent",
        recipient="test-recipient",
        msg_type=MessageType.REQUEST,
        payload={"action": "greet", "name": "world"},
        priority=0,
        ttl_seconds=300,
    )


# ---------------------------------------------------------------------------
# Fixtures: MockModelGateway
# ---------------------------------------------------------------------------


@pytest.fixture
def mock_gateway() -> MagicMock:
    """A mock ModelGateway that returns canned responses.

    The mock's ``complete()`` method returns a JSON string suitable for
    Adagent classification or any other structured response.
    """
    gateway = MagicMock(spec=ModelGateway)
    gateway.registry = MagicMock()
    gateway.default_model = "test-model"

    # Default return for complete()
    gateway.complete = AsyncMock(
        return_value=(
            '{"difficulty": "simple", "task_type": "greeting", '
            '"confidence": 0.95, "reasoning": "trivial task", '
            '"suggested_agent_type": "quicker"}'
        )
    )

    # Default return for complete_with_tools()
    gateway.complete_with_tools = AsyncMock(return_value=("output", None))

    # Default return for complete_structured()
    gateway.complete_structured = AsyncMock(return_value=MagicMock())

    return gateway


@pytest.fixture
def mock_model_gateway() -> MagicMock:
    """Alias for mock_gateway — used in agent tests."""
    return mock_gateway()


# ---------------------------------------------------------------------------
# Fixtures: Plugin registry + tool coordinator helpers
# ---------------------------------------------------------------------------


@pytest.fixture
def mock_plugin_registry() -> MagicMock:
    """A mock PluginRegistry."""
    registry = MagicMock()
    registry.mcp_tools = {}
    registry.agent_types = {}
    registry.agent_plugins = {}
    registry.capability_index = {}
    registry.get_tool = MagicMock(return_value=None)
    return registry


@pytest.fixture
def mock_tool_coordinator() -> MagicMock:
    """A mock ToolCoordinator."""
    coord = MagicMock()
    coord.execute = AsyncMock(return_value={"result": "ok"})
    coord.get_tools_for_agent = MagicMock(return_value=[])
    return coord


@pytest.fixture
def mock_agent_memory() -> MagicMock:
    """A mock AgentMemory."""
    memory = MagicMock()
    memory.remember = AsyncMock(return_value=1)
    memory.recall = AsyncMock(return_value=[])
    memory.forget = AsyncMock(return_value=True)
    memory.review = AsyncMock(return_value=None)
    return memory
