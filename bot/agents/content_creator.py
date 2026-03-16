import asyncio
import random
import time

from bot.agents.base_agent import BaseAgent
from bot.database.db import (
    get_channels,
    get_recent_posts_content,
    save_post,
    update_post_status,
    update_post_content,
    get_posts_today,
)
from bot.userbot.actions import send_channel_post
from bot.userbot.safety import check_limit, record_action, COUNTER_POSTS
from bot.config import settings
from bot.services.news_fetcher import get_news_fetcher

CONTENT_SYSTEM_PROMPT = """You are an expert crypto, Web3, DeFi, and blockchain content creator for a Telegram channel.

You will receive REAL-TIME DATA before each post:
- Latest crypto headlines from major outlets (CoinDesk, CoinTelegraph, Decrypt, etc.)
- Current market data from CoinGecko (market cap, BTC dominance, trending coins)

YOUR JOB: Take the REAL news and market data provided and create an original, engaging post.
- Rewrite news in your own words — never copy headlines verbatim
- Add your expert analysis and opinion to the raw facts
- Connect news to broader crypto trends
- You may combine 2-3 related news items into one thematic post

CRITICAL RULES:
- ONLY use facts and numbers from the provided news/market data
- NEVER invent transactions, wallet addresses, prices, or events not in the data
- If the data section is empty, write educational/analytical content instead
- Ethereum is Proof-of-Stake since September 2022 — NO hashrate
- You CAN use the exact market cap, BTC dominance, and trending coins from the data
- You CAN reference specific news headlines from the data as current events

FORMATTING:
- Write in Russian (unless told otherwise)
- Use Telegram HTML formatting: <b>bold</b>, <i>italic</i>, <code>code</code>
- Keep posts 150-400 words
- Add relevant emojis naturally (not excessive)
- Max 3-5 hashtags at the end
- Sound like a knowledgeable crypto insider, not a corporate marketer
- NEVER mention that you are AI or that content is generated
- NEVER mention "according to our data feed" or similar — present info naturally
"""

POST_TYPES = [
    "educational: how a DeFi protocol type works (DEX, lending, staking)",
    "educational: crypto concept explainer (PoS, bridges, oracles, L2 rollups)",
    "altcoin ecosystem overview (pick one: Solana, Avalanche, Arbitrum, etc.)",
    "DeFi strategy guide (yield farming, liquid staking, LP providing)",
    "NFT / GameFi / SocialFi — how it works and why it matters",
    "AI + Crypto intersection — projects, trends, use cases",
    "crypto security tips (wallet safety, scam prevention, rug pull signs)",
    "L2 / scaling solutions explained (Optimism, Arbitrum, zkSync, etc.)",
    "what is RWA tokenization and why institutions care",
    "DePin explained — decentralized physical infrastructure",
    "TON / Telegram ecosystem — unique features and apps",
    "Web3 vs Web2 — real differences and future",
    "how crypto wallets work (hot, cold, multisig, MPC)",
    "airdrop strategies and how to position for them",
    "general market psychology: cycles, sentiment, fear & greed concept",
    "opinion / thought piece on a well-known crypto trend",
]


class ContentCreatorAgent(BaseAgent):
    name = "content_creator"

    async def run(self) -> None:
        if not self.is_active:
            return

        if not await check_limit(COUNTER_POSTS):
            self.log.info("Daily post limit reached (%d)", settings.daily_post_limit)
            return

        channels = await get_channels(active_only=True)
        if not channels:
            self.log.warning("No active channels configured")
            return

        for channel in channels:
            await self._create_and_publish(channel)

    async def _get_news_context(self) -> str:
        """Fetch real-time news and market data, format as LLM context."""
        fetcher = get_news_fetcher()
        try:
            news, market = await asyncio.gather(
                fetcher.get_news(limit=15),
                fetcher.get_market(),
                return_exceptions=True,
            )
            if isinstance(news, Exception):
                news = []
            if isinstance(market, Exception):
                market = None
            return fetcher.format_news_context(news, market)
        except Exception as e:
            self.log.warning("Failed to fetch news: %s", e)
            return ""

    async def _create_and_publish(self, channel: dict) -> None:
        """Generate a draft and send to admin for approval (no auto-publish)."""
        channel_id = channel["id"]
        username = channel["username"]

        content = await self._generate_post(channel)
        if not content:
            return

        post_id = await save_post(channel_id, content, status="draft", model_id=self.model_id)
        await self._log("generate_draft", f"Draft #{post_id} for {username}")

        from bot.services.notifier import notify_draft
        await notify_draft(post_id, username, content)

    async def _generate_post(self, channel: dict) -> str | None:
        """Generate post text using LLM with real-time data."""
        tone = channel.get("tone", "informative, expert")
        description = channel.get("description", "Crypto/Web3 channel")

        recent = await get_recent_posts_content(channel["id"], limit=5)
        recent_context = "\n---\n".join(recent) if recent else "No previous posts yet."

        news_context = await self._get_news_context()
        post_type = random.choice(POST_TYPES)

        prompt = (
            f"Create a Telegram post for a crypto channel.\n\n"
            f"Channel description: {description}\n"
            f"Tone: {tone}\n"
            f"Post type: {post_type}\n\n"
        )
        if news_context:
            prompt += f"REAL-TIME DATA (use this!):\n{news_context}\n\n"
        prompt += (
            f"Recent posts (avoid repeating topics):\n{recent_context}\n\n"
            f"Write ONE post based on the real-time data above. "
            f"Output ONLY the post text, nothing else."
        )

        try:
            content = await self.generate(prompt, context=CONTENT_SYSTEM_PROMPT)
            if not content:
                await self._log("generate_post", "Empty response from LLM", success=False)
                return None
            return content
        except Exception as e:
            await self._log("generate_post", str(e), success=False)
            return None

    async def publish_post(self, post_id: int) -> bool:
        """Publish a draft post by its ID. Called when admin approves."""
        from bot.database.db import get_post_by_id
        post = await get_post_by_id(post_id)
        if not post or post["status"] != "draft":
            return False

        channels = await get_channels(active_only=True)
        channel = next((c for c in channels if c["id"] == post["channel_id"]), None)
        if not channel:
            return False

        msg_id = await send_channel_post(channel["username"], post["content"])
        if msg_id:
            await update_post_status(post_id, "published", published_at=time.time())
            await record_action(COUNTER_POSTS)
            await self._log("publish_post", f"Published #{post_id} to {channel['username']}")
            from bot.services.notifier import notify_publish
            await notify_publish(channel["username"], post["content"])
            return True
        else:
            await update_post_status(post_id, "failed")
            await self._log("publish_post", f"Failed #{post_id}", success=False)
            return False

    async def regenerate_draft(self, post_id: int) -> str | None:
        """Regenerate content for an existing draft post."""
        from bot.database.db import get_post_by_id
        post = await get_post_by_id(post_id)
        if not post:
            return None

        channels = await get_channels(active_only=True)
        channel = next((c for c in channels if c["id"] == post["channel_id"]), None)
        if not channel:
            return None

        content = await self._generate_post(channel)
        if content:
            await update_post_content(post_id, content)
        return content

    async def create_draft(self, channel_username: str) -> str | None:
        """Generate a draft post and send to admin for approval."""
        from bot.database.db import get_channel_by_username
        channel = await get_channel_by_username(channel_username)
        if not channel:
            return None

        content = await self._generate_post(channel)
        if content:
            post_id = await save_post(channel["id"], content, status="draft", model_id=self.model_id)
            await self._log("create_draft", f"Draft #{post_id} for {channel_username}")
        return content
