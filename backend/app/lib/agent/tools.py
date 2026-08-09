"""Tool schema definitions for the AI investment agent.

Production handlers live in `builtin_tools.py`; this module retains only the
shared schema list so that `build_builtin_registry()` can attach Anthropic-
compatible input_schema + description metadata to each tool."""

# Tool definitions for the Anthropic API
TOOL_DEFINITIONS = [
    {
        "name": "execute_python",
        "description": (
            "Execute Python in a per-conversation sandbox workspace for ad-hoc "
            "analytics the builtin tools can't express — backtests, factor "
            "screens, custom transforms, and charts. pandas/numpy/matplotlib are "
            "available. A read-only `nirvana_data` module is auto-injected: "
            "`nirvana_data.history(symbol)` returns a daily-OHLCV DataFrame and "
            "`nirvana_data.quotes([symbols])` returns cached quote dicts. Write "
            "output files (PNG/CSV/MD/JSON) into the current directory — they are "
            "returned as artifacts and rendered on the canvas. Pure-compute and "
            "data-bridge scripts run immediately; anything needing network, "
            "filesystem-outside-workspace, subprocess, or native code must be "
            "declared in `capabilities` and will require user approval."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "code": {
                    "type": "string",
                    "description": (
                        "Python source to run. stdout/stderr are captured. Write "
                        "artifacts as relative paths in the working directory."
                    ),
                },
                "capabilities": {
                    "type": "array",
                    "items": {
                        "type": "string",
                        "enum": ["network", "filesystem", "process", "native"],
                    },
                    "description": (
                        "Elevated capabilities the script needs. Declaring any "
                        "capability routes the run through the approval gate."
                    ),
                },
            },
            "required": ["code"],
        },
    },
    {
        "name": "save_script",
        "description": (
            "Persist a reusable Python script so it can be re-run on demand or "
            "on a schedule — turn a one-off execute_python analysis (a momentum "
            "screen, a factor model) into a named tool. The script's tier is "
            "derived from its imports (pure-compute is auto-run; network/process/"
            "native requires approval on each run). Optionally attach a schedule "
            "to refresh its output automatically."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "slug": {
                    "type": "string",
                    "description": "Lowercase-hyphen id, e.g. 'momentum-screen'.",
                },
                "code": {
                    "type": "string",
                    "description": (
                        "Python source. A `params` dict is available at runtime, "
                        "populated from run_script's params. Write artifacts as "
                        "relative paths, same as execute_python."
                    ),
                },
                "description": {
                    "type": "string",
                    "description": "One-line summary of what the script does.",
                },
                "params_schema": {
                    "type": "object",
                    "description": "Optional JSON-schema-like description of params.",
                },
                "schedule": {
                    "type": "object",
                    "description": (
                        'Optional auto-run schedule, e.g. {"interval_minutes": '
                        "60}. Omit for on-demand only."
                    ),
                },
            },
            "required": ["slug", "code"],
        },
    },
    {
        "name": "list_scripts",
        "description": "List saved scripts with their tier, schedule, and last-run stamp.",
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "run_script",
        "description": (
            "Re-run a saved script by slug, optionally with params. Returns the "
            "same shape as execute_python (stdout + artifact manifest). The tier "
            "is re-checked against the current source, so an edited script that "
            "gained a risky import will require approval."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "slug": {"type": "string", "description": "The saved script's id."},
                "params": {
                    "type": "object",
                    "description": "Values exposed to the script as its `params` dict.",
                },
            },
            "required": ["slug"],
        },
    },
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
        "name": "search_prediction_markets",
        "description": (
            "Search prediction markets on Polymarket and Kalshi. Returns active "
            "markets with YES/NO probabilities (0-1 scale), volume, liquidity, and "
            "close dates. Search is substring-based over market questions."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Substring to match against market questions (e.g., 'fed', 'election')",
                },
                "platform": {
                    "type": "string",
                    "enum": ["polymarket", "kalshi"],
                    "description": "Restrict to one platform; omit to search both",
                },
                "status": {
                    "type": "string",
                    "enum": ["active", "closed", "settled"],
                    "description": "Market status filter (default: active)",
                },
                "limit": {
                    "type": "integer",
                    "description": "Max markets per platform (default: 20)",
                },
            },
            "required": [],
        },
    },
    {
        "name": "get_prediction_market",
        "description": (
            "Get full detail for one prediction market by platform and ID "
            "(Polymarket numeric ID or Kalshi ticker). Prices are probabilities "
            "on the 0-1 scale."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "platform": {
                    "type": "string",
                    "enum": ["polymarket", "kalshi"],
                    "description": "Which platform the market lives on",
                },
                "market_id": {
                    "type": "string",
                    "description": "Polymarket market ID (e.g., '512329') or Kalshi ticker (case-sensitive)",
                },
            },
            "required": ["platform", "market_id"],
        },
    },
    {
        "name": "scan_prediction_arbitrage",
        "description": (
            "Scan Polymarket and Kalshi for cross-platform arbitrage: matched "
            "markets where buying YES on one platform and selling on the other "
            "locks a spread. Returns scored opportunities (profit %, liquidity, "
            "match confidence, actionability). Requires Kalshi credentials; "
            "results also persist to the arbitrage_opportunities DuckDB table."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "min_profit_pct": {
                    "type": "number",
                    "description": "Minimum profit percent after fees (default: 0.5)",
                },
                "min_liquidity_usd": {
                    "type": "number",
                    "description": "Minimum liquidity USD on both legs (default: 100)",
                },
            },
            "required": [],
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
        "name": "get_stock_metrics",
        "description": (
            "Composite per-stock metrics: performance (multi-period returns), "
            "technicals (vol_30d, rsi_14, atr_pct, dist_ma200, high_52w_pct), and "
            "valuation (pe, mktcap, div_yield). Optional `sections` trims the payload."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "symbol": {
                    "type": "string",
                    "description": "Stock ticker symbol",
                },
                "sections": {
                    "type": "array",
                    "items": {
                        "type": "string",
                        "enum": ["performance", "technicals", "valuation"],
                    },
                    "description": "Optional subset of sections to return; omit for all three.",
                },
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
            "fundamentals (symbol, data, fetched_at), "
            "prediction_markets_cache (platform, market_id, data, fetched_at), "
            "prediction_market_snapshots (platform, market_id, ts, question, "
            "yes_bid, yes_ask, no_bid, no_ask, last_price, volume, liquidity)"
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
        "description": (
            "Create a new watchlist with a given name. Optionally pass "
            "symbols[] to seed it in one step — prefer this over a separate "
            "add_to_watchlist call per ticker when the list is known up front."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Name for the new watchlist"},
                "symbols": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional ticker symbols to add immediately (e.g. ['AAPL', 'MSFT'])",
                },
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
                "symbol": {
                    "type": "string",
                    "description": "Stock ticker symbol (e.g., AAPL)",
                },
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
                "watchlist_id": {
                    "type": "integer",
                    "description": "The watchlist ID to delete",
                },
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
                "symbol": {
                    "type": "string",
                    "description": "Stock ticker symbol to remove",
                },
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
                "symbol": {
                    "type": "string",
                    "description": "ETF ticker symbol (e.g., SPY, QQQ)",
                },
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
                "symbol": {
                    "type": "string",
                    "description": "ETF ticker symbol to remove",
                },
            },
            "required": ["symbol"],
        },
    },
    {
        "name": "get_portfolio_positions",
        "description": "Get all portfolio positions with live values and account breakdown. Returns positions imported from brokerage CSV exports. Filter by account number, name, or type — name/type are fuzzy-matched, so loose phrasing like 'my Roth IRA' or 'brokerage' works.",
        "input_schema": {
            "type": "object",
            "properties": {
                "account_number": {
                    "type": "string",
                    "description": "Optional: filter to a specific account number (full or last-4 digits)",
                },
                "account_name": {
                    "type": "string",
                    "description": "Optional: account name or natural-language reference (e.g. 'Roth IRA', 'my brokerage', 'retirement'). Fuzzy matched.",
                },
                "account_type": {
                    "type": "string",
                    "description": "Optional: account type, e.g. 'Roth IRA', 'Traditional IRA', '401(k)', 'Individual'.",
                },
            },
            "required": [],
        },
    },
    {
        "name": "get_portfolio_summary",
        "description": "Get portfolio summary: total value, day P&L, total P&L, broken down by account. Optionally filter to specific account(s) by number, name, or type (name/type fuzzy-matched).",
        "input_schema": {
            "type": "object",
            "properties": {
                "account_number": {
                    "type": "string",
                    "description": "Optional: filter to a specific account number (full or last-4 digits)",
                },
                "account_name": {
                    "type": "string",
                    "description": "Optional: account name or natural-language reference (e.g. 'Roth IRA', 'my brokerage', 'retirement'). Fuzzy matched.",
                },
                "account_type": {
                    "type": "string",
                    "description": "Optional: account type, e.g. 'Roth IRA', 'Traditional IRA', '401(k)', 'Individual'.",
                },
            },
            "required": [],
        },
    },
    {
        "name": "get_portfolio",
        "description": "Read the portfolio: live-valued positions AND the account summary (total value, day P&L, total P&L, per-account breakdown) in one call. Use this for any 'how's my portfolio / what do I hold / what are my totals' question. Optionally filter to specific account(s) by number, name, or type — name/type are fuzzy-matched, so loose phrasing like 'my Roth IRA' or 'brokerage' works.",
        "input_schema": {
            "type": "object",
            "properties": {
                "account_number": {
                    "type": "string",
                    "description": "Optional: filter to a specific account number (full or last-4 digits)",
                },
                "account_name": {
                    "type": "string",
                    "description": "Optional: account name or natural-language reference (e.g. 'Roth IRA', 'my brokerage', 'retirement'). Fuzzy matched.",
                },
                "account_type": {
                    "type": "string",
                    "description": "Optional: account type, e.g. 'Roth IRA', 'Traditional IRA', '401(k)', 'Individual'.",
                },
            },
            "required": [],
        },
    },
    {
        "name": "web_search",
        "description": (
            "Search the web for current information using Exa. Great for financial news, "
            "company research, market analysis, SEC filings, and general knowledge queries."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Natural language search query",
                },
                "category": {
                    "type": "string",
                    "enum": ["company", "news", "research paper", "financial report"],
                    "description": "Optional content category filter",
                },
                "num_results": {
                    "type": "integer",
                    "description": "Number of results (1-10, default 5)",
                },
                "include_domains": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Only return results from these domains",
                },
            },
            "required": ["query"],
        },
    },
    {
        "name": "save_research",
        "description": (
            "Save the per-symbol research document (~/.nirvana/research/). One "
            "document per symbol — saving OVERWRITES any existing doc, so call "
            "get_research first and carry forward what still holds. "
            "last_updated is set automatically. Metric items may carry a live "
            "binding instead of a static value: "
            "{label, binding: {source, symbol, field?}}."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "symbol": {
                    "type": "string",
                    "description": "Ticker symbol, e.g. AAPL or BRK.B",
                },
                "body": {
                    "type": "string",
                    "description": (
                        "Markdown body: investment thesis, metric rationale, "
                        "earnings insights, risks"
                    ),
                },
                "name": {
                    "type": "string",
                    "description": "Company name",
                },
                "conviction": {
                    "type": "string",
                    "enum": ["high", "medium", "low", "none"],
                    "description": "Conviction level for the thesis",
                },
                "tags": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Free-form tags, e.g. mega-cap, turnaround",
                },
                "metrics": {
                    "type": "array",
                    "items": {"type": "object"},
                    "description": (
                        "Key metrics to track: "
                        "{label, value? | binding?, trend?: up|down|flat}"
                    ),
                },
                "artifacts": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": (
                        "Filenames of artifacts from an execute_python run in "
                        "this conversation (e.g. chart.png, screen.csv) to pin "
                        "into the doc. They are copied to durable storage and "
                        "rendered with the research doc."
                    ),
                },
            },
            "required": ["symbol", "body"],
        },
    },
    {
        "name": "get_research",
        "description": (
            "Read saved research. With symbol: the full document (thesis body, "
            "metrics, conviction). Without symbol: summaries of all research docs."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "symbol": {
                    "type": "string",
                    "description": "Ticker symbol; omit to list all research",
                },
            },
        },
    },
    {
        "name": "save_view",
        "description": (
            "Save a composed dashboard view (~/.nirvana/views/<slug>.json), "
            "rendered for the user at /views/<slug>. Saving OVERWRITES an "
            "existing slug. View shape: {schema_version: 1, title, "
            "description?, subjects?, blocks: [...], workflow?} with block kinds "
            "markdown | metric_grid | table | chart | quote_card; data slots "
            "take static data or a live binding. Optional workflow makes the "
            "view re-runnable: {prompt: str, schedule?: a typed object — either "
            "{type:'recurring', freq:'daily'|'weekly'|'monthly'|'quarterly'|"
            "'annual', time:'HH:MM' ET, day_of_week?, day_of_month?(1-28|'last'), "
            "month?} or {type:'event', on:'earnings', when:'same_day_evening'|"
            "'next_morning'}, model?, agent_slug?, "
            "skill_slugs?, "
            "custom_instruction_slugs?, tools?: {allow?, deny?}}; unset persona "
            "fields are snapshotted from the authoring conversation at save time. "
            "The prompt may use {{subject}} (first subject) and {{subjects}} "
            "(comma-joined) tokens filled from the view's subjects at run time. "
            "Add a workflow when the user asks for recurring or event-triggered "
            "research on the view. Load the 'view-authoring' skill for the full "
            "schema, binding sources, and schedule/token guidance before composing."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "slug": {
                    "type": "string",
                    "description": (
                        "URL slug: lowercase letters/digits/hyphens, starts "
                        "with a letter"
                    ),
                },
                "view": {
                    "type": "object",
                    "description": (
                        "The full view document (validated on save). An optional "
                        "'workflow' object is persisted with the view and drives "
                        "scheduled/on-demand re-runs via "
                        "POST /api/files/views/{slug}/run."
                    ),
                },
            },
            "required": ["slug", "view"],
        },
    },
    {
        "name": "get_view",
        "description": (
            "Read a saved view by slug, or list all view summaries when slug "
            "is omitted."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "slug": {
                    "type": "string",
                    "description": "View slug; omit to list all views",
                },
            },
        },
    },
    {
        "name": "get_news_items",
        "description": (
            "Get staged news items for the daily briefing (pre-fetched from "
            "the user's RSS feeds), newest first, within a lookback window."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "lookback_hours": {
                    "type": "integer",
                    "description": "How far back to look (default 36 hours)",
                },
            },
        },
    },
    {
        "name": "get_signal_history",
        "description": (
            "Get past briefing signals for a subject (symbol or theme) so the "
            "briefing can say what happened the last time this fired. Returns "
            "newest-first signals with inclusion and outcome notes."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "subject": {
                    "type": "string",
                    "description": "Symbol (e.g. 'NVDA') or theme slug (e.g. 'ai-capex')",
                },
                "signal_type": {
                    "type": "string",
                    "description": "Optional filter, e.g. 'earnings' or 'guidance'",
                },
                "limit": {
                    "type": "integer",
                    "description": "Max signals to return (default 5)",
                },
            },
            "required": ["subject"],
        },
    },
    {
        "name": "record_signals",
        "description": (
            "Record every scored signal from today's briefing run into the "
            "persistent signal memory. Call once with the full batch BEFORE "
            "saving the briefing view. Each signal needs a named source and "
            "concrete, dated evidence — vague items are rejected."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "signals": {
                    "type": "array",
                    "description": "All scored signals from this run (not just the shortlist)",
                    "items": {
                        "type": "object",
                        "properties": {
                            "subject": {
                                "type": "string",
                                "description": "Symbol or theme slug",
                            },
                            "subject_type": {
                                "type": "string",
                                "enum": ["symbol", "theme"],
                            },
                            "signal_type": {
                                "type": "string",
                                "description": "earnings|guidance|macro|m&a|regulatory|other",
                            },
                            "evidence": {
                                "type": "string",
                                "description": "The concrete, dated fact backing the signal",
                            },
                            "source_name": {"type": "string"},
                            "source_url": {"type": "string"},
                            "confidence": {
                                "type": "number",
                                "description": "0-1",
                            },
                            "score": {
                                "type": "integer",
                                "description": "0-100 relevance to this user",
                            },
                            "why_now": {
                                "type": "string",
                                "description": "One sentence naming what changed today",
                            },
                            "recommended_move": {
                                "type": "string",
                                "enum": [
                                    "watch",
                                    "dig-deeper",
                                    "review-position",
                                    "none",
                                ],
                            },
                            "included_in_briefing": {"type": "boolean"},
                        },
                        "required": ["subject", "signal_type", "evidence"],
                    },
                },
            },
            "required": ["signals"],
        },
    },
]
