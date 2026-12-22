import { create } from 'zustand';
import { API_BASE } from '../config';

const useInboxStore = create((set, get) => ({
  pulse: null,
  snoozedItems: [],
  evaluatingOutcomes: false,
  loading: false,
  error: null,

  fetchPulse: async () => {
    set({ loading: true });
    try {
      const res = await fetch(`${API_BASE}/api/inbox/pulse`, {
        credentials: 'include',
      });
      if (!res.ok) throw new Error(`Pulse fetch failed (${res.status})`);
      const data = await res.json();
      set({ pulse: data, loading: false, error: null });
      return data;
    } catch (err) {
      set({ loading: false, error: err?.message || 'Unable to load companion pulse' });
      return null;
    }
  },

  fetchSnoozed: async () => {
    try {
      const res = await fetch(`${API_BASE}/api/inbox?status=snoozed&limit=20`, {
        credentials: 'include',
      });
      if (!res.ok) return [];
      const data = await res.json();
      const items = data.items || [];
      set({ snoozedItems: items });
      return items;
    } catch {
      return [];
    }
  },

  markStatus: async (itemId, status) => {
    const prev = get().pulse;
    if (prev) {
      const nextItems = status === 'dismissed' || status === 'snoozed'
        ? (prev.inbox || []).filter((i) => i.id !== itemId)
        : (prev.inbox || []).map((i) => (i.id === itemId ? { ...i, status } : i));
      const wasUnread = (prev.inbox || []).some((i) => i.id === itemId && i.status === 'unread');
      const nextUnread = wasUnread && status !== 'unread'
        ? Math.max(0, (prev.unread_count || 0) - 1)
        : prev.unread_count || 0;
      set({ pulse: { ...prev, inbox: nextItems, unread_count: nextUnread } });
    }
    if (status === 'unread' || status === 'read') {
      set((s) => ({
        snoozedItems: s.snoozedItems.filter((i) => i.id !== itemId),
      }));
    }
    try {
      await fetch(`${API_BASE}/api/inbox/${itemId}`, {
        method: 'PATCH',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ status }),
      });
      if (status === 'unread' || status === 'read') {
        await get().fetchPulse();
      }
    } catch {
      // Refresh on next poll
    }
  },

  snoozeItem: async (itemId, hours = 4) => {
    const prev = get().pulse;
    if (prev) {
      const target = (prev.inbox || []).find((i) => i.id === itemId);
      const nextItems = (prev.inbox || []).filter((i) => i.id !== itemId);
      const nextUnread = target?.status === 'unread'
        ? Math.max(0, (prev.unread_count || 0) - 1)
        : prev.unread_count || 0;
      set({
        pulse: {
          ...prev,
          inbox: nextItems,
          unread_count: nextUnread,
          snoozed_count: (prev.snoozed_count || 0) + 1,
        },
      });
    }
    try {
      await fetch(`${API_BASE}/api/inbox/${itemId}`, {
        method: 'PATCH',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ status: 'snoozed', snooze_hours: hours }),
      });
    } catch {
      // Refresh on next poll
    }
  },

  markAllRead: async () => {
    const prev = get().pulse;
    if (prev) {
      set({
        pulse: {
          ...prev,
          unread_count: 0,
          inbox: (prev.inbox || []).map((i) => ({ ...i, status: 'read' })),
        },
      });
    }
    try {
      await fetch(`${API_BASE}/api/inbox/mark-all-read`, {
        method: 'POST',
        credentials: 'include',
      });
    } catch {
      // ignore
    }
  },

  evaluateOutcomes: async (lookbackDays = 7) => {
    set({ evaluatingOutcomes: true });
    try {
      const res = await fetch(
        `${API_BASE}/api/briefing/outcomes/evaluate?lookback_days=${lookbackDays}`,
        { method: 'POST', credentials: 'include' }
      );
      if (!res.ok) throw new Error(`Outcome evaluation failed (${res.status})`);
      const data = await res.json();
      const prev = get().pulse;
      if (prev && data.outcomes) {
        set({ pulse: { ...prev, outcomes: data.outcomes } });
      }
      if (data.stats?.evaluated > 0) {
        await get().fetchPulse();
      }
      set({ evaluatingOutcomes: false });
      return data;
    } catch (err) {
      set({ evaluatingOutcomes: false });
      return { error: err?.message || 'Unable to evaluate outcomes' };
    }
  },
}));

export default useInboxStore;
