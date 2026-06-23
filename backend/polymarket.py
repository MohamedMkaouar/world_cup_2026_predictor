"""Polymarket Gamma API client with a small in-memory cache.

World Cup 2026 match events use the slug pattern:
    fifwc-<home>-<away>-YYYY-MM-DD                 -> 1X2 moneyline (3 Yes/No markets)
    fifwc-<home>-<away>-YYYY-MM-DD-exact-score     -> exact score markets (+ "Any Other Score")
    fifwc-<home>-<away>-YYYY-MM-DD-more-markets    -> totals (O/U), spreads, BTTS, ...
"""

from __future__ import annotations

import json
import re
import threading
import time

import httpx

GAMMA = "https://gamma-api.polymarket.com"
TAG_SLUG = "fifa-world-cup"
CACHE_TTL = 300  # seconds

MATCH_SLUG_RE = re.compile(r"^fifwc-[a-z0-9]+-[a-z0-9]+-\d{4}-\d{2}-\d{2}$")
COMPANION_SUFFIXES = ("-exact-score", "-more-markets", "-halftime-result")

_lock = threading.Lock()
_cache: dict = {"ts": 0.0, "data": None}


def _fetch_all_events() -> list[dict]:
    events: list[dict] = []
    offset = 0
    with httpx.Client(timeout=30, verify=False) as client:
        while True:
            resp = client.get(
                f"{GAMMA}/events",
                params={
                    "limit": 100,
                    "offset": offset,
                    "closed": "false",
                    "tag_slug": TAG_SLUG,
                },
            )
            resp.raise_for_status()
            page = resp.json()
            events.extend(page)
            if len(page) < 100:
                break
            offset += 100
    return events


def get_world_cup_data(force: bool = False) -> dict:
    """Return {"matches": {base_slug: event}, "companions": {base_slug: {kind: event}}, "fetched_at": ts}."""
    with _lock:
        if not force and _cache["data"] is not None and time.time() - _cache["ts"] < CACHE_TTL:
            return _cache["data"]
        events = _fetch_all_events()
        matches: dict[str, dict] = {}
        companions: dict[str, dict] = {}
        for event in events:
            slug = event.get("slug") or ""
            if MATCH_SLUG_RE.match(slug):
                matches[slug] = event
            else:
                for suffix in COMPANION_SUFFIXES:
                    if slug.endswith(suffix):
                        base = slug[: -len(suffix)]
                        companions.setdefault(base, {})[suffix[1:]] = event
                        break
        data = {"matches": matches, "companions": companions, "fetched_at": time.time()}
        _cache["ts"] = time.time()
        _cache["data"] = data
        return data


def parse_prices(market: dict) -> dict[str, float]:
    """Map outcome label -> price for a market ({"Yes": 0.69, "No": 0.31})."""
    try:
        outcomes = json.loads(market.get("outcomes") or "[]")
        prices = json.loads(market.get("outcomePrices") or "[]")
    except (TypeError, ValueError):
        return {}
    if not outcomes or len(outcomes) != len(prices):
        return {}
    try:
        return {o: float(p) for o, p in zip(outcomes, prices)}
    except (TypeError, ValueError):
        return {}


def game_start_time(event: dict) -> str | None:
    for market in event.get("markets", []):
        gst = market.get("gameStartTime")
        if gst:
            # "2026-06-11 19:00:00+00" -> ISO 8601
            return gst.replace(" ", "T").replace("+00", "+00:00")
    return None
