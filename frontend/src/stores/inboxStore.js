import { create } from 'zustand';
import { API_BASE } from '../config';

const useInboxStore = create((set, get) => ({
  pulse: null,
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

  markStatus: async (itemId, status) => {
    const prev = get().pulse;
    if (prev) {
      const nextItems = status === 'dismissed'
        ? (prev.inbox || []).filter((i) => i.id !== itemId)
        : (prev.inbox || []).map((i) => (i.id === itemId ? { ...i, status } : i));
      const wasUnread = (prev.inbox || []).some((i) => i.id === itemId && i.status === 'unread');
      const nextUnread = wasUnread && status !== 'unread'
        ? Math.max(0, (prev.unread_count || 0) - 1)
        : prev.unread_count || 0;
      set({ pulse: { ...prev, inbox: nextItems, unread_count: nextUnread } });
    }
    try {
      await fetch(`${API_BASE}/api/inbox/${itemId}`, {
        method: 'PATCH',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ status }),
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
}));

export default useInboxStore;
