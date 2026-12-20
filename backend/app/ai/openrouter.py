from collections.abc import Sequence
import json
import logging
from typing import Any

import httpx
from pydantic import SecretStr

from app.ai.provider import ProviderCompletion, ProviderFailure, ProviderMessage, ProviderToolCall, provider_request_stage

OPENROUTER_CHAT_URL = "https://openrouter.ai/api/v1/chat/completions"
GROQ_CHAT_URL = "https://api.groq.com/openai/v1/chat/completions"
logger = logging.getLogger(__name__)


class OpenAICompatibleChatProvider:
    """Small OpenAI-compatible chat adapter shared by hosted providers."""

    def __init__(
        self,
        *,
        model: str,
        api_key: SecretStr | None,
        timeout_seconds: float,
        api_url: str,
        provider_name: str,
        max_output_field: str = "max_tokens",
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.model = model
        self.api_key = api_key
        self.timeout_seconds = timeout_seconds
        self.api_url = api_url
        self.provider_name = provider_name
        self.max_output_field = max_output_field
        self.transport = transport

    async def complete(
        self,
        messages: Sequence[ProviderMessage],
        *,
        max_output_tokens: int,
        tools: list[dict[str, Any]] | None = None,
    ) -> ProviderCompletion:
        if self.api_key is None or not self.api_key.get_secret_value().strip():
            raise ProviderFailure("not_configured")

        headers = {
            "Authorization": f"Bearer {self.api_key.get_secret_value()}",
            "Content-Type": "application/json",
            "X-Title": "Filo",
        }
        message_payloads = []
        for message in messages:
            item: dict[str, Any] = {"role": message.role, "content": message.content}
            if getattr(message, "tool_calls", None):
                item["tool_calls"] = message.tool_calls
            if getattr(message, "tool_call_id", None):
                item["tool_call_id"] = message.tool_call_id
            if getattr(message, "name", None):
                item["name"] = message.name
            message_payloads.append(item)
        payload = {
            "model": self.model,
            "messages": message_payloads,
            "stream": False,
        }
        payload[self.max_output_field] = max_output_tokens
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"

        try:
            async with httpx.AsyncClient(
                timeout=self.timeout_seconds,
                transport=self.transport,
            ) as client:
                response = await client.post(self.api_url, headers=headers, json=payload)
        except httpx.TimeoutException:
            logger.warning(
                "AI provider request failed provider=%s stage=%s status=none failure=timeout",
                self.provider_name,
                provider_request_stage.get(),
            )
            raise ProviderFailure("timeout") from None
        except httpx.HTTPError:
            logger.warning(
                "AI provider request failed provider=%s stage=%s status=none failure=connection_error",
                self.provider_name,
                provider_request_stage.get(),
            )
            raise ProviderFailure("unavailable") from None

        logger.info(
            "AI provider response provider=%s stage=%s status=%s content_type=%s",
            self.provider_name,
            provider_request_stage.get(),
            response.status_code,
            response.headers.get("content-type", "unknown"),
        )

        if not response.is_success:
            logger.warning(
                "AI provider HTTP failure provider=%s stage=%s status=%s finish_reason=unavailable content_type=%s response_shape=provider_error_body_not_logged",
                self.provider_name,
                provider_request_stage.get(),
                response.status_code,
                response.headers.get("content-type", "unknown"),
            )

        if response.status_code in {401, 403}:
            raise ProviderFailure("auth_failed")
        if response.status_code == 404:
            raise ProviderFailure("model_unavailable")
        if response.status_code == 429:
            raise ProviderFailure("rate_limited")
        if response.status_code == 402:
            raise ProviderFailure("free_access_unavailable")
        if response.status_code in {408, 504, 524}:
            raise ProviderFailure("timeout")
        if response.status_code >= 500:
            raise ProviderFailure("unavailable")
        if not response.is_success:
            raise ProviderFailure("request_rejected")

        try:
            result: Any = response.json()
        except (ValueError, json.JSONDecodeError):
            logger.warning(
                "AI provider response unreadable provider=%s stage=%s status=%s finish_reason=unknown content_type=%s response_shape=invalid_json",
                self.provider_name,
                provider_request_stage.get(),
                response.status_code,
                response.headers.get("content-type", "unknown"),
            )
            raise ProviderFailure("invalid_response") from None

        finish_reason: Any = None
        try:
            choice = result["choices"][0]
            assistant_message = choice["message"]
            finish_reason = choice.get("finish_reason")
            content = assistant_message.get("content")
            raw_tool_calls = assistant_message.get("tool_calls") or []
            logger.info(
                "AI provider response structure provider=%s stage=%s status=%s finish_reason=%s content_type=%s response_shape=%s content_shape=%s tool_calls_type=%s tool_call_count=%s",
                self.provider_name,
                provider_request_stage.get(),
                response.status_code,
                finish_reason if isinstance(finish_reason, str) else "unknown",
                response.headers.get("content-type", "unknown"),
                _describe_response_shape(result),
                _describe_content_shape(content),
                type(assistant_message.get("tool_calls")).__name__,
                len(raw_tool_calls) if isinstance(raw_tool_calls, list) else "invalid",
            )
            tool_calls = []
            for raw_call in raw_tool_calls:
                function = raw_call["function"]
                arguments = function["arguments"]
                if isinstance(arguments, dict):
                    arguments = json.dumps(arguments)
                if not isinstance(arguments, str):
                    raise ValueError("Invalid tool call arguments")
                tool_calls.append(
                    ProviderToolCall(
                        id=raw_call["id"],
                        name=function["name"],
                        arguments=arguments,
                    )
                )
        except (ValueError, KeyError, IndexError, TypeError):
            logger.warning(
                "AI provider response invalid provider=%s stage=%s status=%s finish_reason=%s content_type=%s response_shape=%s",
                self.provider_name,
                provider_request_stage.get(),
                response.status_code,
                finish_reason if isinstance(finish_reason, str) else "unknown",
                response.headers.get("content-type", "unknown"),
                _describe_response_shape(result),
            )
            raise ProviderFailure("invalid_response") from None
        try:
            normalized_content = _normalize_assistant_content(content)
        except ProviderFailure:
            logger.warning(
                "AI provider content format unsupported provider=%s stage=%s status=%s finish_reason=%s content_type=%s content_shape=%s",
                self.provider_name,
                provider_request_stage.get(),
                response.status_code,
                finish_reason if isinstance(finish_reason, str) else "unknown",
                response.headers.get("content-type", "unknown"),
                _describe_content_shape(content),
            )
            raise
        if normalized_content is None and not tool_calls and finish_reason != "length":
            logger.warning(
                "AI provider response empty provider=%s stage=%s status=%s finish_reason=%s content_type=%s content_shape=%s tool_call_count=0",
                self.provider_name,
                provider_request_stage.get(),
                response.status_code,
                finish_reason if isinstance(finish_reason, str) else "unknown",
                response.headers.get("content-type", "unknown"),
                _describe_content_shape(content),
            )
            raise ProviderFailure("invalid_response")
        if normalized_content is None and not tool_calls and finish_reason == "length":
            logger.warning(
                "AI provider completion truncated before text provider=%s stage=%s status=%s finish_reason=length content_type=%s content_shape=%s",
                self.provider_name,
                provider_request_stage.get(),
                response.status_code,
                response.headers.get("content-type", "unknown"),
                _describe_content_shape(content),
            )
        return ProviderCompletion(
            content=normalized_content,
            tool_calls=tool_calls,
            provider=self.provider_name,
            model=self.model,
            finish_reason=finish_reason if isinstance(finish_reason, str) else None,
        )


def _describe_content_shape(content: Any) -> str:
    if isinstance(content, str):
        return f"string(chars={len(content)})"
    if content is None:
        return "null"
    if isinstance(content, list):
        block_types = [
            str(block.get("type", "missing"))[:40] if isinstance(block, dict) else type(block).__name__
            for block in content[:8]
        ]
        return f"list(count={len(content)},block_types={block_types})"
    return type(content).__name__


def _describe_response_shape(result: Any) -> str:
    if not isinstance(result, dict):
        return type(result).__name__
    choices = result.get("choices")
    if not isinstance(choices, list) or not choices:
        return f"object(keys={sorted(str(key) for key in result)[:20]},choices={type(choices).__name__})"
    choice = choices[0]
    if not isinstance(choice, dict):
        return f"object(choice_type={type(choice).__name__})"
    message = choice.get("message")
    message_keys = sorted(str(key) for key in message)[:20] if isinstance(message, dict) else type(message).__name__
    return f"object(choice_keys={sorted(str(key) for key in choice)[:20]},message={message_keys})"


def _normalize_assistant_content(content: Any) -> str | None:
    """Normalize string and OpenAI-style content-part responses to plain text.

    Chat providers may return assistant content as an array of typed parts.
    Filo only displays text, so non-text parts are deliberately ignored.
    Keeping their order and joining text parts with newlines preserves readable
    multi-block responses without serializing image payloads into chat text.
    """
    if isinstance(content, str):
        return content.strip() or None
    if content is None:
        return None
    if not isinstance(content, list):
        raise ProviderFailure("invalid_response")

    text_parts = [
        part["text"].strip()
        for part in content
        if isinstance(part, dict)
        and part.get("type") in {"text", "output_text"}
        and isinstance(part.get("text"), str)
        and part["text"].strip()
    ]
    return "\n".join(text_parts) or None


class OpenRouterChatProvider(OpenAICompatibleChatProvider):
    """OpenAI-compatible adapter for OpenRouter's free model router."""

    def __init__(
        self,
        *,
        model: str,
        api_key: SecretStr | None,
        timeout_seconds: float,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        super().__init__(
            model=model,
            api_key=api_key,
            timeout_seconds=timeout_seconds,
            api_url=OPENROUTER_CHAT_URL,
            provider_name="openrouter",
            transport=transport,
        )


class GroqChatProvider(OpenAICompatibleChatProvider):
    """OpenAI-compatible adapter for Groq chat completions."""

    def __init__(
        self,
        *,
        model: str,
        api_key: SecretStr | None,
        timeout_seconds: float,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        super().__init__(
            model=model,
            api_key=api_key,
            timeout_seconds=timeout_seconds,
            api_url=GROQ_CHAT_URL,
            provider_name="groq",
            max_output_field="max_completion_tokens",
            transport=transport,
        )
