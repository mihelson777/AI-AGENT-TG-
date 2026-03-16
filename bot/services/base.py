from abc import ABC, abstractmethod
from typing import AsyncIterator


class AIProvider(ABC):
    """Base class for all LLM providers."""

    SYSTEM_PROMPT = (
        "You are a helpful, friendly AI assistant in Telegram specializing in crypto, DeFi, and Web3. "
        "Answer concisely and clearly. Use markdown formatting when appropriate. "
        "Reply in the same language the user writes in. "
        "You have access to REAL-TIME market data that is injected below — use it to answer questions about prices, trends, and market conditions."
    )

    _market_context: str = ""

    def set_market_context(self, context: str) -> None:
        self._market_context = context

    @abstractmethod
    async def generate_stream(
        self, messages: list[dict[str, str]]
    ) -> AsyncIterator[str]:
        """Yield text chunks as they arrive from the LLM API."""
        ...

    def _build_messages(
        self, history: list[dict[str, str]]
    ) -> list[dict[str, str]]:
        system = self.SYSTEM_PROMPT
        if self._market_context:
            system += f"\n\n{self._market_context}"
        return [{"role": "system", "content": system}, *history]
