import json
import random
import time

from bot.agents.base_agent import BaseAgent
from bot.database.db import (
    get_channels,
    get_recent_posts_content,
    upsert_project,
    get_unreviewed_projects,
    mark_project_posted,
    mark_project_reviewed,
    get_project_by_coin_id,
    save_post,
    update_post_status,
)
from bot.userbot.actions import send_channel_post
from bot.userbot.safety import check_limit, record_action, COUNTER_POSTS
from bot.config import settings
from bot.services.alpha_fetcher import get_alpha_fetcher

ALPHA_SYSTEM_PROMPT = """You are a crypto alpha researcher writing for a Russian-speaking Telegram channel.

You receive REAL DATA about new crypto projects, DeFi protocols, testnets, and airdrops.
Your job: write an engaging, informative post based ONLY on the provided data.

POST TYPES you write:

1. NEW PROJECT REVIEW — overview of a recently launched coin/token:
   - What it does, which blockchain, key metrics (price, market cap, TVL)
   - Team/backing if known, tokenomics highlights
   - Your verdict: worth watching or not
   - Links to website/Twitter

2. TESTNET GUIDE — how to participate in a testnet:
   - What project, why it matters
   - Step-by-step what to do
   - Chance of airdrop, estimated effort
   - Links

3. AIRDROP ALERT — potential airdrop opportunity:
   - Which project, what to do to qualify
   - Deadline if known, how legit it is
   - Links and warnings about scams

4. DEFI REVIEW — analysis of a DeFi protocol:
   - What it does, TVL, which chains
   - Growth dynamics (1d/7d change)
   - Risks and opportunities
   - How to get started

CRITICAL RULES:
- Write in Russian
- Use Telegram HTML formatting: <b>bold</b>, <i>italic</i>, <code>code</code>
- Keep posts 200-500 words
- ONLY use facts from the provided data — NEVER invent stats
- Add relevant emojis naturally
- End with 3-5 relevant hashtags
- Sound like a knowledgeable crypto researcher, not a marketer
- Include a clear verdict/recommendation
- NEVER mention you are AI
"""

REVIEW_TYPES = [
    "new_project_review",
    "defi_deep_dive",
    "airdrop_alert",
    "testnet_guide",
    "hidden_gem_analysis",
]


class AlphaScoutAgent(BaseAgent):
    name = "alpha_scout"

    async def run(self) -> None:
        if not self.is_active:
            return

        await self._phase_fetch()
        await self._phase_review_and_publish()

    async def _phase_fetch(self) -> None:
        """Discover new projects and save to DB."""
        fetcher = get_alpha_fetcher()

        try:
            new_coins = await fetcher.get_new_coins(limit=15)
            for coin in new_coins:
                await upsert_project(
                    coin_id=coin.coin_id,
                    name=coin.name,
                    symbol=coin.symbol,
                    category="new_coin",
                    description=coin.description,
                    data_json=coin.data_json,
                )
            if new_coins:
                await self._log("fetch_coins", f"Saved {len(new_coins)} new coins")
        except Exception as e:
            await self._log("fetch_coins", str(e), success=False)

        try:
            defi = await fetcher.get_defi_protocols(min_tvl=500_000, max_results=10)
            for proto in defi:
                await upsert_project(
                    coin_id=proto.coin_id,
                    name=proto.name,
                    symbol=proto.symbol,
                    category="defi",
                    description=proto.description,
                    data_json=proto.data_json,
                )
            if defi:
                await self._log("fetch_defi", f"Saved {len(defi)} DeFi protocols")
        except Exception as e:
            await self._log("fetch_defi", str(e), success=False)

        try:
            alpha_news = await fetcher.get_airdrop_news()
            for item in alpha_news[:10]:
                await upsert_project(
                    coin_id=f"news-{hash(item['title']) % 10**8}",
                    name=item["title"][:100],
                    symbol="",
                    category=item.get("category", "airdrop"),
                    description=f"[{item['source']}] {item['summary'][:500]}",
                    data_json=json.dumps({"url": item.get("url", ""), "source": item["source"]}),
                )
            if alpha_news:
                await self._log("fetch_alpha_news", f"Found {len(alpha_news)} airdrop/testnet news")
        except Exception as e:
            await self._log("fetch_alpha_news", str(e), success=False)

    async def _phase_review_and_publish(self) -> None:
        """Pick an unreviewed project, generate review, publish to channel."""
        if not await check_limit(COUNTER_POSTS):
            self.log.info("Daily post limit reached")
            return

        channels = await get_channels(active_only=True)
        if not channels:
            return

        categories = ["new_coin", "defi", "airdrop", "testnet"]
        random.shuffle(categories)

        project = None
        for cat in categories:
            projects = await get_unreviewed_projects(category=cat, limit=3)
            if projects:
                project = random.choice(projects)
                break

        if not project:
            projects = await get_unreviewed_projects(limit=5)
            if projects:
                project = random.choice(projects)

        if not project:
            self.log.info("No unreviewed projects to publish")
            return

        enriched = await self._enrich_project(project)
        review = await self._generate_review(enriched)
        if not review:
            await mark_project_reviewed(project["id"])
            return

        channel = channels[0]
        post_id = await save_post(channel["id"], review, status="draft", model_id=self.model_id)
        msg_id = await send_channel_post(channel["username"], review)

        if msg_id:
            await update_post_status(post_id, "published", published_at=time.time())
            await mark_project_posted(project["id"])
            await record_action(COUNTER_POSTS)
            await self._log("publish_review", f"Published review of {project['name']} to {channel['username']}")
        else:
            await update_post_status(post_id, "failed")
            await mark_project_reviewed(project["id"])
            await self._log("publish_review", f"Failed to publish review of {project['name']}", success=False)

    async def _enrich_project(self, project: dict) -> dict:
        """Try to get more details from CoinGecko if it's a coin."""
        if project["category"] in ("new_coin",) and not project.get("description"):
            fetcher = get_alpha_fetcher()
            details = await fetcher.get_coin_details(project["coin_id"])
            if details:
                project["description"] = details.description
                extra = json.loads(details.data_json)
                existing = json.loads(project.get("data_json", "{}"))
                existing.update(extra)
                project["data_json"] = json.dumps(existing)
                project["_extra"] = {
                    "website": details.website,
                    "twitter": details.twitter,
                    "telegram": details.telegram_url,
                    "platforms": details.platforms,
                    "categories": details.categories,
                    "tvl": details.tvl,
                    "market_cap": details.market_cap,
                    "price_usd": details.price_usd,
                }
        return project

    async def _generate_review(self, project: dict) -> str | None:
        """Generate a review post via LLM."""
        data = json.loads(project.get("data_json", "{}"))
        extra = project.get("_extra", {})

        context_parts = [
            f"Project: {project['name']} ({project.get('symbol', '')})",
            f"Category: {project['category']}",
        ]
        if project.get("description"):
            context_parts.append(f"Description: {project['description'][:800]}")
        if extra.get("website"):
            context_parts.append(f"Website: {extra['website']}")
        if extra.get("twitter"):
            context_parts.append(f"Twitter: {extra['twitter']}")
        if extra.get("platforms"):
            context_parts.append(f"Blockchains: {extra['platforms']}")
        if extra.get("categories"):
            context_parts.append(f"Categories: {extra['categories']}")
        if extra.get("price_usd"):
            context_parts.append(f"Price: ${extra['price_usd']:,.4f}")
        if extra.get("market_cap"):
            context_parts.append(f"Market Cap: ${extra['market_cap']:,.0f}")
        if extra.get("tvl"):
            context_parts.append(f"TVL: ${extra['tvl']:,.0f}")

        for k, v in data.items():
            if v and k not in ("image",):
                context_parts.append(f"{k}: {v}")

        context_str = "\n".join(context_parts)

        review_type = "DeFi review" if project["category"] == "defi" else \
                      "Airdrop alert" if project["category"] == "airdrop" else \
                      "Testnet guide" if project["category"] == "testnet" else \
                      "New project review"

        recent = await get_recent_posts_content(None, limit=3)
        recent_str = "\n---\n".join(recent) if recent else ""

        prompt = (
            f"Write a {review_type} post for a Telegram crypto channel.\n\n"
            f"=== PROJECT DATA ===\n{context_str}\n\n"
        )
        if recent_str:
            prompt += f"Recent channel posts (avoid overlap):\n{recent_str}\n\n"
        prompt += "Write ONE review post. Output ONLY the post text, nothing else."

        try:
            content = await self.generate(prompt, context=ALPHA_SYSTEM_PROMPT)
            return content if content and len(content) > 50 else None
        except Exception as e:
            await self._log("generate_review", str(e), success=False)
            return None

    async def create_review_draft(self, coin_id: str) -> str | None:
        """Generate a review without publishing. For admin /review command."""
        project = await get_project_by_coin_id(coin_id)
        if not project:
            fetcher = get_alpha_fetcher()
            details = await fetcher.get_coin_details(coin_id)
            if not details:
                return None
            await upsert_project(
                coin_id=details.coin_id,
                name=details.name,
                symbol=details.symbol,
                category="new_coin",
                description=details.description,
                data_json=details.data_json,
            )
            project = await get_project_by_coin_id(coin_id)
            if not project:
                return None

        enriched = await self._enrich_project(project)
        return await self._generate_review(enriched)
