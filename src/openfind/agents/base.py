"""Abstract base class for all OpenFind agents."""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, Any

from openfind.core.message import AgentMessage
from openfind.core.task_unit import Result, TaskUnit

if TYPE_CHECKING:
    from openfind.memory.agent_memory import AgentMemory
    from openfind.models.gateway import ModelGateway
    from openfind.plugins.tool_coordinator import ToolCoordinator

logger = logging.getLogger(__name__)


class AbstractAgent(ABC):
    """Abstract base class for all agents.

    Subclasses must implement :meth:`process`.
    """

    name: str
    personality: str
    model_preference: str
    max_retries: int = 3
    memory: AgentMemory | None
    tool_coordinator: ToolCoordinator | None
    model_gateway: ModelGateway | None
    total_input_tokens: int = 0
    total_output_tokens: int = 0
    task_budget: float = 0.0
    accumulated_cost: float = 0.0

    def __init__(
        self,
        name: str,
        personality: str,
        model_preference: str,
        memory: AgentMemory | None = None,
        tool_coordinator: ToolCoordinator | None = None,
        model_gateway: ModelGateway | None = None,
        max_retries: int = 3,
    ) -> None:
        self.name = name
        self.personality = personality
        self.model_preference = model_preference
        self.memory = memory
        self.tool_coordinator = tool_coordinator
        self.model_gateway = model_gateway
        self.max_retries = max_retries
        self.total_input_tokens = 0
        self.total_output_tokens = 0
        self.task_budget = 0.0
        self.accumulated_cost = 0.0

    @abstractmethod
    async def process(self, task: TaskUnit) -> Result:
        ...

    async def track_llm_call(
        self,
        input_tokens: int,
        output_tokens: int,
        cost: float,
    ) -> bool:
        """Record an LLM call and check whether the budget remains."""
        self.total_input_tokens += input_tokens
        self.total_output_tokens += output_tokens
        self.accumulated_cost += cost
        under_budget = self.accumulated_cost <= self.task_budget
        if not under_budget:
            logger.warning(
                "Agent '%s' exceeded task budget: %.4f > %.4f",
                self.name,
                self.accumulated_cost,
                self.task_budget,
            )
        return under_budget

    async def send_message(self, msg: AgentMessage) -> None:
        """Send a message via the message bus."""
        logger.debug(
            "Agent '%s' sending message to '%s' (type=%s)",
            self.name,
            msg.recipient,
            msg.msg_type,
        )

    async def receive_message(self) -> AgentMessage:
        """Receive a message from the bus."""
        raise NotImplementedError(
            f"Agent '{self.name}' does not support message reception"
        )

    async def save_memory(
        self,
        key: str,
        value: Any,
        memory_type: str = "periodic",
    ) -> int:
        """Store a value into memory under *key*. Returns the record id."""
        if self.memory is not None:
            return await self.memory.remember(
                key=key,
                value=value,
                memory_type=memory_type,
            )
        logger.warning("Agent '%s' has no memory backend", self.name)
        return 0

    async def recall_memory(
        self,
        query: str,
        memory_type: str = "periodic",
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        """Search memories by keyword relevance."""
        if self.memory is not None:
            return await self.memory.recall(
                query=query,
                memory_type=memory_type,
                limit=limit,
            )
        logger.warning("Agent '%s' has no memory backend", self.name)
        return []

    async def call_tool(self, tool_name: str, **kwargs: Any) -> Any:
        """Invoke an external tool through the coordinator."""
        if self.tool_coordinator is not None:
            return await self.tool_coordinator.execute(
                tool_name=tool_name,
                args=kwargs,
                caller_agent=self.name,
            )
        raise RuntimeError(
            f"Agent '{self.name}' has no ToolCoordinator configured"
        )

    def get_available_tools(self) -> list[dict[str, Any]]:
        """Return tool definitions the agent is allowed to call.

        Queries the PluginRegistry through the ToolCoordinator
        when available.  Subclasses may override this method.
        """
        if self.tool_coordinator is None:
            return []
        try:
            registry = getattr(self.tool_coordinator, "_registry", None)
            if registry is not None and hasattr(registry, "find_tools_for_agent"):
                tools = registry.find_tools_for_agent(self.name)
                return [
                    {
                        "name": getattr(t, "tool_name", getattr(t, "name", "?")),
                        "description": getattr(t, "description", ""),
                        "input_schema": getattr(t, "input_schema", {}),
                    }
                    for t in tools
                ]
        except Exception:
            logger.debug("Could not query tool registry", exc_info=True)
        return []

    def build_prompt_with_tools(self, base_prompt: str) -> str:
        """Append available tool definitions to *base_prompt*."""
        tools = self.get_available_tools()
        if not tools:
            return base_prompt

        lines: list[str] = ["", "## Available Tools"]
        for t in tools:
            name = t.get("name", "unknown")
            desc = t.get("description", "").replace("\n", " ")
            lines.append(f"- **{name}**: {desc}")
        return base_prompt + "\n".join(lines)

    def reset_budget(self, budget: float) -> None:
        """Reset cost tracking and set a new budget."""
        self.task_budget = budget
        self.accumulated_cost = 0.0
        self.total_input_tokens = 0
        self.total_output_tokens = 0

    def budget_remaining(self) -> float:
        """Return remaining budget."""
        return self.task_budget - self.accumulated_cost
