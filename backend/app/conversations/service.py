from collections.abc import Sequence

from app.ai.provider import ChatProvider, ProviderChatMessage, ProviderFailure
from app.config import Settings
from app.conversations.models import (
    AssistantMessage,
    ConversationMessageInput,
    ConversationRequest,
    ConversationResponse,
)
from app.errors import ApiError

SYSTEM_PROMPT = (
    "You are Filo, a helpful and clear file assistant. You can answer general questions, "
    "but you only have access to files explicitly attached and listed in the current request. "
    "If someone asks you to inspect or change a file that is not attached, ask them to attach it. "
    "Never claim to have read or processed a file without a successful backend operation result."
)

PROVIDER_FAILURES: dict[str, tuple[int, str, str]] = {
    "not_configured": (503, "provider_not_configured", "Add an OpenRouter or Groq API key to backend settings to enable AI replies."),
    "auth_failed": (503, "provider_auth_failed", "The AI provider rejected its API key. Check the backend configuration."),
    "model_unavailable": (503, "model_unavailable", "The configured free AI model is unavailable. Check the model setting and try again."),
    "rate_limited": (429, "provider_rate_limited", "The AI provider is at its current free-tier limit. Try again later."),
    "free_access_unavailable": (503, "free_access_unavailable", "The provider could not serve this free request. Try again later."),
    "timeout": (504, "provider_timeout", "The AI provider took too long to respond. Try again."),
    "unavailable": (503, "provider_unavailable", "The AI provider is temporarily unavailable. Try again."),
    "invalid_response": (502, "invalid_provider_response", "The AI provider returned an unreadable response. Try again."),
    "request_rejected": (502, "provider_request_rejected", "The AI provider could not process this conversation."),
    "providers_failed": (503, "providers_unavailable", "OpenRouter and Groq could not complete this request. Check provider status and try again."),
}


def estimated_tokens(text: str) -> int:
    """Conservative character-based estimate; no tokenizer dependency is needed."""
    return max(1, (len(text.encode("utf-8")) + 3) // 4)


def fit_history(
    messages: Sequence[ConversationMessageInput],
    *,
    max_history_messages: int,
    max_input_tokens: int,
) -> list[ConversationMessageInput]:
    selected = list(messages[-max_history_messages:])
    system_tokens = estimated_tokens(SYSTEM_PROMPT)

    def count_tokens(items: Sequence[ConversationMessageInput]) -> int:
        return system_tokens + sum(estimated_tokens(message.content) for message in items)

    while len(selected) > 1 and count_tokens(selected) > max_input_tokens:
        selected.pop(0)
    if count_tokens(selected) > max_input_tokens:
        raise ApiError(413, "conversation_too_large", "The latest message exceeds the conversation input limit.")
    return selected


class ConversationService:
    def __init__(self, settings: Settings, provider: ChatProvider) -> None:
        self.settings = settings
        self.provider = provider

    async def respond(self, request: ConversationRequest) -> ConversationResponse:
        history = fit_history(
            request.messages,
            max_history_messages=self.settings.ai_max_history_messages,
            max_input_tokens=self.settings.ai_max_input_tokens,
        )
        provider_messages = [ProviderChatMessage(role="system", content=SYSTEM_PROMPT)]
        provider_messages.extend(
            ProviderChatMessage(role=message.role, content=message.content)
            for message in history
        )
        try:
            completion = await self.provider.complete(
                provider_messages,
                max_output_tokens=self.settings.ai_max_output_tokens,
            )
        except ProviderFailure as failure:
            status_code, code, message = PROVIDER_FAILURES.get(
                failure.code,
                PROVIDER_FAILURES["unavailable"],
            )
            raise ApiError(status_code, code, message) from None

        if completion.finish_reason == "length" and not completion.content and not completion.tool_calls:
            return ConversationResponse(
                message=AssistantMessage(
                    content="The provider reached its output limit before returning text. Try a shorter request or ask me to continue."
                ),
                provider=completion.provider or self.settings.ai_provider,
                model=completion.model or self.settings.ai_model,
            )
        if not completion.content or completion.tool_calls:
            raise ApiError(502, "invalid_provider_response", "The AI provider returned an unreadable response.")

        content = completion.content
        if completion.finish_reason == "length":
            content += "\n\nThis response reached the provider's output limit. Ask me to continue from the last complete point."

        return ConversationResponse(
            message=AssistantMessage(content=content),
            provider=completion.provider or self.settings.ai_provider,
            model=completion.model or self.settings.ai_model,
        )
