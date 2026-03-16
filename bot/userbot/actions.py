import logging

from telethon.tl.functions.channels import GetFullChannelRequest, EditPhotoRequest
from telethon.tl.functions.messages import GetDiscussionMessageRequest

from bot.userbot.client import get_client
from bot.userbot.safety import handle_flood_wait, typing_simulation

log = logging.getLogger(__name__)


@handle_flood_wait
async def send_channel_post(channel: str, text: str, parse_mode: str = "html") -> int | None:
    """Publish a post to a channel. Returns message id or None on failure."""
    client = get_client()
    try:
        entity = await client.get_entity(channel)
        msg = await client.send_message(entity, text, parse_mode=parse_mode)
        log.info("Posted to %s (msg_id=%d)", channel, msg.id)
        return msg.id
    except Exception as e:
        log.error("Failed to post to %s: %s", channel, e)
        return None


@handle_flood_wait
async def send_comment(channel: str, post_id: int, text: str) -> int | None:
    """Send a comment on a channel post (via linked discussion group)."""
    client = get_client()
    try:
        entity = await client.get_entity(channel)
        # Get the discussion message to find the comment thread
        discussion = await client(GetDiscussionMessageRequest(
            peer=entity,
            msg_id=post_id,
        ))
        await typing_simulation()
        reply_msg = await client.send_message(
            discussion.messages[0].peer_id,
            text,
            reply_to=discussion.messages[0].id,
        )
        log.info("Commented on %s post %d (comment_id=%d)", channel, post_id, reply_msg.id)
        return reply_msg.id
    except Exception as e:
        log.error("Failed to comment on %s post %d: %s", channel, post_id, e)
        return None


@handle_flood_wait
async def send_dm(user: str | int, text: str) -> int | None:
    """Send a direct message to a user. Returns message id or None."""
    client = get_client()
    try:
        entity = await client.get_entity(user)
        await typing_simulation()
        msg = await client.send_message(entity, text)
        log.info("DM sent to %s (msg_id=%d)", user, msg.id)
        return msg.id
    except Exception as e:
        log.error("Failed to DM %s: %s", user, e)
        return None


@handle_flood_wait
async def get_channel_posts(channel: str, limit: int = 10) -> list[dict]:
    """Fetch recent posts from a channel."""
    client = get_client()
    try:
        entity = await client.get_entity(channel)
        messages = await client.get_messages(entity, limit=limit)
        results = []
        for msg in messages:
            if msg.text:
                results.append({
                    "id": msg.id,
                    "text": msg.text,
                    "date": msg.date,
                    "views": msg.views or 0,
                })
        return results
    except Exception as e:
        log.error("Failed to get posts from %s: %s", channel, e)
        return []


@handle_flood_wait
async def get_channel_info(channel: str) -> dict | None:
    """Get channel title, description, member count."""
    client = get_client()
    try:
        entity = await client.get_entity(channel)
        full = await client(GetFullChannelRequest(entity))
        return {
            "title": entity.title,
            "username": entity.username or "",
            "about": full.full_chat.about or "",
            "members": full.full_chat.participants_count or 0,
        }
    except Exception as e:
        log.error("Failed to get info for %s: %s", channel, e)
        return None


@handle_flood_wait
async def get_channel_admins(channel: str) -> list[dict]:
    """Get list of channel/group admins."""
    client = get_client()
    try:
        entity = await client.get_entity(channel)
        admins = await client.get_participants(entity, filter=None)
        result = []
        for user in admins:
            if user.bot:
                continue
            result.append({
                "id": user.id,
                "username": user.username or "",
                "first_name": user.first_name or "",
            })
        return result
    except Exception as e:
        log.error("Failed to get admins for %s: %s", channel, e)
        return []


@handle_flood_wait
async def scan_channel_posts(channel: str, limit: int = 100) -> dict:
    """Deep scan of a channel: fetch many posts and build analytics."""
    client = get_client()
    try:
        entity = await client.get_entity(channel)
        full = await client(GetFullChannelRequest(entity))
        messages = await client.get_messages(entity, limit=limit)

        posts = []
        total_views = 0
        total_text_len = 0
        topics: dict[str, int] = {}

        for msg in messages:
            if not msg.text:
                continue
            views = msg.views or 0
            total_views += views
            total_text_len += len(msg.text)
            posts.append({
                "id": msg.id,
                "text": msg.text[:500],
                "date": msg.date.isoformat() if msg.date else "",
                "views": views,
            })

        text_count = len(posts)
        return {
            "title": entity.title,
            "username": entity.username or "",
            "about": full.full_chat.about or "",
            "members": full.full_chat.participants_count or 0,
            "total_posts_scanned": text_count,
            "avg_views": round(total_views / text_count) if text_count else 0,
            "avg_post_length": round(total_text_len / text_count) if text_count else 0,
            "posts": posts,
        }
    except Exception as e:
        log.error("Failed to scan %s: %s", channel, e)
        return {}


@handle_flood_wait
async def update_channel_profile(channel: str, about: str | None = None, title: str | None = None) -> bool:
    """Update channel title and/or description. Requires admin rights."""
    client = get_client()
    try:
        entity = await client.get_entity(channel)
        if about is not None:
            from telethon.tl.functions.messages import EditChatAboutRequest
            await client(EditChatAboutRequest(peer=entity, about=about))
            log.info("Updated about for %s", channel)
        if title is not None:
            from telethon.tl.functions.channels import EditTitleRequest
            await client(EditTitleRequest(channel=entity, title=title))
            log.info("Updated title for %s", channel)
        return True
    except Exception as e:
        log.error("Failed to update profile for %s: %s", channel, e)
        return False


@handle_flood_wait
async def search_channels(query: str, limit: int = 20) -> list[dict]:
    """Search for public channels by keyword."""
    client = get_client()
    try:
        from telethon.tl.functions.contacts import SearchRequest
        result = await client(SearchRequest(q=query, limit=limit))
        channels = []
        for chat in result.chats:
            if hasattr(chat, "broadcast") and chat.broadcast:
                channels.append({
                    "id": chat.id,
                    "title": chat.title,
                    "username": chat.username or "",
                    "members": getattr(chat, "participants_count", 0) or 0,
                })
        return channels
    except Exception as e:
        log.error("Failed to search channels for '%s': %s", query, e)
        return []


@handle_flood_wait
async def extract_forwards_and_mentions(channel: str, limit: int = 50) -> list[dict]:
    """Scan channel posts for forwarded messages and @mentions — find active partners."""
    client = get_client()
    found: dict[str, dict] = {}
    try:
        entity = await client.get_entity(channel)
        messages = await client.get_messages(entity, limit=limit)
        import re
        mention_re = re.compile(r"@([A-Za-z][A-Za-z0-9_]{3,31})")

        for msg in messages:
            if msg.forward and msg.forward.chat:
                fwd_chat = msg.forward.chat
                uname = getattr(fwd_chat, "username", None)
                if uname and hasattr(fwd_chat, "broadcast") and fwd_chat.broadcast:
                    if uname not in found:
                        found[uname] = {
                            "username": uname,
                            "title": getattr(fwd_chat, "title", uname),
                            "source": "forward",
                            "post_date": msg.date.isoformat() if msg.date else "",
                        }

            if msg.text:
                for m in mention_re.findall(msg.text):
                    low = m.lower()
                    if low not in found and low not in ("everyone", "all", "admin", "here"):
                        found[low] = {
                            "username": m,
                            "title": m,
                            "source": "mention",
                            "post_date": msg.date.isoformat() if msg.date else "",
                        }

        return list(found.values())
    except Exception as e:
        log.error("Failed to extract forwards from %s: %s", channel, e)
        return []


@handle_flood_wait
async def check_channel_quality(channel: str) -> dict | None:
    """Check if channel is active and worth partnering with.
    Returns quality stats or None if channel is dead/low-quality."""
    client = get_client()
    try:
        from datetime import datetime, timezone, timedelta
        entity = await client.get_entity(channel)
        if not (hasattr(entity, "broadcast") and entity.broadcast):
            return None

        full = await client(GetFullChannelRequest(entity))
        members = full.full_chat.participants_count or 0

        messages = await client.get_messages(entity, limit=15)
        if len(messages) < 3:
            return None

        now = datetime.now(timezone.utc)
        week_ago = now - timedelta(days=7)
        posts_this_week = 0
        total_views = 0
        view_count = 0

        for msg in messages:
            if msg.date and msg.date > week_ago:
                posts_this_week += 1
            if msg.views:
                total_views += msg.views
                view_count += 1

        if posts_this_week < 3:
            return None

        avg_views = total_views // view_count if view_count else 0
        engagement = round(avg_views / members * 100, 1) if members > 0 else 0

        if avg_views < 100:
            return None

        return {
            "members": members,
            "posts_per_week": posts_this_week,
            "avg_views": avg_views,
            "engagement": engagement,
            "title": entity.title,
            "username": entity.username or "",
        }
    except Exception:
        return None
