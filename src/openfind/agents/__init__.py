"""Agent implementations for the OpenFind framework.

Concrete agent classes are registered here via lazy imports to avoid
circular dependencies during package initialisation.
"""

from __future__ import annotations

from openfind.agents.base import AbstractAgent
from openfind.agents.main_agents import (
    Adagent,
    ClassificationResult,
    Judagent,
    Legagent,
    ReviewVerdict,
    Teachagent,
)
from openfind.agents.sub_agents import (
    AgentType,
    ManagerAgent,
    CoderAgent,
    DeeperAgent,
    QuickerAgent,
    FronterAgent,
    LiberAgent,
)
from openfind.agents.orchestrator import Orchestrator, OrchestratorConfig, Span

__all__ = [
    # Base
    "AbstractAgent",
    # AgentType
    "AgentType",
    # Main governance agents
    "Adagent",
    "Legagent",
    "Judagent",
    "Teachagent",
    # Sub agents
    "ManagerAgent",
    "CoderAgent",
    "DeeperAgent",
    "QuickerAgent",
    "FronterAgent",
    "LiberAgent",
    # Shared data types
    "ClassificationResult",
    "ReviewVerdict",
    # Orchestrator
    "Orchestrator",
    "OrchestratorConfig",
    "Span",
    # Legacy lazy-imported (kept for backward compatibility)
    "BaseAgent",
    "OrchestratorAgent",
    "SpecialistAgent",
]


def BaseAgent() -> type:
    """Lazy-imported :class:`BaseAgent`.

    Imported at call time to break circular dependencies.
    """
    from openfind.agents.base_agent import BaseAgent

    return BaseAgent


def OrchestratorAgent() -> type:
    """Lazy-imported :class:`OrchestratorAgent`."""
    from openfind.agents.orchestrator import OrchestratorAgent

    return OrchestratorAgent


def SpecialistAgent() -> type:
    """Lazy-imported :class:`SpecialistAgent`."""
    from openfind.agents.specialist import SpecialistAgent

    return SpecialistAgent
