"""LiteLLM-based model gateway with retry, fallback, and timeout."""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Optional

from .registry import ModelRegistry

logger = logging.getLogger(__name__)


class ModelGateway:
    """LiteLLM-based model gateway with retry, fallback, and timeout.

    Provides three completion paths:
    - ``complete()`` — standard text completion
    - ``complete_with_tools()`` — completion with function/tool calling
    - ``complete_structured()`` — completion with structured/typed output

    All methods use lazy litellm imports so the module loads even when
    litellm is not installed.
    """

    def __init__(
        self,
        registry: ModelRegistry,
        default_model: str = "deepseek-v4-flash-free",
    ) -> None:
        self.registry = registry
        self.default_model = default_model

    async def complete(
        self,
        model_id: str,
        messages: list[dict[str, Any]],
        temperature: float = 0.7,
        max_tokens: int = 4096,
        timeout: float = 60.0,
    ) -> str:
        """Call an LLM for text completion with retry and fallback.

        Returns the response content as a string.
        """
        response = await self._call_with_retry(
            model_id=model_id,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
            timeout=timeout,
        )
        return response.choices[0].message.content

    async def complete_with_tools(
        self,
        model_id: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        **kwargs: Any,
    ) -> tuple[Optional[str], Optional[list[dict[str, Any]]]]:
        """Call an LLM with function/tool calling support.

        Returns ``(content, tool_calls_list)`` where *tool_calls_list*
        entries conform to::

            {"id": str, "type": "function",
             "function": {"name": str, "arguments": str}}
        """
        response = await self._call_with_retry(
            model_id=model_id,
            messages=messages,
            tools=tools,
            **kwargs,
        )
        message = response.choices[0].message
        content: Optional[str] = message.content

        tool_calls: Optional[list[dict[str, Any]]] = None
        if hasattr(message, "tool_calls") and message.tool_calls:
            tool_calls = []
            for tc in message.tool_calls:
                tool_calls.append(
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {
                            "name": tc.function.name,
                            "arguments": tc.function.arguments,
                        },
                    }
                )

        return content, tool_calls

    async def complete_structured(
        self,
        model_id: str,
        messages: list[dict[str, Any]],
        response_model: type,
        **kwargs: Any,
    ):
        """Call an LLM with structured / typed output support.

        Attempts native JSON mode first, then falls back to
        plain completion + pydantic JSON parsing for models
        without native structured output support.
        """
        import litellm
        from litellm.exceptions import UnsupportedParamsError

        try:
            response = await self._call_with_retry(
                model_id=model_id,
                messages=messages,
                response_format={"type": "json_object"},
                **kwargs,
            )
            content = response.choices[0].message.content
            return response_model.model_validate_json(content)
        except (litellm.exceptions.BadRequestError, UnsupportedParamsError):
            text = await self.complete(model_id, messages, **kwargs)
            return response_model.model_validate_json(text)

    async def _call_with_retry(
        self,
        model_id: str,
        messages: list[dict[str, Any]],
        tools: Optional[list[dict[str, Any]]] = None,
        response_format: Optional[dict[str, Any]] = None,
        temperature: float = 0.7,
        max_tokens: int = 4096,
        timeout: float = 60.0,
    ) -> Any:
        """Core retry loop shared by all public completion methods.

        1. Checks registry availability & finds alternative if degraded.
        2. Builds an ordered model chain: [primary, *fallbacks].
        3. Tries each model with exponential backoff (1s, 2s, 4s).
        4. On total failure marks the primary model as degraded.
        """
        import litellm
        from litellm.exceptions import (
            APIError,
            BadRequestError,
            RateLimitError,
            TimeoutError,
        )

        if not self.registry.get_available(model_id):
            alt = self.registry.find_alternative(model_id, required_capability="chat")
            if alt is not None:
                logger.warning(
                    "Model %s unavailable, falling back to %s",
                    model_id,
                    alt.model_id,
                )
                model_id = alt.model_id
            else:
                logger.warning(
                    "Model %s unavailable and no fallback found, using default %s",
                    model_id,
                    self.default_model,
                )
                model_id = self.default_model

        models_to_try: list[str] = [model_id]
        info = self.registry._models.get(model_id)
        if info is not None and info.fallback_models:
            models_to_try.extend(info.fallback_models)

        models_to_try = models_to_try[:4]

        last_error: Optional[Exception] = None

        for attempt, current_model in enumerate(models_to_try):
            try:
                call_params: dict[str, Any] = {
                    "model": current_model,
                    "messages": messages,
                    "temperature": temperature,
                    "max_tokens": max_tokens,
                    "timeout": timeout,
                }
                if tools is not None:
                    call_params["tools"] = tools
                if response_format is not None:
                    call_params["response_format"] = response_format

                response = await litellm.acompletion(**call_params)

                if current_model in self.registry._degraded:
                    self.registry._degraded.discard(current_model)

                return response

            except (BadRequestError, RateLimitError, TimeoutError, APIError) as exc:
                logger.warning(
                    "Model %s failed (attempt %d/%d): %s: %s",
                    current_model,
                    attempt + 1,
                    len(models_to_try),
                    type(exc).__name__,
                    exc,
                )
                last_error = exc

                if attempt < len(models_to_try) - 1:
                    await asyncio.sleep(2 ** attempt)

        self.registry.mark_degraded(model_id)
        raise RuntimeError(
            f"All models failed after {len(models_to_try)} attempts. "
            f"Last error: {type(last_error).__name__}: {last_error}"
        ) from last_error
