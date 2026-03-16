from bot.config import settings
from bot.services.base import AIProvider
from bot.services.openai_service import OpenAIProvider
from bot.services.claude_service import ClaudeProvider
from bot.services.gemini_service import GeminiProvider
from bot.services.deepseek_service import DeepSeekProvider
from bot.services.groq_service import GroqProvider


def get_provider(model_id: str) -> AIProvider:
    """Instantiate the appropriate AIProvider for the given model_id."""
    match model_id:
        case "gpt-4o":
            if not settings.openai_api_key:
                raise ValueError("OPENAI_API_KEY is not configured")
            return OpenAIProvider(api_key=settings.openai_api_key)

        case "claude-3.5-sonnet":
            if not settings.anthropic_api_key:
                raise ValueError("ANTHROPIC_API_KEY is not configured")
            return ClaudeProvider(api_key=settings.anthropic_api_key)

        case "gemini-2.0-flash":
            if not settings.google_api_key:
                raise ValueError("GOOGLE_API_KEY is not configured")
            return GeminiProvider(api_key=settings.google_api_key)

        case "deepseek-v3":
            if not settings.deepseek_api_key:
                raise ValueError("DEEPSEEK_API_KEY is not configured")
            return DeepSeekProvider(api_key=settings.deepseek_api_key)

        case "groq-llama":
            if not settings.groq_api_key:
                raise ValueError("GROQ_API_KEY is not configured")
            return GroqProvider(api_key=settings.groq_api_key)

        case _:
            raise ValueError(f"Unknown model: {model_id}")
