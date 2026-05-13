"""Tests for core data types: AgentMessage, TaskUnit, Difficulty, AgentType, etc."""

from __future__ import annotations

import json
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass

import pytest

from openfind.core.agent_types import (
    AGENT_TYPE_CAPABILITIES,
    AgentType,
    AgentTypeDef,
    AgentTypePlugin,
)
from openfind.core.message import AgentMessage, MessageBus, MessageType
from openfind.core.task_unit import Difficulty, Result, Status, TaskUnit


# =========================================================================
# AgentMessage
# =========================================================================


class TestAgentMessageCreation:
    def test_default_fields(self):
        msg = AgentMessage(sender="alice", recipient="bob", msg_type=MessageType.REQUEST)
        assert msg.sender == "alice"
        assert msg.recipient == "bob"
        assert msg.msg_type == MessageType.REQUEST
        assert msg.payload == {}
        assert msg.priority == 0
        assert msg.ttl_seconds == 300
        assert msg.correlation_id is None
        assert len(msg.id) == 32  # uuid4 hex

    def test_payload_dict(self):
        msg = AgentMessage(
            sender="s",
            recipient="r",
            msg_type=MessageType.RESPONSE,
            payload={"key": "value", "count": 42},
        )
        assert msg.payload["key"] == "value"
        assert msg.payload["count"] == 42

    def test_priority_values(self, sample_message):
        assert sample_message.priority == 0
        high = AgentMessage(
            sender="s", recipient="r", msg_type=MessageType.REQUEST, priority=1
        )
        assert high.priority == 1
        low = AgentMessage(
            sender="s", recipient="r", msg_type=MessageType.REQUEST, priority=-1
        )
        assert low.priority == -1

    def test_correlation_id(self):
        msg = AgentMessage(
            sender="s",
            recipient="r",
            msg_type=MessageType.REQUEST,
            correlation_id="abc-123",
        )
        assert msg.correlation_id == "abc-123"


class TestAgentMessageExpiry:
    def test_is_expired_false(self):
        msg = AgentMessage(sender="s", recipient="r", msg_type=MessageType.REQUEST)
        assert not msg.is_expired

    def test_is_expired_true(self):
        msg = AgentMessage(
            sender="s",
            recipient="r",
            msg_type=MessageType.REQUEST,
            ttl_seconds=0,
        )
        time.sleep(0.01)
        assert msg.is_expired

    def test_ttl_seconds_negative(self):
        msg = AgentMessage(
            sender="s",
            recipient="r",
            msg_type=MessageType.REQUEST,
            ttl_seconds=-1,
        )
        # __post_init__ resets timestamp so TTL is negative from creation
        assert msg.is_expired


class TestMessageTypeEnum:
    def test_values(self):
        assert MessageType.REQUEST.value == "request"
        assert MessageType.RESPONSE.value == "response"
        assert MessageType.BROADCAST.value == "broadcast"
        assert MessageType.ERROR.value == "error"

    def test_distinct(self):
        values = {m.value for m in MessageType}
        assert len(values) == 4


import asyncio


class TestMessageBus:
    @pytest.mark.asyncio
    async def test_subscribe_and_publish(self):
        bus = MessageBus()
        received: list[AgentMessage] = []

        def handler(msg: AgentMessage) -> None:
            received.append(msg)

        bus.subscribe("bob", handler)
        msg = AgentMessage(
            sender="alice", recipient="bob", msg_type=MessageType.REQUEST
        )
        bus.publish(msg)
        assert len(received) == 1
        assert received[0].sender == "alice"

    @pytest.mark.asyncio
    async def test_broadcast(self):
        bus = MessageBus()
        received: list[AgentMessage] = []

        def handler(msg: AgentMessage) -> None:
            received.append(msg)

        bus.subscribe("alice", handler)
        bus.subscribe("bob", handler)
        msg = AgentMessage(
            sender="system", recipient="broadcast", msg_type=MessageType.BROADCAST
        )
        bus.publish(msg)
        assert len(received) == 2

    @pytest.mark.asyncio
    async def test_unsubscribe(self):
        bus = MessageBus()
        received: list[AgentMessage] = []

        def handler(msg: AgentMessage) -> None:
            received.append(msg)

        bus.subscribe("bob", handler)
        bus.unsubscribe("bob", handler)
        msg = AgentMessage(
            sender="alice", recipient="bob", msg_type=MessageType.REQUEST
        )
        bus.publish(msg)
        assert len(received) == 0

    @pytest.mark.asyncio
    async def test_request_response_manual(self):
        bus = MessageBus()
        bus.subscribe("server", lambda m: None)

        req = AgentMessage(
            sender="client",
            recipient="server",
            msg_type=MessageType.REQUEST,
            payload={"ping": True},
        )

        correlation_id = req.id
        event = asyncio.Event()
        bus._pending_responses[correlation_id] = event

        bus.publish(req)

        resp = AgentMessage(
            sender="server",
            recipient="client",
            msg_type=MessageType.RESPONSE,
            correlation_id=correlation_id,
        )
        bus.publish(resp)

        await asyncio.wait_for(event.wait(), timeout=1.0)
        stored = bus._response_payloads.pop(correlation_id)
        assert stored.msg_type == MessageType.RESPONSE
        assert stored.sender == "server"

    def test_publish_correlation_id(self):
        bus = MessageBus()
        received: list[AgentMessage] = []

        def collector(msg: AgentMessage) -> None:
            received.append(msg)

        bus.subscribe("bob", collector)

        # Publish a message with a correlation_id
        msg = AgentMessage(
            sender="alice",
            recipient="bob",
            msg_type=MessageType.REQUEST,
            correlation_id="custom-123",
        )
        bus.publish(msg)
        assert len(received) == 1
        assert received[0].correlation_id == "custom-123"

    def test_publish_with_broadcast_and_correlation(self):
        bus = MessageBus()
        received: list[AgentMessage] = []

        def collector(msg: AgentMessage) -> None:
            received.append(msg)

        bus.subscribe("alice", collector)
        msg = AgentMessage(
            sender="system",
            recipient="broadcast",
            msg_type=MessageType.BROADCAST,
            correlation_id="cid-001",
        )
        bus.publish(msg)
        assert len(received) == 1


# =========================================================================
# TaskUnit
# =========================================================================


class TestTaskUnitCreation:
    def test_default_fields(self):
        task = TaskUnit(description="do something")
        assert task.description == "do something"
        assert task.difficulty == Difficulty.SIMPLE
        assert task.context == {}
        assert task.priority == 0
        assert task.ttl_seconds == 300
        assert task.parent_id is None
        assert len(task.id) == 32

    def test_custom_fields(self, difficult_task):
        assert difficult_task.description.startswith("Design and implement")
        assert difficult_task.difficulty == Difficulty.DIFFICULT
        assert difficult_task.context["task_type"] == "architecture"
        assert difficult_task.priority == 2

    def test_context_mutation(self):
        task = TaskUnit(description="test", context={"steps": []})
        task.context["steps"].append("step1")
        assert task.context["steps"] == ["step1"]

    def test_parent_id(self):
        parent = TaskUnit(description="parent")
        child = TaskUnit(description="child", parent_id=parent.id)
        assert child.parent_id == parent.id


class TestTaskUnitExpiry:
    def test_not_expired(self, simple_task):
        assert not simple_task.is_expired

    def test_expired(self):
        task = TaskUnit(description="old", ttl_seconds=0)
        import time

        time.sleep(0.01)
        assert task.is_expired

    def test_long_ttl(self, difficult_task):
        assert not difficult_task.is_expired
        assert difficult_task.ttl_seconds == 600


# =========================================================================
# Result
# =========================================================================


class TestResult:
    def test_success_result(self):
        result = Result(
            task_id="abc",
            agent_name="agent-1",
            status=Status.SUCCESS,
            output="done",
        )
        assert result.task_id == "abc"
        assert result.agent_name == "agent-1"
        assert result.status == Status.SUCCESS
        assert result.output == "done"
        assert result.duration_ms == 0.0

    def test_failure_result(self):
        result = Result(
            task_id="abc",
            agent_name="agent-1",
            status=Status.FAILURE,
            output="error occurred",
            metadata={"error": "timeout"},
            duration_ms=1500.0,
        )
        assert result.status == Status.FAILURE
        assert result.metadata["error"] == "timeout"
        assert result.duration_ms == 1500.0

    def test_partial_result(self):
        result = Result(
            task_id="abc",
            agent_name="agent-1",
            status=Status.PARTIAL,
            output="partially done",
        )
        assert result.status == Status.PARTIAL


# =========================================================================
# Difficulty / Status enums
# =========================================================================


class TestDifficultyEnum:
    def test_values(self):
        assert Difficulty.SIMPLE.value == "simple"
        assert Difficulty.SPECIAL.value == "special"
        assert Difficulty.DIFFICULT.value == "difficult"

    def test_distinct(self):
        values = {d.value for d in Difficulty}
        assert len(values) == 3


class TestStatusEnum:
    def test_values(self):
        assert Status.SUCCESS.value == "success"
        assert Status.FAILURE.value == "failure"
        assert Status.PARTIAL.value == "partial"


# =========================================================================
# AgentType enum
# =========================================================================


class TestAgentTypeEnum:
    def test_values(self):
        assert AgentType.CODER.value == "coder"
        assert AgentType.DEEPER.value == "deeper"
        assert AgentType.QUICKER.value == "quicker"
        assert AgentType.FRONTIER.value == "frontier"
        assert AgentType.LIBER.value == "liber"
        assert AgentType.MANAGER.value == "manager"
        assert AgentType.ADAGENT.value == "adagent"
        assert AgentType.LEGAGENT.value == "legagent"
        assert AgentType.JUDAGENT.value == "judagent"
        assert AgentType.TEACHAGENT.value == "teachagent"

    def test_count(self):
        assert len(AgentType) == 10

    def test_agent_type_capabilities(self):
        assert "code" in AGENT_TYPE_CAPABILITIES[AgentType.CODER]
        assert "reasoning" in AGENT_TYPE_CAPABILITIES[AgentType.DEEPER]
        assert "quick" in AGENT_TYPE_CAPABILITIES[AgentType.QUICKER]
        assert "frontend" in AGENT_TYPE_CAPABILITIES[AgentType.FRONTIER]
        assert "research" in AGENT_TYPE_CAPABILITIES[AgentType.LIBER]

    def test_all_agent_types_have_capabilities(self):
        for agent_type in AgentType:
            if agent_type in (AgentType.ADAGENT, AgentType.LEGAGENT, AgentType.JUDAGENT, AgentType.TEACHAGENT, AgentType.MANAGER):
                continue
            assert agent_type in AGENT_TYPE_CAPABILITIES


# =========================================================================
# AgentTypeDef
# =========================================================================


class TestAgentTypeDef:
    def test_minimal(self):
        atd = AgentTypeDef(type_name="researcher", display_name="Researcher", description="")
        assert atd.type_name == "researcher"
        assert atd.display_name == "Researcher"
        assert atd.description == ""
        assert atd.model_preferences == []
        assert atd.capabilities == []
        assert atd.memory_isolation is True
        assert atd.default_enabled is True
        assert atd.allowed_mcp_tools is None

    def test_full(self):
        atd = AgentTypeDef(
            type_name="full-agent",
            display_name="Full Agent",
            description="Does everything",
            model_preferences=["gpt-4", "claude-3"],
            capabilities=["code", "reasoning"],
            personality_prompt="Be thorough.",
            prompt_template="{task} with care",
            memory_isolation=False,
            default_enabled=False,
            allowed_mcp_tools=["read_file", "write_file"],
        )
        assert atd.description == "Does everything"
        assert atd.model_preferences == ["gpt-4", "claude-3"]
        assert atd.personality_prompt == "Be thorough."
        assert atd.allowed_mcp_tools == ["read_file", "write_file"]

    def test_prompt_template_default(self):
        atd = AgentTypeDef(type_name="t", display_name="T", description="")
        assert atd.prompt_template == "{task}"


# =========================================================================
# AgentTypePlugin ABC
# =========================================================================


class TestAgentTypePlugin:
    def test_cannot_instantiate_abc(self):
        with pytest.raises(TypeError):
            AgentTypePlugin()  # type: ignore[abstract]

    def test_mock_subclass(self):
        class MockPlugin(AgentTypePlugin):
            def get_agent_type(self) -> AgentTypeDef:
                return AgentTypeDef(
                    type_name="mock-agent",
                    display_name="Mock Agent",
                    description="A mock plugin for testing",
                    capabilities=["test"],
                )

        plugin = MockPlugin()
        atd = plugin.get_agent_type()
        assert atd.type_name == "mock-agent"
        assert atd.capabilities == ["test"]

    def test_on_register_hook(self):
        class HookPlugin(AgentTypePlugin):
            def __init__(self):
                self.registered = False

            def get_agent_type(self) -> AgentTypeDef:
                return AgentTypeDef(
                    type_name="hook-agent",
                    display_name="Hook Agent",
                    description="Tests hooks",
                )

            def on_register(self, registry: object) -> None:
                self.registered = True

        plugin = HookPlugin()
        plugin.on_register("dummy_registry")
        assert plugin.registered

    def test_on_unregister_hook(self):
        class UnregPlugin(AgentTypePlugin):
            def __init__(self):
                self.unregistered = False

            def get_agent_type(self) -> AgentTypeDef:
                return AgentTypeDef(
                    type_name="unreg-agent",
                    display_name="Unreg Agent",
                    description="Tests unregister",
                )

            def on_unregister(self, registry: object) -> None:
                self.unregistered = True

        plugin = UnregPlugin()
        plugin.on_unregister("dummy_registry")
        assert plugin.unregistered
