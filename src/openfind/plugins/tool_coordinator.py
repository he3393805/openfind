"""Routes tool calls from agents to the correct MCP client.

The :class:`ToolCoordinator` is the entry point used by
:class:`~openfind.agents.base.AbstractAgent.call_tool` — every tool
invocation from an agent flows through this coordinator.
"""
from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING, Any

from openfind.plugins.mcp_client import MCPClient, MCPServerConfig
from openfind.plugins.plugin_registry import MCPToolDef

if TYPE_CHECKING:
    from openfind.plugins.plugin_registry import PluginRegistry

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Custom exceptions
# ---------------------------------------------------------------------------


class ToolNotFoundError(LookupError):
    """Raised when *tool_name* is not registered in the plugin registry."""


class ToolPermissionError(PermissionError):
    """Raised when the calling agent is not allowed to use the requested tool."""


class ToolExecutionError(RuntimeError):
    """Raised when the underlying MCP server returns an error or the call
    fails after all retries are exhausted."""


# ---------------------------------------------------------------------------
# Tool Coordinator
# ---------------------------------------------------------------------------


class ToolCoordinator:
    """Central coordinator for tool execution.

    Routes agent tool-call requests to the appropriate
    :class:`MCPClient`, manages MCP server lifecycle (start / stop /
    health check / auto-restart), and enforces permission rules defined on
    :class:`MCPToolDef`.
    """

    def __init__(self, registry: PluginRegistry) -> None:
        self._registry = registry
        self._clients: dict[str, MCPClient] = {}

    # -- Server lifecycle -------------------------------------------------------

    async def register_server(self, config: MCPServerConfig) -> bool:
        """Create an :class:`MCPClient`, start it, and register its tools.

        Args:
            config: Configuration for the MCP server subprocess.

        Returns:
            ``True`` if the server started and its tools were registered.
        """
        if config.name in self._clients:
            logger.warning(
                "MCP server '%s' is already registered", config.name
            )
            return False

        client = MCPClient(config)
        try:
            await client.start()
        except Exception:
            logger.exception(
                "Failed to start MCP server '%s'", config.name
            )
            return False

        self._clients[config.name] = client

        # Register each discovered tool in the plugin registry
        for tool_desc in config.tools:
            tool_def = MCPToolDef(
                tool_name=tool_desc.get("name", "unknown"),
                description=tool_desc.get("description", ""),
                input_schema=tool_desc.get("inputSchema", {}),
                server_name=config.name,
                capabilities=list(config.env.get("capabilities", "").split(","))
                if config.env and "capabilities" in config.env
                else [],
            )
            self._registry.register_mcp_tool(tool_def)

        for tool_desc in config.tools:
            tool_name: str = tool_desc.get("name", "unknown")
            existing = self._registry.get_tool(tool_name)
            if existing is not None and existing.input_schema == {}:
                existing.input_schema = tool_desc.get("inputSchema", {})

        logger.info(
            "Registered MCP server '%s' with %d tool(s)",
            config.name,
            len(config.tools),
        )
        return True

    async def remove_server(self, name: str) -> bool:
        """Stop and remove a registered MCP server.

        Returns:
            ``True`` if the server was found and removed.
        """
        client = self._clients.pop(name, None)
        if client is None:
            logger.warning("MCP server '%s' is not registered", name)
            return False

        try:
            await client.stop()
        except Exception:
            logger.exception(
                "Error while stopping MCP server '%s'", name
            )

        tools_to_remove = [
            tname
            for tname, tdef in self._registry.mcp_tools.items()
            if tdef.server_name == name
        ]
        for tname in tools_to_remove:
            self._registry.mcp_tools.pop(tname, None)
            logger.debug("Removed tool '%s' from registry", tname)

        logger.info("Removed MCP server '%s'", name)
        return True

    # -- Tool invocation --------------------------------------------------------

    async def execute(
        self,
        tool_name: str,
        args: dict[str, Any],
        caller_agent: str = "unknown",
        timeout: float | None = None,
    ) -> dict:
        """Execute a tool call on behalf of an agent.

        The call flow:

        1. Look up *tool_name* in the :class:`PluginRegistry`.
        2. Verify *caller_agent* is permitted to use the tool.
        3. Find the :class:`MCPClient` that owns the tool.
        4. Dispatch the call and return the result.
        5. On failure: retry once, then raise :class:`ToolExecutionError`.

        Args:
            tool_name: Name of the tool to invoke.
            args: Parameters to pass to the tool.
            caller_agent: Name of the agent type making the call.
            timeout: Optional per-call timeout override.

        Returns:
            The result dict from the MCP server.

        Raises:
            ToolNotFoundError: *tool_name* is not registered.
            ToolPermissionError: *caller_agent* is not allowed.
            ToolExecutionError: The tool call failed after retries.
        """
        tool_def = self._registry.get_tool(tool_name)
        if tool_def is None:
            raise ToolNotFoundError(
                f"Tool '{tool_name}' is not registered in the plugin registry"
            )

        self._check_permission(tool_def, caller_agent)

        client = self._clients.get(tool_def.server_name)
        if client is None:
            # Attempt auto-start from stored config
            server_cfg = self._registry._mcp_server_configs.get(
                tool_def.server_name
            )
            if server_cfg is not None:
                mcp_config = MCPServerConfig(
                    name=server_cfg["name"],
                    command=server_cfg["command"],
                    args=list(server_cfg.get("args", [])),
                    env=server_cfg.get("env"),
                    timeout=server_cfg.get("timeout", 30),
                    auto_restart=server_cfg.get("auto_restart", True),
                )
                ok = await self.register_server(mcp_config)
                if not ok:
                    raise ToolExecutionError(
                        f"Failed to auto-start MCP server "
                        f"'{tool_def.server_name}' for tool '{tool_name}'"
                    )
                client = self._clients.get(tool_def.server_name)
                if client is None:
                    raise ToolExecutionError(
                        f"MCP server '{tool_def.server_name}' is not available"
                    )
            else:
                raise ToolExecutionError(
                    f"MCP server '{tool_def.server_name}' providing "
                    f"tool '{tool_name}' is not registered. "
                    f"Call register_server() first."
                )

        last_exc: Exception | None = None
        for attempt in range(2):  # at most one retry
            try:
                result = await client.call_tool(tool_name, args, timeout)
                return result
            except asyncio.TimeoutError as exc:
                last_exc = exc
                logger.warning(
                    "Tool call '%s' timed out (attempt %d/2)",
                    tool_name,
                    attempt + 1,
                )
            except RuntimeError as exc:
                last_exc = exc
                logger.warning(
                    "Tool call '%s' failed (attempt %d/2): %s",
                    tool_name,
                    attempt + 1,
                    exc,
                )
                # If process died, try restart
                if not client.is_running:
                    logger.info(
                        "MCP server '%s' died — attempting restart",
                        client.name,
                    )
                    await self._restart_server(client.name)

        raise ToolExecutionError(
            f"Tool '{tool_name}' failed after 2 attempts: {last_exc}"
        ) from last_exc

    # -- Health & maintenance ---------------------------------------------------

    async def health_check_all(self) -> dict[str, bool]:
        """Check health of every registered MCP server.

        Servers with ``auto_restart=True`` that fail the health check are
        automatically restarted.

        Returns:
            Map of ``{server_name: is_healthy}``.
        """
        results: dict[str, bool] = {}

        for name, client in list(self._clients.items()):
            healthy = False
            try:
                healthy = await client.health_check()
            except Exception:
                logger.exception(
                    "Health check failed for MCP server '%s'", name
                )

            if not healthy and client.config.auto_restart:
                logger.warning(
                    "MCP server '%s' is unhealthy — attempting restart",
                    name,
                )
                try:
                    await self._restart_server(name)
                    healthy = await client.health_check()
                except Exception:
                    logger.exception(
                        "Failed to restart MCP server '%s'", name
                    )
                    healthy = False

            results[name] = healthy

        return results

    async def shutdown_all(self) -> None:
        """Gracefully stop all registered MCP servers."""
        logger.info("Shutting down all MCP servers (%d total)", len(self._clients))
        results = await asyncio.gather(
            *[client.stop() for client in self._clients.values()],
            return_exceptions=True,
        )
        for name, result in zip(list(self._clients.keys()), results):
            if isinstance(result, Exception):
                logger.warning(
                    "Error shutting down '%s': %s", name, result
                )
        self._clients.clear()

    # -- Internals --------------------------------------------------------------

    def _check_permission(
        self, tool_def: MCPToolDef, caller_agent: str
    ) -> None:
        """Raise :class:`ToolPermissionError` if *caller_agent* is
        not whitelisted."""
        if tool_def.allowed_agents is None:
            return
        if caller_agent not in tool_def.allowed_agents:
            raise ToolPermissionError(
                f"Agent '{caller_agent}' is not allowed to use tool "
                f"'{tool_def.tool_name}'. Allowed agents: "
                f"{tool_def.allowed_agents}"
            )

    async def _restart_server(self, name: str) -> bool:
        """Restart a registered MCP server by stopping then starting it."""
        client = self._clients.get(name)
        if client is None:
            return False

        try:
            await client.stop()
        except Exception:
            logger.debug(
                "Ignored error during stop before restart of '%s'", name
            )

        # Re-create the client to get a clean state
        new_client = MCPClient(client.config)
        try:
            await new_client.start()
        except Exception:
            logger.exception("Restart of MCP server '%s' failed", name)
            return False

        self._clients[name] = new_client

        # Re-register tools from the restarted server
        for tool_desc in new_client.config.tools:
            tool_def = MCPToolDef(
                tool_name=tool_desc.get("name", "unknown"),
                description=tool_desc.get("description", ""),
                input_schema=tool_desc.get("inputSchema", {}),
                server_name=name,
            )
            self._registry.register_mcp_tool(tool_def)

        logger.info("Restarted MCP server '%s'", name)
        return True
