"""Memory facts, model registry, pending actions, news/signals, and conversation search tools."""

import logging
import re
from datetime import datetime, timezone

from app.config import settings
from app.lib.agent.state_patch import PatchOp, StatePatch
from app.lib.agent.tool_protocol import ToolContext, ToolResult
from app.models.memory_fact import MemoryFact
from app.models.pending_action import PendingAction

logger = logging.getLogger(__name__)

async def handle_propose_action(input: dict, ctx: ToolContext) -> ToolResult:
    """Create a pending action that requires user confirmation."""
    try:
        action = PendingAction(
            user_id=ctx.user_id,
            conversation_id=input.get("_conversation_id"),
            action_type=input["action_type"],
            action_payload=input["payload"],
            status="pending",
        )
        ctx.db.add(action)
        ctx.db.commit()
        ctx.db.refresh(action)
        return ToolResult(
            output={
                "pending_action_id": action.id,
                "requires_confirmation": True,
                "description": input["description"],
                "action_type": input["action_type"],
            }
        )
    except Exception as e:
        return ToolResult(error=str(e))


async def handle_get_user_memory(input: dict, ctx: ToolContext) -> ToolResult:
    """Get remembered facts about the user."""
    facts = ctx.db.query(MemoryFact).filter(MemoryFact.user_id == ctx.user_id).all()
    return ToolResult(
        output=[
            {"type": f.fact_type, "content": f.content, "confidence": f.confidence}
            for f in facts
        ]
    )


# Near-duplicate threshold: two facts of the same type whose contents exceed
# this difflib similarity ratio are treated as the same fact and updated in
# place rather than appended (issue #128).
_MEMORY_DEDUP_RATIO = 0.85


async def handle_remember_fact(input: dict, ctx: ToolContext) -> ToolResult:
    """Deliberately save (or update) a fact the user stated.

    Unlike automatic post-turn extraction, this is the agent acting on an
    explicit "remember X" from the user. Near-duplicates (same fact_type,
    difflib ratio > 0.85) update the existing row in place instead of appending
    a second copy, so curated memory doesn't accumulate near-identical entries.
    Every create/update writes a StateLog row.
    """
    import difflib

    from app.lib.agent import state_log
    from app.lib.agent.memory_schemas import FactType

    content = (input.get("content") or "").strip()
    if not content:
        return ToolResult(error="content is required")

    fact_type = input.get("fact_type")
    valid_types = {t.value for t in FactType}
    if fact_type not in valid_types:
        return ToolResult(
            error=f"fact_type must be one of {sorted(valid_types)}, got {fact_type!r}"
        )

    existing = (
        ctx.db.query(MemoryFact)
        .filter(
            MemoryFact.user_id == ctx.user_id,
            MemoryFact.fact_type == fact_type,
        )
        .all()
    )
    match = next(
        (
            f
            for f in existing
            if difflib.SequenceMatcher(None, f.content, content).ratio()
            > _MEMORY_DEDUP_RATIO
        ),
        None,
    )

    if match is not None:
        before = {"content": match.content}
        match.content = content
        match.conversation_id = ctx.conversation_id
        ctx.db.commit()
        ctx.db.refresh(match)
        state_log.record(
            ctx.db,
            user_id=ctx.user_id,
            conversation_id=ctx.conversation_id,
            action_type="remember_fact",
            before_snapshot=before,
            after_snapshot={"fact_id": match.id, "content": content},
            source="harness",
            trigger=ctx.trigger,
        )
        return ToolResult(
            output={
                "fact_id": match.id,
                "content": content,
                "fact_type": fact_type,
                "updated": True,
            }
        )

    fact = MemoryFact(
        user_id=ctx.user_id,
        conversation_id=ctx.conversation_id,
        fact_type=fact_type,
        content=content,
    )
    ctx.db.add(fact)
    ctx.db.commit()
    ctx.db.refresh(fact)
    state_log.record(
        ctx.db,
        user_id=ctx.user_id,
        conversation_id=ctx.conversation_id,
        action_type="remember_fact",
        before_snapshot=None,
        after_snapshot={"fact_id": fact.id, "content": content},
        source="harness",
        trigger=ctx.trigger,
    )
    return ToolResult(
        output={
            "fact_id": fact.id,
            "content": content,
            "fact_type": fact_type,
            "updated": False,
        }
    )


async def handle_add_model(input: dict, ctx: ToolContext) -> ToolResult:
    """Append a new model entry to the live registry in ~/.nirvana/config.json."""
    from app.lib.config_manager import config_manager
    from app.lib.agent.models import (
        _PROVIDER_CONFIG_KEY,
        get_model_registry,
    )

    model_id = (input.get("id") or "").strip()
    display_name = (input.get("display_name") or "").strip()
    provider = (input.get("provider") or "").strip()
    if not model_id or not display_name or not provider:
        return ToolResult(error="id, display_name, and provider are required")

    config_key = (input.get("config_key") or "").strip() or _PROVIDER_CONFIG_KEY.get(
        provider, f"{provider}_api_key"
    )

    registry = get_model_registry()
    if any(m["id"] == model_id for m in registry):
        return ToolResult(
            output={"id": model_id, "added": False, "reason": "already in registry"}
        )

    entry: dict = {
        "id": model_id,
        "display_name": display_name,
        "provider": provider,
        "config_key": config_key,
    }
    base_url = (input.get("base_url") or "").strip()
    if base_url:
        entry["base_url"] = base_url

    registry.append(entry)
    config_manager.set("model_registry", registry)
    return ToolResult(
        output={"id": model_id, "display_name": display_name, "added": True}
    )


async def handle_forget_fact(input: dict, ctx: ToolContext) -> ToolResult:
    """Hard-delete a remembered fact by id (destructive → requires Ask).

    Scoped to the caller's own facts so one user can't delete another's.
    Writes a StateLog row capturing the deleted content.
    """
    from app.lib.agent import state_log

    fact_id = input.get("fact_id")
    fact = (
        ctx.db.query(MemoryFact)
        .filter(MemoryFact.id == fact_id, MemoryFact.user_id == ctx.user_id)
        .first()
    )
    if fact is None:
        return ToolResult(error=f"No remembered fact with id {fact_id}")

    before = {
        "fact_id": fact.id,
        "fact_type": fact.fact_type,
        "content": fact.content,
    }
    ctx.db.delete(fact)
    ctx.db.commit()
    state_log.record(
        ctx.db,
        user_id=ctx.user_id,
        conversation_id=ctx.conversation_id,
        action_type="forget_fact",
        before_snapshot=before,
        after_snapshot=None,
        source="harness",
        trigger=ctx.trigger,
    )
    return ToolResult(output={"fact_id": fact_id, "forgotten": True})

_MIN_EVIDENCE_CHARS = 20


async def handle_get_news_items(input: dict, ctx: ToolContext) -> ToolResult:
    """Staged news items within the lookback window, newest first.

    Optional ``symbol`` / ``holdings_only`` keep only items linked to that
    symbol / to the user's watchlist + portfolio symbols.
    """
    from datetime import timedelta

    from sqlalchemy import func

    from app.lib.briefing.news_match import holdings_universe
    from app.models.briefing import NewsItem, NewsSymbolLink

    lookback_hours = input.get("lookback_hours") or 36
    cutoff = datetime.utcnow() - timedelta(hours=lookback_hours)
    query = (
        ctx.db.query(NewsItem)
        .filter(NewsItem.published_missing.is_(False))
        .filter(func.coalesce(NewsItem.published_at, NewsItem.fetched_at) >= cutoff)
    )
    # Symbol filters ride the news_symbol_links join table (issue #183).
    symbols: set[str] | None = None
    if input.get("holdings_only"):
        symbols = holdings_universe(ctx.db, ctx.user_id)
    if input.get("symbol"):
        wanted = input["symbol"].strip().upper()
        symbols = {wanted} if symbols is None else symbols & {wanted}
    if symbols is not None:
        linked = ctx.db.query(NewsSymbolLink.news_item_id).filter(
            NewsSymbolLink.symbol.in_(symbols)
        )
        query = query.filter(NewsItem.id.in_(linked))
    rows = (
        query.order_by(func.coalesce(NewsItem.published_at, NewsItem.fetched_at).desc())
        .limit(200)
        .all()
    )
    return ToolResult(
        output={
            "lookback_hours": lookback_hours,
            "count": len(rows),
            "items": [
                {
                    "title": r.title,
                    "summary": r.summary,
                    "link": r.link,
                    "feed_name": r.feed_name,
                    "published_at": r.published_at.isoformat()
                    if r.published_at
                    else None,
                }
                for r in rows
            ],
        }
    )

async def handle_get_signal_history(input: dict, ctx: ToolContext) -> ToolResult:
    """Past signals for a subject — powers 'what happened last time this fired'."""
    from sqlalchemy import func

    from app.models.briefing import Signal

    subject = input["subject"].strip()
    limit = input.get("limit") or 5
    query = ctx.db.query(Signal).filter(
        Signal.user_id == ctx.user_id,
        func.upper(Signal.subject) == subject.upper(),
    )
    if input.get("signal_type"):
        query = query.filter(Signal.signal_type == input["signal_type"])
    rows = query.order_by(Signal.run_date.desc(), Signal.id.desc()).limit(limit).all()
    return ToolResult(
        output={
            "subject": subject,
            "signals": [
                {
                    "run_date": r.run_date.isoformat(),
                    "subject": r.subject,
                    "signal_type": r.signal_type,
                    "evidence": r.evidence,
                    "score": r.score,
                    "why_now": r.why_now,
                    "recommended_move": r.recommended_move,
                    "included_in_briefing": r.included_in_briefing,
                    "outcome_note": r.outcome_note,
                    "outcome_score": r.outcome_score,
                }
                for r in rows
            ],
        }
    )


async def handle_get_signal_convergence(input: dict, ctx: ToolContext) -> ToolResult:
    """Subjects where several independent signals stack up (schema D, #184)."""
    from app.lib.briefing.convergence import convergence

    window_days = input.get("window_days") or 14
    return ToolResult(
        output={
            "window_days": window_days,
            "clusters": convergence(ctx.db, ctx.user_id, window_days),
        }
    )


def _snippet(content: str, width: int = 160) -> str:
    """One-line snippet: collapse whitespace, truncate to `width` chars."""
    flat = " ".join((content or "").split())
    return flat if len(flat) <= width else flat[: width - 1] + "…"


async def handle_search_conversations(input: dict, ctx: ToolContext) -> ToolResult:
    """Cross-session recall over past conversations (issue #127).

    A lean grep primitive, agent-driven, zero LLM cost. Three modes:
    - ``around_message_id`` set -> scroll: a context window around that message.
    - ``query`` set -> search: flat matches (conversation id, message id, snippet).
    - neither -> browse: recent conversations, newest first.

    Dual-mode: SQLite uses the FTS5 ``messages_fts`` index; Postgres falls back
    to an ILIKE scan over the live messages table.
    """
    from sqlalchemy import func, text

    from app.models.conversation import Conversation
    from app.models.message import Message

    limit = max(1, min(int(input.get("limit") or 20), 100))
    offset = max(0, int(input.get("offset") or 0))

    # --- scroll mode ---------------------------------------------------------
    if input.get("around_message_id") is not None:
        anchor = (
            ctx.db.query(Message)
            .join(Conversation, Message.conversation_id == Conversation.id)
            .filter(Message.id == input["around_message_id"])
            .filter(Conversation.user_id == ctx.user_id)
            .first()
        )
        if anchor is None:
            return ToolResult(
                error=f"Message {input['around_message_id']} not found",
                error_code="message_not_found",
            )
        window = max(1, min(int(input.get("window") or 3), 25))
        rows = (
            ctx.db.query(Message)
            .filter(Message.conversation_id == anchor.conversation_id)
            .order_by(Message.created_at, Message.id)
            .all()
        )
        idx = next(i for i, r in enumerate(rows) if r.id == anchor.id)
        around = rows[max(0, idx - window) : idx + window + 1]
        return ToolResult(
            output={
                "conversation_id": anchor.conversation_id,
                "messages": [
                    {"id": r.id, "role": r.role, "content": r.content} for r in around
                ],
            }
        )

    # --- browse mode ---------------------------------------------------------
    query = (input.get("query") or "").strip()
    if not query:
        rows = (
            ctx.db.query(
                Conversation.id,
                Conversation.title,
                Conversation.updated_at,
                func.count(Message.id).label("message_count"),
            )
            .outerjoin(Message, Message.conversation_id == Conversation.id)
            .filter(Conversation.user_id == ctx.user_id)
            .group_by(Conversation.id)
            .order_by(Conversation.updated_at.desc())
            .limit(limit)
            .offset(offset)
            .all()
        )
        return ToolResult(
            output={
                "conversations": [
                    {
                        "id": r.id,
                        "title": r.title,
                        "updated_at": r.updated_at.isoformat()
                        if r.updated_at
                        else None,
                        "message_count": r.message_count,
                    }
                    for r in rows
                ]
            }
        )

    # --- search mode ---------------------------------------------------------
    if settings.is_sqlite:
        # FTS5 MATCH, joined back to messages/conversations for the snippet and
        # ownership filter. Wrap the query as a phrase so user input can't be
        # read as FTS operator syntax.
        try:
            fts_rows = ctx.db.execute(
                text(
                    "SELECT m.id AS mid, m.conversation_id AS cid, m.role AS role, "
                    "m.content AS content, c.title AS title "
                    "FROM messages_fts f "
                    "JOIN messages m ON m.id = f.rowid "
                    "JOIN conversations c ON c.id = m.conversation_id "
                    "WHERE f.content MATCH :q AND c.user_id = :uid "
                    "ORDER BY m.id DESC LIMIT :lim OFFSET :off"
                ),
                {
                    "q": f'"{query}"',
                    "uid": ctx.user_id,
                    "lim": limit,
                    "off": offset,
                },
            ).all()
        except Exception as exc:  # FTS table absent / corrupt -> error state
            logger.warning("search_conversations FTS query failed: %s", exc)
            return ToolResult(
                error="Conversation search index is unavailable",
                error_code="fts_unavailable",
            )
        matches = [
            {
                "conversation_id": r.cid,
                "message_id": r.mid,
                "role": r.role,
                "snippet": _snippet(r.content),
                "conversation_title": r.title,
            }
            for r in fts_rows
        ]
    else:
        # ponytail: Postgres ILIKE scan, contract-sanctioned fallback. Swap for
        # a tsvector GIN index if search volume ever makes this scan hurt.
        rows = (
            ctx.db.query(Message, Conversation.title)
            .join(Conversation, Message.conversation_id == Conversation.id)
            .filter(Conversation.user_id == ctx.user_id)
            .filter(Message.content.ilike(f"%{query}%"))
            .order_by(Message.id.desc())
            .limit(limit)
            .offset(offset)
            .all()
        )
        matches = [
            {
                "conversation_id": m.conversation_id,
                "message_id": m.id,
                "role": m.role,
                "snippet": _snippet(m.content),
                "conversation_title": title,
            }
            for m, title in rows
        ]

    return ToolResult(output={"matches": matches})


def _validate_signal(sig: dict) -> str | None:
    """Mechanical CHECK backstop — reject vague items. Returns a reason or None."""
    evidence = (sig.get("evidence") or "").strip()
    if len(evidence) < _MIN_EVIDENCE_CHARS:
        return f"evidence too vague (<{_MIN_EVIDENCE_CHARS} chars)"
    if not (sig.get("source_name") or "").strip():
        return "missing source_name"
    return None


async def handle_record_signals(input: dict, ctx: ToolContext) -> ToolResult:
    """Batch-insert today's scored signals, tied to the running BriefingRun."""
    from app.models.briefing import BriefingRun, Signal

    run = (
        ctx.db.query(BriefingRun)
        .filter(
            BriefingRun.user_id == ctx.user_id,
            BriefingRun.status == "running",
        )
        .order_by(BriefingRun.id.desc())
        .first()
    )
    if not run:
        return ToolResult(
            error="No running briefing run — record_signals only works inside a briefing run"
        )

    recorded = 0
    rejected: list[dict] = []
    for sig in input.get("signals", []):
        reason = _validate_signal(sig)
        if reason:
            rejected.append({"subject": sig.get("subject"), "reason": reason})
            continue
        published = sig.get("published_at")
        ctx.db.add(
            Signal(
                user_id=ctx.user_id,
                run_id=run.id,
                run_date=run.run_date,
                subject=sig["subject"].strip(),
                subject_type=sig.get("subject_type") or "symbol",
                signal_type=sig["signal_type"],
                evidence=sig["evidence"].strip(),
                source_name=sig.get("source_name"),
                source_url=sig.get("source_url"),
                published_at=datetime.fromisoformat(published)
                if isinstance(published, str)
                else None,
                confidence=sig.get("confidence"),
                score=sig.get("score"),
                why_now=sig.get("why_now"),
                recommended_move=sig.get("recommended_move"),
                included_in_briefing=bool(sig.get("included_in_briefing")),
            )
        )
        recorded += 1
    ctx.db.commit()
    return ToolResult(output={"recorded": recorded, "rejected": rejected})
