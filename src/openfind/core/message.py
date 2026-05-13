"""Inter-agent communication protocol.

All agents within the OpenFind framework communicate exclusively through
structured AgentMessage objects transported via the async MessageBus.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable


class MessageType(Enum):
    """Categorisation of an inter-agent message."""

    REQUEST = "request"
    RESPONSE = "response"
    BROADCAST = "broadcast"
    ERROR = "error"


@dataclass
class AgentMessage:
    """A structured message for inter-agent communication.

    Every message carries metadata sufficient for routing, correlation,
    prioritisation and TTL-based expiry.
    """

    sender: str
    """Name of the sending agent."""

    recipient: str
    """Name of the target agent, or ``"broadcast"`` for all subscribers."""

    msg_type: MessageType
    """Semantic category of the message."""

    payload: dict[str, object] = field(default_factory=dict)
    """Arbitrary JSON-serialisable data carried by the message."""

    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    """Unique message identifier (hex-encoded UUID)."""

    priority: int = 0
    """Message priority (1 = high, 0 = normal, -1 = low)."""

    ttl_seconds: int = 300
    """Time-to-live in seconds; expired messages are silently dropped."""

    correlation_id: str | None = None
    """Links a response to its originating request for RPC-style patterns."""

    timestamp: float = field(default_factory=time.time)
    """Unix timestamp of when the message was created (auto-set)."""

    def __post_init__(self) -> None:
        """Ensure the timestamp reflects creation time."""
        self.timestamp = time.time()

    @property
    def is_expired(self) -> bool:
        """``True`` when the message has outlived its TTL."""
        return time.time() - self.timestamp > self.ttl_seconds


class MessageBus:
    """Async in-memory pub/sub message bus.

    Agents subscribe by name and receive messages whose ``recipient`` matches
    either their agent name or the literal ``"broadcast"``.  The bus also
    supports a simple request-response pattern backed by ``asyncio.Event``.
    """

    def __init__(self) -> None:
        self._subscribers: dict[str, list[Callable[[AgentMessage], None]]] = (
            defaultdict(list)
        )
        self._pending_responses: dict[str, asyncio.Event] = {}
        self._response_payloads: dict[str, AgentMessage] = {}

    # ------------------------------------------------------------------
    # Pub / sub
    # ------------------------------------------------------------------

    def publish(self, msg: AgentMessage) -> None:
        """Deliver *msg* to every subscriber whose name matches the recipient.

        Messages that have exceeded their TTL are silently dropped.
        Broadcast messages (``recipient == "broadcast"``) are sent to **all**
        subscribers.
        """
        if msg.is_expired:
            return

        targets: list[str] = []
        if msg.recipient == "broadcast":
            targets.extend(self._subscribers.keys())
        else:
            targets.append(msg.recipient)

        for name in targets:
            for cb in self._subscribers.get(name, []):
                cb(msg)

        # If someone is waiting for a correlated response, resolve them.
        if msg.correlation_id and msg.correlation_id in self._pending_responses:
            self._response_payloads[msg.correlation_id] = msg
            self._pending_responses[msg.correlation_id].set()

    def subscribe(self, agent_name: str, callback: Callable[[AgentMessage], None]) -> None:
        """Register *callback* to receive messages addressed to *agent_name*."""
        self._subscribers[agent_name].append(callback)

    def unsubscribe(self, agent_name: str, callback: Callable[[AgentMessage], None]) -> None:
        """Remove a previously registered *callback*."""
        try:
            self._subscribers[agent_name].remove(callback)
        except ValueError:
            pass

    # ------------------------------------------------------------------
    # Request-response
    # ------------------------------------------------------------------

    async def request(
        self,
        agent_name: str,
        msg: AgentMessage,
        timeout: float = 30.0,
    ) -> AgentMessage:
        """Publish *msg* and wait for a correlated response.

        The returned message carries the same ``correlation_id`` as *msg*.

        Raises ``asyncio.TimeoutError`` if no response is received within
        *timeout* seconds.
        """
        correlation_id = msg.correlation_id or msg.id
        msg.correlation_id = correlation_id

        event = asyncio.Event()
        self._pending_responses[correlation_id] = event

        self.publish(msg)

        try:
            await asyncio.wait_for(event.wait(), timeout=timeout)
        except asyncio.TimeoutError:
            self._pending_responses.pop(correlation_id, None)
            self._response_payloads.pop(correlation_id, None)
            raise

        response = self._response_payloads.pop(correlation_id)
        self._pending_responses.pop(correlation_id, None)
        return response
