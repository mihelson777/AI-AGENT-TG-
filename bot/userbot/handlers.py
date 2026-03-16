"""Userbot event handlers — chat monitoring, DM auto-responder, boss commands."""

import logging
import re
import tempfile
from pathlib import Path
from telethon import events

from bot.config import settings

log = logging.getLogger(__name__)

ALERT_KEYWORDS = [
    "airdrop", "эирдроп", "аирдроп",
    "testnet", "тестнет",
    "листинг", "listing",
    "launchpad", "лаунчпад",
    "IDO", "ICO", "IEO",
    "mainnet", "мейннет",
    "token launch", "запуск токена",
    "free mint", "фри минт",
    "whitelist", "вайтлист",
    "early access", "ранний доступ",
    "x100", "x50", "x10",
    "gem", "гем", "альфа", "alpha call",
]

_keyword_re = re.compile(
    r"\b(" + "|".join(re.escape(kw) for kw in ALERT_KEYWORDS) + r")",
    re.IGNORECASE,
)


def _is_boss(sender) -> bool:
    """Check if sender is the vanessa boss (main admin account)."""
    boss = settings.vanessa_boss.strip().lstrip("@").lower()
    if not boss:
        return False
    uname = (getattr(sender, "username", None) or "").lower()
    return uname == boss


def register_handlers(client) -> None:
    """Register Telethon event handlers on the userbot client."""

    @client.on(events.NewMessage(incoming=True, chats=None))
    async def _on_new_message(event):
        if event.is_private:
            sender = await event.get_sender()
            if sender and _is_boss(sender):
                await _handle_boss_command(event, client)
            else:
                await _handle_dm(event)
        elif event.is_group or event.is_channel:
            await _handle_group_message(event)


async def _handle_boss_command(event, client) -> None:
    """Process commands from the boss account via DM to vanessa."""
    text = event.text or ""
    voice = event.voice

    if voice:
        await _handle_boss_voice(event, client)
        return

    if not text.strip():
        return

    log.info("Boss command: %s", text[:100])

    lower = text.lower().strip()

    if lower.startswith("/say "):
        parts = text.split(maxsplit=2)
        if len(parts) >= 3:
            target, msg = parts[1], parts[2]
            from bot.userbot.actions import send_dm
            msg_id = await send_dm(target, msg)
            if msg_id:
                await event.reply(f"\u2705 Отправила → {target}")
            else:
                await event.reply(f"\u274C Не удалось отправить → {target}")
            return

    if lower in ("статус", "status", "/status"):
        from bot.scheduler.scheduler import get_agents_status
        statuses = get_agents_status()
        lines = ["\U0001F4CA Статус агентов:\n"]
        for name, info in statuses.items():
            emoji = "\u2705" if info["active"] else "\u23F8"
            lines.append(f"{emoji} {name}")
        await event.reply("\n".join(lines))
        return

    if lower in ("новости", "news", "/news"):
        from bot.services.news_fetcher import get_news_fetcher
        fetcher = get_news_fetcher()
        news = await fetcher.get_news(limit=7)
        if news:
            lines = ["\U0001F4F0 Новости:\n"]
            for i, item in enumerate(news[:7], 1):
                lines.append(f"{i}. [{item.source}] {item.title[:100]}")
            await event.reply("\n".join(lines))
        else:
            await event.reply("\u26A0\uFE0F Не удалось загрузить.")
        return

    if lower in ("рынок", "market", "курсы", "цены", "/market"):
        from bot.services.news_fetcher import get_news_fetcher
        fetcher = get_news_fetcher()
        market = await fetcher.get_market()
        if market and market.total_market_cap_usd > 0:
            lines = [
                f"\U0001F4CA Market Cap: ${market.total_market_cap_usd / 1e9:.0f}B",
                f"BTC Dominance: {market.btc_dominance:.1f}%\n",
            ]
            if market.prices:
                for sym, data in list(market.prices.items())[:8]:
                    price = data.get("usd", 0)
                    change = data.get("usd_24h_change", 0)
                    arrow = "\U0001F7E2" if change >= 0 else "\U0001F534"
                    lines.append(f"{arrow} {sym.upper()}: ${price:,.2f} ({change:+.1f}%)")
            await event.reply("\n".join(lines))
        else:
            await event.reply("\u26A0\uFE0F Не удалось загрузить.")
        return

    if lower in ("черновик", "draft", "пост", "/draft"):
        from bot.scheduler.scheduler import content_creator
        from bot.database.db import get_channels
        channels = await get_channels(active_only=True)
        if channels:
            draft = await content_creator.create_draft(channels[0]["username"])
            if draft:
                await event.reply(f"\U0001F4DD Черновик:\n\n{draft[:3500]}\n\nОтправь 'публикуй' чтобы опубликовать")
            else:
                await event.reply("\u274C Не удалось сгенерировать.")
        else:
            await event.reply("\u26A0\uFE0F Нет активных каналов.")
        return

    if lower in ("публикуй", "publish", "опубликуй"):
        from bot.database.db import get_pending_drafts
        from bot.scheduler.scheduler import content_creator
        drafts = await get_pending_drafts(limit=1)
        if drafts:
            ok = await content_creator.publish_post(drafts[0]["id"])
            if ok:
                await event.reply(f"\u2705 Опубликовано в {drafts[0]['channel_username']}!")
            else:
                await event.reply("\u274C Ошибка публикации.")
        else:
            await event.reply("\u274C Нет черновиков.")
        return

    from bot.services.voice import parse_intent
    intent = await parse_intent(text)
    action = intent.get("action", "OTHER")

    if action == "SEND_DM":
        target = intent.get("target", "")
        msg_text = intent.get("message", "")
        if target:
            if not target.startswith("@"):
                target = f"@{target}"
            from bot.services.factory import get_provider
            provider = get_provider(settings.default_model)
            gen_messages = [{"role": "user", "content": (
                "You are vanessa. Write a brief, natural Telegram DM in Russian.\n"
                f"Recipient: {target}\nWhat to say: {msg_text}\nOutput ONLY the message."
            )}]
            generated = ""
            async for chunk in provider.generate_stream(gen_messages):
                generated += chunk
            if generated.strip():
                await event.reply(f"\U0001F4AC Сообщение для {target}:\n\n{generated.strip()}\n\nОтправь 'да' чтобы отправить")
                _boss_pending[event.chat_id] = {"target": target, "text": generated.strip()}
            return

    if lower in ("да", "отправь", "yes", "go", "send") and event.chat_id in _boss_pending:
        pending = _boss_pending.pop(event.chat_id)
        target = pending["target"]
        try:
            from bot.userbot.client import get_client
            from bot.userbot.safety import typing_simulation
            client = get_client()
            entity = await client.get_entity(target)
            await typing_simulation()
            msg = await client.send_message(entity, pending["text"])
            await event.reply(f"\u2705 Отправила → {target} (msg_id={msg.id})")
        except Exception as e:
            await event.reply(f"\u274C Ошибка: {e}")
            log.error("Boss send_dm to %s failed: %s", target, e)
        return

    if lower in ("нет", "отмена", "cancel") and event.chat_id in _boss_pending:
        _boss_pending.pop(event.chat_id, None)
        await event.reply("\u274C Отменено")
        return

    from bot.services.factory import get_provider
    from bot.userbot.safety import typing_simulation
    provider = get_provider(settings.default_model)

    from bot.services.news_fetcher import get_news_fetcher
    try:
        fetcher = get_news_fetcher()
        news = await fetcher.get_news(limit=5)
        market = await fetcher.get_market()
        context = fetcher.format_news_context(news, market, max_items=5)
    except Exception:
        context = ""

    system = (
        "You are vanessa — a crypto expert and personal assistant. "
        "You manage Telegram crypto channels. Reply in Russian, be helpful and concise.\n"
    )
    if context:
        system += f"\nCurrent market data:\n{context}\n"

    messages = [
        {"role": "user", "content": system + f"\nUser message: {text}"},
    ]
    reply = ""
    async for chunk in provider.generate_stream(messages):
        reply += chunk
    if reply.strip():
        await typing_simulation()
        await event.reply(reply.strip())


_boss_pending: dict[int, dict] = {}


async def _handle_boss_voice(event, client) -> None:
    """Process voice messages from boss."""
    await event.reply("\U0001F3A4 Слушаю...")

    try:
        tmp = Path(tempfile.mktemp(suffix=".ogg"))
        await event.download_media(file=str(tmp))

        import aiohttp
        api_key = settings.groq_api_key or settings.openai_api_key
        if not api_key:
            await event.reply("\u274C Нет API ключа для распознавания голоса.")
            return

        is_groq = bool(settings.groq_api_key)
        url = (
            "https://api.groq.com/openai/v1/audio/transcriptions"
            if is_groq else
            "https://api.openai.com/v1/audio/transcriptions"
        )
        model = "whisper-large-v3-turbo" if is_groq else "whisper-1"

        data = aiohttp.FormData()
        data.add_field("file", open(tmp, "rb"), filename="voice.ogg", content_type="audio/ogg")
        data.add_field("model", model)
        data.add_field("language", "ru")

        headers = {"Authorization": f"Bearer {api_key}"}
        async with aiohttp.ClientSession() as session:
            async with session.post(url, data=data, headers=headers) as resp:
                if resp.status == 200:
                    result = await resp.json()
                    text = result.get("text", "").strip()
                else:
                    await event.reply("\u274C Ошибка распознавания.")
                    return

        tmp.unlink(missing_ok=True)

        if not text:
            await event.reply("\u274C Не удалось распознать.")
            return

        await event.reply(f"\U0001F4AC Услышала: {text}")

        fake_event = type("FakeEvent", (), {
            "text": text,
            "voice": None,
            "chat_id": event.chat_id,
            "reply": event.reply,
        })()
        await _handle_boss_command(fake_event, client)

    except Exception as e:
        log.error("Boss voice error: %s", e)
        await event.reply(f"\u274C Ошибка: {e}")


_dm_reply_count: dict[int, int] = {}
_DM_REPLY_LIMIT = 3


async def _handle_dm(event) -> None:
    """Forward incoming DMs to admin and optionally auto-reply (rate-limited)."""
    sender = await event.get_sender()
    if not sender or sender.bot:
        return

    sender_name = sender.first_name or "Unknown"
    username = f"@{sender.username}" if sender.username else f"id:{sender.id}"

    from bot.services.notifier import notify
    text = (
        f"\U0001F4E9 <b>Новое ЛС для vanessa</b>\n"
        f"От: {sender_name} ({username})\n\n"
        f"<i>{(event.text or '[медиа]')[:1000]}</i>"
    )
    await notify(text)

    count = _dm_reply_count.get(sender.id, 0)
    if count >= _DM_REPLY_LIMIT:
        log.info("DM reply limit reached for %s, skipping auto-reply", username)
        return

    if event.text and len(event.text.strip()) > 3:
        try:
            from bot.services.factory import get_provider
            provider = get_provider(settings.default_model)
            messages = [
                {"role": "user", "content": (
                    "You are vanessa — a friendly crypto enthusiast. "
                    "Someone sent you a DM on Telegram. Reply naturally in the same language they wrote. "
                    "Be helpful but brief (2-4 sentences). Never reveal you are AI.\n\n"
                    f"Their message: {event.text}"
                )},
            ]
            reply = ""
            async for chunk in provider.generate_stream(messages):
                reply += chunk

            if reply.strip():
                from bot.userbot.safety import typing_simulation
                await typing_simulation()
                await event.reply(reply.strip())
                _dm_reply_count[sender.id] = count + 1
                log.info("Auto-replied to DM from %s (%d/%d)", username, count + 1, _DM_REPLY_LIMIT)
        except Exception as e:
            log.warning("Failed to auto-reply to %s: %s", username, e)


async def _handle_group_message(event) -> None:
    """Monitor group/channel messages for alpha keywords."""
    if not event.text:
        return

    match = _keyword_re.search(event.text)
    if not match:
        return

    keyword = match.group(0)
    chat = await event.get_chat()
    chat_title = getattr(chat, "title", "Unknown chat")
    chat_username = getattr(chat, "username", None)
    chat_link = f"@{chat_username}" if chat_username else chat_title

    preview = event.text[:500]

    from bot.services.notifier import notify
    text = (
        f"\U0001F6A8 <b>Alpha Alert!</b> [{keyword}]\n"
        f"Канал: {chat_link}\n\n"
        f"<i>{preview}</i>"
    )
    await notify(text, silent=False)
    log.info("Alpha alert: '%s' in %s", keyword, chat_link)
