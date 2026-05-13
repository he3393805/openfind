"""Model Registry — capability-aware model routing for OpenFind."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional


@dataclass
class ModelInfo:
    """Structured model metadata for capability-based routing.

    Fields:
        model_id (str, e.g. "deepseek-v4-flash-free"): Unique model identifier.
        capabilities (list[str]): Capability tags the model supports.
        context_window (int): Maximum token limit for context.
        latency_ms (int): Approximate response latency in milliseconds.
        cost_per_1k_input (float): Cost in USD per 1K input tokens.
        cost_per_1k_output (float): Cost in USD per 1K output tokens.
        fallback_models (list[str]): Ordered fallback chain of model IDs.
        provider (str): LLM provider name (e.g. "deepseek", "openai").
        max_output_tokens (int): Maximum tokens the model can generate.
    """

    model_id: str
    capabilities: list[str] = field(default_factory=list)
    context_window: int = 4096
    latency_ms: int = 0
    cost_per_1k_input: float = 0.0
    cost_per_1k_output: float = 0.0
    fallback_models: list[str] = field(default_factory=list)
    provider: str = ""
    max_output_tokens: int = 4096


class ModelRegistry:
    """Registry mapping models to capabilities.

    Features:
    - register_model(info): Add a model to the registry
    - find_for_capability(capability, min_context_window=0): Find all models
      supporting a capability, sorted by cost ascending
    - find_alternative(preferred, required_capability): Find fallback if
      preferred model is unavailable
    - mark_degraded(model_id): Mark a model as temporarily unavailable
    - get_available(model_id): Check if a model is available
    - list_all(): Return all registered models
    - load_from_config(config): Bulk-load models from a YAML config dict

    Implementation uses an in-memory dict keyed by model_id with a
    secondary capability!model_id index for fast lookup.
    """

    def __init__(self) -> None:
        self._models: dict[str, ModelInfo] = {}
        self._capability_index: dict[str, list[tuple[str, float]]] = {}
        self._degraded: set[str] = set()

    def register_model(self, info: ModelInfo) -> None:
        """Register a model with its metadata and capability tags."""
        self._models[info.model_id] = info
        cost = info.cost_per_1k_input + info.cost_per_1k_output
        for cap in info.capabilities:
            if cap not in self._capability_index:
                self._capability_index[cap] = []
            self._capability_index[cap].append((info.model_id, cost))

    def find_for_capability(
        self,
        capability: str,
        min_context_window: int = 0,
    ) -> list[ModelInfo]:
        """Find all models supporting *capability*, sorted by cost ascending.

        Only returns models whose context_window >= min_context_window and
        that are not currently marked as degraded.
        """
        index = self._capability_index.get(capability)
        if not index:
            return []

        result: list[ModelInfo] = []
        for model_id, _cost in index:
            info = self._models[model_id]
            if info.context_window >= min_context_window and model_id not in self._degraded:
                result.append(info)

        result.sort(key=lambda m: m.cost_per_1k_input + m.cost_per_1k_output)
        return result

    def find_alternative(
        self,
        preferred: str,
        required_capability: str,
    ) -> Optional[ModelInfo]:
        """Walk the preferred model's fallback chain and return the first
        available model that supports *required_capability*.

        Returns ``None`` when no suitable fallback is found.
        """
        info = self._models.get(preferred)
        if info is None:
            return None

        for fallback_id in info.fallback_models:
            if fallback_id not in self._models:
                continue
            if fallback_id in self._degraded:
                continue
            fb = self._models[fallback_id]
            if required_capability in fb.capabilities:
                return fb

        matches = self.find_for_capability(required_capability)
        if matches:
            return matches[0]

        return None

    def mark_degraded(self, model_id: str) -> None:
        """Mark a model as temporarily unavailable.

        Degraded models are excluded from query results
        until explicitly restored.
        """
        self._degraded.add(model_id)

    def get_available(self, model_id: str) -> bool:
        """Return ``True`` if *model_id* is registered and not degraded."""
        return model_id in self._models and model_id not in self._degraded

    def list_all(self) -> list[ModelInfo]:
        """Return all registered models."""
        return list(self._models.values())

    def load_from_config(self, config: dict) -> None:
        """Bulk-register models from a YAML config dict.

        Expected structure (matching ``default.yaml``)::

            models:
              default: deepseek-v4-flash-free
              deepseek-v4-flash-free:
                provider: deepseek
                context_window: 1048576
                max_output_tokens: 8192
                capabilities: [code, reasoning, chat]
                latency_profile: low
                cost_per_1k_input: 0.0
                cost_per_1k_output: 0.0
              fallbacks:
                - gpt-4o-mini
                - claude-3-haiku

        The ``default`` and ``fallbacks`` keys are metadata
        and are skipped during model registration.
        """
        latency_map: dict[str, int] = {
            "very_low": 100,
            "low": 500,
            "medium": 2000,
            "high": 5000,
            "very_high": 10000,
        }

        global_fallbacks: list[str] = config.get("fallbacks", [])

        for key, value in config.items():
            if key in ("default", "fallbacks"):
                continue
            if not isinstance(value, dict):
                continue

            raw_latency = value.get("latency_profile") or value.get("latency", "medium")
            latency_ms: int = latency_map.get(
                str(raw_latency).lower(), 2000
            )

            info = ModelInfo(
                model_id=key,
                provider=value.get("provider", ""),
                context_window=int(value.get("context_window", 4096)),
                max_output_tokens=int(value.get("max_output_tokens", 4096)),
                capabilities=list(value.get("capabilities", [])),
                latency_ms=latency_ms,
                cost_per_1k_input=float(value.get("cost_per_1k_input", 0.0)),
                cost_per_1k_output=float(value.get("cost_per_1k_output", 0.0)),
                fallback_models=list(
                    value.get("fallbacks", global_fallbacks)
                ),
            )
            self.register_model(info)
