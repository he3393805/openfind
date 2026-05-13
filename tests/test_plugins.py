"""Tests for the plugin system: PluginRegistry, ToolCoordinator, MCPClient."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from openfind.core.agent_types import AgentTypeDef, AgentTypePlugin
from openfind.plugins.mcp_client import MCPClient, MCPServerConfig
from openfind.plugins.plugin_registry import MCPToolDef, PluginRegistry
from openfind.plugins.tool_coordinator import (
    ToolCoordinator,
    ToolExecutionError,
    ToolNotFoundError,
    ToolPermissionError,
)


# =========================================================================
# MCPToolDef
# =========================================================================


class TestMCPToolDef:
    def test_minimal(self):
        tool = MCPToolDef(
            tool_name="read_file",
            description="Read a file",
            input_schema={"type": "object"},
            server_name="fs-server",
        )
        assert tool.tool_name == "read_file"
        assert tool.server_name == "fs-server"
        assert tool.capabilities == []
        assert tool.allowed_agents is None

    def test_full(self):
        tool = MCPToolDef(
            tool_name="write_file",
            description="Write a file",
            input_schema={"type": "object", "properties": {}},
            server_name="fs-server",
            capabilities=["filesystem"],
            allowed_agents=["coder", "editor"],
        )
        assert tool.allowed_agents == ["coder", "editor"]
        assert tool.capabilities == ["filesystem"]


# =========================================================================
# PluginRegistry
# =========================================================================


class TestPluginRegistryAgentPlugins:
    def test_register_agent_plugin(self):
        registry = PluginRegistry()
        plugin = _make_mock_plugin("test-agent", "Test Agent", ["code"])
        ok = registry.register_agent_plugin(plugin)
        assert ok is True
        assert "test-agent" in registry.agent_types
        assert "test-agent" in registry.agent_plugins

    def test_register_duplicate_agent_plugin(self):
        registry = PluginRegistry()
        plugin = _make_mock_plugin("dup-agent", "Dup", ["code"])
        registry.register_agent_plugin(plugin)
        ok = registry.register_agent_plugin(plugin)
        assert ok is False

    def test_unregister_agent_plugin(self):
        registry = PluginRegistry()
        plugin = _make_mock_plugin("removable", "Removable", ["test"])
        registry.register_agent_plugin(plugin)
        ok = registry.unregister_agent_plugin("removable")
        assert ok is True
        assert "removable" not in registry.agent_types

    def test_unregister_nonexistent(self):
        registry = PluginRegistry()
        ok = registry.unregister_agent_plugin("ghost")
        assert ok is False

    def test_capability_index_built_on_register(self):
        registry = PluginRegistry()
        plugin = _make_mock_plugin("cap-agent", "Cap", ["code", "test"])
        registry.register_agent_plugin(plugin)
        assert "code" in registry.capability_index
        assert "cap-agent" in registry.capability_index["code"]

    def test_on_register_hook_called(self):
        registry = PluginRegistry()
        plugin = _make_mock_plugin("hook-test", "Hook", ["test"])
        registry.register_agent_plugin(plugin)
        assert plugin._on_register_called is True

    def test_on_unregister_hook_called(self):
        registry = PluginRegistry()
        plugin = _make_mock_plugin("unhook", "Unhook", ["test"])
        registry.register_agent_plugin(plugin)
        registry.unregister_agent_plugin("unhook")
        assert plugin._on_unregister_called is True


class TestPluginRegistryMCPTools:
    def test_register_mcp_tool(self):
        registry = PluginRegistry()
        tool = MCPToolDef(
            tool_name="my-tool",
            description="Does something",
            input_schema={},
            server_name="my-server",
        )
        ok = registry.register_mcp_tool(tool)
        assert ok is True
        assert "my-tool" in registry.mcp_tools

    def test_register_duplicate_mcp_tool(self):
        registry = PluginRegistry()
        tool = MCPToolDef(
            tool_name="dup",
            description="dup",
            input_schema={},
            server_name="s1",
        )
        registry.register_mcp_tool(tool)
        ok = registry.register_mcp_tool(tool)
        assert ok is False

    def test_get_tool(self):
        registry = PluginRegistry()
        tool = MCPToolDef(
            tool_name="get-it",
            description="test",
            input_schema={},
            server_name="s1",
        )
        registry.register_mcp_tool(tool)
        assert registry.get_tool("get-it") is tool
        assert registry.get_tool("nonexistent") is None

    def test_list_tools(self):
        registry = PluginRegistry()
        t1 = MCPToolDef(tool_name="t1", description="", input_schema={}, server_name="s")
        t2 = MCPToolDef(tool_name="t2", description="", input_schema={}, server_name="s")
        registry.register_mcp_tool(t1)
        registry.register_mcp_tool(t2)
        assert len(registry.list_tools()) == 2

    def test_list_agent_types(self):
        registry = PluginRegistry()
        plugin = _make_mock_plugin("list-me", "List", ["test"])
        registry.register_agent_plugin(plugin)
        types = registry.list_agent_types()
        assert len(types) == 1
        assert types[0].type_name == "list-me"


class TestPluginRegistryFindToolsForAgent:
    def test_unrestricted_tool_returned(self):
        registry = PluginRegistry()
        plugin = _make_mock_plugin("my-agent", "My", ["code"])
        registry.register_agent_plugin(plugin)
        tool = MCPToolDef(
            tool_name="open-tool",
            description="open",
            input_schema={},
            server_name="s",
            allowed_agents=None,
        )
        registry.register_mcp_tool(tool)
        tools = registry.find_tools_for_agent("my-agent")
        assert "open-tool" in [t.tool_name for t in tools]

    def test_restricted_tool_allowed(self):
        registry = PluginRegistry()
        plugin = _make_mock_plugin("my-agent", "My", ["code"])
        registry.register_agent_plugin(plugin)
        tool = MCPToolDef(
            tool_name="restricted",
            description="restricted",
            input_schema={},
            server_name="s",
            allowed_agents=["my-agent"],
        )
        registry.register_mcp_tool(tool)
        tools = registry.find_tools_for_agent("my-agent")
        assert any(t.tool_name == "restricted" for t in tools)

    def test_restricted_tool_denied(self):
        registry = PluginRegistry()
        plugin = _make_mock_plugin("my-agent", "My", ["code"])
        registry.register_agent_plugin(plugin)
        tool = MCPToolDef(
            tool_name="others-tool",
            description="others",
            input_schema={},
            server_name="s",
            allowed_agents=["other-agent"],
        )
        registry.register_mcp_tool(tool)
        tools = registry.find_tools_for_agent("my-agent")
        assert not any(t.tool_name == "others-tool" for t in tools)

    def test_capability_match(self):
        registry = PluginRegistry()
        plugin = _make_mock_plugin("coder", "Coder", ["code"])
        registry.register_agent_plugin(plugin)
        tool = MCPToolDef(
            tool_name="fmt-tool",
            description="fmt",
            input_schema={},
            server_name="s",
            capabilities=["code"],
        )
        registry.register_mcp_tool(tool)
        tools = registry.find_tools_for_agent("coder")
        assert any(t.tool_name == "fmt-tool" for t in tools)

    def test_no_agent_type_found(self):
        registry = PluginRegistry()
        tool = MCPToolDef(
            tool_name="orphan",
            description="orphan",
            input_schema={},
            server_name="s",
            allowed_agents=None,
        )
        registry.register_mcp_tool(tool)
        tools = registry.find_tools_for_agent("unknown")
        # Unrestricted tool should still be returned
        assert any(t.tool_name == "orphan" for t in tools)


class TestPluginRegistryLoadFromConfig:
    def test_load_agent_plugins_from_config(self):
        registry = PluginRegistry()
        config = {
            "agent_plugins": {
                "custom-researcher": {
                    "enabled": True,
                    "display_name": "Custom Researcher",
                    "description": "Research agent",
                    "tags": ["research", "analysis"],
                }
            },
            "mcp_plugins": {},
        }
        # The load_from_config is async, so we use the event loop
        # But internally it doesn't do async ops for agent plugins
        import asyncio

        asyncio.run(registry.load_from_config(config))
        assert "custom-researcher" in registry.agent_types

    def test_load_mcp_plugins_from_config(self):
        registry = PluginRegistry()
        config = {
            "agent_plugins": {},
            "mcp_plugins": {
                "filesystem_mcp": {
                    "enabled": True,
                    "command": "npx",
                    "args": ["-y", "@modelcontextprotocol/server-filesystem"],
                    "capabilities": ["read", "write", "list"],
                    "description": "File system operations",
                }
            },
        }
        import asyncio

        asyncio.run(registry.load_from_config(config))
        assert "filesystem_mcp" in registry._mcp_server_configs
        # Should have placeholder tools
        assert registry.get_tool("filesystem_mcp.read") is not None
        assert registry.get_tool("filesystem_mcp.write") is not None


# =========================================================================
# ToolCoordinator
# =========================================================================


class TestToolCoordinatorConstruction:
    def test_init(self, mock_plugin_registry):
        tc = ToolCoordinator(mock_plugin_registry)
        assert tc._registry is mock_plugin_registry
        assert tc._clients == {}


class TestToolCoordinatorPermission:
    def test_no_permission_restriction(self, mock_plugin_registry):
        tc = ToolCoordinator(mock_plugin_registry)
        tool_def = MCPToolDef(
            tool_name="public",
            description="public",
            input_schema={},
            server_name="s",
            allowed_agents=None,
        )
        # Should not raise
        tc._check_permission(tool_def, "any-agent")

    def test_permission_allowed(self, mock_plugin_registry):
        tc = ToolCoordinator(mock_plugin_registry)
        tool_def = MCPToolDef(
            tool_name="private",
            description="private",
            input_schema={},
            server_name="s",
            allowed_agents=["authorized"],
        )
        tc._check_permission(tool_def, "authorized")

    def test_permission_denied(self, mock_plugin_registry):
        tc = ToolCoordinator(mock_plugin_registry)
        tool_def = MCPToolDef(
            tool_name="private",
            description="private",
            input_schema={},
            server_name="s",
            allowed_agents=["authorized"],
        )
        with pytest.raises(ToolPermissionError):
            tc._check_permission(tool_def, "unauthorized")


class TestToolCoordinatorExecute:
    def test_tool_not_found(self, mock_plugin_registry):
        mock_plugin_registry.get_tool.return_value = None
        tc = ToolCoordinator(mock_plugin_registry)
        with pytest.raises(ToolNotFoundError):
            import asyncio

            asyncio.run(tc.execute("ghost-tool", {}, "agent"))

    def test_execute_no_client_for_server(self, mock_plugin_registry):
        tool_def = MCPToolDef(
            tool_name="orphan-tool",
            description="orphan",
            input_schema={},
            server_name="missing-server",
            allowed_agents=None,
        )
        mock_plugin_registry.get_tool.return_value = tool_def
        tc = ToolCoordinator(mock_plugin_registry)
        with pytest.raises(ToolExecutionError):
            import asyncio

            asyncio.run(tc.execute("orphan-tool", {}, "agent"))


# =========================================================================
# MCPClient (construction only)
# =========================================================================


class TestMCPServerConfig:
    def test_defaults(self):
        cfg = MCPServerConfig(name="test-server", command="python")
        assert cfg.name == "test-server"
        assert cfg.command == "python"
        assert cfg.args == []
        assert cfg.env is None
        assert cfg.tools == []
        assert cfg.timeout == 30
        assert cfg.auto_restart is True

    def test_custom(self):
        cfg = MCPServerConfig(
            name="my-server",
            command="npx",
            args=["-y", "some-package"],
            env={"KEY": "value"},
            tools=[{"name": "tool1"}],
            timeout=60,
            auto_restart=False,
        )
        assert cfg.command == "npx"
        assert cfg.env == {"KEY": "value"}
        assert cfg.timeout == 60
        assert cfg.auto_restart is False


class TestMCPClientConstruction:
    def test_init(self):
        cfg = MCPServerConfig(name="test", command="python")
        client = MCPClient(cfg)
        assert client.config is cfg
        assert client.is_running is False
        assert client.name == "test"

    def test_not_running_after_init(self):
        cfg = MCPServerConfig(name="test", command="python")
        client = MCPClient(cfg)
        assert client.is_running is False
        assert client._process is None
        assert client._initialized is False


# =========================================================================
# Helpers
# =========================================================================


def _make_mock_plugin(
    type_name: str,
    display_name: str,
    capabilities: list[str],
) -> AgentTypePlugin:
    """Create a mock AgentTypePlugin for testing."""

    class _MockPlugin(AgentTypePlugin):
        def __init__(self):
            self._on_register_called = False
            self._on_unregister_called = False

        def get_agent_type(self) -> AgentTypeDef:
            return AgentTypeDef(
                type_name=type_name,
                display_name=display_name,
                description=f"Mock {display_name}",
                capabilities=capabilities,
            )

        def on_register(self, registry: object) -> None:
            self._on_register_called = True

        def on_unregister(self, registry: object) -> None:
            self._on_unregister_called = True

    return _MockPlugin()
