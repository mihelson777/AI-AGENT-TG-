import logging
from pathlib import Path

from telethon import TelegramClient

from bot.config import settings

log = logging.getLogger(__name__)

SESSION_PATH = Path(__file__).resolve().parent.parent.parent / "data" / "userbot"

_client: TelegramClient | None = None


def get_client() -> TelegramClient:
    global _client
    if _client is None:
        SESSION_PATH.parent.mkdir(parents=True, exist_ok=True)
        _client = TelegramClient(
            str(SESSION_PATH),
            api_id=settings.tg_api_id,
            api_hash=settings.tg_api_hash,
        )
    return _client


async def start_userbot() -> TelegramClient:
    client = get_client()
    if not client.is_connected():
        await client.start(phone=settings.tg_phone)
        me = await client.get_me()
        log.info("Userbot started as %s (id=%d)", me.first_name, me.id)

        from bot.userbot.handlers import register_handlers
        register_handlers(client)
        log.info("Userbot event handlers registered")
    return client


async def stop_userbot() -> None:
    global _client
    if _client and _client.is_connected():
        await _client.disconnect()
        log.info("Userbot disconnected")
    _client = None
