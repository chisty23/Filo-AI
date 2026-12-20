import asyncio
from collections.abc import Sequence

import httpx
import pytest
from pydantic import SecretStr
from fastapi.testclient import TestClient

from app.ai.fallback import OpenRouterWithGroqFallback
from app.ai.openrouter import GROQ_CHAT_URL, GroqChatProvider, OpenRouterChatProvider
from app.ai.provider import ProviderChatMessage, ProviderCompletion, ProviderFailure
from app.config import Settings
from app.main import create_app


class StubProvider:
    def __init__(self, result: ProviderCompletion | ProviderFailure) -> None:
        self.result = result
        self.calls = 0
        self.received_tools: list[dict[str, object]] | None = None

    async def complete(
        self,
        messages: Sequence[ProviderChatMessage],
        *,
        max_output_tokens: int,
        tools: list[dict[str, object]] | None = None,
    ) -> ProviderCompletion:
        self.calls += 1
        self.received_tools = tools
        if isinstance(self.result, ProviderFailure):
            raise self.result
        return self.result


def _completion(text: str, provider: str | None = None, model: str | None = None) -> ProviderCompletion:
    return ProviderCompletion(content=text, tool_calls=[], provider=provider, model=model)


def _run(primary_failure: str, fallback_failure: str | None = None, *, fallback_configured: bool = True):
    primary = StubProvider(ProviderFailure(primary_failure))
    fallback = StubProvider(
        ProviderFailure(fallback_failure) if fallback_failure else _completion("Groq fallback reply", "groq", "qwen/qwen3.8-27b")
    )
    provider = OpenRouterWithGroqFallback(primary, fallback, fallback_configured=fallback_configured)
    messages = [ProviderChatMessage(role="user", content="Hello")]
    return asyncio.run(provider.complete(messages, max_output_tokens=80)), primary, fallback


def test_primary_success_does_not_call_groq() -> None:
    primary = StubProvider(_completion("OpenRouter reply", "openrouter", "openrouter/free"))
    fallback = StubProvider(_completion("Should not run", "groq"))
    provider = OpenRouterWithGroqFallback(primary, fallback, fallback_configured=True)

    response = asyncio.run(provider.complete([ProviderChatMessage(role="user", content="Hello")], max_output_tokens=80))

    assert response.content == "OpenRouter reply"
    assert response.provider == "openrouter"
    assert primary.calls == 1
    assert fallback.calls == 0


def test_primary_output_limit_retries_same_request_with_groq() -> None:
    primary = StubProvider(ProviderCompletion(
        content="Partial OpenRouter text.", tool_calls=[], provider="openrouter", model="openrouter/free", finish_reason="length",
    ))
    fallback = StubProvider(_completion("Complete Groq text.", "groq", "test-groq-model"))
    provider = OpenRouterWithGroqFallback(primary, fallback, fallback_configured=True)

    response = asyncio.run(provider.complete(
        [ProviderChatMessage(role="user", content="Summarize this section")], max_output_tokens=512,
    ))

    assert response.content == "Complete Groq text."
    assert response.finish_reason is None
    assert response.provider == "groq"
    assert primary.calls == fallback.calls == 1


@pytest.mark.parametrize("failure", ["rate_limited", "timeout", "unavailable", "model_unavailable", "free_access_unavailable"])
def test_transient_primary_failure_uses_groq(failure: str) -> None:
    response, primary, fallback = _run(failure)
    assert response.content == "Groq fallback reply"
    assert response.provider == "groq"
    assert primary.calls == 1 and fallback.calls == 1


def test_missing_openrouter_key_uses_configured_groq_fallback() -> None:
    response, primary, fallback = _run("not_configured")
    assert response.provider == "groq"
    assert primary.calls == fallback.calls == 1


def test_missing_both_keys_returns_not_configured_without_calling_groq() -> None:
    primary = StubProvider(ProviderFailure("not_configured"))
    fallback = StubProvider(_completion("Should not run", "groq"))
    provider = OpenRouterWithGroqFallback(primary, fallback, fallback_configured=False)
    with pytest.raises(ProviderFailure, match="not_configured"):
        asyncio.run(provider.complete([ProviderChatMessage(role="user", content="Hello")], max_output_tokens=80))
    assert fallback.calls == 0


def test_both_providers_failing_returns_a_safe_combined_failure() -> None:
    primary = StubProvider(ProviderFailure("timeout"))
    fallback = StubProvider(ProviderFailure("rate_limited"))
    provider = OpenRouterWithGroqFallback(primary, fallback, fallback_configured=True)
    with pytest.raises(ProviderFailure, match="providers_failed"):
        asyncio.run(provider.complete([ProviderChatMessage(role="user", content="Hello")], max_output_tokens=80))
    assert primary.calls == 1 and fallback.calls == 1


def test_non_transient_primary_failure_does_not_call_groq() -> None:
    primary = StubProvider(ProviderFailure("auth_failed"))
    fallback = StubProvider(_completion("Should not run", "groq"))
    provider = OpenRouterWithGroqFallback(primary, fallback, fallback_configured=True)
    with pytest.raises(ProviderFailure, match="auth_failed"):
        asyncio.run(provider.complete([ProviderChatMessage(role="user", content="Hello")], max_output_tokens=80))
    assert fallback.calls == 0


def test_groq_adapter_uses_backend_key_and_supported_model() -> None:
    observed: dict[str, object] = {}

    async def handler(request: httpx.Request) -> httpx.Response:
        observed["url"] = str(request.url)
        observed["authorization"] = request.headers.get("authorization")
        observed["payload"] = await request.aread()
        return httpx.Response(200, json={"choices": [{"message": {"content": "Groq works."}}]})

    provider = GroqChatProvider(
        model="qwen/qwen3.8-27b",
        api_key=SecretStr("test-groq-key"),
        timeout_seconds=2,
        transport=httpx.MockTransport(handler),
    )
    completion = asyncio.run(provider.complete([ProviderChatMessage(role="user", content="Hello")], max_output_tokens=80))

    assert completion.content == "Groq works."
    assert completion.provider == "groq"
    assert completion.model == "qwen/qwen3.8-27b"
    assert observed["url"] == GROQ_CHAT_URL
    assert observed["authorization"] == "Bearer test-groq-key"
    assert b'"model":"qwen/qwen3.8-27b"' in observed["payload"]
    assert b'"max_completion_tokens":80' in observed["payload"]


def test_groq_adapter_normalizes_text_blocks_and_preserves_truncation_reason() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(200, json={"choices": [{"message": {"content": [
            {"type": "text", "text": "Groq first block."},
            {"type": "text", "text": "Groq second block."},
        ]}, "finish_reason": "length"}]})

    provider = GroqChatProvider(
        model="qwen/qwen3.8-27b", api_key=SecretStr("test-groq-key"), timeout_seconds=2,
        transport=httpx.MockTransport(handler),
    )
    completion = asyncio.run(provider.complete(
        [ProviderChatMessage(role="user", content="Summarize")], max_output_tokens=80,
    ))

    assert completion.content == "Groq first block.\nGroq second block."
    assert completion.finish_reason == "length"


def test_malformed_openrouter_response_uses_groq_fallback() -> None:
    async def malformed_primary(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(200, content=b'{"choices": [', headers={"content-type": "application/json"})

    async def valid_groq(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(200, json={"choices": [{"message": {"content": "Groq recovered the response."}, "finish_reason": "stop"}]})

    primary = OpenRouterChatProvider(
        model="openrouter/free", api_key=SecretStr("test-primary-key"), timeout_seconds=2,
        transport=httpx.MockTransport(malformed_primary),
    )
    fallback = GroqChatProvider(
        model="qwen/qwen3.8-27b", api_key=SecretStr("test-groq-key"), timeout_seconds=2,
        transport=httpx.MockTransport(valid_groq),
    )
    provider = OpenRouterWithGroqFallback(primary, fallback, fallback_configured=True)

    completion = asyncio.run(provider.complete(
        [ProviderChatMessage(role="user", content="Summarize")], max_output_tokens=512,
    ))

    assert completion.content == "Groq recovered the response."
    assert completion.provider == "groq"


@pytest.mark.parametrize(
    ("raised", "failure_code"),
    [
        (httpx.ReadTimeout("provider timeout"), "timeout"),
        (httpx.ConnectError("connection refused"), "unavailable"),
    ],
)
def test_groq_adapter_maps_timeout_and_connection_errors(raised: Exception, failure_code: str) -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        del request
        raise raised

    provider = GroqChatProvider(
        model="qwen/qwen3.8-27b",
        api_key=SecretStr("test-groq-key"),
        timeout_seconds=2,
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(ProviderFailure, match=failure_code):
        asyncio.run(provider.complete([ProviderChatMessage(role="user", content="Hello")], max_output_tokens=80))


def test_groq_key_uses_existing_unprefixed_backend_env_name(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "backend-only-placeholder")
    settings = Settings(_env_file=None)
    assert settings.groq_api_key is not None
    assert settings.groq_api_key.get_secret_value() == "backend-only-placeholder"


def test_http_conversation_reports_groq_and_safe_error_for_both_failures(tmp_path) -> None:
    primary = StubProvider(ProviderFailure("rate_limited"))
    fallback = StubProvider(_completion("Answered by fallback", "groq", "qwen/qwen3.8-27b"))
    settings = Settings(_env_file=None, upload_storage_dir=tmp_path)
    client = TestClient(create_app(settings, OpenRouterWithGroqFallback(primary, fallback, fallback_configured=True)))
    with client:
        successful = client.post("/api/v1/conversations/respond", json={"messages": [{"role": "user", "content": "Hi"}]})
    assert successful.status_code == 200
    assert successful.json()["provider"] == "groq"

    primary = StubProvider(ProviderFailure("timeout"))
    fallback = StubProvider(ProviderFailure("unavailable"))
    client = TestClient(create_app(settings, OpenRouterWithGroqFallback(primary, fallback, fallback_configured=True)))
    with client:
        failed = client.post("/api/v1/conversations/respond", json={"messages": [{"role": "user", "content": "Hi"}]})
    assert failed.status_code == 503
    assert failed.json()["error"]["code"] == "providers_unavailable"
    assert "OpenRouter and Groq" in failed.json()["error"]["message"]

