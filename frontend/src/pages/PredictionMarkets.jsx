import { useCallback, useEffect, useState } from 'react';
import { Search, RefreshCw, TrendingUp, AlertCircle } from 'lucide-react';
import PageHeader from '../components/PageHeader';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { fmtCompact, fmtPct } from '../lib/format';
import { API_BASE } from '../config';

// Prediction-market prices are probabilities on a 0–1 scale; show them as a
// whole-percent "YES price" (0.65 → 65%).
const pctFromProb = (p) => (p == null ? '—' : `${Math.round(p * 100)}%`);
const spreadPct = (p) => (p == null ? '—' : `${(p * 100).toFixed(1)}%`);
const closesIn = (days) => (days == null ? '—' : `${Math.round(days)}d`);

const PLATFORM_CLASSES = {
  polymarket: 'bg-primary/10 text-primary',
  kalshi: 'bg-success/10 text-success',
};

function PlatformBadge({ platform }) {
  const cls = PLATFORM_CLASSES[platform] || 'bg-muted text-muted-foreground';
  return (
    <span className={`inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium capitalize ${cls}`}>
      {platform}
    </span>
  );
}

function MarketBrowser() {
  const [markets, setMarkets] = useState([]);
  const [query, setQuery] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(false);

  const fetchMarkets = useCallback(async (q) => {
    setLoading(true);
    setError(false);
    try {
      const params = new URLSearchParams({ status: 'active', limit: '50' });
      if (q) params.set('q', q);
      const res = await fetch(`${API_BASE}/api/prediction-markets/search?${params}`, {
        credentials: 'include',
      });
      if (!res.ok) {
        setError(true);
        setMarkets([]);
        return;
      }
      const data = await res.json();
      setMarkets(data.markets || []);
    } catch {
      setError(true);
      setMarkets([]);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchMarkets('');
  }, [fetchMarkets]);

  return (
    <section className="space-y-3">
      <div className="flex items-center justify-between">
        <h2 className="text-sm font-semibold text-foreground">Markets</h2>
        <div className="relative w-64">
          <Search className="absolute left-2.5 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" strokeWidth={1.75} />
          <Input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && fetchMarkets(query.trim())}
            placeholder="Search markets…"
            className="h-9 pl-8"
          />
        </div>
      </div>

      {error ? (
        <div className="flex items-center gap-2 rounded-lg border border-border bg-card px-4 py-8 text-sm text-muted-foreground">
          <AlertCircle className="h-4 w-4 text-destructive" strokeWidth={1.75} />
          Couldn’t load prediction markets. Try again in a moment.
        </div>
      ) : markets.length === 0 && !loading ? (
        <div className="rounded-lg border border-border bg-card px-4 py-8 text-center text-sm text-muted-foreground">
          No markets found.
        </div>
      ) : (
        <div className={`overflow-hidden rounded-lg border border-border ${loading ? 'opacity-60' : ''}`}>
          <table className="w-full text-sm">
            <thead className="bg-muted/40 text-xs uppercase tracking-wide text-muted-foreground">
              <tr>
                <th className="px-3 py-2 text-left font-medium">Platform</th>
                <th className="px-3 py-2 text-left font-medium">Question</th>
                <th className="px-3 py-2 text-right font-medium">YES</th>
                <th className="px-3 py-2 text-right font-medium">Spread</th>
                <th className="px-3 py-2 text-right font-medium">Volume 24h</th>
                <th className="px-3 py-2 text-right font-medium">Closes in</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {markets.map((m) => (
                <tr key={`${m.platform}:${m.market_id}`} className="hover:bg-muted/30">
                  <td className="px-3 py-2"><PlatformBadge platform={m.platform} /></td>
                  <td className="px-3 py-2 max-w-md">
                    {m.url ? (
                      <a href={m.url} target="_blank" rel="noopener noreferrer" className="text-foreground hover:text-primary hover:underline">
                        {m.question}
                      </a>
                    ) : (
                      <span className="text-foreground">{m.question}</span>
                    )}
                  </td>
                  <td className="px-3 py-2 text-right font-medium tabular-nums">{pctFromProb(m.yes_mid)}</td>
                  <td className="px-3 py-2 text-right tabular-nums text-muted-foreground">{spreadPct(m.yes_spread)}</td>
                  <td className="px-3 py-2 text-right tabular-nums text-muted-foreground">{fmtCompact(m.volume_24h)}</td>
                  <td className="px-3 py-2 text-right tabular-nums text-muted-foreground">{closesIn(m.days_until_close)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function ArbitrageTable() {
  const [opps, setOpps] = useState([]);
  const [loading, setLoading] = useState(false);
  const [scanning, setScanning] = useState(false);

  const fetchLatest = useCallback(async () => {
    setLoading(true);
    try {
      const res = await fetch(`${API_BASE}/api/prediction-markets/arbitrage`, { credentials: 'include' });
      const data = res.ok ? await res.json() : { opportunities: [] };
      setOpps(data.opportunities || []);
    } catch {
      setOpps([]);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchLatest();
  }, [fetchLatest]);

  const rescan = async () => {
    setScanning(true);
    try {
      const res = await fetch(`${API_BASE}/api/prediction-markets/arbitrage/scan`, {
        method: 'POST',
        credentials: 'include',
      });
      const data = res.ok ? await res.json() : { opportunities: [] };
      setOpps(data.opportunities || []);
    } catch {
      // leave the previous scan in place on failure
    } finally {
      setScanning(false);
    }
  };

  return (
    <section className="space-y-3">
      <div className="flex items-center justify-between">
        <h2 className="flex items-center gap-2 text-sm font-semibold text-foreground">
          <TrendingUp className="h-4 w-4 text-primary" strokeWidth={1.75} />
          Cross-platform arbitrage
        </h2>
        <Button variant="outline" size="sm" onClick={rescan} disabled={scanning}>
          <RefreshCw className={`h-4 w-4 ${scanning ? 'animate-spin' : ''}`} strokeWidth={1.75} />
          Rescan
        </Button>
      </div>

      {opps.length === 0 && !loading ? (
        <div className="rounded-lg border border-border bg-card px-4 py-8 text-center text-sm text-muted-foreground">
          No arbitrage opportunities in the latest scan.
        </div>
      ) : (
        <div className={`overflow-hidden rounded-lg border border-border ${scanning || loading ? 'opacity-60' : ''}`}>
          <table className="w-full text-sm">
            <thead className="bg-muted/40 text-xs uppercase tracking-wide text-muted-foreground">
              <tr>
                <th className="px-3 py-2 text-left font-medium">Buy → Sell</th>
                <th className="px-3 py-2 text-left font-medium">Question</th>
                <th className="px-3 py-2 text-right font-medium">Buy</th>
                <th className="px-3 py-2 text-right font-medium">Sell</th>
                <th className="px-3 py-2 text-right font-medium">Profit</th>
                <th className="px-3 py-2 text-right font-medium">Liquidity</th>
                <th className="px-3 py-2 text-right font-medium">Match</th>
                <th className="px-3 py-2 text-right font-medium">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {opps.map((o, i) => (
                <tr key={`${o.scan_id}:${i}`} className="hover:bg-muted/30">
                  <td className="px-3 py-2">
                    <span className="flex items-center gap-1.5">
                      <PlatformBadge platform={o.buy_platform} />
                      <span className="text-muted-foreground">→</span>
                      <PlatformBadge platform={o.sell_platform} />
                    </span>
                  </td>
                  <td className="px-3 py-2 max-w-xs truncate text-foreground">{o.buy_question}</td>
                  <td className="px-3 py-2 text-right tabular-nums">{pctFromProb(o.buy_price)}</td>
                  <td className="px-3 py-2 text-right tabular-nums">{pctFromProb(o.sell_price)}</td>
                  <td className="px-3 py-2 text-right font-medium tabular-nums text-success">{fmtPct(o.profit_pct)}</td>
                  <td className="px-3 py-2 text-right tabular-nums text-muted-foreground">{pctFromProb(o.liquidity_score)}</td>
                  <td className="px-3 py-2 text-right tabular-nums text-muted-foreground">{pctFromProb(o.match_similarity)}</td>
                  <td className="px-3 py-2 text-right">
                    {o.is_actionable ? (
                      <span className="inline-flex items-center rounded-full bg-success/10 px-2 py-0.5 text-xs font-medium text-success">
                        Actionable
                      </span>
                    ) : (
                      <span className="text-xs text-muted-foreground">—</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

export default function PredictionMarkets() {
  return (
    <div className="flex flex-col h-screen bg-background">
      <div className="flex-1 overflow-auto">
        <div className="max-w-7xl mx-auto px-6 py-6 space-y-8">
          <PageHeader title="Prediction Markets" />
          <MarketBrowser />
          <ArbitrageTable />
        </div>
      </div>
    </div>
  );
}
