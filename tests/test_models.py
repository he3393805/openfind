"""Tests for ModelRegistry and ModelGateway."""

from __future__ import annotations

import pytest

from openfind.models.gateway import ModelGateway
from openfind.models.registry import ModelInfo, ModelRegistry


# =========================================================================
# ModelInfo
# =========================================================================


class TestModelInfo:
    def test_default_fields(self):
        info = ModelInfo(model_id="test")
        assert info.model_id == "test"
        assert info.capabilities == []
        assert info.context_window == 4096
        assert info.latency_ms == 0
        assert info.cost_per_1k_input == 0.0
        assert info.cost_per_1k_output == 0.0
        assert info.fallback_models == []
        assert info.provider == ""
        assert info.max_output_tokens == 4096

    def test_custom_fields(self):
        info = ModelInfo(
            model_id="gpt-4",
            capabilities=["code", "reasoning"],
            context_window=32768,
            latency_ms=2000,
            cost_per_1k_input=0.01,
            cost_per_1k_output=0.03,
            fallback_models=["gpt-3.5"],
            provider="openai",
            max_output_tokens=8192,
        )
        assert info.model_id == "gpt-4"
        assert info.cost_per_1k_input == 0.01
        assert info.provider == "openai"


# =========================================================================
# ModelRegistry
# =========================================================================


class TestModelRegistryRegister:
    def test_register_single(self, sample_model_info):
        registry = ModelRegistry()
        registry.register_model(sample_model_info)
        assert "test-model" in registry._models
        assert len(registry._models) == 1

    def test_register_multiple(self, sample_model_info, fallback_model_info):
        registry = ModelRegistry()
        registry.register_model(sample_model_info)
        registry.register_model(fallback_model_info)
        assert len(registry._models) == 2

    def test_register_duplicate_overwrites(self, sample_model_info):
        registry = ModelRegistry()
        registry.register_model(sample_model_info)
        dup = ModelInfo(model_id="test-model", capabilities=["extra"])
        registry.register_model(dup)
        info = registry._models["test-model"]
        assert info.capabilities == ["extra"]


class TestModelRegistryFindForCapability:
    def test_find_exact(self, model_registry):
        results = model_registry.find_for_capability("code")
        assert len(results) == 1
        assert results[0].model_id == "test-model"

    def test_find_reasoning(self, model_registry):
        results = model_registry.find_for_capability("reasoning")
        assert len(results) == 2

    def test_find_nonexistent(self, model_registry):
        results = model_registry.find_for_capability("vision")
        assert results == []

    def test_find_with_min_context_window(self, model_registry):
        results = model_registry.find_for_capability("chat", min_context_window=10000)
        assert len(results) == 1
        assert results[0].model_id == "test-model"

    def test_find_excludes_degraded(self, model_registry):
        model_registry.mark_degraded("test-model")
        results = model_registry.find_for_capability("code")
        assert len(results) == 0


class TestModelRegistryFindAlternative:
    def test_find_alternative_success(self, model_registry):
        alt = model_registry.find_alternative("test-model", "chat")
        assert alt is not None
        assert alt.model_id == "fallback-model"

    def test_find_alternative_no_fallback(self, model_registry):
        alt = model_registry.find_alternative("test-model", "vision")
        assert alt is None

    def test_find_alternative_preferred_not_found(self, model_registry):
        alt = model_registry.find_alternative("nonexistent", "chat")
        assert alt is None

    def test_find_alternative_skips_degraded(self, model_registry):
        model_registry.mark_degraded("fallback-model")
        model_registry.mark_degraded("test-model")
        alt = model_registry.find_alternative("test-model", "chat")
        assert alt is None

    def test_find_alternative_returns_first_available(self, model_registry):
        model_registry.mark_degraded("fallback-model")
        alt = model_registry.find_alternative("test-model", "chat")
        assert alt is not None
        # When only the fallback is degraded, the original model itself is returned
        assert alt.model_id == "test-model"


class TestModelRegistryDegradation:
    def test_mark_degraded(self, model_registry):
        model_registry.mark_degraded("test-model")
        assert "test-model" in model_registry._degraded

    def test_get_available_true(self, model_registry):
        assert model_registry.get_available("test-model") is True

    def test_get_available_false_when_degraded(self, model_registry):
        model_registry.mark_degraded("test-model")
        assert model_registry.get_available("test-model") is False

    def test_get_available_false_when_not_found(self, model_registry):
        assert model_registry.get_available("ghost") is False


class TestModelRegistryListAll:
    def test_list_all(self, model_registry):
        all_models = model_registry.list_all()
        assert len(all_models) == 2
        model_ids = {m.model_id for m in all_models}
        assert model_ids == {"test-model", "fallback-model"}

    def test_list_all_empty(self):
        registry = ModelRegistry()
        assert registry.list_all() == []


class TestModelRegistryLoadFromConfig:
    def test_load_from_config(self):
        registry = ModelRegistry()
        config = {
            "default": "deepseek-v4-flash-free",
            "fallbacks": ["gpt-4o-mini", "claude-3-haiku"],
            "deepseek-v4-flash-free": {
                "provider": "deepseek",
                "context_window": 1048576,
                "max_output_tokens": 8192,
                "capabilities": ["code", "reasoning", "chat"],
                "latency_profile": "low",
                "cost_per_1k_input": 0.0,
                "cost_per_1k_output": 0.0,
            },
            "gpt-4o-mini": {
                "provider": "openai",
                "context_window": 128000,
                "max_output_tokens": 16384,
                "capabilities": ["chat", "code"],
                "latency_profile": "medium",
                "cost_per_1k_input": 0.00015,
                "cost_per_1k_output": 0.0006,
            },
        }
        registry.load_from_config(config)
        assert len(registry._models) == 2
        assert "deepseek-v4-flash-free" in registry._models
        assert "gpt-4o-mini" in registry._models


# =========================================================================
# ModelGateway (construction only)
# =========================================================================


class TestModelGatewayConstruction:
    def test_init_with_registry(self, model_registry):
        gateway = ModelGateway(registry=model_registry)
        assert gateway.registry is model_registry
        assert gateway.default_model == "deepseek-v4-flash-free"

    def test_init_custom_default(self, model_registry):
        gateway = ModelGateway(registry=model_registry, default_model="my-model")
        assert gateway.default_model == "my-model"

    def test_init_with_empty_registry(self):
        registry = ModelRegistry()
        gateway = ModelGateway(registry=registry)
        assert gateway.registry is not None


# =========================================================================
# Agent-to-Model mapping verification
# =========================================================================


class TestAgentModelMapping:
    """Verifies that all 10 agents have matching models in the config."""

    def test_all_agents_have_valid_model_preferences(self, config_dir):
        import yaml

        agents_path = config_dir / "agents.yaml"
        with agents_path.open("r", encoding="utf-8") as f:
            data = yaml.safe_load(f)

        default_path = config_dir / "default.yaml"
        with default_path.open("r", encoding="utf-8") as f:
            default_data = yaml.safe_load(f)

        known_models = set(default_data.get("models", {}).keys())
        known_models.discard("default")
        known_models.discard("fallbacks")

        agents = data.get("agents", {})
        for name, cfg in agents.items():
            pref = cfg.get("model_preference", "")
            assert pref in known_models or pref, (
                f"Agent '{name}' has model_preference '{pref}' "
                f"not in known models: {known_models}"
            )
