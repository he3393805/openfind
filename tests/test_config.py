"""Tests for the configuration system: YAML loading, field validation, defaults."""
from __future__ import annotations
from pathlib import Path
import pytest
import yaml
from openfind.core.config import (
    CostControlConfig,
    OpenFindConfig,
    PluginSystemConfig,
)


class TestOpenFindConfigDirect:
    """Test creating OpenFindConfig directly with matched key structure."""

    def test_defaults(self):
        cfg = OpenFindConfig()
        assert cfg.debug is False
        assert cfg.log_level == "INFO"
        assert cfg.task_ttl == {"simple": 30, "special": 120, "difficult": 600}

    def test_custom_values(self):
        cfg = OpenFindConfig(
            debug=True,
            log_level="DEBUG",
            task_ttl={"simple": 10, "special": 60, "difficult": 300},
        )
        assert cfg.debug is True
        assert cfg.log_level == "DEBUG"
        assert cfg.task_ttl["simple"] == 10

    def test_with_plugin_system(self):
        cfg = OpenFindConfig(
            plugin_system=PluginSystemConfig(enable_agent_plugins=False),
        )
        assert cfg.plugin_system.enable_agent_plugins is False

    def test_with_cost_control(self):
        cfg = OpenFindConfig(
            cost_control=CostControlConfig(max_monthly_tokens=50000),
        )
        assert cfg.cost_control.max_monthly_tokens == 50000


class TestOpenFindConfigLoadFromYaml:
    """Test loading from a temporary YAML file with the correct structure."""

    def test_load_valid_yaml(self, tmpdir):
        path = Path(tmpdir) / "default.yaml"
        data = {
            "debug": True,
            "log_level": "DEBUG",
            "task_ttl": {"simple": 15, "special": 45, "difficult": 180},
        }
        with path.open("w", encoding="utf-8") as f:
            yaml.dump(data, f)
        cfg = OpenFindConfig.load(tmpdir)
        assert cfg.debug is True
        assert cfg.log_level == "DEBUG"
        assert cfg.task_ttl["simple"] == 15

    def test_load_partial_yaml(self, tmpdir):
        path = Path(tmpdir) / "default.yaml"
        with path.open("w", encoding="utf-8") as f:
            yaml.dump({"debug": True}, f)
        cfg = OpenFindConfig.load(tmpdir)
        assert cfg.debug is True
        assert cfg.log_level == "INFO"

    def test_load_empty_yaml(self, tmpdir):
        path = Path(tmpdir) / "default.yaml"
        with path.open("w", encoding="utf-8") as f:
            yaml.dump({}, f)
        cfg = OpenFindConfig.load(tmpdir)
        assert cfg.debug is False

    def test_load_nonexistent_dir_falls_back_to_defaults(self):
        cfg = OpenFindConfig.load("/tmp/__nonexistent_config_dir__")
        assert isinstance(cfg, OpenFindConfig)
        assert cfg.debug is False

    def test_load_with_agents_override(self, tmpdir):
        base_path = Path(tmpdir) / "default.yaml"
        with base_path.open("w", encoding="utf-8") as f:
            yaml.dump({"debug": False, "log_level": "INFO"}, f)
        agents_path = Path(tmpdir) / "agents.yaml"
        with agents_path.open("w", encoding="utf-8") as f:
            yaml.dump({"debug": True, "log_level": "DEBUG"}, f)
        cfg = OpenFindConfig.load(tmpdir)
        assert cfg.debug is True
        assert cfg.log_level == "DEBUG"


class TestOpenFindConfigYamlErrors:
    def test_top_level_not_dict(self, tmpdir):
        path = Path(tmpdir) / "default.yaml"
        with path.open("w", encoding="utf-8") as f:
            yaml.dump("just a string", f)
        with pytest.raises(TypeError, match="Expected a dict"):
            OpenFindConfig.load(tmpdir)

    def test_agents_yaml_not_dict(self, tmpdir):
        base_path = Path(tmpdir) / "default.yaml"
        with base_path.open("w", encoding="utf-8") as f:
            yaml.dump({"debug": True}, f)
        agents_path = Path(tmpdir) / "agents.yaml"
        with agents_path.open("w", encoding="utf-8") as f:
            yaml.dump([1, 2, 3], f)
        with pytest.raises(TypeError, match="Expected a dict"):
            OpenFindConfig.load(tmpdir)

    def test_invalid_field_type(self, tmpdir):
        path = Path(tmpdir) / "default.yaml"
        with path.open("w", encoding="utf-8") as f:
            yaml.dump({"debug": "not_a_bool"}, f)
        with pytest.raises(Exception):
            OpenFindConfig.load(tmpdir)


class TestPluginSystemConfig:
    def test_defaults(self):
        psc = PluginSystemConfig()
        assert psc.enable_agent_plugins is True
        assert psc.enable_mcp_plugins is True
        assert psc.agent_plugin_dirs == ["plugins/agents"]
        assert psc.mcp_plugin_dirs == ["plugins/mcp"]
        assert psc.max_tool_timeout == 60
        assert psc.max_concurrent_tools == 10
        assert psc.tool_retry_count == 2

    def test_custom_values(self):
        psc = PluginSystemConfig(
            enable_agent_plugins=False,
            max_tool_timeout=120,
            max_concurrent_tools=5,
            tool_retry_count=3,
        )
        assert psc.enable_agent_plugins is False
        assert psc.max_tool_timeout == 120
        assert psc.max_concurrent_tools == 5
        assert psc.tool_retry_count == 3

    def test_field_types(self):
        psc = PluginSystemConfig()
        assert isinstance(psc.enable_agent_plugins, bool)
        assert isinstance(psc.agent_plugin_dirs, list)
        assert isinstance(psc.max_tool_timeout, int)


class TestCostControlConfig:
    def test_defaults(self):
        ccc = CostControlConfig()
        assert ccc.max_monthly_tokens == 100_000_000
        assert ccc.max_concurrent_llm_calls == 5
        assert ccc.warn_at_ratio == 0.8

    def test_custom_values(self):
        ccc = CostControlConfig(
            max_monthly_tokens=50_000,
            max_concurrent_llm_calls=2,
            warn_at_ratio=0.5,
        )
        assert ccc.max_monthly_tokens == 50_000
        assert ccc.max_concurrent_llm_calls == 2
        assert ccc.warn_at_ratio == 0.5

    def test_field_types(self):
        ccc = CostControlConfig()
        assert isinstance(ccc.max_monthly_tokens, int)
        assert isinstance(ccc.max_concurrent_llm_calls, int)
        assert isinstance(ccc.warn_at_ratio, float)

    def test_warn_at_ratio_accepts_any_float(self):
        ccc = CostControlConfig(warn_at_ratio=2.0)
        assert ccc.warn_at_ratio == 2.0
        ccc = CostControlConfig(warn_at_ratio=-0.1)
        assert ccc.warn_at_ratio == -0.1


class TestAgentYamlStructure:
    """Validates the real config/agents.yaml without loading through OpenFindConfig."""

    def test_ten_agents_present(self, config_dir):
        agents_path = config_dir / "agents.yaml"
        with agents_path.open("r", encoding="utf-8") as f:
            data = yaml.safe_load(f)
        agents = data.get("agents", {})
        assert len(agents) == 10, f"Expected 10 agents, got {len(agents)}"

    def test_main_agents_present(self, config_dir):
        agents_path = config_dir / "agents.yaml"
        with agents_path.open("r", encoding="utf-8") as f:
            data = yaml.safe_load(f)
        agents = data.get("agents", {})
        for name in ("adagent", "legagent", "judagent", "teachagent"):
            assert name in agents, f"Missing main agent: {name}"

    def test_sub_agents_present(self, config_dir):
        agents_path = config_dir / "agents.yaml"
        with agents_path.open("r", encoding="utf-8") as f:
            data = yaml.safe_load(f)
        agents = data.get("agents", {})
        for name in (
            "coderagent", "deeperagent", "quickeragent",
            "fronteragent", "liberagent", "manageragent",
        ):
            assert name in agents, f"Missing sub agent: {name}"

    def test_each_agent_has_model_preference(self, config_dir):
        agents_path = config_dir / "agents.yaml"
        with agents_path.open("r", encoding="utf-8") as f:
            data = yaml.safe_load(f)
        agents = data.get("agents", {})
        for name, cfg in agents.items():
            assert "model_preference" in cfg, (
                f"Agent '{name}' missing model_preference"
            )

    def test_each_agent_has_capabilities(self, config_dir):
        agents_path = config_dir / "agents.yaml"
        with agents_path.open("r", encoding="utf-8") as f:
            data = yaml.safe_load(f)
        agents = data.get("agents", {})
        for name, cfg in agents.items():
            assert "capabilities" in cfg, (
                f"Agent '{name}' missing capabilities"
            )
            assert len(cfg["capabilities"]) > 0, (
                f"Agent '{name}' has empty capabilities"
            )

    def test_models_section_has_default(self, config_dir):
        default_path = config_dir / "default.yaml"
        with default_path.open("r", encoding="utf-8") as f:
            data = yaml.safe_load(f)
        models = data.get("models", {})
        assert "default" in models
        assert "deepseek-v4-flash-free" in models

    def test_plugin_system_section_exists(self, config_dir):
        default_path = config_dir / "default.yaml"
        with default_path.open("r", encoding="utf-8") as f:
            data = yaml.safe_load(f)
        assert "plugin_system" in data
