"""MCP client for managing external MCP server subprocesses.

Implements the `Model Context Protocol <https://spec.modelcontextprotocol.io>`_
for tool execution over JSON-RPC 2.0 via stdin/stdout.
"""
from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------


@dataclass
class MCPServerConfig:
    """Configuration for a single MCP server subprocess.

    Attributes:
        name: Logical name used to identify this server in logs and routing.
        command: Executable path (e.g. ``"npx"``, ``"python"``).
        args: Command-line arguments.
        env: Optional environment variable overrides.
        tools: List of tool descriptors (name / description / input_schema)
            that this server declares — populated after startup.
        timeout: Default timeout in seconds for tool calls.
        auto_restart: When ``True``, the :class:`ToolCoordinator` will
            attempt to restart this server if the process dies.
    """

    name: str
    command: str
    args: list[str] = field(default_factory=list)
    env: dict[str, str] | None = None
    tools: list[dict] = field(default_factory=list)
    timeout: int = 30
    auto_restart: bool = True


# ---------------------------------------------------------------------------
# JSON-RPC helpers
# ---------------------------------------------------------------------------

_INITIALIZE_PARAMS: dict[str, Any] = {
    "protocolVersion": "2024-11-05",
    "capabilities": {},
    "clientInfo": {"name": "openfind", "version": "0.1.0"},
}


def _make_request(method: str, params: dict | None = None, _next_id: list[int] = [0]) -> dict:
    """Build a JSON-RPC 2.0 request dict with an auto-incrementing id."""
    _next_id[0] += 1
    req: dict[str, Any] = {
        "jsonrpc": "2.0",
        "id": _next_id[0],
        "method": method,
    }
    if params is not None:
        req["params"] = params
    return req


# ---------------------------------------------------------------------------
# MCP Client
# ---------------------------------------------------------------------------


class MCPClient:
    """Manages a single MCP server process lifecycle.

    Communicates with an MCP server subprocess via **JSON-RPC 2.0** over the
    process's ``stdin`` / ``stdout`` streams.

    Usage::

        config = MCPServerConfig(name="filesystem", command="npx",
                                 args=["-y", "@modelcontextprotocol/server-filesystem"])
        client = MCPClient(config)
        await client.start()
        result = await client.call_tool("read_file", {"path": "/tmp/test.txt"})
        await client.stop()
    """

    def __init__(self, config: MCPServerConfig) -> None:
        self.config = config

        self._process: asyncio.subprocess.Process | None = None
        self._initialized: bool = False
        self._pending_requests: dict[int, asyncio.Future[dict]] = {}
        self._reader_task: asyncio.Task[None] | None = None
        self._request_lock = asyncio.Lock()

    # -- Properties -------------------------------------------------------------

    @property
    def is_running(self) -> bool:
        """``True`` when the subprocess is alive and the MCP handshake completed."""
        if self._process is None or self._process.returncode is not None:
            return False
        return self._initialized

    @property
    def name(self) -> str:
        """Convenience accessor for ``config.name``."""
        return self.config.name

    # -- Lifecycle --------------------------------------------------------------

    async def start(self) -> None:
        """Launch the MCP server subprocess and perform the initialise handshake.

        Raises:
            RuntimeError: If the process cannot be spawned or the handshake
                fails within ``config.timeout`` seconds.
        """
        if self._process is not None:
            logger.warning("MCP client '%s' is already running", self.name)
            return

        logger.info(
            "Starting MCP server: %s → %s %s",
            self.name,
            self.config.command,
            " ".join(self.config.args),
        )

        try:
            self._process = await asyncio.create_subprocess_exec(
                self.config.command,
                *self.config.args,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env={
                    **self.config.env,
                }
                if self.config.env
                else None,
            )
        except FileNotFoundError:
            raise RuntimeError(
                f"MCP server executable not found: {self.config.command}"
            ) from None

        self._reader_task = asyncio.create_task(self._read_loop())

        try:
            async with asyncio.timeout(self.config.timeout):
                result = await self._send_request("initialize", _INITIALIZE_PARAMS)
                logger.debug(
                    "MCP server '%s' initialized: %s", self.name, result
                )
                await self._send_request(
                    "notifications/initialized", {}
                )
                self._initialized = True
        except asyncio.TimeoutError:
            await self._cleanup()
            raise RuntimeError(
                f"MCP server '{self.name}' did not initialise within "
                f"{self.config.timeout}s"
            ) from None
        except Exception:
            await self._cleanup()
            raise

        try:
            tools_result = await self._send_request("tools/list", {})
            tools_list = tools_result.get("tools", []) if isinstance(tools_result, dict) else []
            self.config.tools = list(tools_list)
            logger.info(
                "MCP server '%s' provides %d tool(s)",
                self.name,
                len(self.config.tools),
            )
        except Exception:
            logger.warning(
                "Failed to list tools from MCP server '%s': %s",
                self.name,
                _exc_name(),
            )

    async def stop(self) -> None:
        """Gracefully shut down the MCP server.

        Sends a ``shutdown`` request, then terminates the subprocess.
        """
        if not self._initialized:
            await self._cleanup()
            return

        logger.info("Stopping MCP server: %s", self.name)

        try:
            async with asyncio.timeout(5):
                await self._send_request("shutdown", {})
        except Exception:
            logger.debug(
                "Shutdown request to '%s' failed (continuing): %s",
                self.name,
                _exc_name(),
            )

        await self._cleanup()

    async def _cleanup(self) -> None:
        """Terminate the subprocess and reset internal state."""
        self._initialized = False

        for fut in self._pending_requests.values():
            if not fut.done():
                fut.set_exception(RuntimeError("MCP client is shutting down"))
        self._pending_requests.clear()

        if self._reader_task is not None and not self._reader_task.done():
            self._reader_task.cancel()
            try:
                await self._reader_task
            except asyncio.CancelledError:
                pass
            self._reader_task = None

        if self._process is not None and self._process.returncode is None:
            try:
                self._process.terminate()
                async with asyncio.timeout(5):
                    await self._process.wait()
            except (asyncio.TimeoutError, ProcessLookupError):
                try:
                    self._process.kill()
                    await self._process.wait()
                except (ProcessLookupError, Exception):
                    pass

        self._process = None

    # -- Tool execution ---------------------------------------------------------

    async def call_tool(
        self,
        tool_name: str,
        arguments: dict[str, Any],
        timeout: float | None = None,
    ) -> dict:
        """Invoke a tool on the MCP server.

        Args:
            tool_name: Name of the tool to call.
            arguments: Parameters to pass to the tool.
            timeout: Override the default timeout from config.

        Returns:
            The ``result`` dict from the JSON-RPC response.

        Raises:
            RuntimeError: If the client is not initialised.
            asyncio.TimeoutError: If the tool call exceeds the timeout.
        """
        if not self._initialized:
            raise RuntimeError(
                f"MCP client '{self.name}' is not initialised"
            )

        effective_timeout = timeout if timeout is not None else self.config.timeout

        params = {"name": tool_name, "arguments": arguments}
        return await self._send_request("tools/call", params, effective_timeout)

    async def list_tools(self) -> list[dict]:
        """Fetch the tool list from the MCP server.

        Returns:
            List of tool descriptors (each with ``name``, ``description``,
            ``input_schema``).
        """
        result = await self._send_request("tools/list", {})
        return result.get("tools", []) if isinstance(result, dict) else []

    async def health_check(self) -> bool:
        """Check whether the MCP server is alive and responsive.

        Returns ``True`` if the process is running and initialised.
        A ping-like request (``tools/list`` with strict timeout) is used as
        a liveness probe when possible.
        """
        if self._process is None or self._process.returncode is not None:
            return False
        if not self._initialized:
            return False

        try:
            async with asyncio.timeout(5):
                await self._send_request("tools/list", {})
            return True
        except Exception:
            return False

    # -- JSON-RPC internals -----------------------------------------------------

    async def _send_request(
        self,
        method: str,
        params: dict,
        timeout: float | None = None,
    ) -> dict:
        """Send a JSON-RPC request and wait for its response."""
        request = _make_request(method, params)
        request_id: int = request["id"]

        # Create a future for this request
        loop = asyncio.get_running_loop()
        future = loop.create_future()
        self._pending_requests[request_id] = future

        try:
            async with self._request_lock:
                await self._write_line(json.dumps(request))

            effective_timeout = timeout if timeout is not None else self.config.timeout
            result = await asyncio.wait_for(future, timeout=effective_timeout)
            return result
        finally:
            self._pending_requests.pop(request_id, None)

    async def _write_line(self, line: str) -> None:
        """Write a single line to the subprocess stdin."""
        if self._process is None or self._process.stdin is None:
            raise RuntimeError("No stdin available for MCP server")
        writer = self._process.stdin
        writer.write((line + "\n").encode("utf-8"))
        await writer.drain()

    async def _read_loop(self) -> None:
        """Continuously read JSON-RPC responses from subprocess stdout.

        Runs as a background task. Each response is matched to its
        pending future by correlation ID.
        """
        if self._process is None or self._process.stdout is None:
            return

        reader = self._process.stdout
        buffer = ""

        while True:
            try:
                raw = await reader.readline()
            except Exception:
                # Stream closed or read error
                break

            if not raw:
                # EOF — process exited
                break

            line = raw.decode("utf-8", errors="replace").strip()
            if not line:
                continue

            try:
                response = json.loads(line)
            except json.JSONDecodeError:
                logger.warning(
                    "Ignoring malformed JSON from MCP server '%s': %s",
                    self.name,
                    line[:200],
                )
                continue

            # Handle JSON-RPC responses
            if isinstance(response, dict) and "id" in response:
                req_id = response["id"]
                future = self._pending_requests.get(req_id)
                if future is not None and not future.done():
                    if "error" in response:
                        error_info = response["error"]
                        future.set_exception(
                            RuntimeError(
                                f"MCP error (code={error_info.get('code')}): "
                                f"{error_info.get('message', 'unknown')}"
                            )
                        )
                    else:
                        future.set_result(response.get("result", {}))
                else:
                    logger.debug(
                        "Got response for unknown/finished request id=%s", req_id
                    )

            # Handle notifications (no id field) — just log
            elif isinstance(response, dict) and "method" in response:
                logger.debug(
                    "MCP notification from '%s': %s", self.name, response.get("method")
                )

        # Reader loop ended — fail all pending requests
        for fut in self._pending_requests.values():
            if not fut.done():
                fut.set_exception(RuntimeError("MCP server process terminated"))
        self._pending_requests.clear()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _exc_name() -> str:
    """Return the short name of the currently handled exception."""
    import sys

    exc_info = sys.exc_info()
    if exc_info[0] is not None:
        return exc_info[0].__name__
    return "unknown"
