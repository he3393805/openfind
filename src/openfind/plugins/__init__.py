"""Plugin system for the OpenFind framework.

Supports both **Agent Type plugins** (declaring new agent archetypes) and
**MCP tool plugins** (exposing external tools to agents via the Model
Context Protocol).
"""
from __future__ import annotations

from openfind.core.agent_types import AgentTypePlugin
from openfind.plugins.mcp_client import MCPClient, MCPServerConfig
from openfind.plugins.plugin_registry import MCPToolDef, PluginRegistry
from openfind.plugins.tool_coordinator import (
    ToolCoordinator,
    ToolExecutionError,
    ToolNotFoundError,
    ToolPermissionError,
)

__all__ = [
    "AgentTypePlugin",
    "MCPClient",
    "MCPServerConfig",
    "MCPToolDef",
    "PluginRegistry",
    "ToolCoordinator",
    "ToolExecutionError",
    "ToolNotFoundError",
    "ToolPermissionError",
]
