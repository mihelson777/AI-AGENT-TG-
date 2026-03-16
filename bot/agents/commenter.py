from bot.agents.base_agent import BaseAgent
from bot.database.db import (
    get_target_channels,
    save_comment,
    update_target_last_checked,
    get_comments_today,
)
from bot.userbot.actions import get_channel_posts, send_comment
from bot.userbot.safety import (
    check_limit,
    record_action,
    comment_delay,
    COUNTER_COMMENTS,
)
from bot.config import settings
from bot.services.news_fetcher import get_news_fetcher

COMMENTER_SYSTEM_PROMPT = """You are a knowledgeable crypto, DeFi, and Web3 community member writing comments on Telegram channel posts.

You are deeply into the ENTIRE crypto ecosystem and you follow real-time news.
You may receive current market context — use it to make your comments more relevant and timely.

RULES:
- Write in Russian (match the post language)
- Be insightful, add value — share an opinion, additional info, or ask a smart question
- Sound natural and human. Vary your style: sometimes agree, sometimes challenge, sometimes add context
- Keep it 1-3 sentences. Sometimes short, sometimes a bit longer
- If market data is provided, you CAN reference current trends naturally
- Show deep knowledge across all crypto topics, not just one chain
- NEVER be spammy, promotional, or use hashtags in comments
- NEVER reveal you are AI or mention "data feeds"
- Respond to the SPECIFIC content of the post, not generically
"""


class CommenterAgent(BaseAgent):
    name = "commenter"

    async def run(self) -> None:
        if not self.is_active:
            return

        if not await check_limit(COUNTER_COMMENTS):
            self.log.info("Daily comment limit reached (%d)", settings.daily_comment_limit)
            return

        targets = await get_target_channels(active_only=True)
        if not targets:
            self.log.warning("No target channels configured")
            return

        for target in targets:
            if not await check_limit(COUNTER_COMMENTS):
                break
            await self._process_channel(target)

    async def _process_channel(self, target: dict) -> None:
        username = target["username"]
        target_id = target["id"]

        posts = await get_channel_posts(username, limit=3)
        if not posts:
            return

        latest = posts[0]
        post_text = latest["text"]
        post_id = latest["id"]

        if not post_text or len(post_text) < 20:
            return

        market_hint = ""
        try:
            market = await get_news_fetcher().get_market()
            if market and market.trending_coins:
                trending = ", ".join(c["symbol"] for c in market.trending_coins[:5])
                market_hint = f"\n\nCurrent market context: BTC dominance {market.btc_dominance}%, trending coins: {trending}"
        except Exception:
            pass

        prompt = (
            f"Write a comment for this Telegram channel post:\n\n"
            f"---\n{post_text[:1500]}\n---\n"
            f"{market_hint}\n\n"
            f"Write ONE natural comment. Output ONLY the comment text, nothing else."
        )

        try:
            comment_text = await self.generate(prompt, context=COMMENTER_SYSTEM_PROMPT)
            if not comment_text:
                return

            await comment_delay()

            msg_id = await send_comment(username, post_id, comment_text)

            if msg_id:
                await save_comment(target_id, post_text[:500], comment_text, self.model_id)
                await record_action(COUNTER_COMMENTS)
                await update_target_last_checked(target_id)
                await self._log("comment", f"Commented on {username} post {post_id}")
            else:
                await self._log("comment", f"Failed to comment on {username} post {post_id}", success=False)

        except Exception as e:
            await self._log("comment", f"Error on {username}: {e}", success=False)
