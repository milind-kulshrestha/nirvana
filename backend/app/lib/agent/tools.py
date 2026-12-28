"""Tool schema definitions for the AI investment agent.

Production handlers live in `builtin_tools.py`; this module retains only the
shared schema list so that `build_builtin_registry()` can attach Anthropic-
compatible input_schema + description metadata to each tool."""

# Tool definitions for the Anthropic API
TOOL_DEFINITIONS = [
    {
        "name": "execute_python",
        "description": (
            "Execute Python in a persistent per-conversation sandbox kernel for "
            "iterative analytics the builtin tools can't express — backtests, factor "
            "screens, statistical tests, custom transforms, and charts. "
            "Variables and DataFrames persist across calls in the same conversation "
            "(pass `reset: true` to clear state). "
            "pandas, numpy, scipy, statsmodels, matplotlib, and duckdb are "
            "available. A read-only `nirvana_data` module is auto-injected: "
            "`nirvana_data.history(symbol)` returns a daily-OHLCV DataFrame, "
            "`nirvana_data.quotes([symbols])` returns cached quote dicts, "
            "`nirvana_data.fred(series_id)` returns FRED observations fetched via "
            "`macro`, `nirvana_data.result(\"r3\")` loads any stored tool "
            "result by its handle as a DataFrame, and `nirvana_data.list_results()` "
            "lists available handles — compute on data this way "
            "instead of pasting numbers into code. Write "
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
                "reset": {
                    "type": "boolean",
                    "description": (
                        "Clear all variables in the conversation kernel before "
                        "executing `code` (default false)."
                    ),
                },
                "persistent": {
                    "type": "boolean",
                    "description": (
                        "Keep kernel state across calls in this conversation "
                        "(default true; set false for an isolated one-shot run)."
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
        "name": "delete_script",
        "description": "Permanently delete a saved persistent Python script by slug.",
        "input_schema": {
            "type": "object",
            "properties": {
                "slug": {
                    "type": "string",
                    "description": "Slug of the saved script to delete.",
                },
            },
            "required": ["slug"],
        },
    },
    {
        "name": "calendar",
        "description": (
            "Query upcoming or recent market calendar events from the local "
            "calendar database: earnings dates, dividends, stock splits, and "
            "macro/economic releases (FOMC, CPI, NFP, GDP). Use this to check "
            "upcoming catalysts for holdings or the market this week."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "days_ahead": {
                    "type": "integer",
                    "description": "Days ahead from today to include (default 14, max 90).",
                },
                "days_back": {
                    "type": "integer",
                    "description": "Days back from today to include (default 0, max 30).",
                },
                "event_type": {
                    "type": "string",
                    "enum": ["earnings", "dividend", "split", "macro", "economic"],
                    "description": "Optional filter by event category.",
                },
                "symbol": {
                    "type": "string",
                    "description": "Optional ticker filter (e.g. NVDA).",
                },
                "holdings_only": {
                    "type": "boolean",
                    "description": "When true, restrict ticker-specific events to the user's watchlists and portfolio (macro events remain included).",
                },
            },
            "required": [],
        },
    },
    {
        "name": "list_scheduled_jobs",
        "description": (
            "List all active background scheduled jobs (daily briefing, alert "
            "evaluations, recurring view workflows, post-earnings summaries, "
            "and scheduled scripts) with their next run time and cron schedule."
        ),
        "input_schema": {"type": "object", "properties": {}, "required": []},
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
        "name": "propose_action",
        "description": (
            "Legacy confirmation wrapper for custom actions that lack a dedicated tool. "
            "Do NOT call this for watchlists, alerts, or workspace saves — call the "
            "dedicated `watchlist`, `alerts`, or `workspace` tools directly (they "
            "automatically propose user confirmation)."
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
        "name": "remember_fact",
        "description": (
            "Deliberately save a durable fact the user stated about themselves "
            "(a preference, holding, strategy, or risk tolerance) so it persists "
            "across conversations. Use when the user says things like 'remember "
            "I never buy airlines'. A near-duplicate of an existing fact updates "
            "that fact in place instead of adding a second copy."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "content": {
                    "type": "string",
                    "description": "The fact to remember, in plain language.",
                },
                "fact_type": {
                    "type": "string",
                    "enum": [
                        "preference",
                        "portfolio",
                        "strategy",
                        "risk_tolerance",
                    ],
                    "description": "Category of the fact.",
                },
            },
            "required": ["content", "fact_type"],
        },
    },
    {
        "name": "add_model",
        "description": (
            "Add an LLM model to the user's model registry so it appears in the "
            "model picker. Use when the user asks to add a model by its LiteLLM "
            "id (e.g. 'zai/glm-5.3'). No-op if the id is already registered."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "id": {
                    "type": "string",
                    "description": "LiteLLM model id, '<provider>/<model>'.",
                },
                "display_name": {
                    "type": "string",
                    "description": "Human-readable name for the picker.",
                },
                "provider": {
                    "type": "string",
                    "description": "Provider slug, e.g. anthropic, openai, zai.",
                },
                "config_key": {
                    "type": "string",
                    "description": "Config key holding the API key. Defaults to '<provider>_api_key'.",
                },
                "base_url": {
                    "type": "string",
                    "description": "Optional custom API base URL.",
                },
            },
            "required": ["id", "display_name", "provider"],
        },
    },
    {
        "name": "forget_fact",
        "description": (
            "Permanently delete a remembered fact by its id (get the id from "
            "get_user_memory). Use to remove a stale or wrong fact."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "fact_id": {
                    "type": "integer",
                    "description": "Id of the fact to forget.",
                },
            },
            "required": ["fact_id"],
        },
    },
    {
        "name": "create_monitor",
        "description": (
            "Legacy shorthand to create a price alert (persists an armed Alert row). "
            "Prefer `alerts(operation='create')`, which supports price alerts, "
            "breaking-news alerts, updates, and autonomous `on_trigger` actions."
        ),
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
        "name": "heartbeat",
        "description": (
            "View or update the manual markdown checklist at ~/.nirvana/HEARTBEAT.md. "
            "Note: this file is NOT automatically evaluated by the scheduler — use "
            "`alerts` for automated price/news monitoring or a `workspace` view with "
            "`workflow.schedule` for recurring reviews."
        ),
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
        "name": "undo_last_action",
        "description": "Undo the last agent watchlist mutation in this conversation. Reports a no-op if that action was already undone and reports unsupported action types without guessing.",
        "input_schema": {"type": "object", "properties": {}, "required": []},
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
        "name": "get_news_items",
        "description": (
            "Get staged news items for the daily briefing (pre-fetched from "
            "the user's RSS feeds), newest first, within a lookback window. "
            "Filter with `symbol` or `holdings_only` to get only headlines "
            "deterministically linked to those symbols."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "lookback_hours": {
                    "type": "integer",
                    "description": "How far back to look (default 36 hours)",
                },
                "symbol": {
                    "type": "string",
                    "description": "Only items that mention this ticker (or its company name)",
                },
                "holdings_only": {
                    "type": "boolean",
                    "description": "Only items that mention a watchlist or portfolio symbol",
                },
            },
        },
    },
    {
        "name": "get_market_internals",
        "description": (
            "Get today's market regime: one deterministic 0-100 risk-on/off "
            "score (100 = max risk-on; >=60 risk-on, <=40 risk-off) with a "
            "component breakdown — VIX, S&P and Nasdaq vs 200DMA, % of the "
            "user's watchlist above 200DMA, and the 10Y yield's 20-day change. "
            "Stale inputs are flagged and excluded; if all are stale the "
            "regime is 'neutral' with a null score."
        ),
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "search_conversations",
        "description": (
            "Recall past conversations across sessions — a grep over your own "
            "chat history, no LLM call. With `query`, returns flat matches "
            "(conversation id, message id, one-line snippet), newest first; page "
            "with `limit`/`offset`. With no `query`, browses recent "
            "conversations. With `around_message_id`, scrolls the surrounding "
            "messages of a match so you can read it in context. Use it to answer "
            "'what did I say about X before?' or 'what was my thesis in May?'."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Full-text search terms. Omit to browse recent conversations.",
                },
                "around_message_id": {
                    "type": "integer",
                    "description": "Scroll mode: return the messages surrounding this message id.",
                },
                "window": {
                    "type": "integer",
                    "description": "Scroll mode: messages to include on each side (default 3).",
                },
                "limit": {
                    "type": "integer",
                    "description": "Max results per page (default 20, max 100).",
                },
                "offset": {
                    "type": "integer",
                    "description": "Result offset for paging (default 0).",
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
        "name": "get_signal_convergence",
        "description": (
            "Find subjects where several independent briefing signals converge "
            "within a rolling window (e.g. earnings + guidance + macro on NVDA). "
            "Returns up to 10 clusters of 2+ signals, best convergence_score first."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "window_days": {
                    "type": "integer",
                    "description": "Look-back window in calendar days (default 14)",
                },
            },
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
    {
        "name": "web_fetch",
        "description": (
            "Read the clean full text of a specific public web URL (e.g. an "
            "earnings press release, Fed statement, research paper, or IR page) "
            "when `web_search` highlights are not sufficient. Uses Exa contents "
            "when configured with automatic clean HTTP fallback. Large pages are "
            "stored under a result handle (`rN`) for `read_result` / Python."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "url": {
                    "type": "string",
                    "description": "Public http:// or https:// URL to fetch.",
                },
                "max_chars": {
                    "type": "integer",
                    "description": "Maximum characters to extract (default 30000, max 60000).",
                },
            },
            "required": ["url"],
        },
    },
]
