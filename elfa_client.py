"""
Elfa AI API Client with time-framing support.

Supports timeframes: 15m, 30m, 1h, 4h, 8h, 12h, 24h, 3d, 7d

Endpoints use either:
  - timeWindow param (top-mentions, keyword-mentions, event-summary,
    trending-narratives, token-news)
  - from/to epoch timestamps (trending-tokens, trending-cas)
"""

import os
import time
from datetime import datetime, timezone, timedelta

import requests
from dotenv import load_dotenv

load_dotenv()

BASE_URL = "https://api.elfa.ai/v2"

TIMEFRAME_DELTAS = {
    "15m": timedelta(minutes=15),
    "30m": timedelta(minutes=30),
    "1h": timedelta(hours=1),
    "4h": timedelta(hours=4),
    "8h": timedelta(hours=8),
    "12h": timedelta(hours=12),
    "24h": timedelta(hours=24),
    "3d": timedelta(days=3),
    "7d": timedelta(days=7),
}

VALID_TIMEFRAMES = list(TIMEFRAME_DELTAS.keys())


def _get_api_key():
    key = os.getenv("ELFA_API_KEY")
    if not key:
        raise RuntimeError(
            "ELFA_API_KEY not set. Export it or add it to a .env file."
        )
    return key


def _headers():
    return {"x-elfa-api-key": _get_api_key()}


def _validate_tf(timeframe: str):
    if timeframe not in TIMEFRAME_DELTAS:
        raise ValueError(
            f"Invalid timeframe '{timeframe}'. Choose from: {VALID_TIMEFRAMES}"
        )


def _timeframe_to_from_to(timeframe: str):
    """Convert a timeframe string to (from_ts, to_ts) as epoch seconds."""
    _validate_tf(timeframe)
    now = datetime.now(timezone.utc)
    from_dt = now - TIMEFRAME_DELTAS[timeframe]
    return int(from_dt.timestamp()), int(now.timestamp())


def _get(endpoint: str, params: dict | None = None, retries: int = 3):
    """GET request with retry on rate-limit."""
    url = f"{BASE_URL}/{endpoint}"
    for attempt in range(retries):
        resp = requests.get(url, headers=_headers(), params=params or {}, timeout=30)
        if resp.status_code == 429:
            wait = int(resp.headers.get("Retry-After", 2 ** (attempt + 1)))
            time.sleep(wait)
            continue
        resp.raise_for_status()
        return resp.json()
    raise RuntimeError("Rate limit exceeded after retries.")


def _post(endpoint: str, json_body: dict, retries: int = 3):
    """POST request with retry on rate-limit."""
    url = f"{BASE_URL}/{endpoint}"
    for attempt in range(retries):
        resp = requests.post(
            url, headers=_headers(), json=json_body, timeout=60
        )
        if resp.status_code == 429:
            wait = int(resp.headers.get("Retry-After", 2 ** (attempt + 1)))
            time.sleep(wait)
            continue
        resp.raise_for_status()
        return resp.json()
    raise RuntimeError("Rate limit exceeded after retries.")


# -- Health --

def ping():
    """Health check. Returns {success, data: {message: 'pong'}}."""
    return _get("ping")


# -- Trending Tokens (uses from/to) --

def trending_tokens(timeframe: str = "24h"):
    """Get trending tokens within a timeframe."""
    from_ts, to_ts = _timeframe_to_from_to(timeframe)
    return _get("aggregations/trending-tokens", {"from": from_ts, "to": to_ts})


# -- Top Mentions (uses ticker + timeWindow) --

def top_mentions(
    ticker: str = "BTC",
    timeframe: str = "24h",
    limit: int = 10,
):
    """Get top mentions for a ticker symbol."""
    _validate_tf(timeframe)
    return _get(
        "data/top-mentions",
        {"ticker": ticker, "timeWindow": timeframe, "limit": limit},
    )


# -- Keyword Mentions Search (uses keywords + timeWindow) --

def keyword_mentions(
    keywords: str,
    timeframe: str = "24h",
    limit: int = 20,
):
    """Search mentions by keywords or account name within a time period."""
    _validate_tf(timeframe)
    return _get(
        "data/keyword-mentions",
        {"keywords": keywords, "timeWindow": timeframe, "limit": limit},
    )


# -- Account Smart Stats --

def account_smart_stats(username: str):
    """Get smart engagement stats for a Twitter/X account."""
    return _get("account/smart-stats", {"username": username})


# -- Event Summary (uses keywords + timeWindow, 5 credits) --

def event_summary(keywords: str, timeframe: str = "24h"):
    """AI-generated event summary from keyword mentions."""
    _validate_tf(timeframe)
    return _get(
        "data/event-summary",
        {"keywords": keywords, "timeWindow": timeframe},
    )


# -- Trending Narratives (uses timeWindow, 5 credits) --

def trending_narratives(timeframe: str = "24h"):
    """Get trending crypto narratives from Twitter analysis."""
    _validate_tf(timeframe)
    return _get(
        "data/trending-narratives",
        {"timeWindow": timeframe},
    )


# -- Token News (uses ticker + timeWindow) --

def token_news(ticker: str = "BTC", timeframe: str = "24h", limit: int = 10):
    """Retrieve token-related news mentions."""
    _validate_tf(timeframe)
    return _get(
        "data/token-news",
        {"ticker": ticker, "timeWindow": timeframe, "limit": limit},
    )


# -- Trending Contract Addresses (uses from/to) --

def trending_cas_twitter(timeframe: str = "24h"):
    """Trending contract addresses on Twitter/X."""
    from_ts, to_ts = _timeframe_to_from_to(timeframe)
    return _get(
        "aggregations/trending-cas/twitter",
        {"from": from_ts, "to": to_ts},
    )


def trending_cas_telegram(timeframe: str = "24h"):
    """Trending contract addresses on Telegram."""
    from_ts, to_ts = _timeframe_to_from_to(timeframe)
    return _get(
        "aggregations/trending-cas/telegram",
        {"from": from_ts, "to": to_ts},
    )


# -- AI Chat (requires PAYG+ plan) --

def chat(
    message: str,
    session_id: str | None = None,
    analysis_type: str = "chat",
    asset_metadata: dict | None = None,
):
    """
    Chat with Elfa AI. Requires PAYG or higher subscription.

    analysis_type: chat | macro | summary | tokenIntro | tokenAnalysis | accountAnalysis
    asset_metadata: {symbol, chain, contractAddress, username} as needed.
    """
    body = {"message": message, "analysisType": analysis_type}
    if session_id:
        body["sessionId"] = session_id
    if asset_metadata:
        body["assetMetadata"] = asset_metadata
    return _post("chat", body)

