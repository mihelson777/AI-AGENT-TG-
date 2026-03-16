from aiogram import Router, F
from aiogram.filters import Command
from aiogram.types import Message, CallbackQuery

from bot.config import settings
from bot.database.db import get_user_model, set_user_model, clear_history
from bot.keyboards.inline import get_model_keyboard

router = Router()


@router.message(Command("model"))
async def cmd_model(message: Message) -> None:
    if not settings.available_models:
        await message.answer(
            "\u26A0\uFE0F \u041d\u0438 \u043e\u0434\u0438\u043d API-\u043a\u043b\u044e\u0447 \u043d\u0435 \u043d\u0430\u0441\u0442\u0440\u043e\u0435\u043d. "
            "\u0414\u043e\u0431\u0430\u0432\u044c\u0442\u0435 \u043a\u043b\u044e\u0447\u0438 \u0432 .env \u0444\u0430\u0439\u043b."
        )
        return

    default = settings.default_model or "gpt-4o"
    current = await get_user_model(message.from_user.id, default)
    await message.answer(
        "\U0001F3AF <b>\u0412\u044b\u0431\u0435\u0440\u0438\u0442\u0435 AI \u043c\u043e\u0434\u0435\u043b\u044c:</b>",
        reply_markup=get_model_keyboard(current),
        parse_mode="HTML",
    )


@router.callback_query(F.data.startswith("set_model:"))
async def on_model_selected(callback: CallbackQuery) -> None:
    model_id = callback.data.split(":", 1)[1]

    if model_id not in settings.available_models:
        await callback.answer("\u274C \u041c\u043e\u0434\u0435\u043b\u044c \u043d\u0435\u0434\u043e\u0441\u0442\u0443\u043f\u043d\u0430", show_alert=True)
        return

    await set_user_model(callback.from_user.id, model_id)
    display_name = settings.available_models[model_id]

    await callback.message.edit_text(
        f"\u2705 \u041c\u043e\u0434\u0435\u043b\u044c \u0438\u0437\u043c\u0435\u043d\u0435\u043d\u0430 \u043d\u0430 <b>{display_name}</b>",
        parse_mode="HTML",
    )
    await callback.answer()


@router.message(Command("clear"))
async def cmd_clear(message: Message) -> None:
    deleted = await clear_history(message.from_user.id)
    if deleted:
        await message.answer(
            f"\U0001F9F9 \u0418\u0441\u0442\u043e\u0440\u0438\u044f \u043e\u0447\u0438\u0449\u0435\u043d\u0430 ({deleted} \u0441\u043e\u043e\u0431\u0449.)"
        )
    else:
        await message.answer("\U0001F4AD \u0418\u0441\u0442\u043e\u0440\u0438\u044f \u0443\u0436\u0435 \u043f\u0443\u0441\u0442\u0430.")
