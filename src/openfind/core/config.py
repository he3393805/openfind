"""Configuration system for the OpenFind framework.

All settings are defined as Pydantic v2 ``BaseModel`` subclasses and
loaded from YAML files via ``OpenFindConfig.load()``.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field


class PluginSystemConfig(BaseModel):
    """Settings that control the plugin loading machinery."""

    enable_agent_plugins: bool = True
    """Globally enable / disable agent type plugins."""

    enable_mcp_plugins: bool = True
    """Globally enable / disable MCP tool plugins."""

    agent_plugin_dirs: list[str] = ["plugins/agents"]
    """Directories (relative or absolute) to scan for agent plugins."""

    mcp_plugin_dirs: list[str] = ["plugins/mcp"]
    """Directories (relative or absolute) to scan for MCP plugins."""

    max_tool_timeout: int = 60
    """Maximum allowed timeout in seconds for a single tool invocation."""

    max_concurrent_tools: int = 10
    """Maximum number of tool calls that may run concurrently per agent."""

    tool_retry_count: int = 2
    """Number of retries when a tool invocation fails transiently."""


class CostControlConfig(BaseModel):
    """Budget and rate-limit guardrails for LLM usage."""

    max_monthly_tokens: int = 100_000_000
    """Hard cap on total tokens consumed per calendar month."""

    max_concurrent_llm_calls: int = 5
    """Maximum LLM requests that may be in-flight at the same time."""

    warn_at_ratio: float = 0.8
    """Emit a warning when the monthly budget reaches this fraction."""


class OpenFindConfig(BaseModel):
    """Root configuration object for the OpenFind framework.

    Typically constructed via ``OpenFindConfig.load("config")`` which reads
    ``default.yaml`` and (optionally) ``agents.yaml`` from the given
    directory and merges them.
    """

    debug: bool = False
    """Enable verbose diagnostics and extended logging."""

    log_level: str = "INFO"
    """Logging level (``DEBUG``, ``INFO``, ``WARNING``, ``ERROR``)."""

    plugin_system: PluginSystemConfig = Field(default_factory=PluginSystemConfig)
    """Plugin loading and tool execution settings."""

    cost_control: CostControlConfig = Field(default_factory=CostControlConfig)
    """LLM budget and concurrency limits."""

    task_ttl: dict[str, int] = Field(
        default_factory=lambda: {"simple": 30, "special": 120, "difficult": 600}
    )
    """Default TTL (seconds) per task ``Difficulty`` level."""

    # ------------------------------------------------------------------
    # Loader
    # ------------------------------------------------------------------

    @classmethod
    def load(cls, config_dir: str = "config") -> OpenFindConfig:
        """Load and merge configuration from YAML files.

        Reads ``default.yaml`` and ``agents.yaml`` inside *config_dir*.
        Values from ``agents.yaml`` take precedence over ``default.yaml``.
        Returns a fully validated ``OpenFindConfig`` instance.
        """
        base = Path(config_dir).resolve()

        merged: dict[str, Any] = {}

        # 1. Load default.yaml (optional)
        default_path = base / "default.yaml"
        if default_path.is_file():
            with default_path.open("r", encoding="utf-8") as fh:
                default_data = yaml.safe_load(fh) or {}
                if not isinstance(default_data, dict):
                    raise TypeError(
                        f"Expected a dict at top level of {default_path}, got {type(default_data).__name__}"
                    )
                merged.update(default_data)

        # 2. Load agents.yaml (optional) — overrides default.yaml
        agents_path = base / "agents.yaml"
        if agents_path.is_file():
            with agents_path.open("r", encoding="utf-8") as fh:
                agents_data = yaml.safe_load(fh) or {}
                if not isinstance(agents_data, dict):
                    raise TypeError(
                        f"Expected a dict at top level of {agents_path}, got {type(agents_data).__name__}"
                    )
                merged.update(agents_data)

        return cls(**merged)
