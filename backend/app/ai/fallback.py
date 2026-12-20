from collections.abc import Sequence
from dataclasses import replace
import logging
from typing import Any

from app.ai.provider import ChatProvider, ProviderCompletion, ProviderFailure, ProviderMessage, provider_request_stage

logger = logging.getLogger(__name__)

RETRYABLE_PRIMARY_FAILURES = {
    "rate_limited",
    "timeout",
    "unavailable",
    "model_unavailable",
    "free_access_unavailable",
    "invalid_response",
}


class OpenRouterWithGroqFallback:
    """Uses OpenRouter first and Groq for transient primary-provider failures."""

    def __init__(
        self,
        primary: ChatProvider,
        fallback: ChatProvider,
        *,
        fallback_configured: bool,
        vision_primary: ChatProvider | None = None,
        vision_fallback: ChatProvider | None = None,
        vision_fallback_configured: bool | None = None,
    ) -> None:
        self.primary = primary
        self.fallback = fallback
        self.fallback_configured = fallback_configured
        self.vision_primary = vision_primary
        self.vision_fallback = vision_fallback
        self.vision_fallback_configured = (
            fallback_configured if vision_fallback_configured is None else vision_fallback_configured
        )

    async def complete(
        self,
        messages: Sequence[ProviderMessage],
        *,
        max_output_tokens: int,
        tools: list[dict[str, Any]] | None = None,
    ) -> ProviderCompletion:
        image_request = _contains_image(messages)
        primary = self.vision_primary if image_request and self.vision_primary else self.primary
        fallback = self.vision_fallback if image_request and self.vision_fallback else self.fallback
        fallback_configured = self.vision_fallback_configured if image_request else self.fallback_configured
        try:
            result = await primary.complete(
                messages,
                max_output_tokens=max_output_tokens,
                tools=tools,
            )
        except ProviderFailure as primary_failure:
            should_try_fallback = (
                primary_failure.code in RETRYABLE_PRIMARY_FAILURES
                or primary_failure.code == "not_configured"
            )
            if not should_try_fallback:
                raise
            if not fallback_configured:
                if primary_failure.code == "not_configured":
                    raise ProviderFailure("not_configured") from None
                raise
            logger.warning(
                "AI provider fallback primary=openrouter fallback=groq stage=%s primary_failure=%s",
                _current_stage(),
                primary_failure.code,
            )
            try:
                result = await fallback.complete(
                    messages,
                    max_output_tokens=max_output_tokens,
                    tools=tools,
                )
            except ProviderFailure as fallback_failure:
                logger.warning(
                    "AI provider fallback failed primary=openrouter fallback=groq stage=%s fallback_failure=%s",
                    _current_stage(),
                    fallback_failure.code,
                )
                raise ProviderFailure("providers_failed") from None
            return replace(
                result,
                provider=result.provider or "groq",
                model=result.model or getattr(fallback, "model", None),
            )

        if result.finish_reason == "length" and fallback_configured:
            logger.warning(
                "AI provider fallback primary=openrouter fallback=groq stage=%s primary_failure=output_limit",
                _current_stage(),
            )
            try:
                fallback_result = await fallback.complete(
                    messages,
                    max_output_tokens=max_output_tokens,
                    tools=tools,
                )
            except ProviderFailure as fallback_failure:
                logger.warning(
                    "AI provider output-limit fallback failed primary=openrouter fallback=groq stage=%s fallback_failure=%s",
                    _current_stage(),
                    fallback_failure.code,
                )
            else:
                if fallback_result.content and fallback_result.finish_reason != "length":
                    return replace(
                        fallback_result,
                        provider=fallback_result.provider or "groq",
                        model=fallback_result.model or getattr(fallback, "model", None),
                    )
                if len(fallback_result.content or "") > len(result.content or ""):
                    result = replace(
                        fallback_result,
                        provider=fallback_result.provider or "groq",
                        model=fallback_result.model or getattr(fallback, "model", None),
                    )

        return replace(
            result,
            provider=result.provider or "openrouter",
            model=result.model or getattr(primary, "model", None),
        )


def _current_stage() -> str:
    return provider_request_stage.get()


def _contains_image(messages: Sequence[ProviderMessage]) -> bool:
    for message in messages:
        content = getattr(message, "content", None)
        if isinstance(content, list) and any(
            isinstance(part, dict) and part.get("type") == "image_url"
            for part in content
        ):
            return True
    return False
