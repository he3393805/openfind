"""Dual-layer plugin registry: Agent Type plugins + MCP Tool plugins."""
from __future__ import annotations

import importlib
import inspect
import logging
import pkgutil
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from openfind.core.agent_types import AgentTypeDef, AgentTypePlugin

if TYPE_CHECKING:
    from collections.abc import Sequence

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Data types
# ---------------------------------------------------------------------------


@dataclass
class MCPToolDef:
    """MCP tool definition — describes a tool exposed by an MCP plugin.

    Attributes:
        tool_name: Unique identifier for this tool (e.g. ``"read_file"``).
        description: Human-readable explanation of what the tool does.
        input_schema: JSON Schema describing the expected parameters.
        server_name: Name of the MCP server that provides this tool.
        capabilities: Keywords used to match this tool to agent capabilities.
        allowed_agents: Optional whitelist of agent type names that may
            invoke this tool. ``None`` means unrestricted.
    """

    tool_name: str
    description: str
    input_schema: dict
    server_name: str
    capabilities: list[str] = field(default_factory=list)
    allowed_agents: list[str] | None = None


# ---------------------------------------------------------------------------
# Plugin Registry
# ---------------------------------------------------------------------------


class PluginRegistry:
    """Central registry for all plugins in the OpenFind framework.

    **Dual-layer design:**

    - **Layer 1 (Primary)** — Agent Type plugins
      Register new :class:`AgentTypeDef` s so the task router knows which
      agents exist.  Each plugin is an :class:`AgentTypePlugin` subclass.

    - **Layer 2 (Secondary)** — MCP Tool plugins
      Register :class:`MCPToolDef` entries that describe tools available
      through MCP servers.  Tools are indexed by name and capability so the
      :class:`~openfind.plugins.tool_coordinator.ToolCoordinator` can route
      calls efficiently.
    """

    def __init__(self) -> None:
        # -- Layer 1: Agent types ------------------------------------------------
        self.agent_types: dict[str, AgentTypeDef] = {}
        """Registered agent type definitions, keyed by ``type_name``."""

        self.agent_plugins: dict[str, AgentTypePlugin] = {}
        """Agent plugin instances, keyed by ``type_name``."""

        # -- Layer 2: MCP tools -------------------------------------------------
        self.mcp_tools: dict[str, MCPToolDef] = {}
        """Registered tool definitions, keyed by ``tool_name``."""

        # -- Indices ------------------------------------------------------------
        self.capability_index: dict[str, list[str]] = {}
        """Map ``capability → [type_name, …]`` for O(1) capability queries."""

        self._mcp_server_configs: dict[str, dict] = {}
        """Raw MCP server configs loaded from YAML (used by ToolCoordinator)."""

    # -- Discovery ---------------------------------------------------------------

    async def discover_plugins(
        self,
        agent_plugin_dirs: Sequence[str],
        mcp_plugin_dirs: Sequence[str],
    ) -> None:
        """Scan directories and register every plugin found.

        Args:
            agent_plugin_dirs: Paths (relative or absolute) to scan for
                :class:`AgentTypePlugin` implementations.
            mcp_plugin_dirs: Paths to scan for modules exporting
                :class:`MCPToolDef` instances.
        """
        for dir_path in agent_plugin_dirs:
            await self._scan_agent_plugin_dir(dir_path)
        for dir_path in mcp_plugin_dirs:
            await self._scan_mcp_plugin_dir(dir_path)

    async def _scan_agent_plugin_dir(self, dir_path: str) -> None:
        """Scan *dir_path* for :class:`AgentTypePlugin` subclasses."""
        resolved = Path(dir_path).resolve()
        if not resolved.is_dir():
            logger.warning("Agent plugin directory not found: %s", resolved)
            return

        str_resolved = str(resolved)
        if str_resolved not in sys.path:
            sys.path.insert(0, str_resolved)

        for module_info in pkgutil.iter_modules([str_resolved]):
            try:
                module = importlib.import_module(module_info.name)
            except Exception:
                logger.exception(
                    "Failed to import agent plugin module: %s", module_info.name
                )
                continue

            self._register_plugins_from_module(module)

    def _register_plugins_from_module(self, module: object) -> None:
        """Scan *module* for :class:`AgentTypePlugin` subclasses and register."""
        for name, obj in inspect.getmembers(module, inspect.isclass):
            if (
                issubclass(obj, AgentTypePlugin)
                and obj is not AgentTypePlugin
            ):
                try:
                    plugin_instance = obj()
                    self.register_agent_plugin(plugin_instance)
                    logger.debug(
                        "Discovered agent plugin class %s in %s",
                        name,
                        getattr(module, "__name__", "?"),
                    )
                except Exception:
                    logger.exception(
                        "Failed to instantiate agent plugin %s", name
                    )

    async def _scan_mcp_plugin_dir(self, dir_path: str) -> None:
        """Scan *dir_path* for modules exporting :class:`MCPToolDef` instances."""
        resolved = Path(dir_path).resolve()
        if not resolved.is_dir():
            logger.warning("MCP plugin directory not found: %s", resolved)
            return

        str_resolved = str(resolved)
        if str_resolved not in sys.path:
            sys.path.insert(0, str_resolved)

        for module_info in pkgutil.iter_modules([str_resolved]):
            try:
                module = importlib.import_module(module_info.name)
            except Exception:
                logger.exception(
                    "Failed to import MCP plugin module: %s", module_info.name
                )
                continue

            # Check for __mcp_tools__ module-level attribute
            tools = getattr(module, "__mcp_tools__", None)
            if isinstance(tools, list):
                for tool in tools:
                    if isinstance(tool, MCPToolDef):
                        self.register_mcp_tool(tool)

            # Also pick up loose MCPToolDef instances declared at module level
            for _name, obj in inspect.getmembers(module):
                if isinstance(obj, MCPToolDef):
                    self.register_mcp_tool(obj)

    # -- Agent plugin registration -----------------------------------------------

    def register_agent_plugin(self, plugin: AgentTypePlugin) -> bool:
        """Register an agent type plugin.

        Returns:
            ``True`` on success, ``False`` if *type_name* is already taken.
        """
        agent_type = plugin.get_agent_type()

        if agent_type.type_name in self.agent_types:
            logger.warning(
                "Agent type '%s' is already registered — skipping",
                agent_type.type_name,
            )
            return False

        self.agent_types[agent_type.type_name] = agent_type
        self.agent_plugins[agent_type.type_name] = plugin

        for cap in agent_type.capabilities:
            self.capability_index.setdefault(cap, []).append(
                agent_type.type_name
            )

        try:
            plugin.on_register(self)
        except Exception:
            logger.exception(
                "Agent plugin %s.on_register() raised an exception",
                agent_type.type_name,
            )

        logger.info(
            "Registered agent plugin: %s (%s)",
            agent_type.type_name,
            agent_type.display_name,
        )
        return True

    def unregister_agent_plugin(self, type_name: str) -> bool:
        """Remove an agent type plugin from the registry.

        Returns:
            ``True`` on success, ``False`` if *type_name* was not found.
        """
        plugin = self.agent_plugins.get(type_name)
        if plugin is None:
            logger.warning("Agent plugin '%s' is not registered", type_name)
            return False

        try:
            plugin.on_unregister(self)
        except Exception:
            logger.exception(
                "Agent plugin %s.on_unregister() raised an exception",
                type_name,
            )

        self.agent_types.pop(type_name, None)
        self.agent_plugins.pop(type_name, None)

        for cap, type_names in list(self.capability_index.items()):
            if type_name in type_names:
                type_names.remove(type_name)
                if not type_names:
                    del self.capability_index[cap]

        logger.info("Unregistered agent plugin: %s", type_name)
        return True

    # -- MCP tool registration ---------------------------------------------------

    def register_mcp_tool(self, tool: MCPToolDef) -> bool:
        """Register an MCP tool definition.

        Returns:
            ``True`` on success, ``False`` if *tool_name* is already taken.
        """
        if tool.tool_name in self.mcp_tools:
            logger.warning(
                "MCP tool '%s' is already registered — skipping",
                tool.tool_name,
            )
            return False

        self.mcp_tools[tool.tool_name] = tool
        logger.info(
            "Registered MCP tool: %s (server: %s)",
            tool.tool_name,
            tool.server_name,
        )
        return True

    # -- Query methods -----------------------------------------------------------

    def find_agent_by_capability(self, capability: str) -> list[AgentTypeDef]:
        """Return every agent type that declares the given *capability*."""
        type_names = self.capability_index.get(capability, [])
        return [
            self.agent_types[n]
            for n in type_names
            if n in self.agent_types
        ]

    def find_tools_for_agent(self, agent_name: str) -> list[MCPToolDef]:
        """Return tools accessible to an agent of type *agent_name*.

        A tool is considered accessible when:

        1. Its ``allowed_agents`` list is ``None`` (unrestricted) **or**
           contains *agent_name*.
        2. Its ``capabilities`` list is empty, **or** at least one of its
           capabilities overlaps with the agent type's capabilities.
        """
        agent_type = self.agent_types.get(agent_name)
        agent_caps: set[str] = (
            set(agent_type.capabilities) if agent_type else set()
        )

        result: list[MCPToolDef] = []
        for tool in self.mcp_tools.values():
            # Permission check
            if (
                tool.allowed_agents is not None
                and agent_name not in tool.allowed_agents
            ):
                continue
            # Capability match
            if not tool.capabilities or (agent_caps & set(tool.capabilities)):
                result.append(tool)
        return result

    def get_tool(self, tool_name: str) -> MCPToolDef | None:
        """Look up an MCP tool by name, or return ``None``."""
        return self.mcp_tools.get(tool_name)

    def list_agent_types(self) -> list[AgentTypeDef]:
        """Return all registered agent type definitions."""
        return list(self.agent_types.values())

    def list_tools(self) -> list[MCPToolDef]:
        """Return all registered MCP tool definitions."""
        return list(self.mcp_tools.values())

    # -- Config-based loading ----------------------------------------------------

    async def load_from_config(self, config: dict) -> None:
        """Load plugin definitions from a ``plugins.yaml`` config dict.

        For each entry in ``config["agent_plugins"]`` an :class:`AgentTypeDef`
        is created directly (no module scan needed).

        For each entry in ``config["mcp_plugins"]`` the raw server
        configuration is stored internally so the
        :class:`~openfind.plugins.tool_coordinator.ToolCoordinator` can later
        start the server and discover real tools at runtime.  Placeholder
        :class:`MCPToolDef` entries are created from the declared
        ``capabilities`` for early discovery.
        """
        # -- Agent plugins from config --
        agent_plugins_cfg = config.get("agent_plugins", {}) or {}
        for name, entry in agent_plugins_cfg.items():
            if not entry.get("enabled", True):
                continue
            agent_type = AgentTypeDef(
                type_name=str(name),
                display_name=entry.get("display_name", str(name)),
                description=entry.get("description", ""),
                capabilities=entry.get("tags", []),
                model_preferences=entry.get("model_preferences", []),
                default_enabled=entry.get("enabled", True),
            )
            if name not in self.agent_types:
                self.agent_types[name] = agent_type
                for cap in agent_type.capabilities:
                    self.capability_index.setdefault(cap, []).append(name)
                logger.info("Loaded agent type from config: %s", name)

        # -- MCP plugins from config --
        mcp_plugins_cfg = config.get("mcp_plugins", {}) or {}
        for name, entry in mcp_plugins_cfg.items():
            if not entry.get("enabled", True):
                continue

            caps: list[str] = entry.get("capabilities", [])

            # Store full server config for ToolCoordinator
            self._mcp_server_configs[name] = {
                "name": str(name),
                "command": entry.get("command", ""),
                "args": list(entry.get("args", [])),
                "env": entry.get("env"),
                "timeout": entry.get("timeout", 30),
                "auto_restart": entry.get("auto_restart", True),
                "capabilities": caps,
                "description": entry.get("description", ""),
            }

            # Create placeholder MCPToolDef entries for early discovery
            for cap in caps:
                tool_def = MCPToolDef(
                    tool_name=f"{name}.{cap}",
                    description=f"{entry.get('description', '')} — {cap}",
                    input_schema={},
                    server_name=str(name),
                    capabilities=[cap],
                )
                self.register_mcp_tool(tool_def)

            logger.info("Loaded MCP plugin config: %s", name)
