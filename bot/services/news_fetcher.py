"""
Real-time crypto news aggregator.

Sources:
  1. RSS feeds — CoinDesk, CoinTelegraph, Decrypt, The Block, Bitcoin Magazine
  2. CoinGecko API — trending coins, global market data (free, no key)
  3. CryptoPanic API — aggregated news + Twitter sentiment (free key)
"""

import asyncio
import logging
import time
from dataclasses import dataclass, field
from html import unescape
from typing import Optional

import aiohttp
import feedparser

log = logging.getLogger(__name__)

RSS_FEEDS: dict[str, str] = {
    "CoinDesk": "https://www.coindesk.com/arc/outboundfeeds/rss/",
    "CoinTelegraph": "https://cointelegraph.com/rss",
    "Decrypt": "https://decrypt.co/feed",
    "TheBlock": "https://www.theblock.co/rss.xml",
    "BitcoinMagazine": "https://bitcoinmagazine.com/feed",
    "CryptoSlate": "https://cryptoslate.com/feed/",
}

COINGECKO_TRENDING = "https://api.coingecko.com/api/v3/search/trending"
COINGECKO_GLOBAL = "https://api.coingecko.com/api/v3/global"
COINGECKO_PRICES = (
    "https://api.coingecko.com/api/v3/simple/price"
    "?ids=bitcoin,ethereum,solana,the-open-network,binancecoin,ripple,cardano,dogecoin,avalanche-2,polkadot"
    "&vs_currencies=usd"
    "&include_24hr_change=true"
    "&include_market_cap=true"
)

CRYPTOPANIC_URL = "https://cryptopanic.com/api/free/v1/posts/"

HTTP_TIMEOUT = aiohttp.ClientTimeout(total=15)
HTTP_HEADERS = {
    "User-Agent": "Mozilla/5.0 (CryptoBot/1.0; +https://t.me/)",
    "Accept": "application/rss+xml, application/xml, text/xml, */*",
}


@dataclass
class NewsItem:
    title: str
    source: str
    summary: str = ""
    url: str = ""
    published: str = ""
    kind: str = "news"


COIN_NAMES = {
    "bitcoin": "Bitcoin (BTC)",
    "ethereum": "Ethereum (ETH)",
    "solana": "Solana (SOL)",
    "the-open-network": "TON",
    "binancecoin": "BNB",
    "ripple": "XRP",
    "cardano": "Cardano (ADA)",
    "dogecoin": "Dogecoin (DOGE)",
    "avalanche-2": "Avalanche (AVAX)",
    "polkadot": "Polkadot (DOT)",
}


@dataclass
class MarketSnapshot:
    btc_dominance: float = 0.0
    total_market_cap_usd: float = 0.0
    total_volume_24h_usd: float = 0.0
    active_cryptos: int = 0
    trending_coins: list[dict] = field(default_factory=list)
    prices: dict[str, dict] = field(default_factory=dict)


class NewsFetcher:
    """Fetches and caches crypto news from multiple free sources."""

    def __init__(self, cryptopanic_key: str = "") -> None:
        self._news_cache: list[NewsItem] = []
        self._market_cache: Optional[MarketSnapshot] = None
        self._last_news_fetch: float = 0
        self._last_market_fetch: float = 0
        self._news_ttl = 900       # 15 min
        self._market_ttl = 600     # 10 min
        self._cryptopanic_key = cryptopanic_key

    async def get_news(self, limit: int = 20) -> list[NewsItem]:
        if self._news_cache and (time.time() - self._last_news_fetch) < self._news_ttl:
            return self._news_cache[:limit]

        news: list[NewsItem] = []
        async with aiohttp.ClientSession(timeout=HTTP_TIMEOUT, headers=HTTP_HEADERS) as session:
            tasks = [self._fetch_rss(session, name, url) for name, url in RSS_FEEDS.items()]
            if self._cryptopanic_key:
                tasks.append(self._fetch_cryptopanic(session))
            results = await asyncio.gather(*tasks, return_exceptions=True)

            for result in results:
                if isinstance(result, list):
                    news.extend(result)
                elif isinstance(result, Exception):
                    log.warning("News fetch error: %s", result)

        seen_titles: set[str] = set()
        deduped: list[NewsItem] = []
        for item in news:
            key = item.title.lower().strip()[:80]
            if key not in seen_titles:
                seen_titles.add(key)
                deduped.append(item)

        deduped.sort(key=lambda x: x.published, reverse=True)
        self._news_cache = deduped
        self._last_news_fetch = time.time()
        log.info("Fetched %d news items from %d sources", len(deduped), len(RSS_FEEDS))
        return deduped[:limit]

    async def get_market(self) -> MarketSnapshot:
        if self._market_cache and (time.time() - self._last_market_fetch) < self._market_ttl:
            return self._market_cache

        snapshot = MarketSnapshot()
        async with aiohttp.ClientSession(timeout=HTTP_TIMEOUT) as session:
            global_task = self._fetch_coingecko_global(session)
            trending_task = self._fetch_coingecko_trending(session)
            prices_task = self._fetch_coingecko_prices(session)
            global_data, trending_data, prices_data = await asyncio.gather(
                global_task, trending_task, prices_task, return_exceptions=True
            )

            if isinstance(global_data, dict):
                data = global_data.get("data", {})
                snapshot.btc_dominance = round(data.get("market_cap_percentage", {}).get("btc", 0), 1)
                snapshot.total_market_cap_usd = data.get("total_market_cap", {}).get("usd", 0)
                snapshot.total_volume_24h_usd = data.get("total_volume", {}).get("usd", 0)
                snapshot.active_cryptos = data.get("active_cryptocurrencies", 0)

            if isinstance(trending_data, dict):
                coins = trending_data.get("coins", [])
                snapshot.trending_coins = [
                    {
                        "name": c.get("item", {}).get("name", ""),
                        "symbol": c.get("item", {}).get("symbol", ""),
                        "market_cap_rank": c.get("item", {}).get("market_cap_rank", 0),
                        "price_btc": c.get("item", {}).get("price_btc", 0),
                    }
                    for c in coins[:10]
                ]

            if isinstance(prices_data, dict):
                snapshot.prices = prices_data

        self._market_cache = snapshot
        self._last_market_fetch = time.time()
        btc_price = snapshot.prices.get("bitcoin", {}).get("usd", 0)
        log.info("Market data updated: BTC $%s, dom %.1f%%, trending %d coins",
                 f"{btc_price:,.0f}" if btc_price else "?",
                 snapshot.btc_dominance, len(snapshot.trending_coins))
        return snapshot

    def format_news_context(
        self,
        news: list[NewsItem],
        market: Optional[MarketSnapshot] = None,
        max_items: int = 12,
    ) -> str:
        """Format news + market data into a context string for the LLM."""
        parts: list[str] = []

        if market and market.total_market_cap_usd > 0:
            cap_b = market.total_market_cap_usd / 1e9
            vol_b = market.total_volume_24h_usd / 1e9
            parts.append(
                f"=== CRYPTO MARKET RIGHT NOW ===\n"
                f"Total Market Cap: ${cap_b:,.0f}B\n"
                f"24h Volume: ${vol_b:,.0f}B\n"
                f"BTC Dominance: {market.btc_dominance}%\n"
                f"Active Cryptocurrencies: {market.active_cryptos:,}\n"
            )

            if market.prices:
                price_lines = []
                for coin_id, data in market.prices.items():
                    name = COIN_NAMES.get(coin_id, coin_id)
                    price = data.get("usd", 0)
                    change = data.get("usd_24h_change", 0)
                    if price:
                        sign = "+" if change and change > 0 else ""
                        change_str = f" ({sign}{change:.1f}% 24h)" if change else ""
                        price_lines.append(f"  {name}: ${price:,.2f}{change_str}")
                if price_lines:
                    parts.append("Current prices:\n" + "\n".join(price_lines) + "\n")

            if market.trending_coins:
                trending_str = ", ".join(
                    f"{c['name']} ({c['symbol']})" for c in market.trending_coins[:7]
                )
                parts.append(f"Trending on CoinGecko: {trending_str}\n")

        if news:
            parts.append("=== LATEST CRYPTO NEWS (real, verified headlines) ===")
            for i, item in enumerate(news[:max_items], 1):
                summary = f" — {item.summary[:200]}" if item.summary else ""
                parts.append(f"{i}. [{item.source}] {item.title}{summary}")

        return "\n".join(parts)

    def invalidate_cache(self) -> None:
        self._last_news_fetch = 0
        self._last_market_fetch = 0

    # ──────── Private fetchers ────────

    async def _fetch_rss(self, session: aiohttp.ClientSession, source: str, url: str) -> list[NewsItem]:
        items: list[NewsItem] = []
        try:
            async with session.get(url) as resp:
                if resp.status != 200:
                    log.warning("RSS %s returned %d", source, resp.status)
                    return items
                raw = await resp.text()

            feed = await asyncio.get_event_loop().run_in_executor(None, feedparser.parse, raw)

            for entry in feed.entries[:8]:
                title = unescape(entry.get("title", "")).strip()
                summary = unescape(entry.get("summary", entry.get("description", ""))).strip()
                summary = summary.replace("<p>", "").replace("</p>", "").strip()
                if len(summary) > 300:
                    summary = summary[:300] + "..."

                items.append(NewsItem(
                    title=title,
                    source=source,
                    summary=summary,
                    url=entry.get("link", ""),
                    published=entry.get("published", ""),
                    kind="rss",
                ))
        except Exception as e:
            log.warning("RSS fetch error (%s): %s", source, e)
        return items

    async def _fetch_cryptopanic(self, session: aiohttp.ClientSession) -> list[NewsItem]:
        items: list[NewsItem] = []
        try:
            params = {"auth_token": self._cryptopanic_key, "public": "true", "kind": "news"}
            async with session.get(CRYPTOPANIC_URL, params=params) as resp:
                if resp.status != 200:
                    return items
                data = await resp.json()

            for post in data.get("results", [])[:10]:
                items.append(NewsItem(
                    title=post.get("title", ""),
                    source="CryptoPanic",
                    url=post.get("url", ""),
                    published=post.get("published_at", ""),
                    kind="cryptopanic",
                ))
        except Exception as e:
            log.warning("CryptoPanic fetch error: %s", e)
        return items

    async def _fetch_coingecko_prices(self, session: aiohttp.ClientSession) -> dict:
        try:
            async with session.get(COINGECKO_PRICES) as resp:
                if resp.status == 200:
                    return await resp.json()
        except Exception as e:
            log.warning("CoinGecko prices error: %s", e)
        return {}

    async def _fetch_coingecko_global(self, session: aiohttp.ClientSession) -> dict:
        try:
            async with session.get(COINGECKO_GLOBAL) as resp:
                if resp.status == 200:
                    return await resp.json()
        except Exception as e:
            log.warning("CoinGecko global error: %s", e)
        return {}

    async def _fetch_coingecko_trending(self, session: aiohttp.ClientSession) -> dict:
        try:
            async with session.get(COINGECKO_TRENDING) as resp:
                if resp.status == 200:
                    return await resp.json()
        except Exception as e:
            log.warning("CoinGecko trending error: %s", e)
        return {}


# Global singleton
_fetcher: Optional[NewsFetcher] = None


def get_news_fetcher() -> NewsFetcher:
    global _fetcher
    if _fetcher is None:
        from bot.config import settings
        _fetcher = NewsFetcher(cryptopanic_key=getattr(settings, "cryptopanic_api_key", "") or "")
    return _fetcher
