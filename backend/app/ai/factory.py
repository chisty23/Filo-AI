from app.ai.openrouter import OpenRouterChatProvider
from app.ai.provider import ChatProvider
from app.config import Settings


def create_provider(settings: Settings) -> ChatProvider:
    if settings.ai_provider == "openrouter":
        return OpenRouterChatProvider(
            model=settings.ai_model,
            api_key=settings.openrouter_api_key,
            timeout_seconds=settings.ai_timeout_seconds,
        )
    raise ValueError("Unsupported AI provider configuration.")
