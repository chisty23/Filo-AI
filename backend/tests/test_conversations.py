import asyncio
from pathlib import Path
from typing import Sequence

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError

from app.ai.openrouter import OPENROUTER_CHAT_URL, OpenRouterChatProvider
from app.ai.provider import ProviderChatMessage, ProviderCompletion, ProviderFailure
from app.config import Settings
from app.main import create_app


class MockProvider:
    def __init__(
        self,
        content: str = "Hello from Filo.",
        failure: str | None = None,
        finish_reason: str | None = None,
    ) -> None:
        self.content = content
        self.failure = failure
        self.finish_reason = finish_reason
        self.calls: list[tuple[list[ProviderChatMessage], int]] = []

    async def complete(
        self,
        messages: Sequence[ProviderChatMessage],
        *,
        max_output_tokens: int,
        tools: list[dict[str, object]] | None = None,
    ) -> ProviderCompletion:
        self.calls.append((list(messages), max_output_tokens))
        if self.failure:
            raise ProviderFailure(self.failure)
        return ProviderCompletion(content=self.content, tool_calls=[], finish_reason=self.finish_reason)


def make_client(
    tmp_path: Path,
    provider: MockProvider | None = None,
    **settings_overrides: object,
) -> tuple[TestClient, MockProvider]:
    configured_provider = provider or MockProvider()
    settings = Settings(_env_file=None, upload_storage_dir=tmp_path, **settings_overrides)
    return TestClient(create_app(settings, configured_provider)), configured_provider


def test_conversation_keeps_uploaded_text_out_of_provider_prompt_until_tool_call(tmp_path: Path) -> None:
    client, provider = make_client(tmp_path)
    with client:
        upload = client.post(
            "/api/v1/uploads",
            files={"files": ("private.txt", b"private file text", "text/plain")},
        )
        uploaded_file = upload.json()["files"][0]
        response = client.post(
            "/api/v1/conversations/respond",
            json={
                "messages": [
                    {
                        "role": "user",
                        "content": "Please help with this file.",
                        "upload_id": upload.json()["upload_id"],
                        "file_ids": [uploaded_file["id"]],
                    },
                ]
            },
        )

    assert response.status_code == 200
    assert response.json() == {
        "message": {"role": "assistant", "content": "Hello from Filo."},
        "provider": "openrouter",
        "model": "openrouter/free",
        "operations": [],
        "files": [],
    }
    messages, output_limit = provider.calls[0]
    assert [message.role for message in messages] == ["system", "user"]
    assert "private file text" not in str([message.content for message in messages])
    assert messages[-1].content == "Please help with this file."
    assert output_limit == 4096


def test_long_provider_response_is_preserved_without_backend_truncation(tmp_path: Path) -> None:
    long_response = "Complete answer. " * 3000
    client, provider = make_client(tmp_path, provider=MockProvider(content=long_response))
    with client:
        response = client.post(
            "/api/v1/conversations/respond",
            json={"messages": [{"role": "user", "content": "Give me a detailed response"}]},
        )

    assert response.status_code == 200
    assert response.json()["message"]["content"] == long_response
    assert provider.calls[0][1] == 4096


def test_provider_length_finish_reason_is_explained_to_user(tmp_path: Path) -> None:
    client, _ = make_client(tmp_path, provider=MockProvider(content="Partial answer", finish_reason="length"))
    with client:
        response = client.post(
            "/api/v1/conversations/respond",
            json={"messages": [{"role": "user", "content": "Summarize this"}]},
        )

    assert response.status_code == 200
    assert response.json()["message"]["content"].startswith("Partial answer")
    assert "Ask me to continue from the last complete point" in response.json()["message"]["content"]


@pytest.mark.parametrize(
    ("failure", "status_code", "error_code"),
    [
        ("not_configured", 503, "provider_not_configured"),
        ("auth_failed", 503, "provider_auth_failed"),
        ("model_unavailable", 503, "model_unavailable"),
        ("rate_limited", 429, "provider_rate_limited"),
        ("timeout", 504, "provider_timeout"),
        ("unavailable", 503, "provider_unavailable"),
    ],
)
def test_provider_failures_return_safe_api_errors(
    tmp_path: Path,
    failure: str,
    status_code: int,
    error_code: str,
) -> None:
    client, _ = make_client(tmp_path, provider=MockProvider(failure=failure))
    with client:
        response = client.post(
            "/api/v1/conversations/respond",
            json={"messages": [{"role": "user", "content": "Hello"}]},
        )

    assert response.status_code == status_code
    assert response.json()["error"]["code"] == error_code
    assert "test-secret-key" not in response.text


def test_missing_openrouter_key_is_reported_without_calling_provider(tmp_path: Path) -> None:
    settings = Settings(_env_file=None, upload_storage_dir=tmp_path, openrouter_api_key=None)
    client = TestClient(create_app(settings))
    with client:
        response = client.post(
            "/api/v1/conversations/respond",
            json={"messages": [{"role": "user", "content": "Hello"}]},
        )

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "provider_not_configured"


def test_invalid_provider_and_non_free_model_configuration_are_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, ai_provider="groq")  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        Settings(_env_file=None, ai_model="some-provider/paid-model")


def test_history_is_bounded_to_configured_message_count(tmp_path: Path) -> None:
    client, provider = make_client(tmp_path, ai_max_history_messages=2)
    with client:
        response = client.post(
            "/api/v1/conversations/respond",
            json={
                "messages": [
                    {"role": "user", "content": "old question"},
                    {"role": "assistant", "content": "old answer"},
                    {"role": "user", "content": "recent question"},
                ]
            },
        )

    assert response.status_code == 200
    assert [message.content for message in provider.calls[0][0][1:]] == ["old answer", "recent question"]


def test_token_estimate_drops_old_context_and_rejects_oversized_latest_message(tmp_path: Path) -> None:
    client, provider = make_client(tmp_path, ai_max_input_tokens=256)
    with client:
        fits = client.post(
            "/api/v1/conversations/respond",
            json={
                "messages": [
                    {"role": "user", "content": "a" * 800},
                    {"role": "assistant", "content": "b" * 800},
                    {"role": "user", "content": "latest"},
                ]
            },
        )
        too_large = client.post(
            "/api/v1/conversations/respond",
            json={"messages": [{"role": "user", "content": "c" * 1200}]},
        )

    assert fits.status_code == 200
    assert [message.content for message in provider.calls[0][0][1:]] == ["latest"]
    assert too_large.status_code == 413
    assert too_large.json()["error"]["code"] == "conversation_too_large"


def test_invalid_conversation_messages_are_rejected(tmp_path: Path) -> None:
    client, provider = make_client(tmp_path)
    with client:
        blank = client.post(
            "/api/v1/conversations/respond",
            json={"messages": [{"role": "user", "content": "  \n"}]},
        )
        assistant_last = client.post(
            "/api/v1/conversations/respond",
            json={"messages": [{"role": "assistant", "content": "Hi"}]},
        )

    assert blank.status_code == 422
    assert assistant_last.status_code == 422
    assert provider.calls == []


def test_openrouter_adapter_uses_backend_key_and_chat_completions_contract() -> None:
    observed: dict[str, object] = {}

    async def handler(request: httpx.Request) -> httpx.Response:
        observed["url"] = str(request.url)
        observed["authorization"] = request.headers.get("authorization")
        observed["payload"] = await request.aread()
        return httpx.Response(200, json={"choices": [{"message": {"content": "Adapter works."}, "finish_reason": "length"}]})

    provider = OpenRouterChatProvider(
        model="openrouter/free",
        api_key=SecretStr("test-secret-key"),
        timeout_seconds=2,
        transport=httpx.MockTransport(handler),
    )
    completion = asyncio.run(
        provider.complete(
            [ProviderChatMessage(role="user", content="Hello")],
            max_output_tokens=80,
        )
    )

    assert completion.content == "Adapter works."
    assert completion.finish_reason == "length"
    assert observed["url"] == OPENROUTER_CHAT_URL
    assert observed["authorization"] == "Bearer test-secret-key"
    assert b'"model":"openrouter/free"' in observed["payload"]
    assert b'"max_tokens":80' in observed["payload"]


def test_openrouter_adapter_normalizes_multiple_text_content_blocks() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(200, json={"choices": [{"message": {"content": [
            {"type": "text", "text": "First part."},
            {"type": "image_url", "image_url": {"url": "data:image/png;base64,hidden"}},
            {"type": "output_text", "text": "Second part."},
        ]}, "finish_reason": "length"}]})

    provider = OpenRouterChatProvider(
        model="openrouter/free",
        api_key=SecretStr("test-secret-key"),
        timeout_seconds=2,
        transport=httpx.MockTransport(handler),
    )
    completion = asyncio.run(provider.complete(
        [ProviderChatMessage(role="user", content="Summarize")], max_output_tokens=80,
    ))

    assert completion.content == "First part.\nSecond part."
    assert completion.finish_reason == "length"


def test_openrouter_adapter_rejects_response_with_only_non_text_content() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(200, json={"choices": [{"message": {"content": [
            {"type": "image_url", "image_url": {"url": "data:image/png;base64,hidden"}},
        ]}}]})

    provider = OpenRouterChatProvider(
        model="openrouter/free", api_key=SecretStr("test-secret-key"), timeout_seconds=2,
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(ProviderFailure, match="invalid_response"):
        asyncio.run(provider.complete(
            [ProviderChatMessage(role="user", content="Summarize")], max_output_tokens=80,
        ))


def test_openrouter_adapter_accepts_empty_content_when_tool_call_is_present() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(200, json={"choices": [{"message": {
            "content": [],
            "tool_calls": [{"id": "call-1", "function": {
                "name": "inspect_files", "arguments": "{}",
            }}],
        }, "finish_reason": "tool_calls"}]})

    provider = OpenRouterChatProvider(
        model="openrouter/free", api_key=SecretStr("test-secret-key"), timeout_seconds=2,
        transport=httpx.MockTransport(handler),
    )
    completion = asyncio.run(provider.complete(
        [ProviderChatMessage(role="user", content="Inspect")], max_output_tokens=80,
    ))

    assert completion.content is None
    assert completion.tool_calls[0].name == "inspect_files"


def test_openrouter_adapter_maps_rate_limit_without_exposing_upstream_body() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"error": {"message": "sensitive upstream text"}})

    provider = OpenRouterChatProvider(
        model="openrouter/free",
        api_key=SecretStr("test-secret-key"),
        timeout_seconds=2,
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(ProviderFailure, match="rate_limited"):
        asyncio.run(
            provider.complete(
                [ProviderChatMessage(role="user", content="Hello")],
                max_output_tokens=80,
            )
        )
