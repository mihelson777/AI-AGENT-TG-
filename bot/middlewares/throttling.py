import time
from typing import Any, Awaitable, Callable, Dict

from aiogram import BaseMiddleware
from aiogram.types import Message, TelegramObject


class ThrottlingMiddleware(BaseMiddleware):
    """Simple per-user rate limiter based on a sliding window."""

    def __init__(self, rate_limit: int = 10, period: float = 60.0) -> None:
        self._rate_limit = rate_limit
        self._period = period
        self._user_timestamps: Dict[int, list[float]] = {}

    async def __call__(
        self,
        handler: Callable[[TelegramObject, Dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: Dict[str, Any],
    ) -> Any:
        if not isinstance(event, Message) or not event.from_user:
            return await handler(event, data)

        user_id = event.from_user.id
        now = time.time()

        timestamps = self._user_timestamps.setdefault(user_id, [])
        # Remove timestamps outside the window
        timestamps[:] = [t for t in timestamps if now - t < self._period]

        if len(timestamps) >= self._rate_limit:
            wait = int(self._period - (now - timestamps[0])) + 1
            await event.answer(
                f"\u26A0\uFE0F \u0421\u043b\u0438\u0448\u043a\u043e\u043c \u043c\u043d\u043e\u0433\u043e \u0437\u0430\u043f\u0440\u043e\u0441\u043e\u0432. "
                f"\u041f\u043e\u0434\u043e\u0436\u0434\u0438\u0442\u0435 {wait} \u0441\u0435\u043a.",
            )
            return None

        timestamps.append(now)
        return await handler(event, data)
