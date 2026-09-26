import { useCallback, useEffect, useState } from 'react';
import { RefreshCw } from 'lucide-react';
import PageHeader from '../components/PageHeader';
import { Button } from '@/components/ui/button';
import { API_BASE } from '../config';
import { fmtCurrency, fmtNumber, fmtPct } from '../lib/format';
import { formatRelativeTime } from '../components/layout/sidebarUtils';

const POLL_MS = 60 * 60 * 1000; // hourly, plus mount + manual refresh

const TILE_LABELS = {
  '^GSPC': 'S&P 500',
  '^IXIC': 'Nasdaq',
  '^VIX': 'VIX',
  '^TNX': '10Y yield',
  'CL=F': 'Crude oil',
  'GC=F': 'Gold',
  'BTC-USD': 'Bitcoin',
};

// ^TNX is already yield percent (same value market_internals uses); other ^
// symbols are index points; the rest are dollar prices.
function fmtTilePrice(symbol, price) {
  if (symbol === '^TNX') return fmtPct(price);
  if (symbol.startsWith('^')) return fmtNumber(price);
  return fmtCurrency(price);
}

const changeClass = (n) =>
  n > 0 ? 'text-success' : n < 0 ? 'text-destructive' : 'text-muted-foreground';

function Section({ title, testId, children, className = '' }) {
  return (
    <section data-testid={testId} className={`rounded-lg border border-border bg-card p-4 ${className}`}>
      <h2 className="text-sm font-semibold text-foreground mb-3">{title}</h2>
      {children}
    </section>
  );
}

const Muted = ({ children }) => <p className="text-sm text-muted-foreground">{children}</p>;

function SectionError({ error }) {
  return <p className="text-sm text-destructive">Couldn&apos;t load: {error}</p>;
}

function StaleMarker() {
  return (
    <span className="ml-1.5 rounded px-1.5 py-0.5 text-[10px] font-medium uppercase bg-warning/10 text-warning">
      stale
    </span>
  );
}

// Semicircle gauge. Colors are Tailwind token classes, so the browser resolves
// them from the theme's CSS vars at render time (light/dark both work).
function Gauge({ score }) {
  const pct = score == null ? 0 : Math.max(0, Math.min(100, score));
  const arc = 'M 10 60 A 50 50 0 0 1 110 60';
  return (
    <svg viewBox="0 0 120 68" className="w-40 h-auto" role="img" aria-label={`Regime score ${score ?? 'unavailable'}`}>
      <path d={arc} fill="none" strokeWidth="10" strokeLinecap="round" className="stroke-muted" />
      <path
        d={arc}
        fill="none"
        strokeWidth="10"
        strokeLinecap="round"
        pathLength="100"
        strokeDasharray={`${pct} 100`}
        className="stroke-primary"
      />
      <text x="60" y="58" textAnchor="middle" className="fill-foreground text-[22px] font-semibold tabular-nums">
        {score ?? '—'}
      </text>
    </svg>
  );
}

function RegimeSection({ regime, error }) {
  return (
    <Section title="Regime" testId="radar-regime">
      {error ? (
        <SectionError error={error} />
      ) : !regime ? (
        <Muted>No regime data yet.</Muted>
      ) : (
        <div className="flex flex-wrap items-center gap-6">
          <div className="flex flex-col items-center">
            <Gauge score={regime.score} />
            <span className="text-sm font-medium text-foreground capitalize">{regime.regime}</span>
          </div>
          <ul className="flex-1 min-w-[14rem] divide-y divide-border">
            {regime.components.map((c) => (
              <li key={c.key} data-testid="regime-component" className="flex items-center justify-between py-1.5 text-sm">
                <span className="text-foreground">
                  {c.label}
                  {c.stale && <StaleMarker />}
                </span>
                <span className={`tabular-nums ${changeClass(c.contribution)}`}>
                  {c.contribution == null ? '—' : `${c.contribution > 0 ? '+' : ''}${c.contribution}`}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </Section>
  );
}

function TilesSection({ tiles, error }) {
  return (
    <Section title="Markets" testId="radar-tiles">
      {error ? (
        <SectionError error={error} />
      ) : (
        <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-7 gap-3">
          {tiles.map((t) => (
            <div key={t.symbol} className="rounded-md bg-muted/40 p-3">
              <div className="text-xs text-muted-foreground">
                {TILE_LABELS[t.symbol] || t.symbol}
                {t.stale && <StaleMarker />}
              </div>
              {t.error ? (
                <div className="text-sm text-muted-foreground mt-1" title={t.error}>Unavailable</div>
              ) : (
                <>
                  <div className="text-base font-semibold text-foreground tabular-nums mt-1">
                    {fmtTilePrice(t.symbol, t.price)}
                  </div>
                  <div className={`text-xs tabular-nums ${changeClass(t.change_percent)}`}>
                    {fmtPct(t.change_percent, { signed: true })}
                  </div>
                </>
              )}
            </div>
          ))}
        </div>
      )}
    </Section>
  );
}

function NewsSection({ items, error }) {
  return (
    <Section title="News on your holdings" testId="radar-news">
      {error ? (
        <SectionError error={error} />
      ) : items.length === 0 ? (
        <Muted>No headlines on your holdings in the last 36h</Muted>
      ) : (
        <ul className="divide-y divide-border">
          {items.map((n) => (
            <li key={n.id} className="py-2">
              <a href={n.link} target="_blank" rel="noreferrer" className="text-sm text-foreground hover:text-primary">
                {n.title}
              </a>
              <div className="text-xs text-muted-foreground mt-0.5">
                {n.symbols.join(', ')} · {n.source} · Tier {n.tier} ·{' '}
                <time dateTime={n.published_at} title={new Date(n.published_at).toLocaleString()}>
                  {formatRelativeTime(n.published_at)}
                </time>
              </div>
            </li>
          ))}
        </ul>
      )}
    </Section>
  );
}

function ConvergenceSection({ clusters, error }) {
  return (
    <Section title="Converging signals" testId="radar-convergence">
      {error ? (
        <SectionError error={error} />
      ) : clusters.length === 0 ? (
        <Muted>No converging signals</Muted>
      ) : (
        <ul className="divide-y divide-border">
          {clusters.map((c) => (
            <li key={c.subject} className="flex items-center justify-between py-2 text-sm">
              <div className="min-w-0">
                <div className="font-medium text-foreground">{c.subject}</div>
                <div className="text-xs text-muted-foreground truncate">
                  {c.signal_count} signals · {(c.signal_types || []).join(', ')}
                </div>
              </div>
              <span className="tabular-nums text-foreground">{c.convergence_score}</span>
            </li>
          ))}
        </ul>
      )}
    </Section>
  );
}

export default function MarketRadar() {
  const [snap, setSnap] = useState(null);
  const [loading, setLoading] = useState(true);
  const [fetchError, setFetchError] = useState(null);

  const refresh = useCallback(async () => {
    setLoading(true);
    try {
      const res = await fetch(`${API_BASE}/api/radar/snapshot`, { credentials: 'include' });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      setSnap(await res.json());
      setFetchError(null);
    } catch (e) {
      setFetchError(e.message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    refresh();
    const id = setInterval(refresh, POLL_MS);
    return () => clearInterval(id);
  }, [refresh]);

  const errors = snap?.errors || {};

  return (
    <div className="flex flex-col h-screen bg-background">
      <div className="flex-1 overflow-auto">
        <div className="max-w-7xl mx-auto px-6 py-6">
          <PageHeader
            title="Market Radar"
            subtitle={snap ? `Updated ${new Date(snap.as_of).toLocaleTimeString()}` : undefined}
            actions={
              <Button variant="outline" size="sm" onClick={refresh} disabled={loading}>
                <RefreshCw className={`h-4 w-4 ${loading ? 'animate-spin' : ''}`} strokeWidth={1.75} />
                Refresh
              </Button>
            }
          />
          {fetchError && !snap && <SectionError error={fetchError} />}
          {!snap && !fetchError && <Muted>Loading…</Muted>}
          {snap && (
            // Keep the previous view mounted and dimmed while refetching.
            <div className={`grid gap-4 lg:grid-cols-2 transition-opacity ${loading ? 'opacity-60' : ''}`}>
              <RegimeSection regime={snap.regime} error={errors.regime} />
              <ConvergenceSection clusters={snap.convergence || []} error={errors.convergence} />
              <div className="lg:col-span-2">
                <TilesSection tiles={snap.tiles || []} error={errors.tiles} />
              </div>
              <div className="lg:col-span-2">
                <NewsSection items={snap.holdings_news || []} error={errors.holdings_news} />
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
