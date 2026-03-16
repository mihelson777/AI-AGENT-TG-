"""Notification service — sends alerts to admin via bot."""

import logging
from typing import Optional

log = logging.getLogger(__name__)

_bot_instance = None
_admin_id: int | None = None


def init_notifier(bot, admin_id: int) -> None:
    global _bot_instance, _admin_id
    _bot_instance = bot
    _admin_id = admin_id


async def notify(text: str, silent: bool = False) -> None:
    """Send a notification to the admin. silent=True for non-urgent updates."""
    if not _bot_instance or not _admin_id:
        return
    try:
        await _bot_instance.send_message(
            _admin_id,
            text,
            parse_mode="HTML",
            disable_notification=silent,
        )
    except Exception as e:
        log.warning("Failed to send notification: %s", e)


async def notify_action(agent: str, action: str, details: str = "") -> None:
    emoji = {
        "content_creator": "\u270D\uFE0F",
        "commenter": "\U0001F4AC",
        "ad_hunter": "\U0001F4B0",
        "alpha_scout": "\U0001F52C",
    }.get(agent, "\U0001F916")

    text = f"{emoji} <b>{agent}</b>: {action}"
    if details:
        text += f"\n<i>{details[:500]}</i>"
    await notify(text, silent=True)


async def notify_error(agent: str, error: str) -> None:
    text = f"\u26A0\uFE0F <b>{agent} ERROR</b>\n<code>{error[:800]}</code>"
    await notify(text, silent=False)


async def notify_publish(channel: str, preview: str) -> None:
    text = (
        f"\U0001F4E2 <b>Опубликован пост</b> в {channel}\n\n"
        f"{preview[:300]}..."
    )
    await notify(text, silent=True)


async def notify_dm_sent(target: str, preview: str) -> None:
    text = (
        f"\u2709\uFE0F <b>DM отправлен</b> → @{target}\n\n"
        f"<i>{preview[:300]}...</i>"
    )
    await notify(text, silent=True)


async def notify_draft(post_id: int, channel: str, content: str) -> None:
    """Send draft to admin with Publish/Regenerate/Delete buttons."""
    if not _bot_instance or not _admin_id:
        return
    try:
        from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="\u2705 Опубликовать",
                    callback_data=f"draft:publish:{post_id}",
                ),
                InlineKeyboardButton(
                    text="\U0001F504 Переделать",
                    callback_data=f"draft:regen:{post_id}",
                ),
            ],
            [
                InlineKeyboardButton(
                    text="\u274C Удалить",
                    callback_data=f"draft:delete:{post_id}",
                ),
            ],
        ])
        text = (
            f"\U0001F4DD <b>Новый черновик</b> для {channel}\n"
            f"<code>ID: {post_id}</code>\n\n"
            f"{content[:3500]}"
        )
        await _bot_instance.send_message(
            _admin_id,
            text,
            parse_mode="HTML",
            reply_markup=kb,
        )
    except Exception as e:
        log.warning("Failed to send draft notification: %s", e)
