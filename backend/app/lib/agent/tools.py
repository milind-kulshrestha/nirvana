"""Custom tools for the AI investment agent."""
import json
import logging
import re
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy.orm import Session

from app.models.watchlist import Watchlist
from app.models.watchlist_item import WatchlistItem
from app.models.pending_action import PendingAction
from app.models.memory_fact import MemoryFact
from app.lib import market_data

_NIRVANA_DIR = Path.home() / ".nirvana"

logger = logging.getLogger(__name__)

# Tool definitions for the Anthropic API
TOOL_DEFINITIONS = [
    {
        "name": "get_quote",
        "description": "Get real-time quote for a stock symbol including price, change, volume",
        "input_schema": {
            "type": "object",
            "properties": {
                "symbol": {
                    "type": "string",
                    "description": "Stock ticker symbol (e.g., AAPL, MSFT)",
                }
            },
            "required": ["symbol"],
        },
    },
    {
        "name": "get_watchlists",
        "description": "List the user's watchlists with item counts",
        "input_schema": {
            "type": "object",
            "properties": {},
            "required": [],
        },
    },
    {
        "name": "get_watchlist_items",
        "description": "Get all stocks in a specific watchlist with their current quotes",
        "input_schema": {
            "type": "object",
            "properties": {
                "watchlist_id": {
                    "type": "integer",
                    "description": "The watchlist ID",
                }
            },
            "required": ["watchlist_id"],
        },
    },
    {
        "name": "get_price_history",
        "description": "Get 6-month price history for a symbol (daily close prices)",
        "input_schema": {
            "type": "object",
            "properties": {
                "symbol": {
                    "type": "string",
                    "description": "Stock ticker symbol",
                }
            },
            "required": ["symbol"],
        },
    },
    {
        "name": "get_financial_ratios",
        "description": "Get P/E, P/B, P/S valuation ratios for a symbol",
        "input_schema": {
            "type": "object",
            "properties": {
                "symbol": {
                    "type": "string",
                    "description": "Stock ticker symbol",
                }
            },
            "required": ["symbol"],
        },
    },
    {
        "name": "search_symbol",
        "description": "Search for a stock or ETF by name or partial ticker",
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Search query (company name or ticker)",
                }
            },
            "required": ["query"],
        },
    },
    {
        "name": "propose_action",
        "description": (
            "Propose an action for the user to confirm. Use this when you want to "
            "modify the user's data (add stock, remove stock, create alert). "
            "The user must approve before it executes."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "action_type": {
                    "type": "string",
                    "enum": ["create_alert", "add_to_watchlist", "remove_stock"],
                    "description": "Type of action to propose",
                },
                "description": {
                    "type": "string",
                    "description": "Human-readable description of what this action will do",
                },
                "payload": {
                    "type": "object",
                    "description": "Action parameters (e.g., {symbol, watchlist_id, threshold})",
                },
            },
            "required": ["action_type", "description", "payload"],
        },
    },
    {
        "name": "get_user_memory",
        "description": "Get remembered facts about the current user (preferences, strategies, etc.)",
        "input_schema": {
            "type": "object",
            "properties": {},
            "required": [],
        },
    },
    {
        "name": "create_monitor",
        "description": "Create a background price monitor/alert for a symbol",
        "input_schema": {
            "type": "object",
            "properties": {
                "symbol": {
                    "type": "string",
                    "description": "Stock ticker symbol",
                },
                "condition": {
                    "type": "string",
                    "enum": ["above", "below"],
                    "description": "Trigger when price goes above or below threshold",
                },
                "threshold": {
                    "type": "number",
                    "description": "Price threshold",
                },
                "message": {
                    "type": "string",
                    "description": "Alert message to show when triggered",
                },
            },
            "required": ["symbol", "condition", "threshold"],
        },
    },
    {
        "name": "export_report",
        "description": "Export an analysis report to a file on disk",
        "input_schema": {
            "type": "object",
            "properties": {
                "title": {
                    "type": "string",
                    "description": "Report title",
                },
                "content": {
                    "type": "string",
                    "description": "Report content in markdown",
                },
                "filename": {
                    "type": "string",
                    "description": "Output filename (without path)",
                },
            },
            "required": ["title", "content"],
        },
    },
    {
        "name": "query_market_data",
        "description": (
            "Run a SQL query against the local market data cache (DuckDB). "
            "Tables: daily_prices (symbol, date, open, high, low, close, volume), "
            "quotes_cache (symbol, data, fetched_at), "
            "fundamentals (symbol, data, fetched_at)"
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "SQL SELECT query to execute against the DuckDB market data cache",
                },
            },
            "required": ["query"],
        },
    },
    {
        "name": "heartbeat",
        "description": "View or update the periodic monitoring checklist (~/.nirvana/HEARTBEAT.md).",
        "input_schema": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["view", "update"],
                    "description": "Whether to view or update the heartbeat checklist",
                },
                "content": {
                    "type": "string",
                    "description": "New markdown content (required for update action)",
                },
            },
            "required": ["action"],
        },
    },
    {
        "name": "skill",
        "description": "Invoke a registered skill workflow by name. Returns step-by-step instructions to follow.",
        "input_schema": {
            "type": "object",
            "properties": {
                "skill": {
                    "type": "string",
                    "description": "Exact skill name (e.g., 'research-stock')",
                },
            },
            "required": ["skill"],
        },
    },
    {
        "name": "create_watchlist",
        "description": "Create a new watchlist with a given name",
        "input_schema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Name for the new watchlist"},
            },
            "required": ["name"],
        },
    },
    {
        "name": "add_to_watchlist",
        "description": "Add a stock symbol to an existing watchlist",
        "input_schema": {
            "type": "object",
            "properties": {
                "watchlist_id": {"type": "integer", "description": "The watchlist ID"},
                "symbol": {"type": "string", "description": "Stock ticker symbol (e.g., AAPL)"},
            },
            "required": ["watchlist_id", "symbol"],
        },
    },
    {
        "name": "delete_watchlist",
        "description": "Delete a watchlist by ID (permanently removes the watchlist and all its items)",
        "input_schema": {
            "type": "object",
            "properties": {
                "watchlist_id": {"type": "integer", "description": "The watchlist ID to delete"},
            },
            "required": ["watchlist_id"],
        },
    },
    {
        "name": "remove_from_watchlist",
        "description": "Remove a stock symbol from a watchlist",
        "input_schema": {
            "type": "object",
            "properties": {
                "watchlist_id": {"type": "integer", "description": "The watchlist ID"},
                "symbol": {"type": "string", "description": "Stock ticker symbol to remove"},
            },
            "required": ["watchlist_id", "symbol"],
        },
    },
    {
        "name": "get_etf_snapshot",
        "description": "Get the ETF dashboard snapshot with all tracked ETFs grouped by category",
        "input_schema": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "get_etf_holdings",
        "description": "Get top holdings for a specific ETF",
        "input_schema": {
            "type": "object",
            "properties": {
                "symbol": {"type": "string", "description": "ETF ticker symbol (e.g., SPY, QQQ)"},
            },
            "required": ["symbol"],
        },
    },
    {
        "name": "add_etf_symbol",
        "description": "Add a custom ETF symbol to the ETF dashboard",
        "input_schema": {
            "type": "object",
            "properties": {
                "symbol": {"type": "string", "description": "ETF ticker symbol to add"},
            },
            "required": ["symbol"],
        },
    },
    {
        "name": "remove_etf_symbol",
        "description": "Remove a custom ETF symbol from the ETF dashboard",
        "input_schema": {
            "type": "object",
            "properties": {
                "symbol": {"type": "string", "description": "ETF ticker symbol to remove"},
            },
            "required": ["symbol"],
        },
    },
    {
        "name": "get_portfolio_positions",
        "description": "Get all portfolio positions with live values and account breakdown. Returns positions imported from brokerage CSV exports.",
        "input_schema": {
            "type": "object",
            "properties": {
                "account_number": {
                    "type": "string",
                    "description": "Optional: filter to a specific account number",
                },
            },
            "required": [],
        },
    },
    {
        "name": "get_portfolio_summary",
        "description": "Get portfolio summary: total value, day P&L, total P&L, broken down by account",
        "input_schema": {
            "type": "object",
            "properties": {},
            "required": [],
        },
    },
]


_HEARTBEAT_PATH = _NIRVANA_DIR / "HEARTBEAT.md"


def _get_readonly_connection():
    """Get a read-only DuckDB connection (defense-in-depth layer 2)."""
    from app.lib.market_cache import _DB_PATH
    import duckdb
    return duckdb.connect(str(_DB_PATH), read_only=True)


class ToolExecutor:
    """Executes tool calls from the AI agent."""

    def __init__(self, db: Session, user_id: int, skill_manager=None):
        self.db = db
        self.user_id = user_id
        self.skill_manager = skill_manager

    async def execute(self, tool_name: str, tool_input: dict) -> str:
        """Execute a tool and return the result as a string."""
        handler = getattr(self, f"_handle_{tool_name}", None)
        if handler:
            try:
                result = await handler(tool_input)
                return str(result)
            except Exception as e:
                logger.error(f"Tool execution error ({tool_name}): {e}")
                return f"Error executing {tool_name}: {str(e)}"

        return f"Unknown tool: {tool_name}"

    async def _handle_get_quote(self, input: dict) -> dict:
        """Get real-time quote with 200-day moving average."""
        symbol = input["symbol"].upper()
        env = market_data.get_quote(symbol)
        if env["data"] is None:
            return {"error": env["meta"].get("error") or "Quote unavailable"}
        ma_env = market_data.get_ma_200(symbol)
        return {**env["data"], "symbol": symbol, "ma_200": ma_env["data"]}

    async def _handle_get_watchlists(self, input: dict) -> list:
        """List user's watchlists with item counts."""
        watchlists = (
            self.db.query(Watchlist)
            .filter(Watchlist.user_id == self.user_id)
            .all()
        )
        return [
            {
                "id": w.id,
                "name": w.name,
                "item_count": len(w.items),
                "created_at": w.created_at.isoformat(),
            }
            for w in watchlists
        ]

    async def _handle_get_watchlist_items(self, input: dict) -> list | dict:
        """Get all stocks in a watchlist with current quotes."""
        watchlist_id = input["watchlist_id"]
        watchlist = (
            self.db.query(Watchlist)
            .filter(
                Watchlist.id == watchlist_id,
                Watchlist.user_id == self.user_id,
            )
            .first()
        )
        if not watchlist:
            return {"error": "Watchlist not found"}

        items = []
        for item in watchlist.items:
            env = market_data.get_quote(item.symbol)
            if env["data"] is None:
                items.append({"symbol": item.symbol, "error": env["meta"].get("error") or "Failed to fetch quote"})
            else:
                items.append({"symbol": item.symbol, **env["data"]})
        return items

    async def _handle_get_price_history(self, input: dict) -> dict:
        """Get 6-month price history for charting."""
        symbol = input["symbol"].upper()
        env = market_data.get_history(symbol)
        if env["data"] is None:
            return {"error": env["meta"].get("error") or "History unavailable"}
        rows = env["data"]
        return {"symbol": symbol, "data": rows, "count": len(rows)}

    async def _handle_get_financial_ratios(self, input: dict) -> dict:
        """Placeholder — fundamentals are now available via market_data.get_fundamentals; this tool is unused but the schema is retained for backward compat."""
        symbol = input["symbol"].upper()
        return {
            "symbol": symbol,
            "message": "Financial ratios not yet available. Coming in Phase 2.",
        }

    async def _handle_search_symbol(self, input: dict) -> list | dict:
        """Search for symbols via Yahoo Finance."""
        query = input["query"]
        try:
            import yfinance as yf
            results = yf.Search(query, max_results=10)
            quotes = results.quotes or []
            if not quotes:
                return {"results": [], "message": "No results found"}
            return [
                {
                    "symbol": q.get("symbol"),
                    "name": q.get("longname") or q.get("shortname") or "",
                    "exchange": q.get("exchDisp") or q.get("exchange"),
                    "type": q.get("typeDisp") or q.get("quoteType"),
                }
                for q in quotes if q.get("symbol")
            ]
        except Exception as e:
            return {"error": f"Search failed: {str(e)}"}

    async def _handle_propose_action(self, input: dict) -> dict:
        """Create a pending action that requires user confirmation."""
        action = PendingAction(
            user_id=self.user_id,
            conversation_id=input.get("_conversation_id"),
            action_type=input["action_type"],
            action_payload=input["payload"],
            status="pending",
        )
        self.db.add(action)
        self.db.commit()
        self.db.refresh(action)
        return {
            "pending_action_id": action.id,
            "requires_confirmation": True,
            "description": input["description"],
            "action_type": input["action_type"],
        }

    async def _handle_get_user_memory(self, input: dict) -> list:
        """Get remembered facts about the user."""
        facts = (
            self.db.query(MemoryFact)
            .filter(MemoryFact.user_id == self.user_id)
            .all()
        )
        return [
            {"type": f.fact_type, "content": f.content, "confidence": f.confidence}
            for f in facts
        ]

    async def _handle_create_monitor(self, input: dict) -> dict:
        """Create a background price monitor and persist to monitors.json."""
        symbol = input["symbol"].upper()
        condition = input["condition"]
        threshold = input["threshold"]
        message = input.get("message", f"{symbol} is {condition} {threshold}")

        monitors_path = _NIRVANA_DIR / "monitors.json"
        _NIRVANA_DIR.mkdir(parents=True, exist_ok=True)

        # Load existing monitors
        monitors = []
        if monitors_path.exists():
            try:
                monitors = json.loads(monitors_path.read_text())
            except (json.JSONDecodeError, OSError):
                monitors = []

        monitor = {
            "id": len(monitors) + 1,
            "user_id": self.user_id,
            "symbol": symbol,
            "condition": condition,
            "threshold": threshold,
            "message": message,
            "active": True,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        monitors.append(monitor)
        monitors_path.write_text(json.dumps(monitors, indent=2))

        return {
            "monitor_id": monitor["id"],
            "symbol": symbol,
            "condition": condition,
            "threshold": threshold,
            "message": message,
            "status": "created",
        }

    async def _handle_export_report(self, input: dict) -> dict:
        """Export a markdown analysis report to disk."""
        title = input["title"]
        content = input["content"]
        filename = input.get("filename")

        if not filename:
            # Auto-generate filename from title
            safe_title = re.sub(r"[^\w\s-]", "", title).strip().replace(" ", "_")
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"{safe_title}_{timestamp}.md"

        # Ensure filename is safe (no path traversal)
        filename = Path(filename).name

        exports_dir = _NIRVANA_DIR / "exports"
        exports_dir.mkdir(parents=True, exist_ok=True)

        file_path = exports_dir / filename
        report_content = f"# {title}\n\n*Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}*\n\n{content}"
        file_path.write_text(report_content)

        return {
            "filename": filename,
            "path": str(file_path),
            "size_bytes": file_path.stat().st_size,
            "status": "exported",
        }

    async def _handle_heartbeat(self, input: dict) -> str:
        """View or update the heartbeat monitoring checklist."""
        action = input["action"]
        if action == "view":
            if not _HEARTBEAT_PATH.exists():
                return "No heartbeat configured yet. Use 'update' action to create one."
            return _HEARTBEAT_PATH.read_text()
        elif action == "update":
            content = input.get("content", "")
            _NIRVANA_DIR.mkdir(parents=True, exist_ok=True)
            _HEARTBEAT_PATH.write_text(content)
            return f"Heartbeat checklist updated ({len(content)} chars)."
        return f"Unknown heartbeat action: {action}"

    async def _handle_skill(self, input: dict) -> str:
        """Load and return skill content for the agent to follow."""
        skill_name = input.get("skill", "")
        if not self.skill_manager:
            return f"Skill system not available."
        content = self.skill_manager.load_skill_content(skill_name)
        if content is None:
            return f"Skill '{skill_name}' not found."
        return content

    async def _handle_query_market_data(self, input: dict) -> dict | list:
        """Execute a read-only SQL query against the DuckDB market data cache."""
        query = input["query"].strip()

        # Only allow SELECT queries
        first_keyword = query.split()[0].upper() if query else ""
        if first_keyword not in ("SELECT", "WITH", "EXPLAIN"):
            return {"error": "Only SELECT queries are allowed. INSERT/UPDATE/DELETE/DROP are not permitted."}

        # Block dangerous keywords even within CTEs
        dangerous = re.search(
            r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|TRUNCATE|REPLACE|ATTACH|PRAGMA|COPY|EXPORT)\b",
            query,
            re.IGNORECASE,
        )
        if dangerous:
            return {"error": f"Query contains forbidden keyword: {dangerous.group(0)}. Only read-only queries are allowed."}

        try:
            conn = _get_readonly_connection()
            result = conn.execute(query).fetchall()
            columns = [desc[0] for desc in conn.description()]

            rows = []
            for row in result[:500]:  # Limit to 500 rows
                row_dict = {}
                for col, val in zip(columns, row):
                    # Convert date/datetime objects to strings for JSON
                    if hasattr(val, "isoformat"):
                        val = val.isoformat()
                    row_dict[col] = val
                rows.append(row_dict)

            return {
                "columns": columns,
                "rows": rows,
                "row_count": len(rows),
                "truncated": len(result) > 500,
            }
        except Exception as e:
            return {"error": f"Query failed: {str(e)}"}

    async def _handle_get_portfolio_positions(self, input: dict) -> dict:
        """Return portfolio positions with live quotes."""
        from app.models.portfolio_position import PortfolioPosition

        query = self.db.query(PortfolioPosition)
        account_number = input.get("account_number")
        if account_number:
            query = query.filter(PortfolioPosition.account_number == account_number)
        rows = query.order_by(PortfolioPosition.account_number, PortfolioPosition.symbol).all()

        if not rows:
            return {"positions": [], "message": "No portfolio positions found."}

        positions = []
        for r in rows:
            pos = {
                "account_number": r.account_number,
                "account_name": r.account_name,
                "symbol": r.symbol,
                "description": r.description,
                "position_type": r.position_type,
                "quantity": r.quantity,
                "cost_basis_total": r.cost_basis_total,
                "current_value": r.current_value,
            }
            ptype = (r.position_type or "").lower()
            if "cash" not in ptype and "money market" not in ptype and r.symbol and "**" not in r.symbol:
                env = market_data.get_quote(r.symbol)
                if env["data"] is not None:
                    live_price = env["data"].get("price", 0)
                    qty = r.quantity or 0
                    live_value = qty * live_price
                    pos["live_price"] = live_price
                    pos["live_value"] = live_value
                    if r.cost_basis_total:
                        pos["total_gain_loss"] = live_value - r.cost_basis_total
                else:
                    pos["live_price"] = None
            positions.append(pos)

        return {"positions": positions, "count": len(positions)}

    async def _handle_get_portfolio_summary(self, input: dict) -> dict:
        """Return portfolio summary with totals by account."""
        from app.models.portfolio_position import PortfolioPosition

        rows = self.db.query(PortfolioPosition).all()
        if not rows:
            return {"message": "No portfolio positions found."}

        by_account = {}
        for r in rows:
            acct = by_account.setdefault(r.account_number, {
                "account_name": r.account_name, "total_value": 0,
                "cost_basis": 0, "day_gain_loss": 0, "positions": 0,
            })
            acct["total_value"] += r.current_value or 0
            acct["cost_basis"] += r.cost_basis_total or 0
            acct["day_gain_loss"] += r.today_gain_loss_dollar or 0
            acct["positions"] += 1

        grand_value = sum(a["total_value"] for a in by_account.values())
        grand_cost = sum(a["cost_basis"] for a in by_account.values())
        grand_day = sum(a["day_gain_loss"] for a in by_account.values())
        grand_pnl = grand_value - grand_cost

        return {
            "total_value": round(grand_value, 2),
            "total_pnl": round(grand_pnl, 2),
            "total_pnl_pct": round((grand_pnl / grand_cost * 100) if grand_cost else 0, 2),
            "day_gain_loss": round(grand_day, 2),
            "accounts_count": len(by_account),
        }
