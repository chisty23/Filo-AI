from collections.abc import Sequence
import json
from typing import Any

import httpx
from pydantic import SecretStr

from app.ai.provider import ProviderCompletion, ProviderFailure, ProviderMessage, ProviderToolCall

OPENROUTER_CHAT_URL = "https://openrouter.ai/api/v1/chat/completions"


class OpenRouterChatProvider:
    """OpenAI-compatible chat adapter for OpenRouter's free model router."""

    def __init__(
        self,
        *,
        model: str,
        api_key: SecretStr | None,
        timeout_seconds: float,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.model = model
        self.api_key = api_key
        self.timeout_seconds = timeout_seconds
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
            "max_tokens": max_output_tokens,
            "stream": False,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"

        try:
            async with httpx.AsyncClient(
                timeout=self.timeout_seconds,
                transport=self.transport,
            ) as client:
                response = await client.post(OPENROUTER_CHAT_URL, headers=headers, json=payload)
        except httpx.TimeoutException:
            raise ProviderFailure("timeout") from None
        except httpx.HTTPError:
            raise ProviderFailure("unavailable") from None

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
            assistant_message = result["choices"][0]["message"]
            content = assistant_message.get("content")
            raw_tool_calls = assistant_message.get("tool_calls") or []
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
            raise ProviderFailure("invalid_response") from None
        if content is not None and not isinstance(content, str):
            raise ProviderFailure("invalid_response")
        normalized_content = content.strip() if isinstance(content, str) and content.strip() else None
        if normalized_content is None and not tool_calls:
            raise ProviderFailure("invalid_response")
        return ProviderCompletion(content=normalized_content, tool_calls=tool_calls)
