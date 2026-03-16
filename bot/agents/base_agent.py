import logging
from abc import ABC, abstractmethod

from bot.config import settings
from bot.database.db import log_agent_action
from bot.services.factory import get_provider
from bot.userbot.safety import is_night_time


class BaseAgent(ABC):
    """Base class for all AI agents."""

    name: str = "base"
    _paused: bool = False

    def __init__(self, model_id: str | None = None) -> None:
        self.model_id = model_id or settings.default_model or "gpt-4o"
        self.log = logging.getLogger(f"agent.{self.name}")

    @property
    def is_active(self) -> bool:
        return not self._paused and not is_night_time()

    def pause(self) -> None:
        self._paused = True
        self.log.info("Agent %s paused", self.name)

    def resume(self) -> None:
        self._paused = False
        self.log.info("Agent %s resumed", self.name)

    async def generate(self, prompt: str, context: str = "") -> str:
        """Generate text via LLM using the configured provider."""
        provider = get_provider(self.model_id)
        messages = []
        if context:
            messages.append({"role": "user", "content": context})
            messages.append({"role": "assistant", "content": "Understood. I'll use this context."})
        messages.append({"role": "user", "content": prompt})

        full_text = ""
        async for chunk in provider.generate_stream(messages):
            full_text += chunk
        return full_text.strip()

    async def _log(self, action: str, details: str = "", success: bool = True) -> None:
        await log_agent_action(self.name, action, details, success)
        if success:
            self.log.info("%s: %s", action, details[:100] if details else "ok")
        else:
            self.log.error("%s FAILED: %s", action, details[:200] if details else "unknown")
            from bot.services.notifier import notify_error
            await notify_error(self.name, f"{action}: {details}")

    @abstractmethod
    async def run(self) -> None:
        """Execute one cycle of the agent's work."""
        ...
