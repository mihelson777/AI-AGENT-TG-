import time
from datetime import datetime

from aiogram import Router, F
from aiogram.filters import Command
from aiogram.types import Message, CallbackQuery

from bot.config import settings
from bot.database.db import (
    get_channels,
    get_target_channels,
    get_advertisers,
    get_agent_logs,
    get_posts_today,
    get_comments_today,
    get_dms_today,
    get_posts,
    add_channel,
    add_target_channel,
)
from bot.scheduler.scheduler import (
    ALL_AGENTS,
    get_agents_status,
    pause_agent,
    resume_agent,
    content_creator,
    ad_hunter,
    alpha_scout,
    get_scheduler,
)
from bot.admin.keyboards import get_main_menu, get_agents_keyboard
from bot.services.news_fetcher import get_news_fetcher

router = Router()


def _admin_only(user_id: int) -> bool:
    return settings.admin_user_id == 0 or user_id == settings.admin_user_id


# ────────────── Commands ──────────────

@router.message(Command("admin"))
async def cmd_admin(message: Message) -> None:
    if not _admin_only(message.from_user.id):
        return
    await message.answer(
        "\U0001F916 <b>AI Agent Control Panel</b>",
        reply_markup=get_main_menu(),
        parse_mode="HTML",
    )


@router.message(Command("status"))
async def cmd_status(message: Message) -> None:
    if not _admin_only(message.from_user.id):
        return
    text = await _build_status_text()
    await message.answer(text, parse_mode="HTML")


@router.message(Command("post"))
async def cmd_post_now(message: Message) -> None:
    if not _admin_only(message.from_user.id):
        return
    channels = await get_channels(active_only=True)
    if not channels:
        await message.answer("\u26A0\uFE0F \u041D\u0435\u0442 \u0430\u043A\u0442\u0438\u0432\u043D\u044B\u0445 \u043A\u0430\u043D\u0430\u043B\u043E\u0432. \u0414\u043E\u0431\u0430\u0432\u044C\u0442\u0435 \u0447\u0435\u0440\u0435\u0437 /addchannel @username")
        return
    await message.answer("\u23F3 \u0413\u0435\u043D\u0435\u0440\u0438\u0440\u0443\u044E \u0438 \u043F\u0443\u0431\u043B\u0438\u043A\u0443\u044E \u043F\u043E\u0441\u0442...")
    await content_creator.run()
    await message.answer("\u2705 \u0413\u043E\u0442\u043E\u0432\u043E!")


@router.message(Command("draft"))
async def cmd_draft(message: Message) -> None:
    if not _admin_only(message.from_user.id):
        return
    channels = await get_channels(active_only=True)
    if not channels:
        await message.answer("\u26A0\uFE0F \u041D\u0435\u0442 \u0430\u043A\u0442\u0438\u0432\u043D\u044B\u0445 \u043A\u0430\u043D\u0430\u043B\u043E\u0432.")
        return
    ch = channels[0]
    await message.answer("\u23F3 Генерирую черновик...")
    draft = await content_creator.create_draft(ch["username"])
    if draft:
        from bot.database.db import get_posts
        posts = await get_posts(channel_id=ch["id"], status="draft", limit=1)
        if posts:
            post_id = posts[0]["id"]
            from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
            kb = InlineKeyboardMarkup(inline_keyboard=[
                [
                    InlineKeyboardButton(text="\u2705 Опубликовать", callback_data=f"draft:publish:{post_id}"),
                    InlineKeyboardButton(text="\U0001F504 Переделать", callback_data=f"draft:regen:{post_id}"),
                ],
                [InlineKeyboardButton(text="\u274C Удалить", callback_data=f"draft:delete:{post_id}")],
            ])
            await message.answer(
                f"\U0001F4DD <b>Черновик #{post_id}</b> для {ch['username']}:\n\n{draft[:3500]}",
                parse_mode="HTML",
                reply_markup=kb,
            )
        else:
            await message.answer(f"\U0001F4DD <b>Черновик для {ch['username']}:</b>\n\n{draft}", parse_mode="HTML")
    else:
        await message.answer("\u274C Не удалось сгенерировать.")


@router.message(Command("scan"))
async def cmd_scan(message: Message) -> None:
    """Deep scan a channel: posts, views, topics, style."""
    if not _admin_only(message.from_user.id):
        return
    args = message.text.split()
    if len(args) < 2:
        await message.answer(
            "\u2139\uFE0F Использование: /scan @channel [кол-во постов]\n"
            "Пример: /scan @Crypto_ProfitsRU 50"
        )
        return
    channel = args[1]
    limit = int(args[2]) if len(args) > 2 and args[2].isdigit() else 50

    await message.answer(f"\U0001F50D Сканирую {channel} (последние {limit} постов)...")

    from bot.userbot.actions import scan_channel_posts
    from bot.database.db import update_channel, get_channel_by_username

    data = await scan_channel_posts(channel, limit=limit)
    if not data:
        await message.answer("\u274C Не удалось просканировать канал. Проверьте username.")
        return

    # Save channel info to DB if it's our channel
    existing = await get_channel_by_username(channel)
    if existing:
        await update_channel(
            channel,
            title=data.get("title", ""),
            description=data.get("about", "")[:500],
        )

    lines = [
        f"\U0001F4CA <b>Аналитика канала {channel}:</b>\n",
        f"\U0001F4CC Название: <b>{data.get('title', '?')}</b>",
        f"\U0001F465 Подписчики: <b>{data.get('members', 0):,}</b>",
        f"\U0001F4DD Описание: {(data.get('about') or 'нет')[:200]}",
        f"\n\U0001F4CA <b>Статистика постов ({data.get('total_posts_scanned', 0)} шт.):</b>",
        f"  \U0001F441 Среднее просмотров: <b>{data.get('avg_views', 0):,}</b>",
        f"  \U0001F4CF Средняя длина поста: <b>{data.get('avg_post_length', 0)}</b> символов",
    ]

    posts = data.get("posts", [])
    if posts:
        top_posts = sorted(posts, key=lambda p: p.get("views", 0), reverse=True)[:3]
        lines.append("\n\U0001F525 <b>Топ-3 по просмотрам:</b>")
        for i, p in enumerate(top_posts, 1):
            title = p["text"][:80].replace("<", "&lt;").replace("\n", " ")
            lines.append(f"  {i}. [{p['views']:,} \U0001F441] {title}...")

        lines.append(f"\n\U0001F4C5 <b>Последние 5 тем:</b>")
        for p in posts[:5]:
            title = p["text"][:100].replace("<", "&lt;").replace("\n", " ")
            date_str = p.get("date", "")[:10]
            lines.append(f"  \u2022 [{date_str}] {title}...")

    if existing:
        lines.append("\n\u2705 Данные канала обновлены в базе.")

    await message.answer("\n".join(lines), parse_mode="HTML")


@router.message(Command("channels"))
async def cmd_channels(message: Message) -> None:
    if not _admin_only(message.from_user.id):
        return
    channels = await get_channels(active_only=False)
    if not channels:
        await message.answer("\U0001F4E1 \u041D\u0435\u0442 \u043A\u0430\u043D\u0430\u043B\u043E\u0432. \u0414\u043E\u0431\u0430\u0432\u044C\u0442\u0435: /addchannel @username")
        return
    lines = ["\U0001F4E1 <b>\u041C\u043E\u0438 \u043A\u0430\u043D\u0430\u043B\u044B:</b>\n"]
    for ch in channels:
        status = "\u2705" if ch["is_active"] else "\u274C"
        lines.append(f"{status} {ch['username']} — {ch.get('title', '')}")
    await message.answer("\n".join(lines), parse_mode="HTML")


@router.message(Command("addchannel"))
async def cmd_add_channel(message: Message) -> None:
    if not _admin_only(message.from_user.id):
        return
    args = message.text.split()
    if len(args) < 2:
        await message.answer("\u2139\uFE0F \u0418\u0441\u043F\u043E\u043B\u044C\u0437\u043E\u0432\u0430\u043D\u0438\u0435: /addchannel @ch1 @ch2 ...")
        return
    added = []
    for username in args[1:]:
        username = username.strip()
        if username:
            await add_channel(username)
            added.append(username)
    await message.answer(f"\u2705 \u041A\u0430\u043D\u0430\u043B\u044B \u0434\u043E\u0431\u0430\u0432\u043B\u0435\u043D\u044B: {', '.join(added)}")


@router.message(Command("addtarget"))
async def cmd_add_target(message: Message) -> None:
    if not _admin_only(message.from_user.id):
        return
    args = message.text.split()
    if len(args) < 2:
        await message.answer("\u2139\uFE0F \u0418\u0441\u043F\u043E\u043B\u044C\u0437\u043E\u0432\u0430\u043D\u0438\u0435: /addtarget @ch1 @ch2 ...")
        return
    added = []
    for username in args[1:]:
        username = username.strip()
        if username:
            await add_target_channel(username)
            added.append(username)
    await message.answer(f"\u2705 \u0426\u0435\u043B\u0435\u0432\u044B\u0435 \u043A\u0430\u043D\u0430\u043B\u044B \u0434\u043E\u0431\u0430\u0432\u043B\u0435\u043D\u044B: {', '.join(added)}")


@router.message(Command("setupchannel"))
async def cmd_setup_channel(message: Message) -> None:
    """Set up channel profile (description) via Telethon. Requires admin rights."""
    if not _admin_only(message.from_user.id):
        return
    channels = await get_channels(active_only=True)
    if not channels:
        await message.answer("\u26A0\uFE0F Нет каналов. Добавьте через /addchannel @username")
        return

    await message.answer("\u23F3 Настраиваю профили каналов...")

    from bot.userbot.actions import update_channel_profile, get_channel_info
    from bot.services.news_fetcher import get_news_fetcher

    fetcher = get_news_fetcher()
    market = await fetcher.get_market()

    results = []
    for ch in channels:
        username = ch["username"]
        info = await get_channel_info(username)
        current_about = info.get("about", "") if info else ""
        members = info.get("members", 0) if info else 0

        new_about = (
            "🚀 Крипто, DeFi, Web3 — всё важное из мира блокчейна\n"
            "📰 Новости и аналитика\n"
            "💡 Обзоры проектов\n"
            "📊 Тренды и on-chain данные\n"
            "🪂 Airdrop-гайды\n\n"
            "BTC • ETH • SOL • TON • DeFi • NFT\n\n"
            "По рекламе → ЛС админу"
        )

        ok = await update_channel_profile(username, about=new_about)
        if ok:
            results.append(f"\u2705 {username} — описание обновлено")
        else:
            results.append(
                f"\u274C {username} — не удалось обновить. "
                f"Убедитесь что vanessa — админ канала с правом редактирования."
            )

    await message.answer(
        "\U0001F4DD <b>Настройка каналов:</b>\n\n" + "\n".join(results),
        parse_mode="HTML",
    )


@router.message(Command("targets"))
async def cmd_targets(message: Message) -> None:
    if not _admin_only(message.from_user.id):
        return
    targets = await get_target_channels(active_only=False)
    if not targets:
        await message.answer("\U0001F3AF \u041D\u0435\u0442 \u0446\u0435\u043B\u0435\u0432\u044B\u0445 \u043A\u0430\u043D\u0430\u043B\u043E\u0432. \u0414\u043E\u0431\u0430\u0432\u044C\u0442\u0435: /addtarget @channel")
        return
    lines = ["\U0001F3AF <b>\u0426\u0435\u043B\u0435\u0432\u044B\u0435 \u043A\u0430\u043D\u0430\u043B\u044B (\u043A\u043E\u043C\u043C\u0435\u043D\u0442\u044B):</b>\n"]
    for t in targets:
        status = "\u2705" if t["is_active"] else "\u274C"
        lines.append(f"{status} {t['username']} (priority: {t['priority']})")
    await message.answer("\n".join(lines), parse_mode="HTML")


@router.message(Command("drafts"))
async def cmd_drafts(message: Message) -> None:
    """Show pending drafts awaiting approval."""
    if not _admin_only(message.from_user.id):
        return
    from bot.database.db import get_pending_drafts
    drafts = await get_pending_drafts(limit=5)
    if not drafts:
        await message.answer("\U0001F4DD Нет черновиков на ревью.")
        return

    for d in drafts:
        from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [
                InlineKeyboardButton(text="\u2705 Опубликовать", callback_data=f"draft:publish:{d['id']}"),
                InlineKeyboardButton(text="\U0001F504 Переделать", callback_data=f"draft:regen:{d['id']}"),
            ],
            [InlineKeyboardButton(text="\u274C Удалить", callback_data=f"draft:delete:{d['id']}")],
        ])
        text = (
            f"\U0001F4DD <b>Черновик #{d['id']}</b> для {d['channel_username']}\n\n"
            f"{d['content'][:3500]}"
        )
        await message.answer(text, parse_mode="HTML", reply_markup=kb)


@router.message(Command("adscan"))
async def cmd_ad_scan(message: Message) -> None:
    """Manually trigger advertiser discovery."""
    if not _admin_only(message.from_user.id):
        return
    await message.answer("\U0001F50D Ищу рекламодателей...")
    try:
        await ad_hunter.discover()
        advs = await get_advertisers(limit=5)
        if advs:
            names = ", ".join(f"@{a['username']}" for a in advs[:5])
            await message.answer(f"\u2705 Поиск завершён! Последние: {names}\n\nСм. /ads")
        else:
            await message.answer("\u2705 Поиск завершён. Пока никого не нашёл — нужны target-каналы (/addtarget)")
    except Exception as e:
        await message.answer(f"\u274C Ошибка: {e}")


@router.message(Command("ads"))
async def cmd_ads(message: Message) -> None:
    if not _admin_only(message.from_user.id):
        return
    advs = await get_advertisers(limit=20)
    if not advs:
        await message.answer("\U0001F4B0 \u041D\u0435\u0442 \u0440\u0435\u043A\u043B\u0430\u043C\u043E\u0434\u0430\u0442\u0435\u043B\u0435\u0439 \u0432 \u0431\u0430\u0437\u0435.")
        return
    status_emoji = {"found": "\U0001F50D", "contacted": "\u2709\uFE0F", "replied": "\U0001F4AC", "deal": "\u2705", "rejected": "\u274C", "ignored": "\u2B55"}
    lines = ["\U0001F4B0 <b>\u0420\u0435\u043A\u043B\u0430\u043C\u043E\u0434\u0430\u0442\u0435\u043B\u0438:</b>\n"]
    for a in advs:
        emoji = status_emoji.get(a["status"], "\u2753")
        lines.append(f"{emoji} @{a['username']} — {a['status']}")
    await message.answer("\n".join(lines), parse_mode="HTML")


@router.message(Command("logs"))
async def cmd_logs(message: Message) -> None:
    if not _admin_only(message.from_user.id):
        return
    logs = await get_agent_logs(limit=15)
    if not logs:
        await message.answer("\U0001F4DD \u041B\u043E\u0433\u0438 \u043F\u0443\u0441\u0442\u044B.")
        return
    lines = ["\U0001F4DD <b>\u041F\u043E\u0441\u043B\u0435\u0434\u043D\u0438\u0435 \u0434\u0435\u0439\u0441\u0442\u0432\u0438\u044F:</b>\n"]
    for lg in logs:
        ts = datetime.fromtimestamp(lg["created_at"]).strftime("%H:%M")
        ok = "\u2705" if lg["success"] else "\u274C"
        lines.append(f"{ok} [{ts}] <b>{lg['agent_name']}</b>: {lg['action']} — {lg['details'][:80]}")
    await message.answer("\n".join(lines), parse_mode="HTML")


@router.message(Command("testdm"))
async def cmd_test_dm(message: Message) -> None:
    """Preview an outreach DM without actually sending it."""
    if not _admin_only(message.from_user.id):
        return
    args = message.text.split()
    if len(args) < 2:
        await message.answer(
            "\u2139\uFE0F Использование: /testdm @channel_username\n"
            "Сгенерирует пример DM-сообщения для рекламодателя (без отправки)."
        )
        return
    target = args[1]
    await message.answer("\u23F3 Генерирую пример DM...")
    try:
        preview = await ad_hunter.preview_outreach(target)
        if preview:
            await message.answer(
                f"\U0001F4E8 <b>Превью DM для {target}:</b>\n\n{preview}",
                parse_mode="HTML",
            )
        else:
            await message.answer("\u274C Не удалось сгенерировать. Проверьте username канала.")
    except Exception as e:
        await message.answer(f"\u274C Ошибка: {e}")


@router.message(Command("alpha"))
async def cmd_alpha(message: Message) -> None:
    """Show recently discovered projects."""
    if not _admin_only(message.from_user.id):
        return
    from bot.database.db import get_recent_projects
    projects = await get_recent_projects(limit=15)
    if not projects:
        await message.answer("\U0001F50D Проектов пока нет. Alpha Scout найдёт их автоматически или запустите /alphascan")
        return
    cat_emoji = {"new_coin": "\U0001FA99", "defi": "\U0001F4B0", "airdrop": "\U0001F4E6", "testnet": "\U0001F9EA", "launch": "\U0001F680"}
    lines = ["\U0001F50D <b>Последние найденные проекты:</b>\n"]
    for p in projects:
        emoji = cat_emoji.get(p["category"], "\U0001F4A1")
        reviewed = "\u2705" if p["reviewed"] else "\u23F3"
        posted = " \U0001F4E2" if p["posted"] else ""
        lines.append(f"{reviewed}{emoji} <b>{p['name']}</b> ({p.get('symbol', '')}) — {p['category']}{posted}")
    lines.append(f"\n\U0001F4CA Всего: {len(projects)} проектов")
    lines.append("\u2139\uFE0F /review <coin_id> — сгенерировать обзор")
    await message.answer("\n".join(lines), parse_mode="HTML")


@router.message(Command("alphascan"))
async def cmd_alpha_scan(message: Message) -> None:
    """Manually trigger Alpha Scout fetch phase."""
    if not _admin_only(message.from_user.id):
        return
    await message.answer("\U0001F50D Сканирую новые проекты...")
    try:
        await alpha_scout._phase_fetch()
        from bot.database.db import get_recent_projects
        projects = await get_recent_projects(limit=5)
        names = ", ".join(p["name"] for p in projects[:5])
        await message.answer(f"\u2705 Сканирование завершено!\nПоследние: {names}\n\nСм. /alpha")
    except Exception as e:
        await message.answer(f"\u274C Ошибка: {e}")


@router.message(Command("review"))
async def cmd_review(message: Message) -> None:
    """Generate a review draft for a specific project."""
    if not _admin_only(message.from_user.id):
        return
    args = message.text.split(maxsplit=1)
    if len(args) < 2:
        await message.answer(
            "\u2139\uFE0F Использование: /review <coin_id>\n"
            "Пример: /review bitcoin\n"
            "Пример: /review solana\n\n"
            "coin_id — ID из CoinGecko (см. /alpha)"
        )
        return
    coin_id = args[1].strip().lower()
    await message.answer(f"\u23F3 Генерирую обзор для <b>{coin_id}</b>...", parse_mode="HTML")
    try:
        review = await alpha_scout.create_review_draft(coin_id)
        if review:
            await message.answer(
                f"\U0001F4DD <b>Обзор {coin_id}:</b>\n\n{review}",
                parse_mode="HTML",
            )
        else:
            await message.answer(f"\u274C Не удалось сгенерировать обзор для {coin_id}. Проверьте ID на CoinGecko.")
    except Exception as e:
        await message.answer(f"\u274C Ошибка: {e}")


@router.message(Command("pause"))
async def cmd_pause(message: Message) -> None:
    if not _admin_only(message.from_user.id):
        return
    args = message.text.split()
    if len(args) < 2:
        for name in ALL_AGENTS:
            pause_agent(name)
        await message.answer("\u23F8 \u0412\u0441\u0435 \u0430\u0433\u0435\u043D\u0442\u044B \u043D\u0430 \u043F\u0430\u0443\u0437\u0435.")
    else:
        name = args[1]
        if pause_agent(name):
            await message.answer(f"\u23F8 \u0410\u0433\u0435\u043D\u0442 {name} \u043D\u0430 \u043F\u0430\u0443\u0437\u0435.")
        else:
            await message.answer(f"\u274C \u0410\u0433\u0435\u043D\u0442 {name} \u043D\u0435 \u043D\u0430\u0439\u0434\u0435\u043D.")


@router.message(Command("resume"))
async def cmd_resume(message: Message) -> None:
    if not _admin_only(message.from_user.id):
        return
    args = message.text.split()
    if len(args) < 2:
        for name in ALL_AGENTS:
            resume_agent(name)
        await message.answer("\u25B6\uFE0F \u0412\u0441\u0435 \u0430\u0433\u0435\u043D\u0442\u044B \u0432\u043E\u0437\u043E\u0431\u043D\u043E\u0432\u043B\u0435\u043D\u044B.")
    else:
        name = args[1]
        if resume_agent(name):
            await message.answer(f"\u25B6\uFE0F \u0410\u0433\u0435\u043D\u0442 {name} \u0432\u043E\u0437\u043E\u0431\u043D\u043E\u0432\u043B\u0451\u043D.")
        else:
            await message.answer(f"\u274C \u0410\u0433\u0435\u043D\u0442 {name} \u043D\u0435 \u043D\u0430\u0439\u0434\u0435\u043D.")


@router.message(Command("news"))
async def cmd_news(message: Message) -> None:
    if not _admin_only(message.from_user.id):
        return
    await message.answer("\u23F3 Загружаю свежие новости...")
    fetcher = get_news_fetcher()
    fetcher.invalidate_cache()
    news = await fetcher.get_news(limit=10)
    if not news:
        await message.answer("\u26A0\uFE0F Не удалось загрузить новости. Проверьте интернет.")
        return
    lines = ["\U0001F4F0 <b>Свежие крипто-новости:</b>\n"]
    for i, item in enumerate(news[:10], 1):
        lines.append(f"{i}. <b>[{item.source}]</b> {item.title[:120]}")
    await message.answer("\n".join(lines), parse_mode="HTML")


@router.message(Command("market"))
async def cmd_market(message: Message) -> None:
    if not _admin_only(message.from_user.id):
        return
    await message.answer("\u23F3 Загружаю рыночные данные...")
    fetcher = get_news_fetcher()
    market = await fetcher.get_market()
    if not market or market.total_market_cap_usd == 0:
        await message.answer("\u26A0\uFE0F Не удалось загрузить данные рынка.")
        return
    cap_b = market.total_market_cap_usd / 1e9
    vol_b = market.total_volume_24h_usd / 1e9
    lines = [
        "\U0001F4CA <b>Крипторынок сейчас:</b>\n",
        f"\U0001F4B0 Капитализация: <b>${cap_b:,.0f}B</b>",
        f"\U0001F4C8 Объём 24ч: <b>${vol_b:,.0f}B</b>",
        f"\u20BF BTC доминация: <b>{market.btc_dominance}%</b>",
        f"\U0001F4A1 Активных крипто: <b>{market.active_cryptos:,}</b>",
    ]
    if market.trending_coins:
        lines.append("\n\U0001F525 <b>Тренды CoinGecko:</b>")
        for c in market.trending_coins[:7]:
            rank = f"#{c['market_cap_rank']}" if c.get("market_cap_rank") else ""
            lines.append(f"  \u2022 {c['name']} ({c['symbol']}) {rank}")
    await message.answer("\n".join(lines), parse_mode="HTML")


@router.message(Command("schedule"))
async def cmd_schedule(message: Message) -> None:
    if not _admin_only(message.from_user.id):
        return
    sched = get_scheduler()
    if not sched:
        await message.answer("\u26A0\uFE0F \u041F\u043B\u0430\u043D\u0438\u0440\u043E\u0432\u0449\u0438\u043A \u043D\u0435 \u0437\u0430\u043F\u0443\u0449\u0435\u043D.")
        return
    jobs = sched.get_jobs()
    lines = ["\u23F0 <b>\u0420\u0430\u0441\u043F\u0438\u0441\u0430\u043D\u0438\u0435:</b>\n"]
    for job in jobs:
        next_run = job.next_run_time.strftime("%d.%m %H:%M") if job.next_run_time else "N/A"
        lines.append(f"\u2022 <b>{job.name}</b> — \u0441\u043B\u0435\u0434. \u0437\u0430\u043F\u0443\u0441\u043A: {next_run}")
    await message.answer("\n".join(lines), parse_mode="HTML")


# ────────────── Voice Control (vanessa as assistant) ──────────────

@router.message(Command("say"))
async def cmd_say(message: Message) -> None:
    """Send a message through vanessa: /say @user Hello!"""
    if not _admin_only(message.from_user.id):
        return
    parts = (message.text or "").split(maxsplit=2)
    if len(parts) < 3:
        await message.answer(
            "\u2139\uFE0F Использование:\n"
            "<code>/say @username Привет, как дела?</code>\n"
            "<code>/say @channel_name Текст поста</code>",
            parse_mode="HTML",
        )
        return

    target = parts[1]
    text = parts[2]

    from bot.userbot.actions import send_dm
    msg_id = await send_dm(target, text)
    if msg_id:
        await message.answer(f"\u2705 vanessa отправила сообщение → {target}")
    else:
        await message.answer(f"\u274C Не удалось отправить → {target}")


@router.message(Command("sayai"))
async def cmd_say_ai(message: Message) -> None:
    """AI-generated message through vanessa: /sayai @user тема сообщения"""
    if not _admin_only(message.from_user.id):
        return
    parts = (message.text or "").split(maxsplit=2)
    if len(parts) < 3:
        await message.answer(
            "\u2139\uFE0F Использование:\n"
            "<code>/sayai @username Спросить про коллаб</code>\n"
            "vanessa напишет от себя по ИИ-генерации",
            parse_mode="HTML",
        )
        return

    target = parts[1]
    instruction = parts[2]
    await message.answer(f"\u23F3 Генерирую сообщение для {target}...")

    try:
        from bot.services.factory import get_provider
        provider = get_provider(settings.default_model)
        messages = [
            {"role": "user", "content": (
                "You are vanessa — a friendly crypto enthusiast and channel manager. "
                "Write a Telegram DM based on the instruction below.\n"
                "Write in Russian unless told otherwise. Be natural, friendly, brief.\n"
                "Output ONLY the message text.\n\n"
                f"Recipient: {target}\n"
                f"Instruction: {instruction}"
            )},
        ]
        generated = ""
        async for chunk in provider.generate_stream(messages):
            generated += chunk

        if not generated.strip():
            await message.answer("\u274C Не удалось сгенерировать.")
            return

        from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="\u2705 Отправить",
                    callback_data=f"vanessa:send:{target}",
                ),
                InlineKeyboardButton(
                    text="\U0001F504 Переделать",
                    callback_data=f"vanessa:regen:{target}",
                ),
            ],
            [InlineKeyboardButton(text="\u274C Отмена", callback_data="vanessa:cancel")],
        ])
        _pending_messages[target] = {"text": generated.strip(), "instruction": instruction}
        await message.answer(
            f"\U0001F4AC <b>Сообщение для {target}:</b>\n\n<i>{generated.strip()}</i>",
            parse_mode="HTML",
            reply_markup=kb,
        )
    except Exception as e:
        await message.answer(f"\u274C Ошибка: {e}")


@router.message(Command("dmlog"))
async def cmd_dm_log(message: Message) -> None:
    """Show recent DMs sent/received by vanessa."""
    if not _admin_only(message.from_user.id):
        return
    logs = await get_agent_logs(limit=20)
    dm_logs = [l for l in logs if "DM" in l.get("details", "") or "outreach" in l.get("action", "")]
    if not dm_logs:
        await message.answer("\U0001F4EC Нет DM-логов.")
        return
    lines = ["\U0001F4EC <b>Последние DM:</b>\n"]
    for lg in dm_logs[:10]:
        ts = datetime.fromtimestamp(lg["created_at"]).strftime("%H:%M")
        emoji = "\u2705" if lg["success"] else "\u274C"
        lines.append(f"{emoji} {ts} — {lg['details'][:100]}")
    await message.answer("\n".join(lines), parse_mode="HTML")


_pending_messages: dict[str, dict] = {}


# ────────────── Voice Message Handler ──────────────

@router.message(F.voice)
async def handle_voice(message: Message) -> None:
    """Process voice messages from admin — transcribe and execute."""
    if not _admin_only(message.from_user.id):
        return

    await message.answer("\U0001F3A4 Распознаю голос...")

    from bot.services.voice import transcribe_voice, parse_intent

    text = await transcribe_voice(message.bot, message.voice.file_id)
    if not text:
        await message.answer("\u274C Не удалось распознать голос. Проверьте GROQ_API_KEY.")
        return

    await message.answer(f"\U0001F4AC Распознано: <i>{text}</i>", parse_mode="HTML")

    intent = await parse_intent(text)
    action = intent.get("action", "OTHER")
    target = intent.get("target", "")
    msg_text = intent.get("message", "")

    if action == "SEND_DM" and target:
        if not target.startswith("@"):
            target = f"@{target}"
        from bot.services.factory import get_provider
        provider = get_provider(settings.default_model)
        gen_messages = [
            {"role": "user", "content": (
                "You are vanessa — a friendly person on Telegram. "
                "Write a natural DM in Russian based on the instruction.\n"
                "Output ONLY the message text.\n\n"
                f"Recipient: {target}\n"
                f"What to say: {msg_text}"
            )},
        ]
        generated = ""
        async for chunk in provider.generate_stream(gen_messages):
            generated += chunk

        if generated.strip():
            from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
            kb = InlineKeyboardMarkup(inline_keyboard=[
                [
                    InlineKeyboardButton(text="\u2705 Отправить", callback_data=f"vanessa:send:{target}"),
                    InlineKeyboardButton(text="\U0001F504 Переделать", callback_data=f"vanessa:regen:{target}"),
                ],
                [InlineKeyboardButton(text="\u274C Отмена", callback_data="vanessa:cancel")],
            ])
            _pending_messages[target] = {"text": generated.strip(), "instruction": msg_text}
            await message.answer(
                f"\U0001F4AC <b>Сообщение для {target}:</b>\n\n<i>{generated.strip()}</i>",
                parse_mode="HTML",
                reply_markup=kb,
            )
        else:
            await message.answer("\u274C Не удалось сгенерировать сообщение.")

    elif action == "CREATE_POST":
        channels = await get_channels(active_only=True)
        if not channels:
            await message.answer("\u26A0\uFE0F Нет активных каналов.")
            return
        await message.answer("\u23F3 Генерирую черновик...")
        draft = await content_creator.create_draft(channels[0]["username"])
        if draft:
            from bot.database.db import get_posts
            posts = await get_posts(channel_id=channels[0]["id"], status="draft", limit=1)
            if posts:
                post_id = posts[0]["id"]
                from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
                kb = InlineKeyboardMarkup(inline_keyboard=[
                    [
                        InlineKeyboardButton(text="\u2705 Опубликовать", callback_data=f"draft:publish:{post_id}"),
                        InlineKeyboardButton(text="\U0001F504 Переделать", callback_data=f"draft:regen:{post_id}"),
                    ],
                    [InlineKeyboardButton(text="\u274C Удалить", callback_data=f"draft:delete:{post_id}")],
                ])
                await message.answer(
                    f"\U0001F4DD <b>Черновик #{post_id}:</b>\n\n{draft[:3500]}",
                    parse_mode="HTML",
                    reply_markup=kb,
                )
            else:
                await message.answer(f"\U0001F4DD Черновик:\n\n{draft[:3500]}")

    elif action == "CHECK_STATUS":
        text = await _build_status_text()
        await message.answer(text, parse_mode="HTML")

    elif action == "CHECK_NEWS":
        fetcher = get_news_fetcher()
        fetcher.invalidate_cache()
        news = await fetcher.get_news(limit=10)
        if news:
            lines = ["\U0001F4F0 <b>Свежие новости:</b>\n"]
            for i, item in enumerate(news[:10], 1):
                lines.append(f"{i}. <b>[{item.source}]</b> {item.title[:120]}")
            await message.answer("\n".join(lines), parse_mode="HTML")
        else:
            await message.answer("\u26A0\uFE0F Не удалось загрузить новости.")

    elif action == "CHECK_MARKET":
        fetcher = get_news_fetcher()
        market = await fetcher.get_market()
        if market and market.total_market_cap_usd > 0:
            lines = [
                "\U0001F4CA <b>Рынок:</b>\n",
                f"Market Cap: <b>${market.total_market_cap_usd / 1e9:.0f}B</b>",
                f"BTC Dominance: <b>{market.btc_dominance:.1f}%</b>",
            ]
            if market.prices:
                lines.append("\n<b>Курсы:</b>")
                for sym, data in list(market.prices.items())[:8]:
                    price = data.get("usd", 0)
                    change = data.get("usd_24h_change", 0)
                    arrow = "\U0001F7E2" if change >= 0 else "\U0001F534"
                    lines.append(f"{arrow} {sym.upper()}: ${price:,.2f} ({change:+.1f}%)")
            await message.answer("\n".join(lines), parse_mode="HTML")
        else:
            await message.answer("\u26A0\uFE0F Не удалось загрузить данные.")

    elif action == "SEARCH_ADS":
        await message.answer("\U0001F50D Запускаю поиск рекламодателей...")
        await ad_hunter.discover()
        await message.answer("\u2705 Поиск завершён! Смотри /ads")

    elif action == "ALPHA_SCAN":
        await message.answer("\U0001F52C Запускаю Alpha Scout...")
        await alpha_scout.run()
        await message.answer("\u2705 Сканирование завершено! Смотри /alpha")

    else:
        await message.answer(
            f"\U0001F914 Не совсем понял. Вот что я услышал:\n\n<i>{text}</i>\n\n"
            "Попробуй сказать чётче, например:\n"
            "• «Напиши Васе что завтра созвон»\n"
            "• «Сделай пост про биткоин»\n"
            "• «Покажи рынок»\n"
            "• «Найди рекламодателей»",
            parse_mode="HTML",
        )


# ────────────── Vanessa Voice Callbacks ──────────────

@router.callback_query(F.data.startswith("vanessa:send:"))
async def cb_vanessa_send(callback: CallbackQuery) -> None:
    if not _admin_only(callback.from_user.id):
        return
    target = callback.data.split(":", 2)[2]
    pending = _pending_messages.pop(target, None)
    if not pending:
        await callback.answer("\u274C Сообщение не найдено")
        return

    from bot.userbot.actions import send_dm
    msg_id = await send_dm(target, pending["text"])
    await callback.message.edit_reply_markup(reply_markup=None)
    if msg_id:
        await callback.message.reply(f"\u2705 vanessa отправила → {target}")
    else:
        await callback.message.reply(f"\u274C Не удалось отправить → {target}")
    await callback.answer()


@router.callback_query(F.data.startswith("vanessa:regen:"))
async def cb_vanessa_regen(callback: CallbackQuery) -> None:
    if not _admin_only(callback.from_user.id):
        return
    target = callback.data.split(":", 2)[2]
    pending = _pending_messages.get(target)
    if not pending:
        await callback.answer("\u274C Сообщение не найдено")
        return

    await callback.answer("\U0001F504 Генерирую...")
    try:
        from bot.services.factory import get_provider
        provider = get_provider(settings.default_model)
        messages = [
            {"role": "user", "content": (
                "You are vanessa — a friendly crypto enthusiast and channel manager. "
                "Write a Telegram DM based on the instruction below.\n"
                "Write in Russian unless told otherwise. Be natural, friendly, brief.\n"
                "Output ONLY the message text.\n\n"
                f"Recipient: {target}\n"
                f"Instruction: {pending['instruction']}"
            )},
        ]
        generated = ""
        async for chunk in provider.generate_stream(messages):
            generated += chunk

        if generated.strip():
            _pending_messages[target]["text"] = generated.strip()
            from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
            kb = InlineKeyboardMarkup(inline_keyboard=[
                [
                    InlineKeyboardButton(text="\u2705 Отправить", callback_data=f"vanessa:send:{target}"),
                    InlineKeyboardButton(text="\U0001F504 Переделать", callback_data=f"vanessa:regen:{target}"),
                ],
                [InlineKeyboardButton(text="\u274C Отмена", callback_data="vanessa:cancel")],
            ])
            await callback.message.edit_text(
                f"\U0001F4AC <b>Новый вариант для {target}:</b>\n\n<i>{generated.strip()}</i>",
                parse_mode="HTML",
                reply_markup=kb,
            )
    except Exception as e:
        await callback.message.reply(f"\u274C Ошибка: {e}")


@router.callback_query(F.data == "vanessa:cancel")
async def cb_vanessa_cancel(callback: CallbackQuery) -> None:
    if not _admin_only(callback.from_user.id):
        return
    _pending_messages.clear()
    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.message.reply("\u274C Отменено")
    await callback.answer()


# ────────────── Draft Approval Callbacks ──────────────

@router.callback_query(F.data.startswith("draft:publish:"))
async def cb_draft_publish(callback: CallbackQuery) -> None:
    if not _admin_only(callback.from_user.id):
        return
    post_id = int(callback.data.split(":")[2])
    await callback.answer("\u23F3 Публикую...")
    ok = await content_creator.publish_post(post_id)
    if ok:
        await callback.message.edit_reply_markup(reply_markup=None)
        await callback.message.reply("\u2705 Опубликовано!")
    else:
        await callback.message.reply("\u274C Ошибка публикации")


@router.callback_query(F.data.startswith("draft:regen:"))
async def cb_draft_regen(callback: CallbackQuery) -> None:
    if not _admin_only(callback.from_user.id):
        return
    post_id = int(callback.data.split(":")[2])
    await callback.answer("\U0001F504 Генерирую новый вариант...")
    new_content = await content_creator.regenerate_draft(post_id)
    if new_content:
        from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [
                InlineKeyboardButton(text="\u2705 Опубликовать", callback_data=f"draft:publish:{post_id}"),
                InlineKeyboardButton(text="\U0001F504 Переделать", callback_data=f"draft:regen:{post_id}"),
            ],
            [InlineKeyboardButton(text="\u274C Удалить", callback_data=f"draft:delete:{post_id}")],
        ])
        await callback.message.edit_text(
            f"\U0001F4DD <b>Новый вариант</b>\n<code>ID: {post_id}</code>\n\n{new_content[:3500]}",
            parse_mode="HTML",
            reply_markup=kb,
        )
    else:
        await callback.message.reply("\u274C Не удалось сгенерировать")


@router.callback_query(F.data.startswith("draft:delete:"))
async def cb_draft_delete(callback: CallbackQuery) -> None:
    if not _admin_only(callback.from_user.id):
        return
    post_id = int(callback.data.split(":")[2])
    from bot.database.db import update_post_status
    await update_post_status(post_id, "failed")
    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.message.reply("\U0001F5D1 Черновик удалён")
    await callback.answer()


# ────────────── Callbacks ──────────────

@router.callback_query(F.data == "admin:menu")
async def cb_menu(callback: CallbackQuery) -> None:
    if not _admin_only(callback.from_user.id):
        return
    await callback.message.edit_text(
        "\U0001F916 <b>AI Agent Control Panel</b>",
        reply_markup=get_main_menu(),
        parse_mode="HTML",
    )
    await callback.answer()


@router.callback_query(F.data == "admin:status")
async def cb_status(callback: CallbackQuery) -> None:
    if not _admin_only(callback.from_user.id):
        return
    text = await _build_status_text()
    await callback.message.edit_text(text, parse_mode="HTML", reply_markup=get_agents_keyboard())
    await callback.answer()


@router.callback_query(F.data.startswith("agent:pause:"))
async def cb_pause_agent(callback: CallbackQuery) -> None:
    if not _admin_only(callback.from_user.id):
        return
    name = callback.data.split(":")[-1]
    pause_agent(name)
    text = await _build_status_text()
    await callback.message.edit_text(text, parse_mode="HTML", reply_markup=get_agents_keyboard())
    await callback.answer(f"{name} paused")


@router.callback_query(F.data.startswith("agent:resume:"))
async def cb_resume_agent(callback: CallbackQuery) -> None:
    if not _admin_only(callback.from_user.id):
        return
    name = callback.data.split(":")[-1]
    resume_agent(name)
    text = await _build_status_text()
    await callback.message.edit_text(text, parse_mode="HTML", reply_markup=get_agents_keyboard())
    await callback.answer(f"{name} resumed")


@router.callback_query(F.data == "admin:pause_all")
async def cb_pause_all(callback: CallbackQuery) -> None:
    if not _admin_only(callback.from_user.id):
        return
    for name in ALL_AGENTS:
        pause_agent(name)
    await callback.message.edit_text(
        "\u23F8 <b>\u0412\u0441\u0435 \u0430\u0433\u0435\u043D\u0442\u044B \u043D\u0430 \u043F\u0430\u0443\u0437\u0435</b>",
        reply_markup=get_main_menu(),
        parse_mode="HTML",
    )
    await callback.answer()


@router.callback_query(F.data == "admin:resume_all")
async def cb_resume_all(callback: CallbackQuery) -> None:
    if not _admin_only(callback.from_user.id):
        return
    for name in ALL_AGENTS:
        resume_agent(name)
    await callback.message.edit_text(
        "\u25B6\uFE0F <b>\u0412\u0441\u0435 \u0430\u0433\u0435\u043D\u0442\u044B \u0437\u0430\u043F\u0443\u0449\u0435\u043D\u044B</b>",
        reply_markup=get_main_menu(),
        parse_mode="HTML",
    )
    await callback.answer()


@router.callback_query(F.data == "admin:logs")
async def cb_logs(callback: CallbackQuery) -> None:
    if not _admin_only(callback.from_user.id):
        return
    logs = await get_agent_logs(limit=10)
    if not logs:
        await callback.message.edit_text(
            "\U0001F4DD \u041B\u043E\u0433\u0438 \u043F\u0443\u0441\u0442\u044B.",
            reply_markup=get_main_menu(),
            parse_mode="HTML",
        )
    else:
        lines = ["\U0001F4DD <b>\u041F\u043E\u0441\u043B\u0435\u0434\u043D\u0438\u0435 \u0434\u0435\u0439\u0441\u0442\u0432\u0438\u044F:</b>\n"]
        for lg in logs:
            ts = datetime.fromtimestamp(lg["created_at"]).strftime("%H:%M")
            ok = "\u2705" if lg["success"] else "\u274C"
            lines.append(f"{ok} [{ts}] <b>{lg['agent_name']}</b>: {lg['action']}")
        lines.append("")
        await callback.message.edit_text(
            "\n".join(lines),
            reply_markup=get_main_menu(),
            parse_mode="HTML",
        )
    await callback.answer()


# For other callbacks we just acknowledge and redirect to menu
@router.callback_query(F.data.startswith("admin:"))
async def cb_generic_admin(callback: CallbackQuery) -> None:
    if not _admin_only(callback.from_user.id):
        return
    action = callback.data.split(":")[-1]
    await callback.answer(f"{action}: use /{action} command")


# ────────────── Helpers ──────────────

async def _build_status_text() -> str:
    posts = await get_posts_today()
    comments = await get_comments_today()
    dms = await get_dms_today()
    agents = get_agents_status()

    lines = [
        "\U0001F4CA <b>\u0421\u0442\u0430\u0442\u0443\u0441 \u0441\u0438\u0441\u0442\u0435\u043C\u044B</b>\n",
        f"<b>\u0421\u0435\u0433\u043E\u0434\u043D\u044F:</b>",
        f"  \U0001F4E2 \u041F\u043E\u0441\u0442\u044B: {posts}/{settings.daily_post_limit}",
        f"  \U0001F4AC \u041A\u043E\u043C\u043C\u0435\u043D\u0442\u044B: {comments}/{settings.daily_comment_limit}",
        f"  \u2709\uFE0F DM: {dms}/{settings.daily_dm_limit}",
        "",
        "<b>\u0410\u0433\u0435\u043D\u0442\u044B:</b>",
    ]
    for name, info in agents.items():
        if info["paused"]:
            status = "\u23F8 \u043F\u0430\u0443\u0437\u0430"
        elif info["active"]:
            status = "\u2705 \u0430\u043A\u0442\u0438\u0432\u0435\u043D"
        else:
            status = "\U0001F319 \u043D\u043E\u0447\u043D\u043E\u0439 \u0440\u0435\u0436\u0438\u043C"
        lines.append(f"  \u2022 <b>{name}</b>: {status} ({info['model']})")

    return "\n".join(lines)
