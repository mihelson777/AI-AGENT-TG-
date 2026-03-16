"""Voice message processing — transcription via Whisper + AI intent parsing."""

import logging
import tempfile
from pathlib import Path

log = logging.getLogger(__name__)


async def transcribe_voice(bot, file_id: str) -> str | None:
    """Download a voice message and transcribe via Groq Whisper."""
    from bot.config import settings

    api_key = settings.groq_api_key or settings.openai_api_key
    if not api_key:
        return None

    try:
        file = await bot.get_file(file_id)
        tmp = Path(tempfile.mktemp(suffix=".ogg"))
        await bot.download_file(file.file_path, destination=str(tmp))

        import aiohttp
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
                    log.info("Transcribed voice: %s", text[:100])
                    return text
                else:
                    error = await resp.text()
                    log.error("Whisper API error %d: %s", resp.status, error[:200])
                    return None
    except Exception as e:
        log.error("Voice transcription failed: %s", e)
        return None
    finally:
        try:
            tmp.unlink(missing_ok=True)
        except Exception:
            pass


INTENT_PROMPT = """You are an intent parser for a Telegram bot admin.
The admin sent a VOICE message (transcribed below). Parse the intent and return a structured response.

Available actions:
1. SEND_DM — send a message to someone. Extract: target (@username or name), message text
2. CREATE_POST — generate a post for the channel. Extract: topic (if any)
3. CHECK_STATUS — admin wants to see status/stats
4. CHECK_NEWS — admin wants crypto news
5. CHECK_MARKET — admin wants market data / prices
6. SEARCH_ADS — scan for advertisers
7. ALPHA_SCAN — search for new projects
8. OTHER — anything else, just pass through the text

Respond STRICTLY in this JSON format (no markdown, no code blocks):
{"action": "ACTION_NAME", "target": "@username or empty", "message": "message text or topic", "original": "full transcription"}

Examples:
- "Напиши Васе что завтра созвон в 10" → {"action": "SEND_DM", "target": "Вася", "message": "Привет! Завтра созвон в 10, будь на связи", "original": "..."}
- "Сделай пост про биткоин" → {"action": "CREATE_POST", "target": "", "message": "bitcoin analysis", "original": "..."}
- "Что с рынком" → {"action": "CHECK_MARKET", "target": "", "message": "", "original": "..."}
- "Покажи статус" → {"action": "CHECK_STATUS", "target": "", "message": "", "original": "..."}

Transcribed voice message:
"""


async def parse_intent(text: str) -> dict:
    """Use LLM to parse intent from transcribed voice."""
    import json
    from bot.config import settings
    from bot.services.factory import get_provider

    provider = get_provider(settings.default_model)
    messages = [{"role": "user", "content": INTENT_PROMPT + text}]

    result = ""
    async for chunk in provider.generate_stream(messages):
        result += chunk

    result = result.strip()
    if result.startswith("```"):
        result = result.split("\n", 1)[-1].rsplit("```", 1)[0]

    try:
        return json.loads(result)
    except json.JSONDecodeError:
        return {"action": "OTHER", "target": "", "message": text, "original": text}
