import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { toast } from 'sonner';
import useChatStore from '../../stores/chatStore';
import useInboxStore from '../../stores/inboxStore';
import {
  Sparkles,
  TrendingUp,
  Search,
  PieChart,
  Clock,
  ArrowRight,
  Radar,
  Bell,
  FileText,
  CalendarDays,
  Check,
  X,
  Bot,
  ShieldAlert,
  Activity,
  Eye,
  Zap,
  BellOff,
  RotateCcw,
  Target,
  RefreshCw,
} from 'lucide-react';

const QUICK_PROMPTS = [
  {
    label: 'Scan my watchlist for opportunities',
    icon: TrendingUp,
    tag: 'Watchlists',
    desc: 'Surface momentum breakouts, MA200 setups, and outliers',
  },
  {
    label: 'Review my portfolio risks and catalysts',
    icon: PieChart,
    tag: 'Portfolio',
    desc: 'Check concentration, live P&L, and upcoming earnings',
  },
  {
    label: 'Deep-dive AAPL valuation',
    icon: Search,
    tag: 'Fundamentals',
    desc: 'Multiples, cash flow, margins, insider trades, and earnings',
  },
  {
    label: 'Brief me on market regime and risks',
    icon: Radar,
    tag: 'Market Radar',
    desc: 'VIX, yields, converging signals, and holdings headlines',
  },
];

const KIND_META = {
  alert_investigation: {
    label: 'Investigation',
    cls: 'bg-primary/15 text-primary ring-1 ring-inset ring-primary/30',
  },
  alert_triggered: {
    label: 'Alert',
    cls: 'bg-warning/15 text-warning ring-1 ring-inset ring-warning/30',
  },
  briefing_ready: {
    label: 'Briefing',
    cls: 'bg-success/15 text-success ring-1 ring-inset ring-success/30',
  },
  workflow_completed: {
    label: 'Report',
    cls: 'bg-secondary text-foreground/85 border border-border/60',
  },
  outcome_review: {
    label: 'Outcomes',
    cls: 'bg-primary/12 text-primary ring-1 ring-inset ring-primary/25',
  },
};

function buildActPrompt(item) {
  switch (item.kind) {
    case 'alert_triggered':
      return `Investigate why ${item.symbol || 'this alert'} triggered (${item.title}${item.summary ? `: ${item.summary}` : ''}), assess the impact on my exposure, and outline key levels, trade-offs, and alert threshold adjustments to consider.`;
    case 'alert_investigation':
      return `Based on the ${item.symbol || ''} investigation ("${item.title}"), outline the key risks, thesis checkpoints, and follow-up research or alert levels to consider for my position or watchlist.`;
    case 'briefing_ready':
      return `Walk me through today's Daily Briefing ("${item.title}") and highlight the top 3 signals, portfolio exposures, and follow-up checks to prioritize.`;
    case 'outcome_review':
      return `Review our recent signal outcomes (${item.summary || item.title}) — what worked, what missed, and what watchlist or alert-rule adjustments are worth considering?`;
    default:
      return `Summarize the key takeaways, risks, and follow-up checks from "${item.title}"${item.summary ? `: ${item.summary}` : ''}.`;
  }
}

export default function WelcomeState() {
  const navigate = useNavigate();
  const { sendMessage, conversations, loadConversations, selectConversation } = useChatStore();
  const pulse = useInboxStore((s) => s.pulse);
  const snoozedItems = useInboxStore((s) => s.snoozedItems);
  const evaluatingOutcomes = useInboxStore((s) => s.evaluatingOutcomes);
  const fetchPulse = useInboxStore((s) => s.fetchPulse);
  const fetchSnoozed = useInboxStore((s) => s.fetchSnoozed);
  const markStatus = useInboxStore((s) => s.markStatus);
  const snoozeItem = useInboxStore((s) => s.snoozeItem);
  const markAllRead = useInboxStore((s) => s.markAllRead);
  const evaluateOutcomes = useInboxStore((s) => s.evaluateOutcomes);

  const [showSnoozed, setShowSnoozed] = useState(false);

  useEffect(() => {
    loadConversations();
    fetchPulse();
  }, [loadConversations, fetchPulse]);

  const recentConvs = conversations.slice(0, 3);
  const hasRecent = recentConvs.length > 0;
  const inbox = pulse?.inbox || [];
  const upcomingEvents = pulse?.upcoming_events || [];
  const unreadCount = pulse?.unread_count || 0;
  const snoozedCount = pulse?.snoozed_count || 0;
  const pendingCount = pulse?.pending_actions_count || 0;
  const armedCount = pulse?.armed_alerts_count || 0;
  const briefing = pulse?.latest_briefing;
  const regime = pulse?.regime;
  const outcomes = pulse?.outcomes || null;

  const handleInspectInboxItem = (item) => {
    if (item.status === 'unread') markStatus(item.id, 'read');
    if (item.conversation_id) {
      selectConversation(item.conversation_id);
      return;
    }
    if (item.view_slug) {
      navigate(`/views/${item.view_slug}`);
      return;
    }
    if (item.kind === 'outcome_review') {
      document.getElementById('signal-outcomes')?.scrollIntoView({ behavior: 'smooth' });
      return;
    }
    if (item.kind === 'alert_triggered') {
      navigate('/alerts');
      return;
    }
    if (item.symbol) {
      navigate('/watchlists');
    }
  };

  const handleActOnInboxItem = (item) => {
    if (item.status === 'unread') markStatus(item.id, 'read');
    sendMessage(buildActPrompt(item));
  };

  const handleSnoozeInboxItem = async (item, hours = 4) => {
    await snoozeItem(item.id, hours);
    toast.success(`Snoozed "${item.title}" for ${hours >= 24 ? '24h' : `${hours}h`}`);
  };

  const handleToggleSnoozed = async () => {
    const next = !showSnoozed;
    setShowSnoozed(next);
    if (next) {
      await fetchSnoozed();
    }
  };

  const handleEvaluateOutcomes = async () => {
    const res = await evaluateOutcomes(7);
    if (res?.error) {
      toast.error(res.error);
      return;
    }
    const count = res?.stats?.evaluated || 0;
    if (count > 0) {
      toast.success(`Scored ${count} mature signal${count > 1 ? 's' : ''}`);
    } else {
      toast.info('All mature 7-day signals are already scored');
    }
  };

  const showInboxSection = inbox.length > 0 || snoozedCount > 0;
  const outcomeSignals = outcomes?.signals || [];

  return (
    <div className="flex-1 flex items-start justify-center px-6 py-7 overflow-y-auto obsidian-grid-bg">
      <div className="w-full max-w-4xl space-y-6">
        {/* Hero */}
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div className="flex items-center gap-3.5">
            <div className="inline-flex items-center justify-center w-11 h-11 rounded-2xl bg-primary/15 ring-1 ring-inset ring-primary/30 shadow-[0_0_24px_-6px_hsl(var(--primary)/0.45)] shrink-0">
              <Sparkles className="h-5 w-5 text-primary" />
            </div>
            <div>
              <h2 className="text-xl sm:text-[22px] font-bold tracking-[-0.025em] text-foreground">
                Companion Desk
              </h2>
              <p className="text-xs text-muted-foreground mt-0.5">
                Autonomous monitoring, scheduled reports, and live portfolio intelligence — press{' '}
                <kbd className="font-mono text-[10px] bg-card px-1.5 py-0.5 rounded border border-border/80 mx-0.5 text-foreground">
                  ⌘K
                </kbd>{' '}
                to jump anywhere.
              </p>
            </div>
          </div>

          {/* Live Telemetry Pills */}
          <div className="flex flex-wrap items-center gap-2">
            {briefing && (
              <button
                type="button"
                onClick={() => navigate(`/views/${briefing.view_slug || 'daily-briefing'}`)}
                className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-card border border-border/80 hover:border-primary/40 text-xs transition-colors"
              >
                <FileText className="h-3.5 w-3.5 text-success" />
                <span className="font-medium text-foreground">Briefing</span>
                <span className="font-mono text-[10.5px] text-muted-foreground tabular-nums">
                  {briefing.run_date}
                </span>
              </button>
            )}
            {regime && (
              <button
                type="button"
                onClick={() => navigate('/radar')}
                className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-card border border-border/80 hover:border-primary/40 text-xs transition-colors"
              >
                <Activity className="h-3.5 w-3.5 text-primary" />
                <span className="capitalize font-medium text-foreground">{regime.regime}</span>
                {regime.score != null && (
                  <span className="font-mono text-[10.5px] tabular-nums text-muted-foreground">
                    {regime.score}/100
                  </span>
                )}
              </button>
            )}
            <button
              type="button"
              onClick={() => navigate('/alerts')}
              className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-card border border-border/80 hover:border-primary/40 text-xs transition-colors"
            >
              <Bell className="h-3.5 w-3.5 text-primary" />
              <span className="font-mono tabular-nums text-foreground font-semibold">{armedCount}</span>
              <span className="text-muted-foreground">armed</span>
            </button>
            {pendingCount > 0 && (
              <span className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-warning/15 border border-warning/30 text-warning text-xs font-medium">
                <ShieldAlert className="h-3.5 w-3.5" />
                <span className="font-mono tabular-nums font-semibold">{pendingCount}</span>
                <span>pending approval</span>
              </span>
            )}
          </div>
        </div>

        {/* Companion Inbox (Proactive Outputs with Inspect / Act / Snooze) */}
        {showInboxSection && (
          <section data-testid="companion-inbox" className="surface-card rounded-xl overflow-hidden">
            <div className="px-4 py-2.5 border-b border-border/70 bg-surface-1/60 flex items-center justify-between gap-2 flex-wrap">
              <div className="flex items-center gap-2">
                <Bot className="h-3.5 w-3.5 text-primary" />
                <span className="text-[10.5px] font-semibold uppercase tracking-[0.08em] text-foreground">
                  Companion Inbox
                </span>
                {unreadCount > 0 && (
                  <span className="px-1.5 py-0.5 rounded-full bg-primary text-primary-foreground font-mono text-[10px] font-bold tabular-nums">
                    {unreadCount} new
                  </span>
                )}
              </div>
              <div className="flex items-center gap-2">
                {snoozedCount > 0 && (
                  <button
                    type="button"
                    onClick={handleToggleSnoozed}
                    className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px] font-mono transition-colors ${
                      showSnoozed
                        ? 'bg-primary/15 text-primary ring-1 ring-inset ring-primary/30'
                        : 'text-muted-foreground hover:text-foreground hover:bg-accent'
                    }`}
                  >
                    <BellOff className="h-3 w-3" />
                    {snoozedCount} snoozed
                  </button>
                )}
                {unreadCount > 0 && (
                  <button
                    type="button"
                    onClick={markAllRead}
                    className="text-[11px] font-medium text-muted-foreground hover:text-foreground transition-colors"
                  >
                    Mark all read
                  </button>
                )}
              </div>
            </div>

            {inbox.length > 0 ? (
              <div className="divide-y divide-border/50">
                {inbox.map((item) => {
                  const badge = KIND_META[item.kind] || KIND_META.workflow_completed;
                  const isUnread = item.status === 'unread';
                  return (
                    <div
                      key={item.id}
                      className={`px-4 py-3 flex flex-col sm:flex-row sm:items-start justify-between gap-3 transition-colors ${
                        isUnread ? 'bg-primary/[0.04]' : 'hover:bg-accent/35'
                      }`}
                    >
                      <button
                        type="button"
                        onClick={() => handleInspectInboxItem(item)}
                        className="flex-1 min-w-0 text-left group"
                      >
                        <div className="flex items-center gap-2 flex-wrap">
                          {isUnread && (
                            <span className="w-1.5 h-1.5 rounded-full bg-primary shrink-0" />
                          )}
                          <span
                            className={`px-1.5 py-0.5 rounded text-[10px] font-mono font-semibold uppercase tracking-wide ${badge.cls}`}
                          >
                            {badge.label}
                          </span>
                          {item.symbol && (
                            <span className="font-mono text-[11px] font-bold text-foreground">
                              {item.symbol}
                            </span>
                          )}
                          <span className="text-[12.5px] font-semibold text-foreground group-hover:text-primary transition-colors truncate">
                            {item.title}
                          </span>
                          <span className="text-[10.5px] font-mono tabular-nums text-muted-foreground ml-auto">
                            {formatRelativeTime(item.created_at)}
                          </span>
                        </div>
                        {item.summary && (
                          <p className="text-xs text-muted-foreground mt-1 line-clamp-2 leading-relaxed">
                            {item.summary}
                          </p>
                        )}
                      </button>

                      {/* One-click Inspect / Act / Snooze controls */}
                      <div className="flex items-center gap-1 shrink-0 pt-0.5">
                        <button
                          type="button"
                          onClick={() => handleInspectInboxItem(item)}
                          className="inline-flex items-center gap-1 px-2 py-1 rounded-md bg-secondary/80 hover:bg-accent text-foreground/90 border border-border/70 text-[11px] font-medium transition-colors active:scale-[0.98]"
                          title="Inspect source thread, view, or alert"
                        >
                          <Eye className="h-3 w-3 text-muted-foreground" />
                          Inspect
                        </button>
                        <button
                          type="button"
                          onClick={() => handleActOnInboxItem(item)}
                          className="inline-flex items-center gap-1 px-2 py-1 rounded-md bg-primary/15 hover:bg-primary/25 text-primary ring-1 ring-inset ring-primary/30 text-[11px] font-semibold transition-colors active:scale-[0.98]"
                          title="Act on this item in a new Companion turn"
                        >
                          <Zap className="h-3 w-3" />
                          Act
                        </button>
                        <button
                          type="button"
                          onClick={() => handleSnoozeInboxItem(item, 4)}
                          className="inline-flex items-center gap-1 px-2 py-1 rounded-md text-muted-foreground hover:text-foreground hover:bg-accent text-[11px] font-medium transition-colors"
                          title="Snooze for 4 hours"
                        >
                          <Clock className="h-3 w-3" />
                          Snooze
                        </button>
                        {isUnread && (
                          <button
                            type="button"
                            onClick={() => markStatus(item.id, 'read')}
                            title="Mark read"
                            aria-label="Mark read"
                            className="p-1 rounded-md text-muted-foreground hover:text-foreground hover:bg-accent"
                          >
                            <Check className="h-3.5 w-3.5" />
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={() => markStatus(item.id, 'dismissed')}
                          title="Dismiss"
                          aria-label="Dismiss"
                          className="p-1 rounded-md text-muted-foreground hover:text-destructive hover:bg-destructive/10"
                        >
                          <X className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>
            ) : (
              <div className="px-4 py-4 text-xs text-muted-foreground flex items-center justify-between">
                <span>Inbox clear — {snoozedCount} snoozed item{snoozedCount === 1 ? '' : 's'} waiting.</span>
              </div>
            )}

            {/* Snoozed items tray */}
            {showSnoozed && snoozedItems.length > 0 && (
              <div className="border-t border-border/70 bg-surface-1/40 divide-y divide-border/40">
                <div className="px-4 py-1.5 text-[10px] font-mono uppercase tracking-[0.08em] text-muted-foreground">
                  Snoozed Items
                </div>
                {snoozedItems.map((item) => (
                  <div
                    key={item.id}
                    className="px-4 py-2 flex items-center justify-between gap-3 text-xs"
                  >
                    <div className="min-w-0 flex items-center gap-2">
                      {item.symbol && (
                        <span className="font-mono text-[11px] font-bold text-foreground">
                          {item.symbol}
                        </span>
                      )}
                      <span className="text-muted-foreground truncate">{item.title}</span>
                    </div>
                    <button
                      type="button"
                      onClick={() => markStatus(item.id, 'unread')}
                      className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md bg-secondary hover:bg-accent text-foreground text-[11px] font-medium shrink-0"
                    >
                      <RotateCcw className="h-3 w-3" />
                      Wake
                    </button>
                  </div>
                ))}
              </div>
            )}
          </section>
        )}

        {/* Signal Outcomes — "Did last week's signal play out?" */}
        {outcomes && (
          <section
            id="signal-outcomes"
            data-testid="signal-outcomes"
            className="surface-card rounded-xl overflow-hidden"
          >
            <div className="px-4 py-2.5 border-b border-border/70 bg-surface-1/60 flex items-center justify-between gap-3 flex-wrap">
              <div className="flex items-center gap-2">
                <Target className="h-3.5 w-3.5 text-primary" />
                <span className="text-[10.5px] font-semibold uppercase tracking-[0.08em] text-foreground">
                  Signal Outcomes
                </span>
                <span className="text-[11px] text-muted-foreground hidden sm:inline">
                  Did last week’s calls play out?
                </span>
              </div>

              <div className="flex items-center gap-2 flex-wrap">
                {outcomes.scored_count > 0 && (
                  <>
                    <span className="px-2 py-0.5 rounded-md bg-secondary/90 border border-border/60 font-mono text-[10.5px] tabular-nums text-foreground">
                      Hit rate{' '}
                      <strong
                        className={
                          outcomes.hit_rate_pct >= 50 ? 'text-success' : 'text-destructive'
                        }
                      >
                        {outcomes.hit_rate_pct}%
                      </strong>
                    </span>
                    <span className="px-2 py-0.5 rounded-md bg-secondary/90 border border-border/60 font-mono text-[10.5px] tabular-nums text-foreground">
                      Avg 7d{' '}
                      <strong
                        className={
                          outcomes.avg_return_pct >= 0 ? 'text-success' : 'text-destructive'
                        }
                      >
                        {outcomes.avg_return_pct >= 0 ? '+' : ''}
                        {outcomes.avg_return_pct.toFixed(2)}%
                      </strong>
                    </span>
                  </>
                )}
                <span className="font-mono text-[10.5px] tabular-nums text-muted-foreground">
                  {outcomes.scored_count} scored · {outcomes.pending_count} pending
                </span>
                <button
                  type="button"
                  onClick={handleEvaluateOutcomes}
                  disabled={evaluatingOutcomes}
                  className="inline-flex items-center gap-1 px-2 py-1 rounded-md bg-secondary/80 hover:bg-accent border border-border/70 text-[11px] font-medium text-foreground transition-colors disabled:opacity-50"
                  title="Score mature 7-day briefing signals against realized closing prices"
                >
                  <RefreshCw
                    className={`h-3 w-3 text-primary ${evaluatingOutcomes ? 'animate-spin' : ''}`}
                  />
                  Check outcomes
                </button>
              </div>
            </div>

            {outcomeSignals.length > 0 ? (
              <div className="divide-y divide-border/50">
                {outcomeSignals.map((sig) => {
                  const isScored = sig.outcome_score != null;
                  const isPos = isScored && sig.outcome_score >= 0;
                  return (
                    <div
                      key={sig.id}
                      className="px-4 py-2.5 flex items-center justify-between gap-3 hover:bg-accent/35 transition-colors"
                    >
                      <div className="min-w-0 flex-1">
                        <div className="flex items-center gap-2 flex-wrap">
                          <span className="font-mono text-[12px] font-bold text-foreground">
                            {sig.subject}
                          </span>
                          <span className="px-1.5 py-0.5 rounded bg-secondary text-[10px] font-mono uppercase tracking-wide text-muted-foreground">
                            {sig.signal_type}
                          </span>
                          <span className="font-mono text-[10.5px] tabular-nums text-muted-foreground">
                            {sig.run_date}
                          </span>
                          {sig.recommended_move && sig.recommended_move !== 'none' && (
                            <span className="text-[10.5px] font-mono text-primary/90">
                              · {sig.recommended_move}
                            </span>
                          )}
                        </div>
                        <p className="text-[11.5px] text-muted-foreground truncate mt-0.5">
                          {sig.outcome_note || sig.why_now || sig.evidence}
                        </p>
                      </div>

                      <div className="flex items-center gap-2 shrink-0">
                        {isScored ? (
                          <span
                            className={`px-2 py-0.5 rounded-md font-mono text-[11px] font-semibold tabular-nums ${
                              isPos
                                ? 'bg-success/15 text-success ring-1 ring-inset ring-success/25'
                                : 'bg-destructive/15 text-destructive ring-1 ring-inset ring-destructive/25'
                            }`}
                          >
                            {isPos ? '+' : ''}
                            {sig.outcome_score.toFixed(2)}%
                          </span>
                        ) : (
                          <span className="px-2 py-0.5 rounded-md bg-muted text-muted-foreground font-mono text-[10.5px]">
                            Pending 7d
                          </span>
                        )}
                        <button
                          type="button"
                          onClick={() =>
                            sendMessage(
                              isScored
                                ? `Review why ${sig.subject} (${sig.signal_type} signal on ${sig.run_date}) moved ${sig.outcome_score >= 0 ? '+' : ''}${sig.outcome_score.toFixed(2)}% (${sig.outcome_note || sig.evidence}). What is the takeaway now?`
                                : `Check current progress on the ${sig.subject} (${sig.signal_type}) signal from ${sig.run_date}: ${sig.evidence}`
                            )
                          }
                          className="px-2 py-1 rounded-md text-[11px] font-medium text-muted-foreground hover:text-primary hover:bg-primary/10 transition-colors"
                        >
                          Review
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>
            ) : (
              <div className="px-4 py-4 flex items-center justify-between gap-3 text-xs text-muted-foreground">
                <span>
                  Briefing signals are automatically tracked and scored against realized 7-day closing prices.
                </span>
                <button
                  type="button"
                  onClick={() => sendMessage('Run my daily market briefing and identify key signals for my holdings.')}
                  className="shrink-0 text-primary hover:underline font-medium"
                >
                  Generate signals →
                </button>
              </div>
            )}
          </section>
        )}

        {/* Upcoming 7-Day Catalysts */}
        {upcomingEvents.length > 0 && (
          <div>
            <div className="flex items-center justify-between mb-2 px-1">
              <span className="text-[10px] font-semibold uppercase tracking-[0.09em] text-muted-foreground/75 flex items-center gap-1.5">
                <CalendarDays className="h-3 w-3 text-primary" />
                Upcoming Catalysts (7d)
              </span>
              <button
                type="button"
                onClick={() => navigate('/calendar')}
                className="text-[11px] text-muted-foreground hover:text-primary transition-colors"
              >
                Full calendar →
              </button>
            </div>
            <div className="flex flex-wrap gap-2">
              {upcomingEvents.map((ev) => (
                <button
                  key={ev.id}
                  type="button"
                  onClick={() =>
                    sendMessage(
                      ev.ticker
                        ? `Prepare a concise ${ev.event_type} preview for ${ev.ticker} ahead of ${ev.event_date}.`
                        : `What should I watch for ${ev.title} on ${ev.event_date} given my portfolio?`,
                    )
                  }
                  className="inline-flex items-center gap-2 px-3 py-1.5 rounded-lg surface-card hover:border-primary/40 hover:bg-accent/50 text-xs transition-all"
                >
                  <span className="font-mono text-[10.5px] text-muted-foreground tabular-nums">
                    {ev.event_date.slice(5)}
                  </span>
                  {ev.ticker && (
                    <span className="font-mono font-bold text-primary">{ev.ticker}</span>
                  )}
                  <span className="text-foreground truncate max-w-[180px]">{ev.title}</span>
                </button>
              ))}
            </div>
          </div>
        )}

        {/* Quick Start Grid */}
        <div>
          <div className="text-[10px] font-semibold uppercase tracking-[0.09em] text-muted-foreground/75 mb-2.5 px-1">
            Quick Launch
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
            {QUICK_PROMPTS.map((prompt) => {
              const Icon = prompt.icon;
              return (
                <button
                  key={prompt.label}
                  type="button"
                  onClick={() => sendMessage(prompt.label)}
                  className="surface-card rounded-xl p-3.5 text-left hover:border-primary/40 hover:bg-accent/50 transition-all duration-fast group flex flex-col gap-2"
                >
                  <div className="flex items-center justify-between gap-2">
                    <div className="inline-flex items-center gap-2">
                      <div className="w-7 h-7 rounded-lg bg-primary/15 ring-1 ring-inset ring-primary/25 flex items-center justify-center shrink-0">
                        <Icon className="h-3.5 w-3.5 text-primary" />
                      </div>
                      <span className="text-[10px] font-mono uppercase tracking-[0.07em] text-muted-foreground">
                        {prompt.tag}
                      </span>
                    </div>
                    <ArrowRight className="h-3.5 w-3.5 text-muted-foreground/40 group-hover:text-primary group-hover:translate-x-0.5 transition-all shrink-0" />
                  </div>
                  <div>
                    <div className="text-[13px] font-semibold text-foreground leading-snug">
                      {prompt.label}
                    </div>
                    <div className="text-[11px] text-muted-foreground mt-0.5 leading-relaxed">
                      {prompt.desc}
                    </div>
                  </div>
                </button>
              );
            })}
          </div>
        </div>

        {/* Recent Threads */}
        {hasRecent && (
          <div>
            <div className="text-[10px] font-semibold uppercase tracking-[0.09em] text-muted-foreground/75 mb-2 px-1">
              Recent Threads
            </div>
            <div className="surface-card rounded-xl divide-y divide-border/50 overflow-hidden">
              {recentConvs.map((conv) => (
                <button
                  key={conv.id}
                  type="button"
                  onClick={() => selectConversation(conv.id)}
                  className="flex items-center gap-3 w-full text-left px-4 py-2.5 hover:bg-accent/60 text-foreground transition-colors duration-fast group"
                >
                  <Clock className="h-3.5 w-3.5 text-muted-foreground/60 group-hover:text-primary transition-colors shrink-0" />
                  <span className="flex-1 text-[13px] font-medium truncate">
                    {conv.title || 'Untitled analysis'}
                  </span>
                  <span className="text-[10.5px] font-mono tabular-nums text-muted-foreground shrink-0">
                    {formatRelativeTime(conv.updated_at || conv.created_at)}
                  </span>
                </button>
              ))}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

function formatRelativeTime(dateStr) {
  if (!dateStr) return '';
  const date = new Date(dateStr);
  const now = new Date();
  const diffMs = now - date;
  const diffMin = Math.floor(diffMs / 60000);
  const diffHr = Math.floor(diffMs / 3600000);
  const diffDay = Math.floor(diffMs / 86400000);

  if (diffMin < 1) return 'just now';
  if (diffMin < 60) return `${diffMin}m ago`;
  if (diffHr < 24) return `${diffHr}h ago`;
  if (diffDay < 7) return `${diffDay}d ago`;
  return date.toLocaleDateString();
}
