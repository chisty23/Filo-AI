from app.ai.fallback import OpenRouterWithGroqFallback
from app.ai.openrouter import GroqChatProvider, OpenRouterChatProvider
from app.ai.provider import ChatProvider
from app.config import Settings


def create_provider(settings: Settings) -> ChatProvider:
    if settings.ai_provider == "openrouter":
        primary = OpenRouterChatProvider(
            model=settings.ai_model,
            api_key=settings.openrouter_api_key,
            timeout_seconds=settings.ai_timeout_seconds,
        )
        fallback = GroqChatProvider(
            model=settings.groq_model,
            api_key=settings.groq_api_key,
            timeout_seconds=settings.ai_timeout_seconds,
        )
        vision_primary = OpenRouterChatProvider(
            model=settings.ai_vision_model,
            api_key=settings.openrouter_api_key,
            timeout_seconds=settings.ai_timeout_seconds,
        )
        vision_fallback = GroqChatProvider(
            model=settings.groq_vision_model,
            api_key=settings.groq_api_key,
            timeout_seconds=settings.ai_timeout_seconds,
        )
        return OpenRouterWithGroqFallback(
            primary,
            fallback,
            fallback_configured=bool(
                settings.groq_api_key and settings.groq_api_key.get_secret_value().strip()
            ),
            vision_primary=vision_primary,
            vision_fallback=vision_fallback,
            vision_fallback_configured=bool(
                settings.groq_api_key and settings.groq_api_key.get_secret_value().strip()
            ),
        )
    raise ValueError("Unsupported AI provider configuration.")
