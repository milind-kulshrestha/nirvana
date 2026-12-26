from typing import Any

from pydantic import BaseModel, ConfigDict, RootModel


class StrictResultModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class UntypedToolResult(RootModel[Any]):
    pass


class StringResult(RootModel[str]):
    pass


class MessageResult(StrictResultModel):
    message: str


class MarketMetaResult(StrictResultModel):
    symbol: str
    as_of: str
    source: str
    ttl_seconds: int
    is_stale: bool
    expires_at: str | None = None
    error: str | None = None
    error_class: str | None = None


class MarketEnvelopeResult(StrictResultModel):
    data: Any
    meta: MarketMetaResult


class ArbitrageScanResult(StrictResultModel):
    opportunities: list[dict[str, Any]]
    scanned: dict[str, int]
    matched_pairs: int | None = None
    message: str


class MemoryFactResult(StrictResultModel):
    type: str
    content: str
    confidence: float


class MemoryFactsResult(RootModel[list[MemoryFactResult]]):
    pass


class RememberFactResult(StrictResultModel):
    fact_id: int
    content: str
    fact_type: str
    # True when a near-duplicate was updated in place instead of a new row
    # being appended (issue #128).
    updated: bool


class ForgetFactResult(StrictResultModel):
    fact_id: int
    forgotten: bool


class AddModelResult(StrictResultModel):
    id: str
    added: bool
    display_name: str | None = None
    reason: str | None = None


class PendingActionResult(StrictResultModel):
    pending_action_id: int
    requires_confirmation: bool
    description: str
    action_type: str


class MonitorResult(StrictResultModel):
    alert_id: int
    symbol: str
    condition: str
    threshold: float
    message: str
    status: str


class ExportResult(StrictResultModel):
    filename: str
    path: str
    size_bytes: int
    status: str


class EtfSnapshotEmptyResult(StrictResultModel):
    groups: dict[str, Any]
    built_at: None
    message: str


class EtfSnapshotResult(RootModel[MarketEnvelopeResult | EtfSnapshotEmptyResult]):
    pass


class EtfMutationResult(StrictResultModel):
    symbol: str
    status: str


class EtfAddResult(RootModel[EtfMutationResult | MessageResult]):
    pass


class AccountResult(StrictResultModel):
    number: str
    name: str
    type: str | None


class PortfolioEmptyResult(StrictResultModel):
    positions: list[Any]
    message: str


class PortfolioNoMatchResult(StrictResultModel):
    message: str
    available_accounts: list[AccountResult]


class PortfolioResult(
    RootModel[MarketEnvelopeResult | PortfolioEmptyResult | PortfolioNoMatchResult]
):
    pass


class WebSearchItemResult(StrictResultModel):
    title: str | None
    url: str
    published_date: str | None
    highlights: list[str] | None = None


class WebSearchResult(StrictResultModel):
    query: str
    num_results: int
    results: list[WebSearchItemResult]


class ScriptSavedResult(StrictResultModel):
    slug: str
    tier: str
    capabilities: list[str]
    schedule: dict[str, Any] | None
    status: str


class ScriptSummaryResult(StrictResultModel):
    slug: str
    description: str
    tier: str
    capabilities: list[str]
    params_schema: dict[str, Any] | None
    schedule: dict[str, Any] | None
    created_at: str | None
    updated_at: str | None
    last_run: str | None


class ScriptsResult(StrictResultModel):
    scripts: list[ScriptSummaryResult]


class NewsItemResult(StrictResultModel):
    title: str
    summary: str | None
    link: str
    feed_name: str
    published_at: str | None


class NewsItemsResult(StrictResultModel):
    lookback_hours: int
    count: int
    items: list[NewsItemResult]


class RegimeComponentResult(StrictResultModel):
    key: str
    label: str
    value: float | None
    contribution: int | None
    stale: bool


class RegimeMetaResult(StrictResultModel):
    provider: str
    fetched_at: str
    inputs_stale: list[str]


class MarketInternalsResult(StrictResultModel):
    """Schema A — regime composite (design 2026-07-20 §1, #181)."""

    as_of: str
    regime: str
    score: int | None
    components: list[RegimeComponentResult]
    meta: RegimeMetaResult


class SignalResult(StrictResultModel):
    run_date: str
    subject: str
    signal_type: str
    evidence: str
    score: float | None
    why_now: str | None
    recommended_move: str | None
    included_in_briefing: bool
    outcome_note: str | None
    outcome_score: float | None


class SignalHistoryResult(StrictResultModel):
    subject: str
    signals: list[SignalResult]


class ConvergenceSignalResult(StrictResultModel):
    signal_id: int
    run_date: str
    signal_type: str
    score: float | None
    why_now: str | None


class ConvergenceClusterResult(StrictResultModel):
    subject: str
    subject_type: str
    window_days: int
    signal_count: int
    distinct_types: int
    convergence_score: int
    signal_types: list[str]
    signals: list[ConvergenceSignalResult]


class SignalConvergenceResult(StrictResultModel):
    window_days: int
    clusters: list[ConvergenceClusterResult]


class ConversationSearchResult(StrictResultModel):
    """search_conversations output — one of matches / conversations / messages,
    depending on the mode (search / browse / scroll). All optional so a single
    model covers every mode without a discriminated union."""

    matches: list[dict] | None = None
    conversations: list[dict] | None = None
    messages: list[dict] | None = None
    conversation_id: int | None = None


class RejectedSignalResult(StrictResultModel):
    subject: str | None
    reason: str


class RecordSignalsResult(StrictResultModel):
    recorded: int
    rejected: list[RejectedSignalResult]


class WatchlistSummaryResult(StrictResultModel):
    id: int
    name: str
    item_count: int
    created_at: str


class WatchlistsResult(RootModel[list[WatchlistSummaryResult]]):
    pass


class WatchlistMutationResult(StrictResultModel):
    id: int
    name: str
    status: str
    symbols_added: list[str] | None = None


class PerformanceRowResult(StrictResultModel):
    symbol: str
    watchlist: str | None = None
    name: str | None = None
    sector: str | None = None
    one_day: float | None = None
    one_week: float | None = None
    one_month: float | None = None
    three_month: float | None = None
    ytd: float | None = None
    rsi_14: float | None = None
    dist_ma200: float | None = None
    vol_30d: float | None = None


class WatchlistPerformanceResult(StrictResultModel):
    today: list[PerformanceRowResult]
    week: list[PerformanceRowResult]
    mtd: list[PerformanceRowResult]
    quarter: list[PerformanceRowResult]
    ytd: list[PerformanceRowResult]
    all_symbols: list[PerformanceRowResult]
    total_symbols: int
    as_of: str


class WatchlistResult(
    RootModel[
        WatchlistsResult
        | MarketEnvelopeResult
        | WatchlistMutationResult
        | WatchlistPerformanceResult
        | MessageResult
    ]
):
    pass


class SymbolSearchItemResult(StrictResultModel):
    symbol: str
    name: str
    exchange: str | None
    type: str | None


class SymbolSearchItemsResult(RootModel[list[SymbolSearchItemResult]]):
    pass


class SymbolSearchEmptyResult(StrictResultModel):
    results: list[SymbolSearchItemResult]
    message: str


class SqlQueryResult(StrictResultModel):
    columns: list[str]
    rows: list[dict[str, Any]]
    row_count: int
    truncated: bool


class StocksResult(
    RootModel[
        MarketEnvelopeResult
        | SymbolSearchItemsResult
        | SymbolSearchEmptyResult
        | SqlQueryResult
    ]
):
    pass


class ReadResultRowsResult(StrictResultModel):
    handle: str
    total_rows: int
    matched: int
    returned: int
    truncated: bool
    rows: list[dict[str, Any]]


class ReadResultTextResult(StrictResultModel):
    handle: str
    data: str
    truncated: bool


class ReadResultResult(RootModel[ReadResultRowsResult | ReadResultTextResult]):
    pass


class ViewSummaryResult(StrictResultModel):
    slug: str
    title: str
    name: str
    description: str | None
    subjects: list[str]
    tags: list[str]
    conviction: str | None
    artifacts: list[dict[str, Any]]
    schema_version: int
    workflow: dict[str, Any] | None
    last_run: dict[str, Any] | None


class ViewDocumentResult(ViewSummaryResult):
    blocks: list[dict[str, Any]]


class SavedViewResult(StrictResultModel):
    slug: str
    title: str
    url: str
    status: str


class ViewsResult(StrictResultModel):
    views: list[ViewSummaryResult]


class NotesResult(StrictResultModel):
    notes: list[ViewSummaryResult]


class ViewNotFoundResult(StrictResultModel):
    found: bool
    slug: str


class DeletedViewResult(StrictResultModel):
    slug: str
    status: str


class StartedViewRunResult(StrictResultModel):
    slug: str
    run_id: str
    status: str


class WorkspaceResult(
    RootModel[
        SavedViewResult
        | ViewsResult
        | NotesResult
        | ViewNotFoundResult
        | ViewDocumentResult
        | DeletedViewResult
        | StartedViewRunResult
    ]
):
    pass


class CalendarEventItemResult(StrictResultModel):
    id: int
    event_date: str
    event_type: str
    title: str
    ticker: str | None
    importance: str
    source: str
    details: dict[str, Any] | None


class CalendarEventsResult(StrictResultModel):
    start_date: str
    end_date: str
    count: int
    events: list[CalendarEventItemResult]


class AlertItemResult(StrictResultModel):
    id: int
    symbol: str
    condition_type: str
    params: dict[str, Any]
    repeat: bool
    status: str
    message: str | None
    on_trigger: str
    on_trigger_prompt: str | None
    on_trigger_view_slug: str | None
    last_triggered_at: str | None
    created_at: str | None


class AlertsListResult(StrictResultModel):
    count: int
    alerts: list[AlertItemResult]


class AlertDeletedResult(StrictResultModel):
    alert_id: int
    status: str


class AlertsResult(RootModel[AlertsListResult | AlertItemResult | AlertDeletedResult]):
    pass


class DeletedScriptResult(StrictResultModel):
    slug: str
    status: str


class ScheduledJobItemResult(StrictResultModel):
    id: str
    name: str
    type: str
    next_run_time: str | None
    trigger: str


class ScheduledJobsResult(StrictResultModel):
    count: int
    jobs: list[ScheduledJobItemResult]


class PythonExecutionResult(StrictResultModel):
    tier: str
    capabilities: list[str]
    stdout: str
    stderr: str
    exit_code: int | None
    timed_out: bool
    stdout_truncated: bool
    stderr_truncated: bool
    artifacts: list[dict[str, Any]]
    duration_ms: int
    persistent: bool = False
    variables: list[str] = []
    kernel_restarted: bool = False


class ScriptExecutionResult(StrictResultModel):
    slug: str
    stdout: str
    stderr: str
    exit_code: int | None
    timed_out: bool
    stdout_truncated: bool
    stderr_truncated: bool
    artifacts: list[dict[str, Any]]
    duration_ms: int


class CodingTaskResult(StrictResultModel):
    summary: str
    branch: str
    pr_url: str | None
    files_changed: list[str]
    note: str | None = None


class SkillManageResult(StrictResultModel):
    op: str | None = None
    slug: str | None = None
    name: str | None = None
    path: str | None = None
    pinned: bool | None = None
    status: str | None = None
    usage: dict[str, dict[str, Any]] | None = None


class UndoResult(StrictResultModel):
    status: str
    message: str
    undone_action_type: str | None
    target_state_log_id: int | None
    resources: list[str]


class DelegatedTaskResult(StrictResultModel):
    """One child's contribution to the parent: only its goal and summary.

    The child's intermediate tool calls never appear here — that isolation is
    the whole point of delegation (issue #130).
    """

    goal: str
    summary: str


class WebFetchResult(StrictResultModel):
    url: str
    title: str = ""
    source: str
    total_chars: int
    truncated: bool
    text: str


class DelegateTaskResult(StrictResultModel):
    results: list[DelegatedTaskResult]


BUILTIN_RESULT_MODELS: dict[str, type[BaseModel]] = {
    "get_user_memory": MemoryFactsResult,
    "remember_fact": RememberFactResult,
    "forget_fact": ForgetFactResult,
    "add_model": AddModelResult,
    "skill": StringResult,
    "heartbeat": StringResult,
    "propose_action": PendingActionResult,
    "create_monitor": MonitorResult,
    "export_report": ExportResult,
    "undo_last_action": UndoResult,
    "get_portfolio": PortfolioResult,
    "web_search": WebSearchResult,
    "web_fetch": WebFetchResult,
    "save_script": ScriptSavedResult,
    "list_scripts": ScriptsResult,
    "delete_script": DeletedScriptResult,
    "calendar": CalendarEventsResult,
    "list_scheduled_jobs": ScheduledJobsResult,
    "alerts": AlertsResult,
    "get_news_items": NewsItemsResult,
    "get_market_internals": MarketInternalsResult,
    "get_signal_history": SignalHistoryResult,
    "get_signal_convergence": SignalConvergenceResult,
    "record_signals": RecordSignalsResult,
    "search_conversations": ConversationSearchResult,
    "watchlist": WatchlistResult,
    "stocks": StocksResult,
    "macro": MarketEnvelopeResult,
    "filings": MarketEnvelopeResult,
    "read_result": ReadResultResult,
    "workspace": WorkspaceResult,
    "execute_python": PythonExecutionResult,
    "run_script": ScriptExecutionResult,
    "delegate_task": DelegateTaskResult,
    "skill_manage": SkillManageResult,
}
