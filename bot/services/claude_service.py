from typing import AsyncIterator

from anthropic import AsyncAnthropic

from bot.services.base import AIProvider


class ClaudeProvider(AIProvider):
    def __init__(self, api_key: str, model: str = "claude-3-5-sonnet-20241022") -> None:
        self._client = AsyncAnthropic(api_key=api_key)
        self._model = model

    async def generate_stream(
        self, messages: list[dict[str, str]]
    ) -> AsyncIterator[str]:
        # Anthropic uses a separate `system` parameter
        history = [m for m in messages if m["role"] != "system"]

        async with self._client.messages.stream(
            model=self._model,
            system=self.SYSTEM_PROMPT,
            messages=history,
            max_tokens=4096,
            temperature=0.7,
        ) as stream:
            async for text in stream.text_stream:
                yield text
