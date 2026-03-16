import asyncio
import logging
import random
import time
from datetime import datetime
from functools import wraps
from typing import Any, Callable, Coroutine

from telethon.errors import FloodWaitError

from bot.config import settings
from bot.database.db import get_counter, increment_counter

log = logging.getLogger(__name__)

COUNTER_POSTS = "posts"
COUNTER_COMMENTS = "comments"
COUNTER_DMS = "dms"

_LIMITS = {
    COUNTER_POSTS: lambda: settings.daily_post_limit,
    COUNTER_COMMENTS: lambda: settings.daily_comment_limit,
    COUNTER_DMS: lambda: settings.daily_dm_limit,
}


def is_night_time() -> bool:
    hour = datetime.now().hour
    start = settings.night_pause_start
    end = settings.night_pause_end
    if start < end:
        return start <= hour < end
    return hour >= start or hour < end


async def check_limit(counter_name: str) -> bool:
    """Return True if the action is still within daily limits."""
    current = await get_counter(counter_name)
    limit_fn = _LIMITS.get(counter_name)
    if limit_fn is None:
        return True
    return current < limit_fn()


async def record_action(counter_name: str) -> int:
    return await increment_counter(counter_name)


async def random_delay(min_sec: float, max_sec: float) -> None:
    delay = random.uniform(min_sec, max_sec)
    log.debug("Safety delay: %.1fs", delay)
    await asyncio.sleep(delay)


async def comment_delay() -> None:
    await random_delay(settings.comment_delay_min, settings.comment_delay_max)


async def dm_delay() -> None:
    await random_delay(settings.dm_delay_min, settings.dm_delay_max)


async def typing_simulation(seconds: float = 0) -> None:
    """Simulate human typing pause."""
    if seconds <= 0:
        seconds = random.uniform(1.5, 4.0)
    await asyncio.sleep(seconds)


def handle_flood_wait(func: Callable[..., Coroutine]) -> Callable[..., Coroutine]:
    """Decorator that auto-waits on FloodWaitError and retries once."""

    @wraps(func)
    async def wrapper(*args: Any, **kwargs: Any) -> Any:
        try:
            return await func(*args, **kwargs)
        except FloodWaitError as e:
            wait_seconds = e.seconds + random.randint(5, 30)
            log.warning("FloodWait: sleeping %ds (Telegram asked for %ds)", wait_seconds, e.seconds)
            await asyncio.sleep(wait_seconds)
            return await func(*args, **kwargs)

    return wrapper


def jitter_minutes(base_minutes: float, jitter: float = 15.0) -> float:
    """Add random jitter to a schedule interval. Returns minutes."""
    offset = random.uniform(-jitter, jitter)
    return max(1.0, base_minutes + offset)
