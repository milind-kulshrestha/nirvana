import { useEffect, useMemo, useState } from 'react';
import { API_BASE } from '../config';

// Resolve a batch of live data bindings in one round trip.
// Returns { results, loading, error } where `results` is index-aligned with
// the input (per-slot error envelopes come back inside `results`, not as a
// hook-level error). `results` stays null until the first response so block
// components can show their loading state.
export default function useBindings(bindings) {
  const [state, setState] = useState({ results: null, loading: false, error: null });

  // Bindings arrive as fresh array/object literals each render — key the
  // effect on content, not identity.
  const key = useMemo(() => JSON.stringify(bindings ?? []), [bindings]);

  useEffect(() => {
    const parsed = JSON.parse(key);
    if (!parsed.length) {
      setState({ results: [], loading: false, error: null });
      return;
    }

    let cancelled = false;
    setState((s) => ({ ...s, loading: true, error: null }));
    (async () => {
      try {
        const res = await fetch(`${API_BASE}/api/bindings/resolve`, {
          method: 'POST',
          credentials: 'include',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ bindings: parsed }),
        });
        if (!res.ok) {
          const detail = await res.json().catch(() => ({}));
          throw new Error(detail.detail || `HTTP ${res.status}`);
        }
        const data = await res.json();
        if (!cancelled) {
          setState({ results: data.results ?? [], loading: false, error: null });
        }
      } catch (err) {
        if (!cancelled) {
          setState({ results: null, loading: false, error: err.message });
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [key]);

  return state;
}
