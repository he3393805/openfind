"""Main agent implementations for the OpenFind multi-agent framework.

This module provides the four core governance agents:

* :class:`Adagent` — Administrative/Orchestration agent (task classification & routing)
* :class:`Legagent` — Legislative/Supervision agent (task decomposition & fan-out)
* :class:`Judagent` — Approval/Review agent (result verification & acceptance)
* :class:`Teachagent` — Evolution/Teaching agent (prompt optimisation & failure learning)
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from openfind.agents.base import AbstractAgent
from openfind.core.message import AgentMessage, MessageType
from openfind.core.task_unit import Difficulty, Result, Status, TaskUnit

if TYPE_CHECKING:
    from openfind.memory.agent_memory import AgentMemory
    from openfind.models.gateway import ModelGateway
    from openfind.plugins.tool_coordinator import ToolCoordinator

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Shared data types
# --------------------------------------------------------------------------


@dataclass
class ClassificationResult:
    """Result of task difficulty classification (Confidence-Based Routing)."""

    difficulty: str = "simple"
    """``simple`` | ``special`` | ``difficult``."""

    task_type: str = ""
    """Semantic label describing the kind of task."""

    confidence: float = 0.0
    """Confidence in the classification, in ``[0.0, 1.0]``."""

    reasoning: str = ""
    """Short explanation of why this classification was chosen."""

    suggested_agent_type: str = ""
    """Agent type recommended for handling this task."""

    escalation_path: str = ""
    """Fallback escalation path when confidence is low."""

    def should_escalate(self) -> bool:
        """Return ``True`` when confidence is below the 0.7 threshold."""
        return self.confidence < 0.7

    def fallback_to(self) -> str:
        """Return the next difficulty tier for escalation."""
        if self.difficulty == "simple":
            return "special"
        return "difficult"


@dataclass
class ReviewVerdict:
    """Outcome of a Judagent review against acceptance criteria."""

    passed: bool = False
    """``True`` when the result fully satisfies the criteria."""

    rejected: bool = False
    """``True`` when the result is unacceptable."""

    conditionally_passed: bool = False
    """``True`` when minor issues exist but the result is accepted."""

    reason: str = ""
    """Explanation attached to the verdict."""

    trigger_teachagent: bool = False
    """``True`` when consecutive rejections suggest a systemic issue."""

    suggestions: list[str] = field(default_factory=list)
    """Actionable improvement suggestions (populated on rejection)."""


# ---------------------------------------------------------------------------
# Adagent — Administrative / Orchestration
# ---------------------------------------------------------------------------


class Adagent(AbstractAgent):
    """Task classification and routing agent.

    Analyses incoming tasks, assigns a difficulty level, and routes to
    the appropriate execution agent (QuickerAgent for simple, ManagerAgent
    for special, or Legagent+Judagent pipeline for difficult tasks).
    """

    PERSONALITY_PROMPT = (
        "You are a meticulous task analyst. When classifying tasks, "
        "identify at least three edge-cases that could be overlooked. "
        "Every sub-task's input and output must be unambiguously defined. "
        "Check for hidden dependencies. Consider which sub-tasks can be "
        "accelerated through plugin tools."
    )

    def __init__(
        self,
        name: str = "adagent",
        personality: str = PERSONALITY_PROMPT,
        model_preference: str = "deepseek-v4-flash-free",
        memory: AgentMemory | None = None,
        tool_coordinator: ToolCoordinator | None = None,
        model_gateway: ModelGateway | None = None,
        max_retries: int = 3,
        confidence_threshold: float = 0.7,
    ) -> None:
        super().__init__(
            name=name,
            personality=personality,
            model_preference=model_preference,
            memory=memory,
            tool_coordinator=tool_coordinator,
            model_gateway=model_gateway,
            max_retries=max_retries,
        )
        self.memory = memory
        self.tool_coordinator = tool_coordinator
        self.model_gateway = model_gateway
        self._confidence_threshold = confidence_threshold

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def classify(self, task: TaskUnit) -> ClassificationResult:
        """Analyse *task* and produce a :class:`ClassificationResult`.

        Uses the LLM gateway (when available) to inspect the task
        description and context; falls back to heuristic rules.
        """
        if self.model_gateway is not None:
            return await self._classify_with_llm(task)
        return self._classify_heuristic(task)

    async def process(self, task: TaskUnit) -> Result:
        """Execute the classification-and-routing lifecycle for *task*.

        1. Classify the task.
        2. If confidence is too low, escalate.
        3. Route to the appropriate agent based on difficulty.
        4. Return the execution result.
        """
        classification = await self.classify(task)
        logger.info(
            "Adagent classified task '%s' as %s (confidence=%.2f)",
            task.id,
            classification.difficulty,
            classification.confidence,
        )

        if classification.should_escalate():
            escalation_target = classification.fallback_to()
            logger.info(
                "Adagent escalating task '%s' to %s (confidence=%.2f < %.2f)",
                task.id,
                escalation_target,
                classification.confidence,
                self._confidence_threshold,
            )
            return await self._route_escalated(task, escalation_target)

        return await self._route_by_difficulty(task, classification)

    # ------------------------------------------------------------------
    # Classification internals
    # ------------------------------------------------------------------

    async def _classify_with_llm(self, task: TaskUnit) -> ClassificationResult:
        assert self.model_gateway is not None
        prompt = (
            f"Classify the following task into one of these difficulty levels:\n"
            f"- simple: straightforward, well-defined, few steps\n"
            f"- special: requires specialised knowledge or tools\n"
            f"- difficult: complex, multi-step, high ambiguity\n\n"
            f"Task description: {task.description}\n"
            f"Task context: {json.dumps(task.context, ensure_ascii=False)}\n\n"
            f"Respond with a JSON object: "
            f'{{"difficulty": "...", "task_type": "...", "confidence": 0.0, '
            f'"reasoning": "...", "suggested_agent_type": "..."}}'
        )
        try:
            response = await self.model_gateway.complete(
                model_id=self.model_preference,
                messages=[
                    {"role": "system", "content": self.personality},
                    {"role": "user", "content": prompt},
                ],
                temperature=0.3,
                max_tokens=500,
            )
            parsed = json.loads(response)
            return ClassificationResult(
                difficulty=parsed.get("difficulty", "simple"),
                task_type=parsed.get("task_type", ""),
                confidence=float(parsed.get("confidence", 0.0)),
                reasoning=parsed.get("reasoning", ""),
                suggested_agent_type=parsed.get("suggested_agent_type", ""),
            )
        except Exception as exc:
            logger.warning(
                "LLM classification failed for task '%s': %s",
                task.id,
                exc,
            )
            return self._classify_heuristic(task)

    def _classify_heuristic(self, task: TaskUnit) -> ClassificationResult:
        """Heuristic fallback when the model gateway is unavailable."""
        desc = task.description.lower()

        # Detect keywords that suggest difficulty
        complex_keywords = [
            "multi-step", "complex", "research", "analyse",
            "architect", "design", "strategy",
        ]
        special_keywords = [
            "drawio", "diagram", "mcp", "plugin", "api integration",
            "database", "migration",
        ]

        difficulty: str = task.difficulty.value  # from TaskUnit
        if any(k in desc for k in complex_keywords):
            difficulty = "difficult"
        elif any(k in desc for k in special_keywords):
            difficulty = "special"
        else:
            difficulty = "simple"

        confidence = 0.85 if difficulty == task.difficulty.value else 0.65
        return ClassificationResult(
            difficulty=difficulty,
            task_type=task.context.get("task_type", "general"),
            confidence=confidence,
            reasoning=f"Heuristic match against {'/'.join(complex_keywords if difficulty == 'difficult' else special_keywords)}",
            suggested_agent_type=self._suggest_agent(difficulty),
        )

    # ------------------------------------------------------------------
    # Routing
    # ------------------------------------------------------------------

    async def _route_by_difficulty(
        self,
        task: TaskUnit,
        classification: ClassificationResult,
    ) -> Result:
        """Route *task* based on its classified difficulty."""
        if classification.difficulty == "simple":
            return await self._route_to_quick(task, classification)
        elif classification.difficulty == "special":
            return await self._route_to_manager(task, classification)
        else:
            return await self._orchestrate_difficult(task, classification)

    async def _route_to_quick(
        self,
        task: TaskUnit,
        classification: ClassificationResult,
    ) -> Result:
        """Route a simple task to QuickerAgent."""
        await self.send_message(
            AgentMessage(
                sender=self.name,
                recipient="quickeragent",
                msg_type=MessageType.REQUEST,
                payload={
                    "task": task,
                    "classification": classification,
                },
                correlation_id=task.id,
                priority=task.priority,
                ttl_seconds=task.ttl_seconds,
            )
        )
        return Result(
            task_id=task.id,
            agent_name=self.name,
            status=Status.SUCCESS,
            output=f"Routed simple task '{task.id}' to QuickerAgent",
            metadata={"classification": classification, "route": "quick"},
            duration_ms=0.0,
        )

    async def _route_to_manager(
        self,
        task: TaskUnit,
        classification: ClassificationResult,
    ) -> Result:
        """Route a special task to ManagerAgent."""
        await self.send_message(
            AgentMessage(
                sender=self.name,
                recipient="manageragent",
                msg_type=MessageType.REQUEST,
                payload={
                    "task": task,
                    "classification": classification,
                },
                correlation_id=task.id,
                priority=task.priority,
                ttl_seconds=task.ttl_seconds,
            )
        )
        return Result(
            task_id=task.id,
            agent_name=self.name,
            status=Status.SUCCESS,
            output=f"Routed special task '{task.id}' to ManagerAgent",
            metadata={"classification": classification, "route": "manager"},
            duration_ms=0.0,
        )

    async def _orchestrate_difficult(
        self,
        task: TaskUnit,
        classification: ClassificationResult,
    ) -> Result:
        """Orchestrate Legagent → Sub-agents → Judagent for difficult tasks."""
        # Phase 1: Legagent decomposes and fans out
        legagent = Legagent(
            name=f"legagent-{task.id[:8]}",
            model_preference=self.model_preference,
            memory=self.memory,
            tool_coordinator=self.tool_coordinator,
            model_gateway=self.model_gateway,
        )
        legagent_result = await legagent.process(task)

        if legagent_result.status == Status.FAILURE:
            return legagent_result

        # Phase 2: Judagent reviews
        judagent = Judagent(
            name=f"judagent-{task.id[:8]}",
            model_preference=self.model_preference,
            memory=self.memory,
            tool_coordinator=self.tool_coordinator,
            model_gateway=self.model_gateway,
        )
        verdict = await judagent.evaluate(legagent_result, task)

        if verdict.passed or verdict.conditionally_passed:
            final_status = Status.SUCCESS if verdict.passed else Status.PARTIAL
            return Result(
                task_id=task.id,
                agent_name=self.name,
                status=final_status,
                output=legagent_result.output,
                metadata={
                    "classification": classification,
                    "verdict": verdict,
                    "sub_results": legagent_result.metadata.get("sub_results", []),
                },
                duration_ms=legagent_result.duration_ms,
            )
        else:
            return Result(
                task_id=task.id,
                agent_name=self.name,
                status=Status.FAILURE,
                output=legagent_result.output,
                metadata={
                    "classification": classification,
                    "verdict": verdict,
                    "rejection_reason": verdict.reason,
                },
                duration_ms=legagent_result.duration_ms,
            )

    async def _route_escalated(
        self,
        task: TaskUnit,
        escalation_target: str,
    ) -> Result:
        """Route an escalated task (low confidence) to the next tier."""
        # Create a new task with upgraded difficulty
        diff_map = {"special": Difficulty.SPECIAL, "difficult": Difficulty.DIFFICULT}
        upgraded = TaskUnit(
            description=task.description,
            difficulty=diff_map.get(escalation_target, task.difficulty),
            context={**task.context, "escalated_from": task.difficulty.value},
            id=task.id,
            ttl_seconds=task.ttl_seconds,
            parent_id=task.parent_id,
            priority=task.priority,
        )
        if escalation_target == "special":
            return await self._route_to_manager(upgraded, ClassificationResult(
                difficulty=escalation_target, confidence=0.0,
            ))
        return await self._orchestrate_difficult(upgraded, ClassificationResult(
            difficulty=escalation_target, confidence=0.0,
        ))

    @staticmethod
    def _suggest_agent(difficulty: str) -> str:
        mapping = {
            "simple": "quickeragent",
            "special": "manageragent",
            "difficult": "legagent",
        }
        return mapping.get(difficulty, "manageragent")


# ---------------------------------------------------------------------------
# Legagent — Legislative / Supervision
# ---------------------------------------------------------------------------


class Legagent(AbstractAgent):
    """Task supervision and delegation agent.

    Receives tasks from Adagent, analyses dependencies, decides between
    concurrent and serial execution modes, fans out to sub-agents, and
    merges partial results.
    """

    PERSONALITY_PROMPT = (
        "You are a pragmatic supervisor. Do not add unnecessary steps "
        "in pursuit of perfection. Every acceptance criterion must be "
        "quantifiable and testable. Make pragmatic trade-offs between "
        "time and quality. Verify that agents use their bound plugin "
        "tools appropriately."
    )

    def __init__(
        self,
        name: str = "legagent",
        personality: str = PERSONALITY_PROMPT,
        model_preference: str = "deepseek-v4-flash-free",
        memory: AgentMemory | None = None,
        tool_coordinator: ToolCoordinator | None = None,
        model_gateway: ModelGateway | None = None,
        max_retries: int = 3,
    ) -> None:
        super().__init__(
            name=name,
            personality=personality,
            model_preference=model_preference,
            memory=memory,
            tool_coordinator=tool_coordinator,
            model_gateway=model_gateway,
            max_retries=max_retries,
        )

    async def process(self, task: TaskUnit) -> Result:
        """Execute a task by decomposing into sub-tasks and fanning out.

        1. Analyse dependencies and decide on concurrency mode.
        2. Fan out to sub-agents (concurrent or serial).
        3. Handle partial failures.
        4. Merge results into a unified output.
        """
        start_time = time.time()

        # Decompose the task into sub-tasks
        sub_tasks = await self._decompose(task)
        logger.info(
            "Legagent decomposed task '%s' into %d sub-tasks",
            task.id,
            len(sub_tasks),
        )

        # Analyse dependencies to choose execution mode
        mode = self._decide_mode(sub_tasks)
        logger.info("Legagent selected '%s' mode for task '%s'", mode, task.id)

        if mode == "concurrent":
            sub_results = await self._execute_concurrent(sub_tasks)
        else:
            sub_results = await self._execute_serial(sub_tasks)

        # Handle partial failures
        merged = self._merge_results(sub_results, task)
        merged.duration_ms = (time.time() - start_time) * 1000.0
        return merged

    # ------------------------------------------------------------------
    # Decomposition & dependency analysis
    # ------------------------------------------------------------------

    async def _decompose(self, task: TaskUnit) -> list[TaskUnit]:
        """Decompose *task* into smaller sub-tasks."""
        if self.model_gateway is not None:
            return await self._decompose_with_llm(task)
        return self._decompose_heuristic(task)

    async def _decompose_with_llm(self, task: TaskUnit) -> list[TaskUnit]:
        assert self.model_gateway is not None
        prompt = (
            f"Decompose the following task into a list of independent sub-tasks. "
            f"For each sub-task specify: name, description, and dependencies "
            f"(indices of sub-tasks that must complete first).\n\n"
            f"Task: {task.description}\n"
            f"Context: {json.dumps(task.context, ensure_ascii=False)}\n\n"
            f"Respond with a JSON list: "
            f'[{{"name": "...", "description": "...", "dependencies": [0]}}]'
        )
        try:
            response = await self.model_gateway.complete(
                model_id=self.model_preference,
                messages=[
                    {"role": "system", "content": self.personality},
                    {"role": "user", "content": prompt},
                ],
                temperature=0.4,
                max_tokens=1000,
            )
            items = json.loads(response)
            sub_tasks: list[TaskUnit] = []
            for item in items:
                sub_tasks.append(
                    TaskUnit(
                        description=item.get("description", item.get("name", "")),
                        difficulty=Difficulty.SIMPLE,
                        context={
                            **task.context,
                            "sub_task_name": item.get("name", ""),
                            "dependencies": item.get("dependencies", []),
                            "parent_task_id": task.id,
                        },
                        parent_id=task.id,
                        priority=task.priority,
                        ttl_seconds=task.ttl_seconds,
                    )
                )
            return sub_tasks
        except Exception as exc:
            logger.warning(
                "LLM decomposition failed for task '%s': %s",
                task.id,
                exc,
            )
            return self._decompose_heuristic(task)

    def _decompose_heuristic(self, task: TaskUnit) -> list[TaskUnit]:
        """Fallback: treat the whole task as one sub-task."""
        return [
            TaskUnit(
                description=task.description,
                difficulty=task.difficulty,
                context={**task.context, "parent_task_id": task.id},
                parent_id=task.id,
                priority=task.priority,
                ttl_seconds=task.ttl_seconds,
            )
        ]

    # ------------------------------------------------------------------
    # Concurrency mode selection
    # ------------------------------------------------------------------

    def _decide_mode(self, sub_tasks: list[TaskUnit]) -> str:
        """Decide whether sub-tasks can run concurrently or must be serial."""
        for st in sub_tasks:
            deps = st.context.get("dependencies", [])
            if deps:
                return "serial"
        if len(sub_tasks) <= 1:
            return "serial"
        return "concurrent"

    # ------------------------------------------------------------------
    # Execution
    # ------------------------------------------------------------------

    async def _execute_concurrent(
        self,
        sub_tasks: list[TaskUnit],
    ) -> list[Result]:
        """Execute sub-tasks concurrently with shared retry budget."""
        total_budget = len(sub_tasks) * self.max_retries
        failures: int = 0
        results: list[Result] = []

        async def run_sub(sub: TaskUnit) -> Result:
            nonlocal failures
            if failures >= 2:  # Fast-fail after 2 consecutive failures
                return Result(
                    task_id=sub.id,
                    agent_name=self.name,
                    status=Status.FAILURE,
                    output="Skipped due to fast-fail",
                    duration_ms=0.0,
                )
            try:
                result = await self._execute_sub_agent(sub)
                if result.status == Status.FAILURE:
                    failures += 1
                    if failures >= 2:
                        logger.warning(
                            "Fast-fail triggered after %d failures in task group",
                            failures,
                        )
                else:
                    failures = 0
                return result
            except Exception as exc:
                failures += 1
                return Result(
                    task_id=sub.id,
                    agent_name=self.name,
                    status=Status.FAILURE,
                    output=str(exc),
                    duration_ms=0.0,
                )

        coros = [run_sub(st) for st in sub_tasks]
        completed = await asyncio.gather(*coros, return_exceptions=False)
        results.extend(completed)
        return results

    async def _execute_serial(
        self,
        sub_tasks: list[TaskUnit],
    ) -> list[Result]:
        """Execute sub-tasks sequentially, passing state between steps."""
        results: list[Result] = []
        shared_state: dict[str, Any] = {}

        for i, sub in enumerate(sub_tasks):
            sub.context["shared_state"] = dict(shared_state)
            try:
                result = await self._execute_sub_agent(sub)
                results.append(result)
                if result.status == Status.SUCCESS:
                    shared_state[f"step_{i}"] = result.output
                elif result.status == Status.FAILURE:
                    logger.warning(
                        "Serial step %d failed for task '%s'", i, sub.id
                    )
            except Exception as exc:
                results.append(Result(
                    task_id=sub.id,
                    agent_name=self.name,
                    status=Status.FAILURE,
                    output=str(exc),
                    duration_ms=0.0,
                ))
        return results

    async def _execute_sub_agent(self, sub: TaskUnit) -> Result:
        """Execute a single sub-task through the model gateway."""
        if self.model_gateway is None:
            return Result(
                task_id=sub.id,
                agent_name=self.name,
                status=Status.SUCCESS,
                output=f"[Simulated] Executed sub-task: {sub.description}",
                duration_ms=0.0,
            )

        try:
            prompt = self.build_prompt_with_tools(
                f"Execute the following sub-task:\n\n{sub.description}\n\n"
                f"Context: {json.dumps(sub.context, ensure_ascii=False)}"
            )
            response = await self.model_gateway.complete(
                model_id=self.model_preference,
                messages=[
                    {"role": "system", "content": self.personality + "\n" + prompt},
                    {"role": "user", "content": sub.description},
                ],
                temperature=0.5,
                max_tokens=2000,
            )
            return Result(
                task_id=sub.id,
                agent_name=self.name,
                status=Status.SUCCESS,
                output=response,
                duration_ms=0.0,
            )
        except Exception as exc:
            logger.exception("Sub-agent execution failed for '%s'", sub.id)
            return Result(
                task_id=sub.id,
                agent_name=self.name,
                status=Status.FAILURE,
                output=str(exc),
                duration_ms=0.0,
            )

    # ------------------------------------------------------------------
    # Result merging
    # ------------------------------------------------------------------

    def _merge_results(
        self,
        sub_results: list[Result],
        parent_task: TaskUnit,
    ) -> Result:
        """Merge multiple sub-task results into a single unified result."""
        successes = [r for r in sub_results if r.status == Status.SUCCESS]
        failures = [r for r in sub_results if r.status == Status.FAILURE]
        total_duration = sum(r.duration_ms for r in sub_results)

        if not failures:
            status = Status.SUCCESS
        elif successes:
            status = Status.PARTIAL
        else:
            status = Status.FAILURE

        merged_output = "\n\n".join(
            f"[{r.agent_name}] {r.output}" for r in successes
        )
        failure_detail = [
            {"task_id": r.task_id, "error": r.output} for r in failures
        ]

        return Result(
            task_id=parent_task.id,
            agent_name=self.name,
            status=status,
            output=merged_output,
            metadata={
                "sub_results": sub_results,
                "success_count": len(successes),
                "failure_count": len(failures),
                "failures": failure_detail,
            },
            duration_ms=total_duration,
        )


# ---------------------------------------------------------------------------
# Judagent — Approval / Review
# ---------------------------------------------------------------------------


class Judagent(AbstractAgent):
    """Review and approval agent.

    Evaluates sub-agent results against the acceptance criteria defined
    in the original TaskUnit.  Tracks consecutive rejections per agent
    type and triggers Teachagent when systemic issues are detected.
    """

    PERSONALITY_PROMPT = (
        "You are a critical reviewer. Assume every deliverable has hidden "
        "issues and actively search for them. Do not accept 'good enough' "
        "results. Every deficiency must be accompanied by a concrete, "
        "actionable improvement suggestion. Verify that the tool-call "
        "chain is complete and that parameters are correct."
    )

    def __init__(
        self,
        name: str = "judagent",
        personality: str = PERSONALITY_PROMPT,
        model_preference: str = "deepseek-v4-flash-free",
        memory: AgentMemory | None = None,
        tool_coordinator: ToolCoordinator | None = None,
        model_gateway: ModelGateway | None = None,
        max_retries: int = 3,
        max_consecutive_rejections: int = 3,
    ) -> None:
        super().__init__(
            name=name,
            personality=personality,
            model_preference=model_preference,
            memory=memory,
            tool_coordinator=tool_coordinator,
            model_gateway=model_gateway,
            max_retries=max_retries,
        )
        self._max_consecutive_rejections = max_consecutive_rejections
        # Track rejections per agent type
        self._rejection_counts: dict[str, int] = {}

    async def process(self, task: TaskUnit) -> Result:
        """Evaluate the result stored in *task.context* against criteria.

        Expects the sub-agent result to be available in ``task.context``
        under the key ``"result"``.
        """
        sub_result: Result | None = task.context.get("result")
        if sub_result is None:
            return Result(
                task_id=task.id,
                agent_name=self.name,
                status=Status.FAILURE,
                output="No result found in task context for review",
                duration_ms=0.0,
            )
        verdict = await self.evaluate(sub_result, task)
        return Result(
            task_id=task.id,
            agent_name=self.name,
            status=Status.SUCCESS if verdict.passed else Status.FAILURE,
            output=verdict.reason,
            metadata={
                "verdict": verdict,
                "reviewed_agent": sub_result.agent_name,
            },
            duration_ms=0.0,
        )

    async def evaluate(
        self,
        result: Result,
        original_task: TaskUnit,
    ) -> ReviewVerdict:
        """Evaluate *result* against the original task's criteria.

        Returns a :class:`ReviewVerdict` with the review outcome.
        """
        if self.model_gateway is not None:
            return await self._evaluate_with_llm(result, original_task)

        # Heuristic fallback
        if result.status == Status.FAILURE:
            return self._reject(result, "Sub-agent reported failure")

        if result.status == Status.PARTIAL:
            return ReviewVerdict(
                conditionally_passed=True,
                reason="Partial result accepted with reservations",
                suggestions=["Investigate partial failures"],
            )

        return ReviewVerdict(
            passed=True,
            reason="Result accepted (heuristic review)",
        )

    async def _evaluate_with_llm(
        self,
        result: Result,
        original_task: TaskUnit,
    ) -> ReviewVerdict:
        assert self.model_gateway is not None
        acceptance_criteria = original_task.context.get(
            "acceptance_criteria",
            "The result should be correct, complete, and well-structured.",
        )
        prompt = (
            f"Review the following agent result against the acceptance criteria.\n\n"
            f"Acceptance criteria: {acceptance_criteria}\n\n"
            f"Agent result:\n"
            f"  status: {result.status.value}\n"
            f"  output: {result.output[:2000]}\n"
            f"  metadata: {json.dumps(result.metadata, ensure_ascii=False, default=str)[:1000]}\n\n"
            f"Respond with a JSON object:\n"
            f'{{"passed": bool, "rejected": bool, "conditionally_passed": bool, '
            f'"reason": "...", "suggestions": ["..."]}}'
        )
        try:
            response = await self.model_gateway.complete(
                model_id=self.model_preference,
                messages=[
                    {"role": "system", "content": self.personality},
                    {"role": "user", "content": prompt},
                ],
                temperature=0.2,
                max_tokens=500,
            )
            parsed = json.loads(response)

            # Track consecutive rejections
            agent_type = result.agent_name
            if parsed.get("rejected", False):
                count = self._rejection_counts.get(agent_type, 0) + 1
                self._rejection_counts[agent_type] = count
                trigger_teach = count >= self._max_consecutive_rejections
                if trigger_teach:
                    logger.warning(
                        "Agent '%s' rejected %d consecutive times — triggering Teachagent",
                        agent_type,
                        count,
                    )
                return ReviewVerdict(
                    rejected=True,
                    reason=parsed.get("reason", "Rejected by LLM review"),
                    trigger_teachagent=trigger_teach,
                    suggestions=parsed.get("suggestions", []),
                )
            else:
                # Reset rejection count on pass
                self._rejection_counts.pop(agent_type, None)
                return ReviewVerdict(
                    passed=parsed.get("passed", False),
                    conditionally_passed=parsed.get("conditionally_passed", False),
                    reason=parsed.get("reason", "Accepted by LLM review"),
                    suggestions=parsed.get("suggestions", []),
                )
        except Exception as exc:
            logger.warning("LLM review failed: %s", exc)
            return self._reject(result, f"LLM review error: {exc}")

    def _reject(self, result: Result, reason: str) -> ReviewVerdict:
        """Produce a rejection verdict and update counters."""
        agent_type = result.agent_name
        count = self._rejection_counts.get(agent_type, 0) + 1
        self._rejection_counts[agent_type] = count
        return ReviewVerdict(
            rejected=True,
            reason=reason,
            trigger_teachagent=count >= self._max_consecutive_rejections,
        )


# ---------------------------------------------------------------------------
# Teachagent — Evolution / Teaching
# ---------------------------------------------------------------------------


class Teachagent(AbstractAgent):
    """Evolution and teaching agent.

    Learns from failure patterns, optimises agent prompts, maintains a
    version tree of prompts in memory, and supports rollback to previous
    versions.  On cold start it loads seed memories from configuration.
    """

    PERSONALITY_PROMPT = (
        "You are an evolution architect. Analyse failure patterns to "
        "identify root causes in agent prompts. Optimise prompts for "
        "clarity, precision, and effectiveness. Maintain version history "
        "to enable safe rollback. Every change should have a measurable "
        "improvement hypothesis."
    )

    PROMPT_VERSION_KEY = "prompt_version:{}:{}"
    PROMPT_CURRENT_KEY = "prompt_current:{}"

    def __init__(
        self,
        name: str = "teachagent",
        personality: str = PERSONALITY_PROMPT,
        model_preference: str = "deepseek-v4-flash-free",
        memory: AgentMemory | None = None,
        tool_coordinator: ToolCoordinator | None = None,
        model_gateway: ModelGateway | None = None,
        max_retries: int = 3,
        seed_memories: dict[str, list[dict[str, Any]]] | None = None,
    ) -> None:
        super().__init__(
            name=name,
            personality=personality,
            model_preference=model_preference,
            memory=memory,
            tool_coordinator=tool_coordinator,
            model_gateway=model_gateway,
            max_retries=max_retries,
        )
        self._seed_memories = seed_memories or {}
        self._prompt_version_counters: dict[str, int] = {}
        self._cold_start_done = False

    async def process(self, task: TaskUnit) -> Result:
        """Handle evolution-related tasks.

        Task type is determined from ``task.context["evolution_action"]``:
        ``"learn"``, ``"optimize"``, or ``"rollback"``.
        """
        action = task.context.get("evolution_action", "learn")
        agent_type = task.context.get("agent_type", "unknown")

        if action == "optimize":
            new_prompt = await self.optimize_prompt(agent_type)
            return Result(
                task_id=task.id,
                agent_name=self.name,
                status=Status.SUCCESS,
                output=new_prompt,
                metadata={"action": "optimize", "agent_type": agent_type},
                duration_ms=0.0,
            )
        elif action == "rollback":
            version = task.context.get("version", 0)
            restored = await self.rollback(agent_type, version)
            return Result(
                task_id=task.id,
                agent_name=self.name,
                status=Status.SUCCESS,
                output=restored,
                metadata={"action": "rollback", "agent_type": agent_type, "version": version},
                duration_ms=0.0,
            )
        else:
            failure_pattern = task.context.get("failure_pattern", task.description)
            await self.learn_from_failure(agent_type, failure_pattern)
            return Result(
                task_id=task.id,
                agent_name=self.name,
                status=Status.SUCCESS,
                output=f"Learned from failure for {agent_type}",
                metadata={"action": "learn", "agent_type": agent_type},
                duration_ms=0.0,
            )

    # ------------------------------------------------------------------
    # Cold start
    # ------------------------------------------------------------------

    async def cold_start(self) -> None:
        """Load seed memories into the agent's memory store."""
        if self._cold_start_done:
            return

        logger.info("Teachagent cold-start: loading seed memories")
        for agent_type, memories in self._seed_memories.items():
            for mem in memories:
                key = mem.get("key", f"seed:{agent_type}:{uuid.uuid4().hex[:8]}")
                value = mem.get("value", "")
                memory_type = mem.get("memory_type", "seed")
                await self.save_memory(key, value, memory_type=memory_type)
                logger.debug("  Loaded seed memory '%s' for %s", key, agent_type)
        self._cold_start_done = True

    # ------------------------------------------------------------------
    # Learning
    # ------------------------------------------------------------------

    async def learn_from_failure(
        self,
        agent_type: str,
        failure_pattern: str,
    ) -> None:
        """Analyse *failure_pattern* and store the lesson in memory."""
        analysis = await self._analyse_failure(agent_type, failure_pattern)

        lesson_key = f"failure_lesson:{agent_type}:{uuid.uuid4().hex[:8]}"
        await self.save_memory(
            key=lesson_key,
            value={
                "agent_type": agent_type,
                "failure_pattern": failure_pattern,
                "analysis": analysis,
                "timestamp": time.time(),
            },
            memory_type="failure_lesson",
        )
        logger.info(
            "Teachagent recorded failure lesson for '%s': %s",
            agent_type,
            lesson_key,
        )

    async def _analyse_failure(
        self,
        agent_type: str,
        failure_pattern: str,
    ) -> str:
        """Use the LLM to analyse a failure pattern."""
        if self.model_gateway is None:
            return f"Recorded failure pattern for {agent_type}: {failure_pattern[:200]}"

        prompt = (
            f"Analyse this failure pattern for agent type '{agent_type}'.\n\n"
            f"Failure pattern: {failure_pattern}\n\n"
            f"Identify: 1) Root cause 2) Prompt improvement suggestion "
            f"3) Whether this is a systemic issue.\n"
            f"Respond concisely in 3-5 sentences."
        )
        try:
            return await self.model_gateway.complete(
                model_id=self.model_preference,
                messages=[
                    {"role": "system", "content": self.personality},
                    {"role": "user", "content": prompt},
                ],
                temperature=0.3,
                max_tokens=500,
            )
        except Exception as exc:
            logger.warning("Failure analysis failed: %s", exc)
            return f"Analysis failed: {exc}"

    # ------------------------------------------------------------------
    # Prompt optimisation & versioning
    # ------------------------------------------------------------------

    async def optimize_prompt(self, agent_type: str) -> str:
        """Review the current prompt for *agent_type* and return an optimised version."""
        current_prompt = await self._get_current_prompt(agent_type)

        if self.model_gateway is None:
            return current_prompt

        prompt = (
            f"Review and optimise the following system prompt for agent type "
            f"'{agent_type}'.  Make it clearer, more precise, and more effective.\n\n"
            f"Current prompt:\n{current_prompt}\n\n"
            f"Return only the optimised prompt text."
        )
        try:
            optimised = await self.model_gateway.complete(
                model_id=self.model_preference,
                messages=[
                    {"role": "system", "content": self.personality},
                    {"role": "user", "content": prompt},
                ],
                temperature=0.4,
                max_tokens=1000,
            )
            await self._save_prompt_version(agent_type, optimised)
            return optimised
        except Exception as exc:
            logger.warning("Prompt optimisation failed: %s", exc)
            return current_prompt

    async def rollback(self, agent_type: str, version: int) -> str:
        """Roll back the prompt for *agent_type* to a previous *version*.

        If *version* is ``0``, returns the initial (seed) prompt.
        Returns the restored prompt text.
        """
        key = self.PROMPT_VERSION_KEY.format(agent_type, version)
        memories = await self.recall_memory(key)

        if memories:
            restored = memories[0]["value"]
            # Save as the new current version
            await self._save_prompt_version(agent_type, restored)
            logger.info(
                "Teachagent rolled back '%s' to version %d",
                agent_type,
                version,
            )
            return restored

        logger.warning(
            "Version %d not found for '%s', returning current prompt",
            version,
            agent_type,
        )
        return await self._get_current_prompt(agent_type)

    # ------------------------------------------------------------------
    # Internal version management
    # ------------------------------------------------------------------

    async def _get_current_prompt(self, agent_type: str) -> str:
        """Retrieve the current prompt for *agent_type* from memory."""
        key = self.PROMPT_CURRENT_KEY.format(agent_type)
        memories = await self.recall_memory(key, memory_type="prompt")
        if memories:
            return str(memories[0]["value"])
        return self.PERSONALITY_PROMPT

    async def _save_prompt_version(self, agent_type: str, prompt_text: str) -> int:
        """Save *prompt_text* as a new version and update the current pointer."""
        counter = self._prompt_version_counters.get(agent_type, 0) + 1
        self._prompt_version_counters[agent_type] = counter

        # Save versioned entry
        version_key = self.PROMPT_VERSION_KEY.format(agent_type, counter)
        await self.save_memory(
            key=version_key,
            value=prompt_text,
            memory_type="prompt",
        )

        # Update current pointer
        current_key = self.PROMPT_CURRENT_KEY.format(agent_type)
        await self.save_memory(
            key=current_key,
            value=prompt_text,
            memory_type="prompt",
        )

        logger.info(
            "Teachagent saved prompt v%d for '%s'",
            counter,
            agent_type,
        )
        return counter
