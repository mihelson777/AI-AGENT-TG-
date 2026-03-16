import asyncio
import logging
import sys

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.types import BotCommand, BotCommandScopeAllPrivateChats

from bot.config import settings
from bot.database.db import init_db, add_channel, add_target_channel


async def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
        stream=sys.stdout,
    )
    log = logging.getLogger(__name__)

    # 1. Init database
    await init_db()
    log.info("Database initialized")

    # 2. Seed channels from config
    for ch in settings.my_channels_list:
        await add_channel(ch)
    for ch in settings.target_channels_list:
        await add_target_channel(ch)

    available = settings.available_models
    if not available:
        log.warning("No LLM API keys configured — agents will not work")
    else:
        log.info("Available models: %s", ", ".join(available.values()))

    # 3. Start Telethon userbot
    userbot_client = None
    if settings.userbot_configured:
        from bot.userbot.client import start_userbot
        userbot_client = await start_userbot()
        log.info("Userbot started")
    else:
        log.warning("Userbot not configured (TG_API_ID/TG_API_HASH/TG_PHONE missing)")

    # 4. Create scheduler
    from bot.scheduler.scheduler import create_scheduler, start_scheduler
    create_scheduler()
    if userbot_client and available:
        start_scheduler()
        log.info("Scheduler started — agents are running")
    else:
        log.warning("Scheduler NOT started (userbot or LLM not configured)")

    # 5. Setup aiogram admin bot
    bot = Bot(
        token=settings.bot_token,
        default=DefaultBotProperties(parse_mode=None),
    )
    dp = Dispatcher()

    # Register admin panel
    from bot.admin.handlers import router as admin_router
    dp.include_router(admin_router)

    # Register legacy chatbot handlers
    from bot.handlers import start, settings as settings_handlers, chat
    from bot.middlewares.throttling import ThrottlingMiddleware

    dp.message.middleware(
        ThrottlingMiddleware(
            rate_limit=settings.rate_limit_per_minute,
            period=60.0,
        )
    )
    dp.include_router(start.router)
    dp.include_router(settings_handlers.router)
    dp.include_router(chat.router)

    # 6. Init notification service
    from bot.services.notifier import init_notifier
    init_notifier(bot, settings.admin_user_id)

    # 7. Set bot profile: commands, description, bio
    await _setup_bot_profile(bot, log)

    log.info("Admin bot starting in polling mode...")
    try:
        await dp.start_polling(bot, allowed_updates=["message", "callback_query"])
    finally:
        from bot.scheduler.scheduler import stop_scheduler
        stop_scheduler()
        if userbot_client:
            from bot.userbot.client import stop_userbot
            await stop_userbot()
        await bot.session.close()
        log.info("Shutdown complete")


async def _setup_bot_profile(bot: Bot, log: logging.Logger) -> None:
    """Configure bot commands, description, and about on startup."""
    try:
        commands = [
            BotCommand(command="start", description="Запустить бота"),
            BotCommand(command="admin", description="Панель управления агентами"),
            BotCommand(command="status", description="Статус системы и агентов"),
            BotCommand(command="news", description="Свежие крипто-новости"),
            BotCommand(command="market", description="Рыночные данные CoinGecko"),
            BotCommand(command="draft", description="Сгенерировать черновик поста"),
            BotCommand(command="drafts", description="Черновики на ревью"),
            BotCommand(command="post", description="Опубликовать пост в канал"),
            BotCommand(command="scan", description="Аналитика канала"),
            BotCommand(command="channels", description="Мои каналы"),
            BotCommand(command="targets", description="Целевые каналы"),
            BotCommand(command="ads", description="Найденные рекламодатели"),
            BotCommand(command="logs", description="Последние действия агентов"),
            BotCommand(command="schedule", description="Расписание задач"),
            BotCommand(command="testdm", description="Превью рекламного DM"),
            BotCommand(command="alpha", description="Найденные новые проекты"),
            BotCommand(command="alphascan", description="Запустить поиск проектов"),
            BotCommand(command="review", description="Обзор проекта по coin_id"),
            BotCommand(command="say", description="Отправить сообщение через vanessa"),
            BotCommand(command="sayai", description="ИИ-сообщение через vanessa"),
            BotCommand(command="dmlog", description="Лог DM vanessa"),
            BotCommand(command="pause", description="Поставить агентов на паузу"),
            BotCommand(command="resume", description="Возобновить агентов"),
            BotCommand(command="model", description="Выбрать AI модель"),
            BotCommand(command="settings", description="Текущие настройки"),
        ]
        await bot.set_my_commands(commands, scope=BotCommandScopeAllPrivateChats())

        await bot.set_my_description(
            description=(
                "🤖 Crypto AI Agent — умный помощник для управления крипто-каналами в Telegram.\n\n"
                "📰 Мониторит мировые крипто-СМИ (CoinDesk, CoinTelegraph, Decrypt) в реальном времени\n"
                "✍️ Создаёт уникальные посты на основе свежих новостей\n"
                "💬 Оставляет экспертные комментарии в крипто-каналах\n"
                "📊 Показывает рыночные данные, тренды и аналитику\n"
                "🔍 Ищет рекламодателей и отправляет персональные предложения\n\n"
                "Нажми /start чтобы начать!"
            )
        )

        await bot.set_my_short_description(
            short_description=(
                "🤖 AI-агент для крипто-каналов: новости, посты, комментарии, "
                "аналитика и поиск рекламодателей"
            )
        )

        await bot.set_my_name(name="Crypto AI Agent")

        log.info("Bot profile configured: commands, description, bio")
    except Exception as e:
        log.warning("Failed to setup bot profile: %s", e)


if __name__ == "__main__":
    asyncio.run(main())
