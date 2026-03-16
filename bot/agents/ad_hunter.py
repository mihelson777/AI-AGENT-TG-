from bot.agents.base_agent import BaseAgent
from bot.database.db import (
    add_advertiser,
    get_advertisers,
    update_advertiser_status,
    get_dms_today,
)
from bot.userbot.actions import (
    get_channel_posts,
    get_channel_info,
    send_dm,
    search_channels,
    extract_forwards_and_mentions,
    check_channel_quality,
)
from bot.userbot.safety import (
    check_limit,
    record_action,
    dm_delay,
    COUNTER_DMS,
)
from bot.config import settings

AD_HUNTER_SYSTEM_PROMPT = """You are writing messages on behalf of a real person — the manager/admin of a crypto Telegram channel.

WHO YOU ARE in messages:
- You are "менеджер по рекламе" (ad manager) of the channel
- You represent the channel mentioned in the prompt
- You write from a personal account — this is normal for Telegram ad deals
- Sign messages with a friendly name like "С уважением, менеджер [channel name]" or just end naturally

STYLE:
- Write in Russian
- Be professional but friendly and human — like a real person reaching out
- Start with a greeting and a genuine compliment about their channel
- Personalize EVERY message based on their channel's topic, style, and audience
- Briefly mention your channel's topic and approximate audience
- Propose specific collaboration types: mutual promo, paid placement, sponsored review, cross-posting
- Optionally mention you can discuss pricing or conditions
- Keep the message 4-6 sentences — not too short, not a wall of text
- NEVER sound like a template or mass mailing
- NEVER reveal you are AI
- NEVER be pushy or desperate
- Use natural Russian, casual-professional tone (как в деловой переписке в Telegram)
"""

AD_MARKERS_RU = [
    "реклама", "партнёр", "партнер", "спонсор", "размещение", "коллаборация",
    "рекламный", "сотрудничество", "pr", "промо", "баннер", "интеграция",
    "#ad", "#реклама", "по рекламе", "рекламодатель",
]

SEARCH_QUERIES = [
    "crypto telegram", "крипто новости", "web3 русский",
    "биткоин канал", "defi telegram", "NFT новости",
    "ethereum анализ", "солана канал", "альткоин обзор",
    "airdrop крипто", "трейдинг крипта", "блокчейн технологии",
    "crypto news russian", "DeFi новости", "TON экосистема",
]


class AdHunterAgent(BaseAgent):
    name = "ad_hunter"
    _our_channel_cache: str = ""

    async def _get_our_channel_info(self) -> str:
        """Build a description of our channel(s) for outreach context."""
        if self._our_channel_cache:
            return self._our_channel_cache

        our_channels = settings.my_channels_list
        if not our_channels:
            return "Crypto/Web3 канал"

        parts = []
        for ch in our_channels[:3]:
            info = await get_channel_info(ch)
            if info:
                parts.append(
                    f"Channel: {ch} — «{info.get('title', ch)}»\n"
                    f"Topic: {info.get('about', 'Crypto, DeFi, Web3')[:200]}\n"
                    f"Subscribers: ~{info.get('members', '?')}"
                )
            else:
                parts.append(f"Channel: {ch} (crypto/Web3)")

        self._our_channel_cache = "\n".join(parts)
        return self._our_channel_cache

    async def run(self) -> None:
        """Full cycle: discover + outreach. Used by scheduler outreach job."""
        if not self.is_active:
            return
        await self.discover()
        await self.outreach()

    async def discover(self) -> None:
        """Find potential advertisers and save to DB. Safe, no DMs sent."""
        if not self.is_active:
            return
        await self._discover_advertisers()

    async def outreach(self) -> None:
        """Send DMs to discovered advertisers. Rate-limited."""
        if not self.is_active:
            return
        if not await check_limit(COUNTER_DMS):
            self.log.info("Daily DM limit reached (%d)", settings.daily_dm_limit)
            return
        await self._send_outreach()

    async def _discover_advertisers(self) -> None:
        """Smart discovery: scan target channels for active ad partners."""
        import random

        existing = await get_advertisers(status=None, limit=1000)
        already_known = {a["username"].lower() for a in existing}
        my_channels = {ch.lstrip("@").lower() for ch in settings.my_channels_list}
        new_found = 0

        async def _try_add(username: str, source: str) -> bool:
            nonlocal new_found
            uname = username.lstrip("@")
            if not uname or uname.lower() in already_known or uname.lower() in my_channels:
                return False

            quality = await check_channel_quality(f"@{uname}")
            if not quality:
                return False

            members = quality["members"]
            if members < 500 or members > 500_000:
                return False

            await add_advertiser(username=uname, channel=f"@{uname}")
            already_known.add(uname.lower())
            new_found += 1
            await self._log(
                "discover",
                f"Found: @{uname} — {members} subs, "
                f"{quality['posts_per_week']} posts/week, "
                f"~{quality['avg_views']} views, via {source}",
            )
            return True

        # --- Source 1: Forwards & mentions in target channels ---
        target_channels = settings.target_channels_list
        if target_channels:
            ch = random.choice(target_channels)
            self.log.info("Scanning forwards in %s", ch)
            refs = await extract_forwards_and_mentions(ch, limit=80)
            for ref in refs:
                if new_found >= 10:
                    break
                await _try_add(ref["username"], f"fwd/{ch}")

        # --- Source 2: Forwards & mentions in OUR channels ---
        if new_found < 10 and my_channels:
            for ch in list(my_channels)[:2]:
                refs = await extract_forwards_and_mentions(f"@{ch}", limit=50)
                for ref in refs:
                    if new_found >= 10:
                        break
                    await _try_add(ref["username"], f"own/{ch}")

        # --- Source 3: Telegram search (with activity filter) ---
        if new_found < 5:
            query = random.choice(SEARCH_QUERIES)
            self.log.info("Searching Telegram for '%s'", query)
            channels = await search_channels(query, limit=20)
            for ch in channels:
                if new_found >= 10:
                    break
                username = ch.get("username")
                if not username:
                    continue
                members = ch.get("members", 0)
                if members < 500 or members > 500_000:
                    continue
                await _try_add(username, f"search/{query}")

        self.log.info("Discovery done: %d new advertisers added", new_found)

    async def _send_outreach(self) -> None:
        """Send personalized DMs to discovered advertisers."""
        found = await get_advertisers(status="found", limit=5)

        for adv in found:
            if not await check_limit(COUNTER_DMS):
                break

            username = adv["username"]
            adv_channel = adv["channel"]

            channel_info = await get_channel_info(adv_channel) if adv_channel else None
            our_channels = settings.my_channels_list
            our_channel_str = ", ".join(our_channels) if our_channels else "our crypto channel"

            their_info = ""
            if channel_info:
                their_info = (
                    f"Their channel: {channel_info.get('title', username)}\n"
                    f"About: {channel_info.get('about', 'N/A')[:200]}\n"
                    f"Members: ~{channel_info.get('members', 'unknown')}"
                )

            our_info = await self._get_our_channel_info()

            prompt = (
                f"Write a personal outreach DM to a Telegram channel admin.\n"
                f"You are writing as the ad manager of our channel.\n\n"
                f"=== OUR CHANNEL ===\n{our_info}\n\n"
                f"=== THEIR CHANNEL ===\n{their_info or f'@{username}'}\n\n"
                f"Goal: propose advertising collaboration (mutual promo, paid placement, or sponsored review).\n"
                f"Start with a greeting and compliment about their channel.\n"
                f"Write ONLY the message text, nothing else."
            )

            try:
                outreach_text = await self.generate(prompt, context=AD_HUNTER_SYSTEM_PROMPT)
                if not outreach_text:
                    continue

                await dm_delay()

                target = f"@{username}" if not username.startswith("@") else username
                msg_id = await send_dm(target, outreach_text)

                if msg_id:
                    await update_advertiser_status(
                        adv["id"],
                        status="contacted",
                        outreach_text=outreach_text,
                    )
                    await record_action(COUNTER_DMS)
                    await self._log("outreach", f"DM sent to @{username}")
                    from bot.services.notifier import notify_dm_sent
                    await notify_dm_sent(username, outreach_text)
                else:
                    await update_advertiser_status(adv["id"], status="ignored", notes="DM failed")
                    await self._log("outreach", f"Failed to DM @{username}", success=False)

            except Exception as e:
                await self._log("outreach", f"Error with @{username}: {e}", success=False)

    async def preview_outreach(self, target_channel: str) -> str | None:
        """Generate an outreach DM preview without sending. For admin testing."""
        channel_info = await get_channel_info(target_channel)
        our_info = await self._get_our_channel_info()

        their_info = ""
        if channel_info:
            their_info = (
                f"Their channel: {channel_info.get('title', target_channel)}\n"
                f"About: {channel_info.get('about', 'N/A')[:200]}\n"
                f"Members: ~{channel_info.get('members', 'unknown')}"
            )

        prompt = (
            f"Write a personal outreach DM to a Telegram channel admin.\n"
            f"You are writing as the ad manager of our channel.\n\n"
            f"=== OUR CHANNEL ===\n{our_info}\n\n"
            f"=== THEIR CHANNEL ===\n{their_info or target_channel}\n\n"
            f"Goal: propose advertising collaboration (mutual promo, paid placement, or sponsored review).\n"
            f"Start with a greeting and compliment about their channel.\n"
            f"Write ONLY the message text, nothing else."
        )

        return await self.generate(prompt, context=AD_HUNTER_SYSTEM_PROMPT)
