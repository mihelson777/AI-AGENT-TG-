import logging
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger
from apscheduler.triggers.cron import CronTrigger

from bot.agents.content_creator import ContentCreatorAgent
from bot.agents.commenter import CommenterAgent
from bot.agents.ad_hunter import AdHunterAgent
from bot.agents.alpha_scout import AlphaScoutAgent
from bot.services.news_fetcher import get_news_fetcher
from bot.services.notifier import notify_action, notify_error

log = logging.getLogger(__name__)

_scheduler: AsyncIOScheduler | None = None

content_creator = ContentCreatorAgent()
commenter = CommenterAgent()
ad_hunter = AdHunterAgent()
alpha_scout = AlphaScoutAgent()

ALL_AGENTS = {
    "content_creator": content_creator,
    "commenter": commenter,
    "ad_hunter": ad_hunter,
    "alpha_scout": alpha_scout,
}


async def _run_content_creator() -> None:
    try:
        await content_creator.run()
    except Exception as e:
        log.exception("Content creator error: %s", e)
        await notify_error("content_creator", str(e))


async def _run_commenter() -> None:
    try:
        await commenter.run()
    except Exception as e:
        log.exception("Commenter error: %s", e)
        await notify_error("commenter", str(e))


async def _run_ad_discovery() -> None:
    try:
        await ad_hunter.discover()
    except Exception as e:
        log.exception("Ad discovery error: %s", e)
        await notify_error("ad_hunter", str(e))


async def _run_ad_outreach() -> None:
    try:
        await ad_hunter.outreach()
    except Exception as e:
        log.exception("Ad outreach error: %s", e)
        await notify_error("ad_hunter", str(e))


async def _run_alpha_scout() -> None:
    try:
        await alpha_scout.run()
    except Exception as e:
        log.exception("Alpha scout error: %s", e)
        await notify_error("alpha_scout", str(e))


async def _refresh_news() -> None:
    try:
        fetcher = get_news_fetcher()
        fetcher.invalidate_cache()
        news = await fetcher.get_news(limit=15)
        market = await fetcher.get_market()
        log.info("News refreshed: %d items, BTC dom %.1f%%",
                 len(news), market.btc_dominance if market else 0)
    except Exception as e:
        log.exception("News refresh error: %s", e)


def create_scheduler() -> AsyncIOScheduler:
    global _scheduler
    _scheduler = AsyncIOScheduler(timezone="Europe/Moscow")

    # Content creator: every 4 hours
    _scheduler.add_job(
        _run_content_creator,
        trigger=IntervalTrigger(hours=4, jitter=900),
        id="content_creator",
        name="Content Creator",
        replace_existing=True,
    )

    # Commenter: every 2 hours
    _scheduler.add_job(
        _run_commenter,
        trigger=IntervalTrigger(hours=2, jitter=1800),
        id="commenter",
        name="Commenter",
        replace_existing=True,
    )

    # Ad discovery: every 3 hours — build advertiser database
    _scheduler.add_job(
        _run_ad_discovery,
        trigger=IntervalTrigger(hours=3, jitter=1200),
        id="ad_discovery",
        name="Ad Discovery",
        replace_existing=True,
    )

    # Ad outreach: twice a day (11:00 and 17:00) — send DMs
    _scheduler.add_job(
        _run_ad_outreach,
        trigger=CronTrigger(hour="11,17", jitter=1800),
        id="ad_outreach",
        name="Ad Outreach",
        replace_existing=True,
    )

    _scheduler.add_job(
        _run_alpha_scout,
        trigger=IntervalTrigger(hours=6, jitter=1800),
        id="alpha_scout",
        name="Alpha Scout",
        replace_existing=True,
    )

    _scheduler.add_job(
        _refresh_news,
        trigger=IntervalTrigger(minutes=15),
        id="news_refresh",
        name="News Refresh",
        replace_existing=True,
    )

    log.info("Scheduler created with 6 jobs")
    return _scheduler


def get_scheduler() -> AsyncIOScheduler | None:
    return _scheduler


def start_scheduler() -> None:
    if _scheduler and not _scheduler.running:
        _scheduler.start()
        log.info("Scheduler started")


def stop_scheduler() -> None:
    if _scheduler and _scheduler.running:
        _scheduler.shutdown(wait=False)
        log.info("Scheduler stopped")


def pause_agent(agent_name: str) -> bool:
    agent = ALL_AGENTS.get(agent_name)
    if agent:
        agent.pause()
        return True
    return False


def resume_agent(agent_name: str) -> bool:
    agent = ALL_AGENTS.get(agent_name)
    if agent:
        agent.resume()
        return True
    return False


def get_agents_status() -> dict[str, dict]:
    result = {}
    for name, agent in ALL_AGENTS.items():
        result[name] = {
            "active": agent.is_active,
            "paused": agent._paused,
            "model": agent.model_id,
        }
    return result
