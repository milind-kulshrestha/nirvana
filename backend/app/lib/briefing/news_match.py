"""Deterministic news <-> holdings matcher (issue #183).

Links each staged headline to the watchlist/portfolio symbols it mentions, so
"N headlines touch your holdings" is a fact, not an LLM guess. Port of
worldmonitor's ``matchesMarketHeadline``:

* Ticker: case-sensitive word-boundary match ("CAT" never hits "category").
  1-char tickers are never ticker-matched (too noisy: "F", "T").
* Name: case-insensitive substring after stripping suffix tokens (inc, corp,
  ...). A stripped name shorter than 4 chars is skipped.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import logging
import re

from app.lib import market_data

logger = logging.getLogger(__name__)

_STRIP_TOKENS = {
    "inc",
    "corp",
    "corporation",
    "ltd",
    "plc",
    "co",
    "company",
    "holdings",
    "group",
    "the",
}
_MIN_NAME_CHARS = 4


def _normalize(text: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text.lower()).split())


def strip_name(name: str | None) -> str | None:
    """Company name -> match key, or None when too short to match safely."""
    if not name:
        return None
    tokens = _normalize(name).split()
    kept: list[str] = []
    for i, tok in enumerate(tokens):
        if tok in _STRIP_TOKENS:
            continue
        if tok == "class" and i + 1 < len(tokens) and tokens[i + 1] in ("a", "b"):
            continue
        if tok in ("a", "b") and i > 0 and tokens[i - 1] == "class":
            continue
        kept.append(tok)
    stripped = " ".join(kept)
    # Length ignores spaces: "AT&T" -> "at t" is 3 chars and would hit "at the".
    return stripped if len(stripped.replace(" ", "")) >= _MIN_NAME_CHARS else None


def match_symbol(text: str, symbol: str, name: str | None) -> tuple[str, str] | None:
    """Return ``(match_kind, matched_text)`` for one symbol, preferring ticker."""
    if len(symbol) > 1 and re.search(
        rf"(?<![A-Za-z0-9]){re.escape(symbol)}(?![A-Za-z0-9])", text
    ):
        return ("ticker", symbol)
    key = strip_name(name)
    # ponytail: plain substring per spec, so "apple" also hits "pineapple".
    if key and key in _normalize(text):
        return ("name", key)
    return None


def company_name(symbol: str) -> str | None:
    """Company name from the (cached, enveloped) fundamentals op; None on error."""
    env = market_data.get_fundamentals(symbol)
    if env.get("meta", {}).get("error") or not env.get("data"):
        return None
    return env["data"].get("company_name")


def holdings_universe(db, user_id: int) -> set[str]:
    """Upper-cased union of the user's watchlist symbols + portfolio symbols."""
    from app.models.portfolio_position import PortfolioPosition
    from app.models.watchlist import Watchlist
    from app.models.watchlist_item import WatchlistItem

    watch = (
        db.query(WatchlistItem.symbol)
        .join(Watchlist, WatchlistItem.watchlist_id == Watchlist.id)
        .filter(Watchlist.user_id == user_id)
        .all()
    )
    # PortfolioPosition has no user_id — the portfolio is single-tenant.
    held = db.query(PortfolioPosition.symbol).all()
    return {row[0].upper() for row in (*watch, *held) if row[0]}


def link_news_items(db, items, user_id: int, *, company_name=None) -> int:
    """Link ``items`` to the user's symbols. Idempotent. Returns links inserted."""
    from app.models.briefing import NewsSymbolLink

    universe = holdings_universe(db, user_id)
    if not items or not universe:
        return 0
    lookup = company_name or globals()["company_name"]
    symbols = sorted(universe)

    def _safe_name(sym: str) -> tuple[str, str | None]:
        try:
            return sym, lookup(sym)
        except Exception:
            logger.warning("news_match: no company name for %s", sym, exc_info=True)
            return sym, None

    if len(symbols) <= 1:
        names = dict(_safe_name(s) for s in symbols)
    else:
        with ThreadPoolExecutor(max_workers=min(8, len(symbols))) as pool:
            names = dict(pool.map(_safe_name, symbols))

    existing = {
        (row[0], row[1])
        for row in db.query(NewsSymbolLink.news_item_id, NewsSymbolLink.symbol)
        .filter(NewsSymbolLink.news_item_id.in_([i.id for i in items]))
        .all()
    }
    inserted = 0
    for item in items:
        text = f"{item.title}\n{item.summary or ''}"
        for sym in sorted(universe):
            if (item.id, sym) in existing:
                continue
            hit = match_symbol(text, sym, names[sym])
            if hit:
                db.add(
                    NewsSymbolLink(
                        news_item_id=item.id,
                        symbol=sym,
                        match_kind=hit[0],
                        matched_text=hit[1][:200],
                    )
                )
                inserted += 1
    db.commit()
    return inserted
