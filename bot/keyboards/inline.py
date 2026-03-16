from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

from bot.config import settings

MODEL_EMOJI = {
    "gpt-4o": "\U0001f7e2",
    "claude-3.5-sonnet": "\U0001f7e3",
    "gemini-2.0-flash": "\U0001f535",
    "deepseek-v3": "\U0001f7e0",
    "groq-llama": "\U0001f7e1",
}


def get_model_keyboard(current_model: str | None = None) -> InlineKeyboardMarkup:
    """Build an inline keyboard with all available models, highlighting the current one."""
    buttons: list[list[InlineKeyboardButton]] = []
    for model_id, display_name in settings.available_models.items():
        emoji = MODEL_EMOJI.get(model_id, "\u2B50")
        check = " \u2705" if model_id == current_model else ""
        buttons.append([
            InlineKeyboardButton(
                text=f"{emoji} {display_name}{check}",
                callback_data=f"set_model:{model_id}",
            )
        ])
    return InlineKeyboardMarkup(inline_keyboard=buttons)
