"""Sub-agent implementations for the OpenFind multi-agent framework.

Provides 6 worker agent classes that inherit from :class:`AbstractAgent`:

* **ManagerAgent** — Task routing and capability-based dispatching
* **CoderAgent** — Backend code generation
* **DeeperAgent** — Deep reasoning and complex problem-solving
* **QuickerAgent** — Fast responses for simple tasks
* **FronterAgent** — Frontend engineering and UI/UX
* **LiberAgent** — Research and context gathering

These agents are instantiated by the :class:`OrchestratorAgent` and execute
work units represented as :class:`~openfind.core.task_unit.TaskUnit` objects.
"""

from __future__ import annotations

import json
import logging
import time
from abc import ABC, abstractmethod
from typing import Any, ClassVar, Optional

from ..core.task_unit import TaskUnit, Result, Status
from ..memory.agent_memory import AgentMemory
from ..models.gateway import ModelGateway
from ..models.registry import ModelRegistry

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# AgentType & capabilities imported from core
# ---------------------------------------------------------------------------

from ..core.agent_types import AgentType, AGENT_TYPE_CAPABILITIES


# ---------------------------------------------------------------------------
# Minimal AbstractAgent base class
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------

class AbstractAgent(ABC):
    """Minimal base class for OpenFind agents.

    **NOTE:** This is an inline definition written before
    ``openfind.agents.base`` existed.  When ``base.py`` is added to the
    package, this class should be replaced with ``from openfind.agents.base
    import AbstractAgent`` and the concrete subclasses below updated to
    inherit from the canonical base.
    """

    # -- Class-level metadata (set by subclasses) ---------------------------
    agent_type: ClassVar[AgentType]
    name: str
    personality: str
    model_preference: str

    # -- Per-instance state ------------------------------------------------
    memory: AgentMemory
    max_retries: int = 3
    tool_coordinator: Any = None
    model_gateway: Optional[ModelGateway] = None

    # Token / cost tracking
    total_input_tokens: int = 0
    total_output_tokens: int = 0
    task_budget: float = 0.0
    accumulated_cost: float = 0.0

    def __init__(
        self,
        memory: AgentMemory,
        tool_coordinator: Any = None,
        model_gateway: Optional[ModelGateway] = None,
    ) -> None:
        self.memory = memory
        self.tool_coordinator = tool_coordinator
        self.model_gateway = model_gateway

    # -- Abstract methods --------------------------------------------------

    @abstractmethod
    async def process(self, task: TaskUnit) -> Result:
        """Execute a *task* and return its :class:`Result`.

        Subclasses must implement this to interpret the task description and
        context, invoke the LLM (via :meth:`_chat`), execute tools (via
        :meth:`call_tool`), and produce a structured result.
        """
        ...

    # -- Tool interface ----------------------------------------------------

    async def call_tool(self, tool_name: str, **kwargs: Any) -> Any:
        """Execute an external tool through the plugin layer.

        Parameters
        ----------
        tool_name:
            Name of the tool to invoke (e.g. ``"drawio_mcp_create_diagram"``).
        **kwargs:
            Arguments forwarded to the tool.

        Returns
        -------
        The tool's execution result.

        Raises
        ------
        RuntimeError
            When no ``tool_coordinator`` has been configured.
        """
        if self.tool_coordinator is None:
            raise RuntimeError(
                f"{self.name} has no tool_coordinator configured"
            )
        return await self.tool_coordinator.execute(
            tool_name=tool_name, args=kwargs, caller_agent=self.name,
        )

    def get_available_tools(self) -> list[dict[str, Any]]:
        """Return tools available to this agent formatted for LLM prompts.

        Delegates to the ``tool_coordinator`` for capability-based filtering.
        Returns an empty list when the coordinator is not set.

        Each entry has the keys ``tool_name``, ``description``, and
        ``input_schema``.
        """
        if self.tool_coordinator is None:
            return []
        return self.tool_coordinator.get_tools_for_agent(self.name)

    def build_prompt_with_tools(self, base_prompt: str) -> str:
        """Append available-tool descriptions to *base_prompt*.

        When no tools are available the prompt is returned unchanged.
        """
        tools = self.get_available_tools()
        if not tools:
            return base_prompt

        lines = ["\n\n## Available Tools\n"]
        for t in tools:
            name = t.get("tool_name", "?")
            desc = t.get("description", "")
            schema = json.dumps(t.get("input_schema", {}), ensure_ascii=False)
            lines.append(f"- `{name}`: {desc}")
            lines.append(f"  Input: `{schema}`")
        return base_prompt + "\n".join(lines)

    # -- LLM interface -----------------------------------------------------

    async def _chat(
        self,
        messages: list[dict[str, Any]],
        model_id: str | None = None,
        temperature: float = 0.7,
        max_tokens: int = 4096,
    ) -> dict[str, Any]:
        """Unified LLM call helper that wraps :class:`ModelGateway`.

        Parameters
        ----------
        messages:
            OpenAI-style conversation turns
            (``[{"role": "system"|"user"|"assistant", "content": …}]``).
        model_id:
            Model to use; defaults to :attr:`model_preference`.
        temperature:
            Sampling temperature.
        max_tokens:
            Maximum tokens to generate.

        Returns
        -------
        A dict with keys:

        * ``content`` (``str | None``) — response text
        * ``tool_calls`` (``list[dict] | None``) — structured tool-call requests
        * ``model_used`` (``str``) — the model that actually served the request
        * ``usage`` (``dict``) — token usage statistics
        * ``latency_ms`` (``float``) — wall-clock time of the call
        """
        if self.model_gateway is None:
            raise RuntimeError(
                f"{self.name} has no model_gateway configured"
            )

        effective_model = model_id or self.model_preference
        start = time.monotonic()

        content = await self.model_gateway.complete(
            model_id=effective_model,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
        )

        latency_ms = (time.monotonic() - start) * 1000.0

        return {
            "content": content,
            "tool_calls": None,
            "model_used": effective_model,
            "usage": {},
            "latency_ms": latency_ms,
        }

    # -- Lifecycle helpers -------------------------------------------------

    async def track_llm_call(
        self,
        input_tokens: int,
        output_tokens: int,
        cost: float,
    ) -> bool:
        """Track token usage and check against the task budget.

        Returns ``False`` when the accumulated cost exceeds
        :attr:`task_budget`.
        """
        self.total_input_tokens += input_tokens
        self.total_output_tokens += output_tokens
        self.accumulated_cost += cost
        return self.accumulated_cost <= self.task_budget

    def reset_cost_tracking(self) -> None:
        """Zero out per-task token and cost counters."""
        self.total_input_tokens = 0
        self.total_output_tokens = 0
        self.accumulated_cost = 0.0


# ===================================================================
# Sub-agent implementations
# ===================================================================


class ManagerAgent(AbstractAgent):
    """Task-routing specialist.

    Maintains a model-to-capability mapping and routes incoming tasks to
    the best-matching sub-agent via :meth:`route_task`, which uses a
    Jaccard-like keyword-overlap score between the task requirements and
    each sub-agent's :data:`AGENT_TYPE_CAPABILITIES`.

    Falls back to a standard difficult flow via :meth:`find_alternative`
    when the primary routing target is unavailable.
    """

    agent_type: ClassVar[AgentType] = AgentType.MANAGER
    name: str = "ManagerAgent"
    personality: str = (
        "你是一个任务路由专家，擅长分析任务需求并将其分配给最合适的Agent。"
        "你维护着系统中所有子Agent的能力模型，能够精确匹配任务与Agent的能力。"
    )
    model_preference: str = "deepseek-v4-flash-free"

    def __init__(
        self,
        memory: AgentMemory,
        model_registry: ModelRegistry,
        tool_coordinator: Any = None,
        model_gateway: Optional[ModelGateway] = None,
    ) -> None:
        super().__init__(memory, tool_coordinator, model_gateway)
        self.model_registry = model_registry

    # ------------------------------------------------------------------
    # Routing
    # ------------------------------------------------------------------

    def route_task(self, task: TaskUnit) -> AgentType:
        """Score each sub-agent type against *task* and return the best match.

        The score is a Jaccard-like coefficient computed between the
        capability keywords extracted from the task (description +
        ``task.context["capabilities"]``) and each agent's built-in
        capability set (:data:`AGENT_TYPE_CAPABILITIES`).

        When the best score is 0 (no keyword overlap) the agent falls back
        to :attr:`AgentType.DEEPER` for complex handling.
        """
        required = self._extract_requirements(task)
        scores: dict[AgentType, float] = {}

        for atype, caps in AGENT_TYPE_CAPABILITIES.items():
            if atype == AgentType.MANAGER:
                continue  # never route to self
            if not required:
                scores[atype] = 0.0
                continue
            overlap = len(required & caps)
            scores[atype] = overlap / max(len(required | caps), 1)

        if not scores:
            return AgentType.DEEPER

        best = max(scores, key=lambda at: scores[at])
        if scores[best] == 0.0:
            return AgentType.DEEPER
        return best

    def find_alternative(self, agent_type: AgentType) -> AgentType:
        """Return the next-best agent type when *agent_type* is unavailable.

        Fallback chain::

            CODER   → DEEPER
            DEEPER  → LIBER
            QUICKER → CODER
            FRONTIER → CODER
            LIBER   → DEEPER
        """
        fallback_map: dict[AgentType, AgentType] = {
            AgentType.CODER: AgentType.DEEPER,
            AgentType.DEEPER: AgentType.LIBER,
            AgentType.QUICKER: AgentType.CODER,
            AgentType.FRONTIER: AgentType.CODER,
            AgentType.LIBER: AgentType.DEEPER,
        }
        return fallback_map.get(agent_type, AgentType.DEEPER)

    def _extract_requirements(self, task: TaskUnit) -> set[str]:
        """Extract capability keywords from the task's description and context.

        Only tokens present in the global :data:`AGENT_TYPE_CAPABILITIES`
        keyword pool are retained.
        """
        # Build the keyword pool from all agent capability sets
        all_keywords: set[str] = set()
        for caps in AGENT_TYPE_CAPABILITIES.values():
            all_keywords.update(caps)

        words: set[str] = set()

        # From the description
        desc_lower = task.description.lower()
        # Tokenise on whitespace and common punctuation
        for tok in desc_lower.replace(",", " ").replace(".", " ").split():
            words.add(tok.strip())

        # From explicit context capabilities
        explicit = task.context.get("capabilities")
        if explicit:
            if isinstance(explicit, list):
                for c in explicit:
                    words.add(str(c).lower())
            elif isinstance(explicit, str):
                for tok in explicit.lower().split(","):
                    words.add(tok.strip())

        return words & all_keywords

    # ------------------------------------------------------------------
    # Process
    # ------------------------------------------------------------------

    async def process(self, task: TaskUnit) -> Result:
        """Analyse the task, determine the best sub-agent, and report the
        routing decision."""
        start = time.monotonic()
        try:
            target = self.route_task(task)
            alternative = self.find_alternative(target)

            output = (
                f"Routed task '{task.description}' "
                f"to {target.value} agent\n"
                f"Difficulty: {task.difficulty.value}\n"
                f"Alternative: {alternative.value}"
            )

            result = Result(
                task_id=task.id,
                agent_name=self.name,
                status=Status.SUCCESS,
                output=output,
                metadata={
                    "routed_to": target.value,
                    "alternative": alternative.value,
                    "difficulty": task.difficulty.value,
                    "capabilities_matched": sorted(
                        AGENT_TYPE_CAPABILITIES.get(target, set())
                    ),
                },
                duration_ms=(time.monotonic() - start) * 1000.0,
            )
        except Exception as exc:
            logger.exception("ManagerAgent.process failed")
            result = Result(
                task_id=task.id,
                agent_name=self.name,
                status=Status.FAILURE,
                output=f"Routing failed: {exc}",
                metadata={"error": str(exc)},
                duration_ms=(time.monotonic() - start) * 1000.0,
            )
        return result


# ===================================================================


class CoderAgent(AbstractAgent):
    """Backend code-generation specialist.

    Generates production-quality backend code with a strong emphasis on type
    safety, testability, maintainability, and performance.
    """

    agent_type: ClassVar[AgentType] = AgentType.CODER
    name: str = "CoderAgent"
    personality: str = (
        "你是一个严谨的后端工程师，注重代码质量和类型安全。"
        "优先考虑可测试性、可维护性和性能。"
        "使用Python类型注解，编写完整的单元测试。"
    )
    model_preference: str = "deepseek-v4-flash-free"

    async def process(self, task: TaskUnit) -> Result:
        start = time.monotonic()
        try:
            system_prompt = self.build_prompt_with_tools(
                f"{self.personality}\n\n"
                f"## Task\n{task.description}"
            )
            if task.context:
                system_prompt += (
                    "\n\n## Context\n"
                    f"{json.dumps(task.context, ensure_ascii=False, indent=2)}"
                )

            messages: list[dict[str, Any]] = [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": task.description},
            ]

            response = await self._chat(
                messages=messages,
                model_id=self.model_preference,
                temperature=0.3,
                max_tokens=8192,
            )

            output = response.get("content") or ""
            result = Result(
                task_id=task.id,
                agent_name=self.name,
                status=Status.SUCCESS,
                output=output,
                metadata={
                    "model_used": response.get("model_used"),
                    "latency_ms": response.get("latency_ms"),
                },
                duration_ms=(time.monotonic() - start) * 1000.0,
            )
        except Exception as exc:
            logger.exception("CoderAgent.process failed")
            result = Result(
                task_id=task.id,
                agent_name=self.name,
                status=Status.FAILURE,
                output=f"Code generation failed: {exc}",
                metadata={"error": str(exc)},
                duration_ms=(time.monotonic() - start) * 1000.0,
            )
        return result


# ===================================================================


class DeeperAgent(AbstractAgent):
    """Deep reasoning and complex problem-solving specialist.

    Uses a structured multi-step chain-of-thought process to decompose
    complex problems, analyse multiple dimensions, consider edge cases,
    and produce well-reasoned solutions.
    """

    agent_type: ClassVar[AgentType] = AgentType.DEEPER
    name: str = "DeeperAgent"
    personality: str = (
        "你是一个深度思考者，擅长分解复杂问题、逐步推理。"
        "分析问题的多个维度，考虑边界情况，给出经过深思熟虑的解决方案。"
    )
    model_preference: str = "deepseek-chat"

    async def process(self, task: TaskUnit) -> Result:
        start = time.monotonic()
        try:
            cot_instruction = (
                "请按以下步骤深入分析任务：\n\n"
                "## 第一步：问题理解\n"
                "重新表述问题，确认理解正确。\n\n"
                "## 第二步：维度分析\n"
                "从多个角度分析问题，考虑：\n"
                "- 技术维度\n"
                "- 业务维度\n"
                "- 边界条件\n"
                "- 潜在风险\n\n"
                "## 第三步：方案设计\n"
                "基于分析提出解决方案。\n\n"
                "## 第四步：方案评估\n"
                "评估方案的优劣，考虑替代方案。"
            )

            user_content = (
                f"{cot_instruction}\n\n"
                f"---\n\n"
                f"## 任务\n{task.description}"
            )
            if task.context:
                user_content += (
                    "\n\n## 上下文\n"
                    f"{json.dumps(task.context, ensure_ascii=False, indent=2)}"
                )

            system_prompt = self.build_prompt_with_tools(
                "你是一个深度推理助手。请遵循以下思考框架。"
            )

            messages: list[dict[str, Any]] = [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_content},
            ]

            response = await self._chat(
                messages=messages,
                model_id=self.model_preference,
                temperature=0.5,
                max_tokens=16384,
            )

            output = response.get("content") or ""
            result = Result(
                task_id=task.id,
                agent_name=self.name,
                status=Status.SUCCESS,
                output=output,
                metadata={
                    "model_used": response.get("model_used"),
                    "latency_ms": response.get("latency_ms"),
                    "reasoning_steps": 4,
                },
                duration_ms=(time.monotonic() - start) * 1000.0,
            )
        except Exception as exc:
            logger.exception("DeeperAgent.process failed")
            result = Result(
                task_id=task.id,
                agent_name=self.name,
                status=Status.FAILURE,
                output=f"Deep reasoning failed: {exc}",
                metadata={"error": str(exc)},
                duration_ms=(time.monotonic() - start) * 1000.0,
            )
        return result


# ===================================================================


class QuickerAgent(AbstractAgent):
    """Fast-response agent for simple tasks.

    Optimised for low latency and minimal token usage.  Delivers concise,
    precise answers without over-analysis.
    """

    agent_type: ClassVar[AgentType] = AgentType.QUICKER
    name: str = "QuickerAgent"
    personality: str = (
        "你是一个高效敏捷的助手，擅长快速理解简单问题并给出精准简洁的回答。"
        "避免过度思考，直击要点。"
    )
    model_preference: str = "deepseek-chat"

    async def process(self, task: TaskUnit) -> Result:
        start = time.monotonic()
        try:
            system_prompt = self.build_prompt_with_tools(
                f"{self.personality}\n\n"
                "保持回答简洁、精准、直接。不要过度分析。\n\n"
                f"## 任务\n{task.description}"
            )
            if task.context:
                system_prompt += (
                    "\n\n## Context\n"
                    f"{json.dumps(task.context, ensure_ascii=False, indent=2)}"
                )

            messages: list[dict[str, Any]] = [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": task.description},
            ]

            response = await self._chat(
                messages=messages,
                model_id=self.model_preference,
                temperature=0.3,
                max_tokens=2048,
            )

            output = response.get("content") or ""
            result = Result(
                task_id=task.id,
                agent_name=self.name,
                status=Status.SUCCESS,
                output=output,
                metadata={
                    "model_used": response.get("model_used"),
                    "latency_ms": response.get("latency_ms"),
                },
                duration_ms=(time.monotonic() - start) * 1000.0,
            )
        except Exception as exc:
            logger.exception("QuickerAgent.process failed")
            result = Result(
                task_id=task.id,
                agent_name=self.name,
                status=Status.FAILURE,
                output=f"Quick response failed: {exc}",
                metadata={"error": str(exc)},
                duration_ms=(time.monotonic() - start) * 1000.0,
            )
        return result


# ===================================================================


class FronterAgent(AbstractAgent):
    """Frontend engineering, UI/UX, and creative work specialist.

    Produces visually polished frontend code with attention to interaction
    design, responsive layouts, and accessibility.
    """

    agent_type: ClassVar[AgentType] = AgentType.FRONTIER
    name: str = "FronterAgent"
    personality: str = (
        "你是一个富有创造力的前端工程师，擅长UI/UX设计、动画和交互体验。"
        "注重视觉细节、响应式设计和无障碍访问。"
    )
    model_preference: str = "deepseek-v4-flash-free"

    async def process(self, task: TaskUnit) -> Result:
        start = time.monotonic()
        try:
            system_prompt = self.build_prompt_with_tools(
                f"{self.personality}\n\n"
                f"## 任务\n{task.description}"
            )
            if task.context:
                system_prompt += (
                    "\n\n## Context\n"
                    f"{json.dumps(task.context, ensure_ascii=False, indent=2)}"
                )

            messages: list[dict[str, Any]] = [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": task.description},
            ]

            response = await self._chat(
                messages=messages,
                model_id=self.model_preference,
                temperature=0.5,
                max_tokens=8192,
            )

            output = response.get("content") or ""
            result = Result(
                task_id=task.id,
                agent_name=self.name,
                status=Status.SUCCESS,
                output=output,
                metadata={
                    "model_used": response.get("model_used"),
                    "latency_ms": response.get("latency_ms"),
                },
                duration_ms=(time.monotonic() - start) * 1000.0,
            )
        except Exception as exc:
            logger.exception("FronterAgent.process failed")
            result = Result(
                task_id=task.id,
                agent_name=self.name,
                status=Status.FAILURE,
                output=f"Frontend task failed: {exc}",
                metadata={"error": str(exc)},
                duration_ms=(time.monotonic() - start) * 1000.0,
            )
        return result


# ===================================================================


class LiberAgent(AbstractAgent):
    """Research, context gathering, and information retrieval specialist.

    Follows a structured research workflow: gather requirements, search
    multiple sources, cross-validate, synthesise findings, and cite sources.
    """

    agent_type: ClassVar[AgentType] = AgentType.LIBER
    name: str = "LiberAgent"
    personality: str = (
        "你是一个专业的研究员，擅长搜索信息、分析文档、理解代码库。"
        "注重信息的准确性和完整性，提供有据可查的结论。"
    )
    model_preference: str = "deepseek-v4-flash-free"

    async def process(self, task: TaskUnit) -> Result:
        start = time.monotonic()
        try:
            research_framework = (
                "请按以下步骤进行研究：\n\n"
                "1. **信息收集**：明确需要哪些信息\n"
                "2. **多渠道搜索**：使用可用工具搜索多个来源\n"
                "3. **信息验证**：交叉验证信息的准确性\n"
                "4. **综合分析**：综合各方信息得出结论\n"
                "5. **引用来源**：提供有据可查的引用"
            )

            user_content = (
                f"{research_framework}\n\n"
                f"---\n\n"
                f"## 研究任务\n{task.description}"
            )
            if task.context:
                user_content += (
                    "\n\n## Context\n"
                    f"{json.dumps(task.context, ensure_ascii=False, indent=2)}"
                )

            system_prompt = self.build_prompt_with_tools(
                f"{self.personality}\n\n{research_framework}"
            )

            messages: list[dict[str, Any]] = [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_content},
            ]

            response = await self._chat(
                messages=messages,
                model_id=self.model_preference,
                temperature=0.4,
                max_tokens=16384,
            )

            output = response.get("content") or ""
            result = Result(
                task_id=task.id,
                agent_name=self.name,
                status=Status.SUCCESS,
                output=output,
                metadata={
                    "model_used": response.get("model_used"),
                    "latency_ms": response.get("latency_ms"),
                },
                duration_ms=(time.monotonic() - start) * 1000.0,
            )
        except Exception as exc:
            logger.exception("LiberAgent.process failed")
            result = Result(
                task_id=task.id,
                agent_name=self.name,
                status=Status.FAILURE,
                output=f"Research task failed: {exc}",
                metadata={"error": str(exc)},
                duration_ms=(time.monotonic() - start) * 1000.0,
            )
        return result
