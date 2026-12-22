import { useCallback, useEffect, useState, useId } from 'react';
import {
  RefreshCw,
  Gauge as GaugeIcon,
  Zap,
  Globe2,
  Newspaper,
  ArrowUpRight,
  Sparkles,
  LayoutGrid,
} from 'lucide-react';
import PageHeader from '../components/PageHeader';
import Sparkline from '../components/watchlists/Sparkline';
import { Button } from '@/components/ui/button';
import { API_BASE } from '../config';
import { fmtCurrency, fmtNumber, fmtPct } from '../lib/format';
import { formatRelativeTime } from '../components/layout/sidebarUtils';
import useChatStore from '../stores/chatStore';
import useLayoutStore from '../stores/layoutStore';

const POLL_MS = 60 * 60 * 1000;

const TILE_LABELS = {
  '^GSPC': 'S&P 500',
  '^IXIC': 'Nasdaq',
  '^VIX': 'VIX',
  '^TNX': '10Y yield',
  'CL=F': 'Crude oil',
  'GC=F': 'Gold',
  'BTC-USD': 'Bitcoin',
};

function fmtTilePrice(symbol, price) {
  if (symbol === '^TNX') return fmtPct(price);
  if (symbol.startsWith('^')) return fmtNumber(price);
  return fmtCurrency(price);
}

const changeClass = (n) =>
  n > 0 ? 'text-success' : n < 0 ? 'text-destructive' : 'text-muted-foreground';

function sectorHeatClass(changePct) {
  if (changePct == null) return 'bg-surface/70 border-border/75 text-muted-foreground';
  const abs = Math.abs(changePct);
  if (changePct > 0) {
    if (abs >= 1.5) return 'bg-success/20 border-success/40 text-success';
    if (abs >= 0.5) return 'bg-success/12 border-success/25 text-success';
    return 'bg-success/[0.07] border-success/15 text-success';
  }
  if (changePct < 0) {
    if (abs >= 1.5) return 'bg-destructive/20 border-destructive/40 text-destructive';
    if (abs >= 0.5) return 'bg-destructive/12 border-destructive/25 text-destructive';
    return 'bg-destructive/[0.07] border-destructive/15 text-destructive';
  }
  return 'bg-surface/75 border-border/75 text-muted-foreground';
}

function Section({ title, icon: Icon, badge, testId, children, className = '' }) {
  return (
    <section data-testid={testId} className={`surface-card rounded-xl overflow-hidden flex flex-col ${className}`}>
      <div className="px-4 py-3 border-b border-border/75 bg-surface/40 flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          {Icon && <Icon className="h-3.5 w-3.5 text-primary" />}
          <h2 className="text-xs font-semibold uppercase tracking-[0.08em] text-foreground">
            {title}
          </h2>
        </div>
        {badge}
      </div>
      <div className="p-4 flex-1">{children}</div>
    </section>
  );
}

const Muted = ({ children }) => <p className="text-xs text-muted-foreground">{children}</p>;

function SectionError({ error }) {
  return (
    <p className="text-xs text-destructive bg-destructive/10 border border-destructive/20 rounded-lg px-3 py-2">
      Couldn&apos;t load: {error}
    </p>
  );
}

function StaleMarker() {
  return (
    <span className="ml-1.5 rounded-md px-1.5 py-0.5 text-[9.5px] font-mono font-semibold uppercase bg-warning/15 text-warning ring-1 ring-inset ring-warning/25">
      stale
    </span>
  );
}

function Gauge({ score }) {
  const gradId = useId();
  const glowId = useId();
  const pct = score == null ? 0 : Math.max(0, Math.min(100, score));
  const arc = 'M 14 72 A 56 56 0 0 1 126 72';

  // Terminal orb coordinates along the semicircle centered at (70, 72), r=56
  const theta = Math.PI * (1 - pct / 100);
  const orbX = 70 + 56 * Math.cos(theta);
  const orbY = 72 - 56 * Math.sin(theta);
  const orbColor =
    pct >= 60
      ? 'hsl(var(--success))'
      : pct <= 40
        ? 'hsl(var(--destructive))'
        : 'hsl(var(--primary))';

  return (
    <svg
      viewBox="0 0 140 88"
      className="w-48 h-auto overflow-visible"
      role="img"
      aria-label={`Regime score ${score ?? 'unavailable'}`}
    >
      <defs>
        <linearGradient id={gradId} x1="0%" y1="0%" x2="100%" y2="0%">
          <stop offset="0%" stopColor="hsl(var(--destructive))" />
          <stop offset="50%" stopColor="hsl(var(--primary))" />
          <stop offset="100%" stopColor="hsl(var(--success))" />
        </linearGradient>
        <filter id={glowId} x="-25%" y="-25%" width="150%" height="150%">
          <feGaussianBlur stdDeviation="2.2" result="blur" />
          <feMerge>
            <feMergeNode in="blur" />
            <feMergeNode in="SourceGraphic" />
          </feMerge>
        </filter>
      </defs>

      {/* Recessed track */}
      <path d={arc} fill="none" strokeWidth="10" strokeLinecap="round" className="stroke-muted" />
      {/* Active luminous gradient arc */}
      {score != null && (
        <path
          d={arc}
          fill="none"
          strokeWidth="10"
          strokeLinecap="round"
          pathLength="100"
          strokeDasharray={`${pct} 100`}
          stroke={`url(#${gradId})`}
          filter={`url(#${glowId})`}
        />
      )}
      {/* Luminous terminal marker orb */}
      {score != null && (
        <g>
          <circle cx={orbX} cy={orbY} r="7" fill={orbColor} fillOpacity="0.22" />
          <circle
            cx={orbX}
            cy={orbY}
            r="3.8"
            fill={orbColor}
            stroke="hsl(var(--card))"
            strokeWidth="1.8"
          />
        </g>
      )}
      <text
        x="70"
        y="64"
        textAnchor="middle"
        className="fill-foreground text-[26px] font-bold font-mono tabular-nums"
      >
        {score ?? '—'}
      </text>
      <text x="14" y="85" textAnchor="middle" className="fill-muted-foreground text-[7.5px] font-mono uppercase">
        Risk-Off
      </text>
      <text x="70" y="85" textAnchor="middle" className="fill-muted-foreground text-[7.5px] font-mono uppercase">
        50
      </text>
      <text x="126" y="85" textAnchor="middle" className="fill-muted-foreground text-[7.5px] font-mono uppercase">
        Risk-On
      </text>
    </svg>
  );
}

function RegimeSection({ regime, error }) {
  const regimeTone =
    regime?.score >= 60
      ? 'bg-success/15 text-success ring-success/25'
      : regime?.score <= 40
        ? 'bg-destructive/15 text-destructive ring-destructive/25'
        : 'bg-primary/15 text-primary ring-primary/25';

  return (
    <Section
      title="Market Regime"
      icon={GaugeIcon}
      testId="radar-regime"
      badge={
        regime?.regime ? (
          <span
            className={`px-2 py-0.5 rounded-md text-[10.5px] font-mono font-semibold uppercase ring-1 ring-inset ${regimeTone}`}
          >
            {regime.regime}
          </span>
        ) : null
      }
    >
      {error ? (
        <SectionError error={error} />
      ) : !regime ? (
        <Muted>No regime data yet.</Muted>
      ) : (
        <div className="flex flex-col sm:flex-row items-center gap-6">
          <div className="flex flex-col items-center shrink-0">
            <Gauge score={regime.score} />
            <span className="text-xs font-semibold text-foreground capitalize mt-1">
              {regime.regime}
            </span>
          </div>
          <ul className="flex-1 w-full min-w-[14rem] divide-y divide-border/55">
            {regime.components.map((c) => {
              const barPct = c.contribution != null ? Math.min(100, Math.abs(c.contribution) * 6) : 0;
              const pos = (c.contribution ?? 0) >= 0;
              return (
                <li
                  key={c.key}
                  data-testid="regime-component"
                  className="flex items-center justify-between gap-3 py-2 text-xs"
                >
                  <span className="text-foreground font-medium truncate">
                    {c.label}
                    {c.stale && <StaleMarker />}
                  </span>
                  <div className="flex items-center gap-2.5 shrink-0">
                    <div className="hidden sm:block w-16 h-1.5 rounded-full bg-muted overflow-hidden">
                      {c.contribution != null && (
                        <div
                          className={`h-full rounded-full ${pos ? 'bg-success' : 'bg-destructive'}`}
                          style={{ width: `${barPct}%` }}
                        />
                      )}
                    </div>
                    <span
                      className={`font-mono font-semibold tabular-nums min-w-[34px] text-right ${changeClass(
                        c.contribution,
                      )}`}
                    >
                      {c.contribution == null
                        ? '—'
                        : `${c.contribution > 0 ? '+' : ''}${c.contribution}`}
                    </span>
                  </div>
                </li>
              );
            })}
          </ul>
        </div>
      )}
    </Section>
  );
}

function TilesSection({ tiles, error, onAskTile }) {
  return (
    <Section title="Global Macro Pulse" icon={Globe2} testId="radar-tiles">
      {error ? (
        <SectionError error={error} />
      ) : (
        <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-7 gap-2.5">
          {tiles.map((t) => {
            const up = (t.change_percent ?? 0) > 0;
            const down = (t.change_percent ?? 0) < 0;
            const label = TILE_LABELS[t.symbol] || t.symbol;
            const hasSpark = Array.isArray(t.sparkline) && t.sparkline.length > 1;
            return (
              <button
                key={t.symbol}
                type="button"
                onClick={() => onAskTile?.(t, label)}
                disabled={Boolean(t.error)}
                className="group relative text-left rounded-xl bg-surface/75 border border-border/75 p-3 overflow-hidden transition-all hover:border-primary/45 hover:bg-accent/40 disabled:hover:border-border/75 disabled:hover:bg-surface/75 disabled:cursor-default"
              >
                <div
                  className={`absolute top-0 left-0 right-0 h-[2px] ${
                    t.error
                      ? 'bg-muted-foreground/30'
                      : up
                        ? 'bg-success/80'
                        : down
                          ? 'bg-destructive/80'
                          : 'bg-muted-foreground/40'
                  }`}
                />
                <div className="text-[10.5px] font-semibold uppercase tracking-[0.06em] text-muted-foreground flex items-center flex-wrap">
                  <span>{label}</span>
                  {t.stale && <StaleMarker />}
                </div>
                {t.error ? (
                  <div className="text-xs text-muted-foreground mt-2 font-mono" title={t.error}>
                    Unavailable
                  </div>
                ) : (
                  <>
                    <div className="text-[16px] font-bold font-mono text-foreground tabular-nums tracking-tight mt-1.5">
                      {fmtTilePrice(t.symbol, t.price)}
                    </div>
                    <div className="mt-1.5 flex items-end justify-between gap-1.5">
                      <span
                        className={`inline-block px-1.5 py-0.5 rounded-md font-mono text-[11px] font-semibold tabular-nums ${
                          up
                            ? 'bg-success/15 text-success'
                            : down
                              ? 'bg-destructive/15 text-destructive'
                              : 'bg-muted text-muted-foreground'
                        }`}
                      >
                        {fmtPct(t.change_percent, { signed: true })}
                      </span>
                      {hasSpark && (
                        <div className="shrink-0 opacity-90 group-hover:opacity-100 transition-opacity">
                          <Sparkline points={t.sparkline} dir={t.change_percent ?? 0} w={56} h={20} />
                        </div>
                      )}
                    </div>
                  </>
                )}
              </button>
            );
          })}
        </div>
      )}
    </Section>
  );
}

function SectorHeatmapSection({ sectors, error, onAskSector }) {
  const valid = (sectors || []).filter((s) => !s.error && s.change_percent != null);
  const advancing = valid.filter((s) => s.change_percent > 0).length;
  const declining = valid.filter((s) => s.change_percent < 0).length;
  const total = advancing + declining;
  const greenPct = total > 0 ? (advancing / total) * 100 : 50;

  return (
    <Section
      title="Sector Heatmap"
      icon={LayoutGrid}
      testId="radar-sectors"
      badge={
        total > 0 ? (
          <div className="flex items-center gap-2.5">
            <div className="hidden sm:flex w-16 h-1.5 rounded-full bg-muted overflow-hidden">
              <div className="h-full bg-success" style={{ width: `${greenPct}%` }} />
              <div className="h-full bg-destructive/85" style={{ width: `${100 - greenPct}%` }} />
            </div>
            <span className="text-[10.5px] font-mono tabular-nums">
              <span className="text-success font-semibold">{advancing}↑</span>
              <span className="mx-1 text-muted-foreground/50">/</span>
              <span className="text-destructive font-semibold">{declining}↓</span>
            </span>
          </div>
        ) : null
      }
    >
      {error ? (
        <SectionError error={error} />
      ) : !sectors || sectors.length === 0 ? (
        <Muted>Sector performance unavailable.</Muted>
      ) : (
        <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-6 gap-2">
          {sectors.map((s) => {
            const heat = s.error ? 'bg-surface/60 border-border/70 text-muted-foreground' : sectorHeatClass(s.change_percent);
            return (
              <button
                key={s.symbol}
                type="button"
                onClick={() => onAskSector?.(s)}
                disabled={Boolean(s.error)}
                data-testid={`sector-tile-${s.symbol}`}
                className={`group rounded-xl border px-3 py-2.5 text-left transition-all hover:brightness-110 disabled:hover:brightness-100 disabled:cursor-default ${heat}`}
              >
                <div className="flex items-center justify-between gap-1">
                  <span className="font-mono text-[12px] font-bold tracking-tight text-foreground">
                    {s.symbol}
                  </span>
                  {s.stale && <StaleMarker />}
                </div>
                <div className="text-[11px] text-muted-foreground truncate mt-0.5">
                  {s.name}
                </div>
                <div className="mt-2 flex items-baseline justify-between gap-1.5">
                  {s.error ? (
                    <span className="font-mono text-[11px] text-muted-foreground">Unavailable</span>
                  ) : (
                    <>
                      <span className="font-mono text-[13px] font-bold tabular-nums">
                        {fmtPct(s.change_percent, { signed: true })}
                      </span>
                      {s.price != null && (
                        <span className="font-mono text-[10px] tabular-nums text-muted-foreground/85">
                          {fmtCurrency(s.price)}
                        </span>
                      )}
                    </>
                  )}
                </div>
              </button>
            );
          })}
        </div>
      )}
    </Section>
  );
}

function NewsSection({ items, error, lastFetched, onFetchFresh, refreshing }) {
  return (
    <Section
      title="News on your holdings"
      icon={Newspaper}
      testId="radar-news"
      badge={
        <div className="flex items-center gap-2">
          {lastFetched && (
            <span
              className="text-[10.5px] font-mono tabular-nums text-muted-foreground"
              title={`Feeds last fetched ${new Date(lastFetched).toLocaleString()}`}
            >
              Synced {formatRelativeTime(lastFetched)}
            </span>
          )}
          {items.length > 0 && (
            <span className="text-[10.5px] font-mono tabular-nums text-primary font-semibold">
              {items.length} headline{items.length !== 1 ? 's' : ''}
            </span>
          )}
        </div>
      }
    >
      {error ? (
        <SectionError error={error} />
      ) : items.length === 0 ? (
        <div className="flex items-center justify-between gap-3 flex-wrap">
          <div>
            <Muted>No headlines on your holdings in the last 36h</Muted>
            {lastFetched && (
              <p className="text-[11px] font-mono text-muted-foreground/75 mt-1">
                Last RSS sync: {formatRelativeTime(lastFetched)}
              </p>
            )}
          </div>
          {onFetchFresh && (
            <Button
              variant="outline"
              size="sm"
              onClick={onFetchFresh}
              disabled={refreshing}
              className="h-7 text-xs bg-surface/60 border-border/80 hover:bg-accent"
            >
              <RefreshCw className={`h-3 w-3 ${refreshing ? 'animate-spin text-primary' : ''}`} />
              Fetch fresh feeds
            </Button>
          )}
        </div>
      ) : (
        <ul className="divide-y divide-border/55">
          {items.map((n) => (
            <li key={n.id} className="py-2.5 first:pt-0 last:pb-0 group">
              <div className="flex items-start justify-between gap-3">
                <a
                  href={n.link}
                  target="_blank"
                  rel="noreferrer"
                  className="text-[13px] font-medium text-foreground group-hover:text-primary transition-colors leading-snug inline-flex items-center gap-1"
                >
                  <span>{n.title}</span>
                  <ArrowUpRight className="h-3.5 w-3.5 opacity-0 group-hover:opacity-100 transition-opacity shrink-0 text-primary" />
                </a>
                <time
                  dateTime={n.published_at}
                  title={new Date(n.published_at).toLocaleString()}
                  className="text-[11px] font-mono tabular-nums text-muted-foreground shrink-0"
                >
                  {formatRelativeTime(n.published_at)}
                </time>
              </div>
              <div className="flex items-center gap-2 mt-1.5 flex-wrap text-[11px] text-muted-foreground">
                {(n.symbols || []).map((sym) => (
                  <span
                    key={sym}
                    className="font-mono font-semibold text-[10.5px] px-1.5 py-0.5 rounded bg-primary/10 text-primary ring-1 ring-inset ring-primary/20"
                  >
                    {sym}
                  </span>
                ))}
                <span>{n.source}</span>
                <span className="opacity-40">·</span>
                <span className="font-mono text-[10.5px]">Tier {n.tier}</span>
              </div>
            </li>
          ))}
        </ul>
      )}
    </Section>
  );
}

function ConvergenceSection({ clusters, recentSignals = [], error, onRunBriefing, briefingStarted }) {
  return (
    <Section
      title="Converging signals"
      icon={Zap}
      testId="radar-convergence"
      badge={
        clusters.length > 0 ? (
          <span className="text-[10.5px] font-mono tabular-nums text-primary">
            {clusters.length} active
          </span>
        ) : recentSignals.length > 0 ? (
          <span className="text-[10.5px] font-mono tabular-nums text-muted-foreground">
            {recentSignals.length} recent
          </span>
        ) : null
      }
    >
      {error ? (
        <SectionError error={error} />
      ) : clusters.length === 0 ? (
        <div className="space-y-3">
          <div className="flex items-center justify-between gap-3 flex-wrap">
            <div>
              <Muted>No converging signals</Muted>
              <p className="text-[11px] text-muted-foreground/80 mt-0.5">
                Clusters appear when 2+ briefing signals stack on the same subject within 14 days.
              </p>
            </div>
            {onRunBriefing && (
              <Button
                variant="outline"
                size="sm"
                onClick={onRunBriefing}
                disabled={briefingStarted}
                className="h-7 text-xs bg-surface/60 border-border/80 hover:bg-accent"
              >
                <Sparkles className="h-3 w-3 text-primary" />
                {briefingStarted ? 'Briefing running…' : 'Run Daily Briefing'}
              </Button>
            )}
          </div>
          {recentSignals.length > 0 && (
            <div className="pt-2.5 border-t border-border/60">
              <div className="text-[10px] font-semibold uppercase tracking-[0.08em] text-muted-foreground mb-2">
                Recent individual signals (14d)
              </div>
              <ul className="divide-y divide-border/45">
                {recentSignals.slice(0, 5).map((s) => (
                  <li key={s.id} className="py-1.5 flex items-center justify-between gap-2 text-xs">
                    <div className="min-w-0 flex items-center gap-2">
                      <span className="font-mono font-semibold text-foreground shrink-0">
                        {s.subject}
                      </span>
                      <span className="text-[10px] px-1.5 py-0.5 rounded bg-secondary/90 text-muted-foreground border border-border/60 shrink-0">
                        {s.signal_type}
                      </span>
                      {s.why_now && (
                        <span className="text-[11px] text-muted-foreground truncate">
                          {s.why_now}
                        </span>
                      )}
                    </div>
                    <div className="flex items-center gap-2 shrink-0 font-mono text-[11px] tabular-nums">
                      <span className="text-muted-foreground">{s.run_date}</span>
                      {s.score != null && (
                        <span className="font-bold text-primary min-w-[22px] text-right">
                          {s.score}
                        </span>
                      )}
                    </div>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      ) : (
        <ul className="space-y-2">
          {clusters.map((c) => {
            const pct = Math.max(0, Math.min(100, Number(c.convergence_score) || 0));
            return (
              <li
                key={c.subject}
                className="rounded-xl bg-surface/70 border border-border/75 px-3.5 py-2.5 flex items-center justify-between gap-3"
              >
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2">
                    <span className="font-mono font-bold text-[13px] text-foreground">
                      {c.subject}
                    </span>
                    <span className="text-[10.5px] font-mono text-muted-foreground">
                      {c.signal_count} signals
                    </span>
                  </div>
                  <div className="flex items-center gap-1.5 mt-1 flex-wrap">
                    {(c.signal_types || []).map((t) => (
                      <span
                        key={t}
                        className="text-[10px] px-1.5 py-0.5 rounded bg-secondary/90 text-muted-foreground border border-border/60"
                      >
                        {t}
                      </span>
                    ))}
                  </div>
                </div>
                <div className="flex flex-col items-end gap-1 shrink-0">
                  <span className="font-mono text-sm font-bold tabular-nums text-primary">
                    {c.convergence_score}
                  </span>
                  <div className="w-16 h-1.5 rounded-full bg-muted overflow-hidden">
                    <div
                      className="h-full rounded-full bg-gradient-to-r from-primary to-success"
                      style={{ width: `${pct}%` }}
                    />
                  </div>
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </Section>
  );
}

export default function MarketRadar() {
  const [snap, setSnap] = useState(null);
  const [loading, setLoading] = useState(true);
  const [fetchError, setFetchError] = useState(null);
  const [briefingStarted, setBriefingStarted] = useState(false);

  const refresh = useCallback(async (force = false) => {
    setLoading(true);
    try {
      const url = force
        ? `${API_BASE}/api/radar/snapshot?refresh=true`
        : `${API_BASE}/api/radar/snapshot`;
      const res = await fetch(url, { credentials: 'include' });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      setSnap(await res.json());
      setFetchError(null);
    } catch (e) {
      setFetchError(e.message);
    } finally {
      setLoading(false);
    }
  }, []);

  const triggerBriefing = useCallback(async () => {
    setBriefingStarted(true);
    try {
      await fetch(`${API_BASE}/api/briefing/run?force=true`, {
        method: 'POST',
        credentials: 'include',
      });
    } catch {
      setBriefingStarted(false);
    }
  }, []);

  useEffect(() => {
    refresh(false);
    const id = setInterval(() => refresh(false), POLL_MS);
    return () => clearInterval(id);
  }, [refresh]);

  const errors = snap?.errors || {};
  const openAgentDrawer = useLayoutStore((s) => s.openAgentDrawer);
  const sendMessage = useChatStore((s) => s.sendMessage);

  const handleAskTile = (tile, label) => {
    openAgentDrawer();
    sendMessage(
      `Explain what is driving ${label} (${tile.symbol}) today (${fmtPct(tile.change_percent, { signed: true })}) and how it affects my portfolio and watchlists.`,
    );
  };

  const handleAskSector = (sector) => {
    openAgentDrawer();
    sendMessage(
      `Analyze today's rotation in ${sector.name} (${sector.symbol}, ${fmtPct(sector.change_percent, { signed: true })}) and highlight my exposure across portfolio and watchlists.`,
    );
  };

  const showSectors = Boolean(errors.sectors || (snap?.sectors && snap.sectors.length > 0));

  return (
    <div className="flex flex-col min-h-full">
      <div className="flex-1 overflow-auto">
        <div className="max-w-[1600px] mx-auto px-5 py-5 space-y-4">
          <PageHeader
            title="Market Radar"
            subtitle={
              snap
                ? `Live macro telemetry · Updated ${new Date(snap.as_of).toLocaleTimeString()}`
                : 'Real-time market regime, macro pulse, sector rotation, converging signals, and holdings news'
            }
            actions={
              <>
                <Button
                  size="sm"
                  onClick={() => {
                    openAgentDrawer();
                    sendMessage(
                      'Interpret the current market regime, macro backdrop, sector rotation, and converging signals on Market Radar in the context of my portfolio and watchlists.',
                    );
                  }}
                  className="h-8"
                >
                  <Sparkles className="h-3.5 w-3.5" />
                  Interpret with AI
                </Button>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => refresh(true)}
                  disabled={loading}
                  className="h-8 bg-card border-border/85 hover:bg-accent"
                >
                  <RefreshCw
                    className={`h-3.5 w-3.5 ${loading ? 'animate-spin text-primary' : ''}`}
                    strokeWidth={1.75}
                  />
                  Refresh
                </Button>
              </>
            }
          />
          {fetchError && !snap && <SectionError error={fetchError} />}
          {!snap && !fetchError && (
            <div className="space-y-4">
              <div className="surface-card rounded-xl px-4 py-3 flex items-center gap-2.5 text-xs text-muted-foreground">
                <RefreshCw className="h-3.5 w-3.5 animate-spin text-primary shrink-0" />
                <span>Syncing live macro regime, sector heatmap, and holdings telemetry…</span>
              </div>
              <div className="grid gap-4 lg:grid-cols-2">
                <div className="lg:col-span-2 surface-card rounded-xl h-32 animate-pulse" />
                <div className="lg:col-span-2 surface-card rounded-xl h-36 animate-pulse" />
                <div className="surface-card rounded-xl h-56 animate-pulse" />
                <div className="surface-card rounded-xl h-56 animate-pulse" />
              </div>
            </div>
          )}
          {snap && (
            <div
              className={`grid gap-4 lg:grid-cols-2 transition-opacity ${
                loading ? 'opacity-65' : ''
              }`}
            >
              <div className="lg:col-span-2">
                <TilesSection
                  tiles={snap.tiles || []}
                  error={errors.tiles}
                  onAskTile={handleAskTile}
                />
              </div>
              {showSectors && (
                <div className="lg:col-span-2">
                  <SectorHeatmapSection
                    sectors={snap.sectors || []}
                    error={errors.sectors}
                    onAskSector={handleAskSector}
                  />
                </div>
              )}
              <RegimeSection regime={snap.regime} error={errors.regime} />
              <ConvergenceSection
                clusters={snap.convergence || []}
                recentSignals={snap.recent_signals || []}
                error={errors.convergence}
                onRunBriefing={triggerBriefing}
                briefingStarted={briefingStarted}
              />
              <div className="lg:col-span-2">
                <NewsSection
                  items={snap.holdings_news || []}
                  error={errors.holdings_news}
                  lastFetched={snap.news_last_fetched}
                  onFetchFresh={() => refresh(true)}
                  refreshing={loading}
                />
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
