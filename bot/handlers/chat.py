import logging
import time

from aiogram import Router
from aiogram.enums import ChatAction
from aiogram.types import Message

from bot.config import settings
from bot.database.db import get_user_model, get_history, save_message
from bot.services.factory import get_provider
from bot.services.news_fetcher import get_news_fetcher

router = Router()
log = logging.getLogger(__name__)

TELEGRAM_MSG_LIMIT = 4096
EDIT_INTERVAL = settings.stream_edit_interval


@router.message()
async def handle_text(message: Message) -> None:
    if not message.text:
        return

    if not settings.available_models:
        await message.answer(
            "\u26A0\uFE0F \u041d\u0438 \u043e\u0434\u0438\u043d API-\u043a\u043b\u044e\u0447 \u043d\u0435 \u043d\u0430\u0441\u0442\u0440\u043e\u0435\u043d. "
            "\u0414\u043e\u0431\u0430\u0432\u044c\u0442\u0435 \u043a\u043b\u044e\u0447\u0438 \u0432 .env \u0444\u0430\u0439\u043b."
        )
        return

    user_id = message.from_user.id
    default_model = settings.default_model or "gpt-4o"
    model_id = await get_user_model(user_id, default_model)

    # Ensure the stored model is still available
    if model_id not in settings.available_models:
        model_id = default_model
    
    try:
        provider = get_provider(model_id)
    except ValueError as e:
        await message.answer(f"\u274C \u041e\u0448\u0438\u0431\u043a\u0430: {e}")
        return

    try:
        fetcher = get_news_fetcher()
        news = await fetcher.get_news(limit=8)
        market = await fetcher.get_market()
        context = fetcher.format_news_context(news, market, max_items=8)
        provider.set_market_context(context)
    except Exception:
        pass

    await save_message(user_id, "user", message.text, model_id)
    history = await get_history(user_id, settings.max_history_messages)

    # Send typing indicator and placeholder message
    await message.chat.do(ChatAction.TYPING)
    placeholder = await message.answer("\u2731 \u0414\u0443\u043c\u0430\u044e...")

    full_text = ""
    last_edit = 0.0

    try:
        async for chunk in provider.generate_stream(history):
            full_text += chunk

            now = time.time()
            if now - last_edit >= EDIT_INTERVAL:
                display = _truncate(full_text + " \u25CF")
                try:
                    await placeholder.edit_text(display, parse_mode=None)
                except Exception:
                    pass
                last_edit = now

        # Final edit with the complete response
        display = _truncate(full_text) if full_text else "\u26A0\uFE0F \u041f\u0443\u0441\u0442\u043e\u0439 \u043e\u0442\u0432\u0435\u0442 \u043e\u0442 \u043c\u043e\u0434\u0435\u043b\u0438."
        try:
            await placeholder.edit_text(display, parse_mode="Markdown")
        except Exception:
            # Markdown parse errors — fallback to plain text
            try:
                await placeholder.edit_text(display, parse_mode=None)
            except Exception:
                pass

        if full_text:
            await save_message(user_id, "assistant", full_text, model_id)

    except Exception as exc:
        log.exception("Error during streaming from %s", model_id)
        error_msg = f"\u274C \u041e\u0448\u0438\u0431\u043a\u0430 \u043f\u0440\u0438 \u0433\u0435\u043d\u0435\u0440\u0430\u0446\u0438\u0438 \u043e\u0442\u0432\u0435\u0442\u0430: {type(exc).__name__}"
        try:
            await placeholder.edit_text(error_msg)
        except Exception:
            await message.answer(error_msg)


def _truncate(text: str) -> str:
    if len(text) <= TELEGRAM_MSG_LIMIT:
        return text
    return text[: TELEGRAM_MSG_LIMIT - 20] + "\n\n... (\u043e\u0431\u0440\u0435\u0437\u0430\u043d\u043e)"
