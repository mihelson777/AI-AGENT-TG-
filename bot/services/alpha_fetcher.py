"""
Crypto Alpha fetcher — discovers new projects, testnets, airdrops, DeFi protocols.

Sources:
  1. CoinGecko — recently added coins, coin details
  2. DeFiLlama — new DeFi protocols by TVL
  3. Existing RSS feeds — filtered for airdrop/testnet/launch keywords
"""

import asyncio
import json
import logging
import time
from dataclasses import dataclass, field
from typing import Optional

import aiohttp

log = logging.getLogger(__name__)

COINGECKO_NEW = "https://api.coingecko.com/api/v3/coins/list?include_platform=true"
COINGECKO_MARKETS = (
    "https://api.coingecko.com/api/v3/coins/markets"
    "?vs_currency=usd&order=id_asc&per_page=30&page=1"
    "&sparkline=false&price_change_percentage=24h"
    "&category=recently-added"
)
COINGECKO_COIN = "https://api.coingecko.com/api/v3/coins/{coin_id}"

DEFILLAMA_PROTOCOLS = "https://api.llama.fi/protocols"

HTTP_TIMEOUT = aiohttp.ClientTimeout(total=20)

ALPHA_KEYWORDS = [
    "testnet", "airdrop", "launch", "mainnet", "token launch",
    "тестнет", "аирдроп", "запуск", "мейннет", "листинг",
    "IDO", "ICO", "TGE", "token generation", "early access",
    "incentivized testnet", "points program", "rewards program",
]


@dataclass
class ProjectInfo:
    coin_id: str
    name: str
    symbol: str = ""
    category: str = "new_coin"
    description: str = ""
    platforms: str = ""
    market_cap: float = 0
    price_usd: float = 0
    price_change_24h: float = 0
    tvl: float = 0
    website: str = ""
    twitter: str = ""
    telegram_url: str = ""
    categories: str = ""
    data_json: str = "{}"


class AlphaFetcher:
    """Discovers new crypto projects from multiple free sources."""

    def __init__(self) -> None:
        self._new_coins_cache: list[ProjectInfo] = []
        self._defi_cache: list[ProjectInfo] = []
        self._last_coins_fetch: float = 0
        self._last_defi_fetch: float = 0
        self._cache_ttl = 1800  # 30 min

    async def get_new_coins(self, limit: int = 20) -> list[ProjectInfo]:
        if self._new_coins_cache and (time.time() - self._last_coins_fetch) < self._cache_ttl:
            return self._new_coins_cache[:limit]

        projects: list[ProjectInfo] = []
        async with aiohttp.ClientSession(timeout=HTTP_TIMEOUT) as session:
            try:
                async with session.get(COINGECKO_MARKETS) as resp:
                    if resp.status != 200:
                        log.warning("CoinGecko markets returned %d", resp.status)
                        return self._new_coins_cache[:limit]
                    data = await resp.json()

                for coin in data:
                    projects.append(ProjectInfo(
                        coin_id=coin.get("id", ""),
                        name=coin.get("name", ""),
                        symbol=coin.get("symbol", "").upper(),
                        category="new_coin",
                        price_usd=coin.get("current_price") or 0,
                        market_cap=coin.get("market_cap") or 0,
                        price_change_24h=coin.get("price_change_percentage_24h") or 0,
                        data_json=json.dumps({
                            "image": coin.get("image", ""),
                            "total_volume": coin.get("total_volume") or 0,
                            "high_24h": coin.get("high_24h") or 0,
                            "low_24h": coin.get("low_24h") or 0,
                            "ath": coin.get("ath") or 0,
                            "market_cap_rank": coin.get("market_cap_rank") or 0,
                        }),
                    ))
            except Exception as e:
                log.warning("CoinGecko new coins error: %s", e)

        self._new_coins_cache = projects
        self._last_coins_fetch = time.time()
        log.info("Fetched %d new coins from CoinGecko", len(projects))
        return projects[:limit]

    async def get_coin_details(self, coin_id: str) -> Optional[ProjectInfo]:
        url = COINGECKO_COIN.format(coin_id=coin_id)
        async with aiohttp.ClientSession(timeout=HTTP_TIMEOUT) as session:
            try:
                params = {
                    "localization": "false",
                    "tickers": "false",
                    "market_data": "true",
                    "community_data": "true",
                    "developer_data": "false",
                }
                async with session.get(url, params=params) as resp:
                    if resp.status != 200:
                        return None
                    data = await resp.json()

                desc = data.get("description", {}).get("en", "")[:1000]
                links = data.get("links", {})
                market = data.get("market_data", {})
                platforms_raw = data.get("platforms", {})
                platforms = ", ".join(k for k in platforms_raw if k) if platforms_raw else ""
                categories = ", ".join(data.get("categories", [])[:5])

                homepage = links.get("homepage", [""])[0] if links.get("homepage") else ""
                twitter = links.get("twitter_screen_name", "")
                tg = links.get("telegram_channel_identifier", "")

                return ProjectInfo(
                    coin_id=coin_id,
                    name=data.get("name", ""),
                    symbol=data.get("symbol", "").upper(),
                    category="new_coin",
                    description=desc,
                    platforms=platforms,
                    market_cap=market.get("market_cap", {}).get("usd", 0) or 0,
                    price_usd=market.get("current_price", {}).get("usd", 0) or 0,
                    price_change_24h=market.get("price_change_percentage_24h") or 0,
                    tvl=market.get("total_value_locked", {}).get("usd", 0) if market.get("total_value_locked") else 0,
                    website=homepage,
                    twitter=f"@{twitter}" if twitter else "",
                    telegram_url=f"https://t.me/{tg}" if tg else "",
                    categories=categories,
                    data_json=json.dumps({
                        "genesis_date": data.get("genesis_date", ""),
                        "sentiment_up": data.get("sentiment_votes_up_percentage", 0),
                        "sentiment_down": data.get("sentiment_votes_down_percentage", 0),
                        "watchlist_users": data.get("watchlist_portfolio_users", 0),
                        "coingecko_rank": data.get("coingecko_rank", 0),
                        "coingecko_score": data.get("coingecko_score", 0),
                        "community_score": data.get("community_score", 0),
                        "developer_score": data.get("developer_score", 0),
                        "ath_usd": market.get("ath", {}).get("usd", 0) if market.get("ath") else 0,
                        "total_supply": market.get("total_supply") or 0,
                        "circulating_supply": market.get("circulating_supply") or 0,
                    }),
                )
            except Exception as e:
                log.warning("CoinGecko coin detail error for %s: %s", coin_id, e)
                return None

    async def get_defi_protocols(self, min_tvl: float = 100_000, max_results: int = 15) -> list[ProjectInfo]:
        if self._defi_cache and (time.time() - self._last_defi_fetch) < self._cache_ttl:
            return self._defi_cache[:max_results]

        projects: list[ProjectInfo] = []
        async with aiohttp.ClientSession(timeout=HTTP_TIMEOUT) as session:
            try:
                async with session.get(DEFILLAMA_PROTOCOLS) as resp:
                    if resp.status != 200:
                        return self._defi_cache[:max_results]
                    data = await resp.json()

                sorted_by_change = sorted(
                    [p for p in data if (p.get("tvl") or 0) >= min_tvl],
                    key=lambda p: p.get("change_1d") or 0,
                    reverse=True,
                )

                for proto in sorted_by_change[:max_results]:
                    chains = ", ".join(proto.get("chains", [])[:5])
                    projects.append(ProjectInfo(
                        coin_id=f"defi-{proto.get('slug', proto.get('name', '').lower())}",
                        name=proto.get("name", ""),
                        symbol=proto.get("symbol", "").upper(),
                        category="defi",
                        description=proto.get("description", "")[:500],
                        platforms=chains,
                        tvl=proto.get("tvl") or 0,
                        website=proto.get("url", ""),
                        twitter=f"@{proto['twitter']}" if proto.get("twitter") else "",
                        categories=proto.get("category", ""),
                        data_json=json.dumps({
                            "change_1d": proto.get("change_1d") or 0,
                            "change_7d": proto.get("change_7d") or 0,
                            "chains": proto.get("chains", []),
                            "mcaptvl": proto.get("mcap/tvl") or 0,
                            "staking": proto.get("staking") or 0,
                        }),
                    ))
            except Exception as e:
                log.warning("DeFiLlama error: %s", e)

        self._defi_cache = projects
        self._last_defi_fetch = time.time()
        log.info("Fetched %d DeFi protocols from DeFiLlama (TVL >= $%s)", len(projects), f"{min_tvl:,.0f}")
        return projects[:max_results]

    async def get_airdrop_news(self) -> list[dict]:
        """Filter existing RSS news for airdrop/testnet keywords."""
        from bot.services.news_fetcher import get_news_fetcher
        fetcher = get_news_fetcher()
        all_news = await fetcher.get_news(limit=50)
        results = []
        for item in all_news:
            combined = f"{item.title} {item.summary}".lower()
            if any(kw.lower() in combined for kw in ALPHA_KEYWORDS):
                results.append({
                    "title": item.title,
                    "source": item.source,
                    "summary": item.summary,
                    "url": item.url,
                    "category": _classify_news(combined),
                })
        log.info("Found %d alpha news items from RSS", len(results))
        return results


def _classify_news(text: str) -> str:
    text = text.lower()
    if any(w in text for w in ["airdrop", "аирдроп", "points program", "rewards"]):
        return "airdrop"
    if any(w in text for w in ["testnet", "тестнет", "incentivized"]):
        return "testnet"
    if any(w in text for w in ["mainnet", "мейннет", "launch", "запуск", "tge"]):
        return "launch"
    return "new_coin"


_alpha_fetcher: Optional[AlphaFetcher] = None


def get_alpha_fetcher() -> AlphaFetcher:
    global _alpha_fetcher
    if _alpha_fetcher is None:
        _alpha_fetcher = AlphaFetcher()
    return _alpha_fetcher
