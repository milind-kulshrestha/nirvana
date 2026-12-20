"""Action executor for confirmed AI agent actions."""

import logging
from datetime import datetime
from sqlalchemy.orm import Session

from app.models.pending_action import PendingAction
from app.models.watchlist import Watchlist
from app.models.watchlist_item import WatchlistItem

logger = logging.getLogger(__name__)


class ActionExecutor:
    """Executes confirmed pending actions."""

    def __init__(self, db: Session, user_id: int):
        self.db = db
        self.user_id = user_id

    async def execute(self, action_id: int) -> dict:
        """Execute a pending action after user confirmation."""
        action = (
            self.db.query(PendingAction)
            .filter(
                PendingAction.id == action_id,
                PendingAction.user_id == self.user_id,
                PendingAction.status == "pending",
            )
            .first()
        )

        if not action:
            return {"error": "Action not found or already processed"}

        # Agent-proposed actions carry a ``tool_input`` payload and must run
        # through the tool registry, even when a legacy ``_execute_<type>``
        # method name collides (e.g. ``add_to_watchlist``). Routing those to the
        # legacy handler feeds it the wrong payload shape and rejects the action
        # (GH #19 dead-end for ``add_to_watchlist``).
        is_tool_action = (
            bool(action.action_payload) and "tool_input" in action.action_payload
        )
        handler = (
            None
            if is_tool_action
            else getattr(self, f"_execute_{action.action_type}", None)
        )
        if not handler:
            return await self._execute_tool_action(action)

        try:
            result = handler(action.action_payload)
            from app.lib.agent.state_log import record as log_record

            log_record(
                self.db,
                user_id=self.user_id,
                conversation_id=action.conversation_id,
                action_type=action.action_type,
                before_snapshot=None,
                after_snapshot=result,
                pending_action_id=action.id,
                source="action_executor",
            )
            action.status = "executed"
            action.resolved_at = datetime.utcnow()
            self.db.commit()
            return {"success": True, "result": result}
        except Exception as e:
            logger.error(f"Action execution failed: {e}")
            action.status = "failed"
            action.resolved_at = datetime.utcnow()
            self.db.commit()
            self._log_rejection(action, str(e))
            return {"error": str(e)}

    def _log_rejection(
        self, action: PendingAction, error: str, status: str = "failed"
    ) -> None:
        """Write a single audit row for a confirmed action that failed.

        Confirmed-action failures must leave a durable trace (GH #60); every
        rejection path records before returning ``{"error": ...}``. ``status``
        distinguishes a system ``failed`` (default) from a user ``rejected``.
        """
        from app.lib.agent.state_log import record as log_record

        log_record(
            self.db,
            user_id=self.user_id,
            conversation_id=action.conversation_id,
            action_type=action.action_type,
            before_snapshot=None,
            after_snapshot={"error": error, "status": status},
            pending_action_id=action.id,
            source="action_executor",
        )

    def reject(self, action_id: int) -> dict:
        """Reject a pending action."""
        action = (
            self.db.query(PendingAction)
            .filter(
                PendingAction.id == action_id,
                PendingAction.user_id == self.user_id,
                PendingAction.status == "pending",
            )
            .first()
        )

        if not action:
            return {"error": "Action not found or already processed"}

        action.status = "rejected"
        action.resolved_at = datetime.utcnow()
        self.db.commit()
        return {"success": True}

    def _execute_add_to_watchlist(self, payload: dict) -> dict:
        """Add a stock to a watchlist."""
        watchlist_id = payload.get("watchlist_id")
        symbol = payload.get("symbol", "").upper()

        if not watchlist_id or not symbol:
            raise ValueError("Missing watchlist_id or symbol")

        watchlist = (
            self.db.query(Watchlist)
            .filter(
                Watchlist.id == watchlist_id,
                Watchlist.user_id == self.user_id,
            )
            .first()
        )
        if not watchlist:
            raise ValueError("Watchlist not found")

        # Check for duplicate
        existing = (
            self.db.query(WatchlistItem)
            .filter(
                WatchlistItem.watchlist_id == watchlist_id,
                WatchlistItem.symbol == symbol,
            )
            .first()
        )
        if existing:
            return {"message": f"{symbol} is already in {watchlist.name}"}

        item = WatchlistItem(watchlist_id=watchlist_id, symbol=symbol)
        self.db.add(item)
        self.db.commit()
        return {"message": f"Added {symbol} to {watchlist.name}"}

    def _execute_remove_stock(self, payload: dict) -> dict:
        """Remove a stock from a watchlist."""
        watchlist_id = payload.get("watchlist_id")
        symbol = payload.get("symbol", "").upper()

        if not watchlist_id or not symbol:
            raise ValueError("Missing watchlist_id or symbol")

        item = (
            self.db.query(WatchlistItem)
            .filter(
                WatchlistItem.watchlist_id == watchlist_id,
                WatchlistItem.symbol == symbol,
            )
            .join(Watchlist)
            .filter(Watchlist.user_id == self.user_id)
            .first()
        )

        if not item:
            return {"message": f"{symbol} not found in watchlist"}

        self.db.delete(item)
        self.db.commit()
        return {"message": f"Removed {symbol} from watchlist"}

    def _execute_create_alert(self, payload: dict) -> dict:
        """Persist a real Alert row from an approved ``create_alert`` action."""
        from app.lib.alerts.service import create_alert, normalize_alert_payload

        fields = normalize_alert_payload(payload)
        alert = create_alert(self.db, user_id=self.user_id, **fields)
        return {
            "alert_id": alert.id,
            "symbol": alert.symbol,
            "condition_type": alert.condition_type,
            "params": alert.params,
            "repeat": alert.repeat,
            "status": alert.status,
            "message": f"Alert armed: {alert.symbol} {alert.condition_type} "
            f"{alert.params.get('threshold')}",
        }

    async def _execute_tool_action(self, action: PendingAction) -> dict:
        """Execute a tool-based pending action after user confirmation."""
        from app.lib.agent.builtin_tools import build_builtin_registry
        from app.lib.agent.permissions import effective_classification
        from app.lib.agent.pre_mutation_rules import evaluate_pre_mutation_rules
        from app.lib.agent.tool_executor import execute_tool
        from app.lib.agent.tool_protocol import MutationTrigger, ToolContext

        registry = build_builtin_registry()
        # Mount enabled MCP tools so confirmed `mcp__*` pending actions resolve
        # and execute instead of failing with "Unknown tool".
        if action.action_type.startswith("mcp__"):
            try:
                from app.lib.mcp.bridge import assemble_mcp_tools

                mcp_tools, _warnings = await assemble_mcp_tools()
                for mcp_tool in mcp_tools:
                    if registry.get(mcp_tool.name) is None:
                        registry.register(mcp_tool)
            except Exception as exc:
                logger.warning("Failed to assemble MCP tools for confirm: %s", exc)
        tool = registry.get(action.action_type)
        if not tool:
            action.status = "failed"
            action.resolved_at = datetime.utcnow()
            self.db.commit()
            error = f"Unknown tool: {action.action_type}"
            self._log_rejection(action, error)
            return {"error": error}

        payload = action.action_payload or {}
        trigger_value = payload.get("trigger")
        try:
            trigger = MutationTrigger(trigger_value)
        except (TypeError, ValueError):
            trigger = None
        ctx = ToolContext(
            db=self.db,
            user_id=self.user_id,
            conversation_id=action.conversation_id,
            trigger=trigger,
        )
        tool_input = payload.get("tool_input", {})
        classification = effective_classification(tool, tool_input)
        violation = evaluate_pre_mutation_rules(tool, tool_input, ctx, classification)
        if violation is not None:
            action.status = "failed"
            action.resolved_at = datetime.utcnow()
            self.db.commit()
            error = f"Mutation blocked by rule '{violation.rule}': {violation.message}"
            self._log_rejection(action, error)
            return {"error": error, "rule": violation.rule}

        try:
            result = await execute_tool(tool, tool_input, ctx)

            # Handlers signal failure by returning ToolResult(error=...) rather
            # than raising, so a tool-level failure must not be recorded as a
            # success. Reject the action and surface the error to the caller.
            if getattr(result, "is_error", False):
                self.db.rollback()
                action.status = "failed"
                action.resolved_at = datetime.utcnow()
                self.db.commit()
                self._log_rejection(action, result.error)
                return {"error": result.error}

            from app.lib.agent.state_log import record as log_record

            patch = (
                result.state_patch.to_log_dict()
                if result.state_patch is not None
                else None
            )
            log_record(
                self.db,
                user_id=self.user_id,
                conversation_id=action.conversation_id,
                action_type=action.action_type,
                before_snapshot=patch.get("before") if patch is not None else None,
                after_snapshot=patch if patch is not None else str(result),
                pending_action_id=action.id,
                source="action_executor",
                trigger=trigger,
            )
            action.status = "executed"
            action.resolved_at = datetime.utcnow()
            self.db.commit()
            return {"success": True, "result": str(result)}
        except Exception as e:
            logger.error(f"Tool action execution failed: {e}")
            self.db.rollback()
            action.status = "failed"
            action.resolved_at = datetime.utcnow()
            self.db.commit()
            self._log_rejection(action, str(e))
            return {"error": str(e)}

    def get_pending_actions(self) -> list[dict]:
        """Get all pending actions for the user."""
        actions = (
            self.db.query(PendingAction)
            .filter(
                PendingAction.user_id == self.user_id,
                PendingAction.status == "pending",
            )
            .order_by(PendingAction.created_at.desc())
            .all()
        )

        return [
            {
                "id": a.id,
                "action_type": a.action_type,
                "description": a.action_payload.get("description", "")
                if a.action_payload
                else "",
                "payload": a.action_payload,
                "status": a.status,
                "created_at": a.created_at.isoformat(),
            }
            for a in actions
        ]
