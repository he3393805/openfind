"""Agent type definitions and plugin base class.

Plugins use ``AgentTypeDef`` to declare new agent archetypes and
``AgentTypePlugin`` as the contract the registry expects.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field


@dataclass
class AgentTypeDef:
    """Declarative definition of an agent type.

    Used by plugins to register a new kind of agent with the framework.
    """

    type_name: str
    """Unique identifier for this agent type (e.g. ``"researcher"``)."""

    display_name: str
    """Human-readable label shown in UIs and logs."""

    description: str
    """Long-form explanation of what this agent type does."""

    model_preferences: list[str] = field(default_factory=list)
    """Ordered list of model names the agent prefers (fallback chain)."""

    capabilities: list[str] = field(default_factory=list)
    """Keywords used by the router to match tasks to agents."""

    personality_prompt: str = ""
    """System prompt fragment that defines the agent's "soul"."""

    prompt_template: str = "{task}"
    """Template string with a ``{task}`` placeholder for the task description."""

    memory_isolation: bool = True
    """When ``True`` each agent instance gets its own memory namespace."""

    default_enabled: bool = True
    """Whether this agent type is active without explicit configuration."""

    allowed_mcp_tools: list[str] | None = None
    """Optional whitelist of MCP tool names the agent may invoke.
    ``None`` means unrestricted."""


class AgentTypePlugin(ABC):
    """Base class for Agent Type plugins.

    Subclass this, implement ``get_agent_type()``, and optionally hook into
    the registration lifecycle via ``on_register`` / ``on_unregister``.
    """

    @abstractmethod
    def get_agent_type(self) -> AgentTypeDef:
        """Return the agent type definition this plugin provides."""

    def on_register(self, registry: object) -> None:
        """Called after the plugin has been registered with *registry*.

        Override to perform initialisation that depends on the registry.
        """

    def on_unregister(self, registry: object) -> None:
        """Called before the plugin is removed from *registry*.

        Override to release resources acquired during registration.
        """


# ---------------------------------------------------------------------------
# AgentType enum — built-in agent type identifiers
# ---------------------------------------------------------------------------

from enum import Enum


class AgentType(Enum):
    """Built-in agent type identifiers used throughout the framework."""

    CODER = "coder"
    DEEPER = "deeper"
    QUICKER = "quicker"
    FRONTIER = "frontier"
    LIBER = "liber"
    MANAGER = "manager"
    ADAGENT = "adagent"
    LEGAGENT = "legagent"
    JUDAGENT = "judagent"
    TEACHAGENT = "teachagent"


# ---------------------------------------------------------------------------
# Capability definitions for routing
# ---------------------------------------------------------------------------

AGENT_TYPE_CAPABILITIES: dict[AgentType, set[str]] = {
    AgentType.CODER: {
        "code", "backend", "api", "database", "algorithm",
        "testing", "python", "typescript", "performance", "optimization",
    },
    AgentType.DEEPER: {
        "reasoning", "analysis", "decomposition", "planning",
        "complex", "research", "architecture", "strategy",
    },
    AgentType.QUICKER: {
        "quick", "simple", "fast", "lookup", "trivial",
        "transformation", "formatting",
    },
    AgentType.FRONTIER: {
        "frontend", "ui", "ux", "design", "visual",
        "css", "react", "animation", "responsive",
    },
    AgentType.LIBER: {
        "research", "search", "information", "context",
        "documentation", "investigation", "gathering",
    },
}
