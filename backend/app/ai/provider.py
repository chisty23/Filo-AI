from collections.abc import Sequence
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any
from typing import Protocol


provider_request_stage: ContextVar[str] = ContextVar("provider_request_stage", default="conversation")


class ProviderMessage(Protocol):
    role: str
    content: str | list[dict[str, Any]]


@dataclass(frozen=True)
class ProviderToolCall:
    id: str
    name: str
    arguments: str


@dataclass(frozen=True)
class ProviderCompletion:
    content: str | None
    tool_calls: list[ProviderToolCall]
    provider: str | None = None
    model: str | None = None
    finish_reason: str | None = None


class ChatProvider(Protocol):
    async def complete(
        self,
        messages: Sequence[ProviderMessage],
        *,
        max_output_tokens: int,
        tools: list[dict[str, Any]] | None = None,
    ) -> ProviderCompletion: ...


class ProviderFailure(Exception):
    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


@dataclass(frozen=True)
class ProviderChatMessage:
    role: str
    content: str | list[dict[str, Any]]
    tool_calls: list[dict[str, Any]] | None = None
    tool_call_id: str | None = None
    name: str | None = None
