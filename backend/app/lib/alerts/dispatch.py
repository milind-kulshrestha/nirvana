"""Autonomous Alert → Agent dispatch seam.

Closes the loop between deterministic background monitoring (``alerts.evaluation``)
and the full ``InvestmentAgent`` harness:

1. Every triggered alert persists a durable :class:`InboxItem` (``alert_triggered``)
   so nothing is lost if the user missed an ephemeral toast.
2. When ``on_trigger == "investigate"``, spawns a bounded headless agent turn
   that researches why the alert tripped, saves a real Conversation + Messages,
   and lands an ``alert_investigation`` item in the Companion Inbox.
3. When ``on_trigger == "run_workflow"``, triggers ``views_runner.start_view_run``
   for the configured ``on_trigger_view_slug``.
"""

from __future__ import annotations

import asyncio
import logging
import threading

from app.lib.agent.tool_protocol import MutationTrigger

logger = logging.getLogger(__name__)

INVESTIGATION_TIMEOUT_SECONDS = 300
INVESTIGATION_ALLOW = (
    "stocks",
    "filings",
    "macro",
    "calendar",
    "get_portfolio",
    "watchlist",
    "get_news_items",
    "get_market_internals",
    "get_signal_history",
    "get_signal_convergence",
    "web_search",
)
INVESTIGATION_DENY = (
    "execute_python",
    "run_script",
    "save_script",
    "delete_script",
    "export_report",
    "propose_action",
    "undo_last_action",
    "watchlist:create",
    "watchlist:add",
    "watchlist:remove",
    "watchlist:delete",
    "workspace:delete",
    "workspace:run",
)


def _record_inbox_item(
    db,
    *,
    user_id: int,
    kind: str,
    title: str,
    summary: str | None = None,
    symbol: str | None = None,
    alert_id: int | None = None,
    conversation_id: int | None = None,
    view_slug: str | None = None,
    meta_json: dict | None = None,
):
    from app.models.inbox_item import InboxItem

    item = InboxItem(
        user_id=user_id,
        kind=kind,
        symbol=symbol,
        title=title,
        summary=summary,
        status="unread",
        alert_id=alert_id,
        conversation_id=conversation_id,
        view_slug=view_slug,
        meta_json=meta_json,
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


def _build_investigation_prompt(event: dict) -> str:
    symbol = event.get("symbol", "")
    cond = event.get("condition_type", "")
    price = event.get("price")
    params = event.get("params") or {}
    breaking = event.get("breaking") or {}
    custom = (event.get("on_trigger_prompt") or "").strip()

    headline = breaking.get("headline") or breaking.get("title")
    trigger_desc = f"{symbol} triggered alert `{cond}`"
    if price is not None and "threshold" in params:
        trigger_desc += f" (current price ${price:.2f}, threshold ${params['threshold']})"
    elif headline:
        trigger_desc += f" on breaking news: \"{headline}\""

    lines = [
        f"Autonomous alert investigation: {trigger_desc}.",
        "Investigate concisely and give the user an actionable, balanced brief (no buy/sell orders):",
        f"1. Pull the latest quote and recent price action for {symbol} via `stocks(operation='quote')` and `stocks(operation='history')`.",
        f"2. Check if {symbol} is in the user's portfolio (`get_portfolio`) or upcoming calendar (`calendar`).",
        f"3. Search recent news (`get_news_items` / `web_search`) and recent SEC filings (`filings`) if material to explain *why* this triggered.",
        "4. Summarize in 3–5 tight bullet points: What happened, Why it matters for the user's exposure, and Key levels / catalysts to watch next.",
    ]
    if custom:
        lines.append(f"User's custom focus: {custom}")
    return "\n".join(lines)


def _investigation_harness_config():
    from dataclasses import replace

    from app.lib.agent.config import DEFAULT_HARNESS_CONFIG

    return replace(
        DEFAULT_HARNESS_CONFIG,
        permissions_config={
            "permissions": {
                "allow": list(INVESTIGATION_ALLOW),
                "deny": list(INVESTIGATION_DENY),
            }
        },
        max_iterations=10,
        session_memory_enabled=False,
    )


async def _run_investigation_turn(db, user_id: int, conversation_id: int, prompt: str) -> dict:
    from app.lib.agent.harness import InvestmentAgent

    agent = InvestmentAgent(
        user_id=user_id,
        db=db,
        conversation_id=conversation_id,
        config=_investigation_harness_config(),
        trigger=MutationTrigger.APPROVED_SCHEDULE,
    )
    final = {"content": "", "error": None}
    async for ev in agent.stream_response([{"role": "user", "content": prompt}]):
        ev_type = ev["type"]
        if ev_type == "done":
            final["content"] = ev.get("content", "")
        elif ev_type == "error":
            final["error"] = ev.get("message", "investigation failed")
        elif ev_type in ("incomplete", "malformed"):
            final["error"] = (
                ev.get("message")
                or f"investigation {ev_type}: {ev.get('reason', 'unknown')}"
            )
        elif ev_type == "waiting_for_action":
            final["error"] = (
                f"investigation blocked waiting for confirmation "
                f"(action_id={ev.get('action_id')})"
            )
    return final


def run_alert_investigation(event: dict, *, db=None) -> dict:
    """Execute one synchronous headless investigation for a triggered alert."""
    from app.models.conversation import Conversation
    from app.models.message import Message

    owns_session = db is None
    if owns_session:
        from app.database import SessionLocal

        db = SessionLocal()

    try:
        user_id = event["user_id"]
        symbol = event.get("symbol", "")
        prompt = _build_investigation_prompt(event)

        conv = Conversation(
            user_id=user_id,
            title=f"Alert Investigation: {symbol}",
        )
        db.add(conv)
        db.commit()
        db.refresh(conv)

        db.add(Message(conversation_id=conv.id, role="user", content=prompt))
        db.commit()

        try:
            final = asyncio.run(
                asyncio.wait_for(
                    _run_investigation_turn(db, user_id, conv.id, prompt),
                    timeout=INVESTIGATION_TIMEOUT_SECONDS,
                )
            )
        except Exception as exc:
            final = {"content": "", "error": f"investigation crashed: {exc}"}

        content = final.get("content", "").strip()
        if content:
            db.add(Message(conversation_id=conv.id, role="assistant", content=content))
            db.commit()

        summary = (
            content[:600]
            if content
            else f"Investigation did not complete: {final.get('error') or 'no output'}"
        )
        item = _record_inbox_item(
            db,
            user_id=user_id,
            kind="alert_investigation",
            symbol=symbol,
            title=f"Investigation: {symbol} ({event.get('condition_type', '')})",
            summary=summary,
            alert_id=event.get("alert_id"),
            conversation_id=conv.id,
            meta_json={
                "condition_type": event.get("condition_type"),
                "price": event.get("price"),
                "error": final.get("error"),
            },
        )
        return {
            "conversation_id": conv.id,
            "inbox_item_id": item.id,
            "error": final.get("error"),
        }
    finally:
        if owns_session:
            db.close()


def dispatch_triggered_alert(event: dict, *, db=None, background: bool = True) -> None:
    """Default ``emit`` callback for ``alerts.evaluation``: persist InboxItem and
    trigger any configured autonomous follow-up (``investigate`` / ``run_workflow``)."""
    owns_session = db is None
    if owns_session:
        from app.database import SessionLocal

        db = SessionLocal()

    try:
        symbol = event.get("symbol", "")
        cond = event.get("condition_type", "")
        price = event.get("price")
        msg = event.get("message") or f"{symbol} triggered {cond}"
        breaking = event.get("breaking") or {}
        breaking_headline = breaking.get("headline") or breaking.get("title")
        if price is not None and f"{price:.2f}" not in msg:
            summary = f"{msg} (price: ${price:.2f})"
        elif breaking_headline:
            summary = f"{msg} — {breaking_headline}"
        else:
            summary = msg

        _record_inbox_item(
            db,
            user_id=event["user_id"],
            kind="alert_triggered",
            symbol=symbol,
            title=f"Alert: {symbol} ({cond.replace('_', ' ')})",
            summary=summary,
            alert_id=event.get("alert_id"),
            meta_json={
                "condition_type": cond,
                "params": event.get("params"),
                "price": price,
                "on_trigger": event.get("on_trigger", "notify"),
            },
        )
    except Exception:
        logger.exception("Failed to record inbox item for alert %s", event.get("alert_id"))
    finally:
        if owns_session:
            db.close()

    mode = (event.get("on_trigger") or "notify").lower()
    if mode == "investigate":
        if background:
            threading.Thread(
                target=run_alert_investigation,
                args=(dict(event),),
                daemon=True,
                name=f"alert-investigate-{event.get('alert_id')}",
            ).start()
        else:
            run_alert_investigation(dict(event))
    elif mode == "run_workflow":
        slug = (event.get("on_trigger_view_slug") or "").strip()
        if slug:
            try:
                from app.lib import views_runner

                views_runner.start_view_run(slug)
            except Exception:
                logger.warning(
                    "Alert %s could not trigger workflow '%s'",
                    event.get("alert_id"),
                    slug,
                    exc_info=True,
                )
