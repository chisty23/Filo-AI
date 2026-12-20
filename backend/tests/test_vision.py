import asyncio
import json
from collections.abc import Sequence

import httpx
import pytest
from pydantic import SecretStr, ValidationError

from app.ai.factory import create_provider
from app.ai.fallback import OpenRouterWithGroqFallback
from app.ai.openrouter import GROQ_CHAT_URL, OPENROUTER_CHAT_URL, GroqChatProvider, OpenRouterChatProvider
from app.ai.provider import ProviderChatMessage, ProviderCompletion, ProviderFailure
from app.config import Settings


IMAGE_PARTS = [
    {"type": "text", "text": "Describe this image."},
    {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,AAECAw=="}},
]


class RecordingProvider:
    def __init__(self, result: ProviderCompletion | ProviderFailure) -> None:
        self.result = result
        self.calls: list[Sequence[ProviderChatMessage]] = []
        self.model = "recording-model"

    async def complete(self, messages, *, max_output_tokens, tools=None) -> ProviderCompletion:
        del max_output_tokens, tools
        self.calls.append(list(messages))
        if isinstance(self.result, ProviderFailure):
            raise self.result
        return self.result


def _run(provider, messages):
    return asyncio.run(provider.complete(messages, max_output_tokens=128))


@pytest.mark.parametrize(
    ("provider_type", "url", "model", "token_field"),
    [
        (OpenRouterChatProvider, OPENROUTER_CHAT_URL, "google/gemma-4-26b-a4b-it:free", "max_tokens"),
        (GroqChatProvider, GROQ_CHAT_URL, "qwen/qwen3.8-27b", "max_completion_tokens"),
    ],
)
def test_vision_adapters_send_image_content_with_vision_model(provider_type, url, model, token_field) -> None:
    observed: dict[str, object] = {}

    async def handler(request: httpx.Request) -> httpx.Response:
        observed["url"] = str(request.url)
        observed["payload"] = json.loads(await request.aread())
        return httpx.Response(200, json={"choices": [{"message": {"content": "A screenshot."}, "finish_reason": "stop"}]})

    provider = provider_type(
        model=model, api_key=SecretStr("test-vision-key"), timeout_seconds=2,
        transport=httpx.MockTransport(handler),
    )
    result = _run(provider, [ProviderChatMessage(role="user", content=IMAGE_PARTS)])

    payload = observed["payload"]
    assert observed["url"] == url
    assert payload["model"] == model
    assert payload[token_field] == 128
    assert payload["messages"][0]["content"] == IMAGE_PARTS
    assert result.content == "A screenshot."


def test_image_request_falls_back_to_groq_and_preserves_original_image_data() -> None:
    text_primary = RecordingProvider(ProviderCompletion("text", [], provider="openrouter", model="openrouter/free"))
    text_fallback = RecordingProvider(ProviderCompletion("text fallback", [], provider="groq", model="text-model"))
    vision_primary = RecordingProvider(ProviderFailure("unavailable"))
    vision_fallback = RecordingProvider(ProviderCompletion("Described image.", [], provider="groq", model="qwen/qwen3.8-27b"))
    provider = OpenRouterWithGroqFallback(
        text_primary, text_fallback, fallback_configured=True,
        vision_primary=vision_primary, vision_fallback=vision_fallback, vision_fallback_configured=True,
    )
    messages = [ProviderChatMessage(role="user", content=IMAGE_PARTS)]

    result = _run(provider, messages)

    assert result.provider == "groq"
    assert result.model == "qwen/qwen3.8-27b"
    assert vision_primary.calls == [messages]
    assert vision_fallback.calls == [messages]
    assert text_primary.calls == text_fallback.calls == []
    assert vision_fallback.calls[0][0].content == IMAGE_PARTS


def test_image_request_reports_both_vision_providers_failing() -> None:
    provider = OpenRouterWithGroqFallback(
        RecordingProvider(ProviderCompletion("text", [])),
        RecordingProvider(ProviderCompletion("text fallback", [])),
        fallback_configured=True,
        vision_primary=RecordingProvider(ProviderFailure("unavailable")),
        vision_fallback=RecordingProvider(ProviderFailure("rate_limited")),
        vision_fallback_configured=True,
    )
    with pytest.raises(ProviderFailure, match="providers_failed"):
        _run(provider, [ProviderChatMessage(role="user", content=IMAGE_PARTS)])


def test_missing_vision_key_uses_available_vision_fallback_and_both_missing_is_safe() -> None:
    missing_openrouter = OpenRouterChatProvider(
        model="google/gemma-4-26b-a4b-it:free", api_key=None, timeout_seconds=2,
    )
    groq = RecordingProvider(ProviderCompletion("Groq image answer.", [], provider="groq", model="qwen/qwen3.8-27b"))
    provider = OpenRouterWithGroqFallback(
        RecordingProvider(ProviderCompletion("text", [])), RecordingProvider(ProviderCompletion("text", [])),
        fallback_configured=True, vision_primary=missing_openrouter, vision_fallback=groq,
        vision_fallback_configured=True,
    )
    result = _run(provider, [ProviderChatMessage(role="user", content=IMAGE_PARTS)])
    assert result.provider == "groq"

    no_keys = OpenRouterWithGroqFallback(
        RecordingProvider(ProviderCompletion("text", [])), RecordingProvider(ProviderCompletion("text", [])),
        fallback_configured=True,
        vision_primary=OpenRouterChatProvider(model="google/gemma-4-26b-a4b-it:free", api_key=None, timeout_seconds=2),
        vision_fallback=GroqChatProvider(model="qwen/qwen3.8-27b", api_key=None, timeout_seconds=2),
        vision_fallback_configured=False,
    )
    with pytest.raises(ProviderFailure, match="not_configured"):
        _run(no_keys, [ProviderChatMessage(role="user", content=IMAGE_PARTS)])


def test_unsupported_vision_models_are_rejected() -> None:
    with pytest.raises(ValidationError, match="vision-capable"):
        Settings(_env_file=None, ai_vision_model="openrouter/free")
    with pytest.raises(ValidationError, match="Groq vision model"):
        Settings(_env_file=None, groq_vision_model="llama-3.3-70b-versatile")


def test_text_only_requests_keep_existing_text_models() -> None:
    settings = Settings(
        _env_file=None,
        openrouter_api_key=SecretStr("primary"),
        groq_api_key=SecretStr("fallback"),
        ai_model="openrouter/free",
        ai_vision_model="google/gemma-4-26b-a4b-it:free",
        groq_model="qwen/qwen3.8-27b",
        groq_vision_model="qwen/qwen3.8-27b",
    )
    provider = create_provider(settings)
    assert provider.primary.model == "openrouter/free"
    assert provider.fallback.model == "qwen/qwen3.8-27b"
    assert provider.vision_primary.model == "google/gemma-4-26b-a4b-it:free"
    assert provider.vision_fallback.model == "qwen/qwen3.8-27b"

    text_provider = OpenRouterWithGroqFallback(
        RecordingProvider(ProviderCompletion("text", [], provider="openrouter", model="openrouter/free")),
        RecordingProvider(ProviderCompletion("text fallback", [], provider="groq")),
        fallback_configured=True,
        vision_primary=RecordingProvider(ProviderFailure("unavailable")),
        vision_fallback=RecordingProvider(ProviderCompletion("vision", [], provider="groq")),
        vision_fallback_configured=True,
    )
    result = _run(text_provider, [ProviderChatMessage(role="user", content="Normal text chat")])
    assert result.content == "text"
