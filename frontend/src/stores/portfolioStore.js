import { create } from 'zustand';
import { API_BASE } from '../config';

const usePortfolioStore = create((set, get) => ({
  positions: [],
  accounts: [],
  liveQuotes: {},
  quotesLoading: false,
  lastImport: null,
  activeAccount: 'all',
  status: 'idle', // 'idle' | 'loading' | 'importing' | 'error'

  setActiveAccount: (account) => set({ activeAccount: account }),

  fetchPositions: async () => {
    set({ status: 'loading' });
    try {
      const res = await fetch(`${API_BASE}/api/portfolio/positions`, {
        credentials: 'include',
      });
      if (!res.ok) throw new Error('Failed to fetch positions');
      const data = await res.json();
      const lastImport = data.positions.length > 0
        ? data.positions[0].imported_at
        : null;
      set({
        positions: data.positions,
        accounts: data.accounts,
        lastImport,
        status: 'idle',
      });
      // Fetch live quotes after positions load
      get().fetchLiveQuotes(data.positions);
    } catch (err) {
      console.error('Portfolio fetch error:', err);
      set({ status: 'error' });
    }
  },

  fetchLiveQuotes: async (positions) => {
    const tradeable = (positions || get().positions).filter((p) => {
      const type = (p.position_type || '').toLowerCase();
      const sym = (p.symbol || '');
      if (type.includes('cash') || type.includes('money market')) return false;
      if (sym.includes('**') || sym.includes('--') || !sym) return false;
      return true;
    });

    // Deduplicate symbols
    const symbols = [...new Set(tradeable.map((p) => p.symbol))];
    if (symbols.length === 0) return;

    set({ quotesLoading: true });
    const quotes = {};

    // Fetch in parallel
    await Promise.all(
      symbols.map(async (symbol) => {
        try {
          const res = await fetch(
            `${API_BASE}/api/securities/${symbol}?include=quote`,
            { credentials: 'include' },
          );
          if (res.ok) {
            const data = await res.json();
            if (data.quote) {
              quotes[symbol] = {
                price: data.quote.price,
                change: data.quote.change,
                changePercent: data.quote.change_percent,
                previousClose: data.quote.price - data.quote.change,
              };
            }
          }
        } catch (err) {
          console.error(`Quote fetch failed for ${symbol}:`, err);
        }
      }),
    );

    set({ liveQuotes: quotes, quotesLoading: false });
  },

  importCSV: async (file) => {
    set({ status: 'importing' });
    try {
      const formData = new FormData();
      formData.append('file', file);
      const res = await fetch(`${API_BASE}/api/portfolio/import`, {
        method: 'POST',
        credentials: 'include',
        body: formData,
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || 'Import failed');
      }
      const result = await res.json();
      set({ lastImport: result.imported_at, status: 'idle' });
      // Reload positions
      await get().fetchPositions();
      return result;
    } catch (err) {
      console.error('Portfolio import error:', err);
      set({ status: 'error' });
      throw err;
    }
  },

  updateAccountType: async (accountNumber, accountType) => {
    try {
      const res = await fetch(
        `${API_BASE}/api/portfolio/accounts/${encodeURIComponent(accountNumber)}`,
        {
          method: 'PATCH',
          credentials: 'include',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ account_type: accountType }),
        },
      );
      if (!res.ok) throw new Error('Failed to update account type');
      // Reload so positions + accounts reflect the new type
      await get().fetchPositions();
    } catch (err) {
      console.error('Account type update error:', err);
      throw err;
    }
  },

  deleteAll: async () => {
    try {
      const res = await fetch(`${API_BASE}/api/portfolio/positions`, {
        method: 'DELETE',
        credentials: 'include',
      });
      if (res.ok) {
        set({ positions: [], accounts: [], liveQuotes: {}, lastImport: null });
      }
    } catch (err) {
      console.error('Portfolio delete error:', err);
    }
  },
}));

export default usePortfolioStore;
