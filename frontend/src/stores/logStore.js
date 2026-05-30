import { create } from 'zustand';
import { API_BASE } from '../config';

const useLogStore = create((set, get) => ({
  conversations: [],
  conversationsLoading: false,

  selectedConversationId: null,
  events: [],
  eventsLoading: false,
  conversationTitle: null,

  detailedView: true,

  toggleDetailedView: () => set((s) => ({ detailedView: !s.detailedView })),

  fetchConversations: async () => {
    set({ conversationsLoading: true });
    try {
      const res = await fetch(`${API_BASE}/api/logs`, { credentials: 'include' });
      if (!res.ok) throw new Error('Failed to fetch logs');
      const data = await res.json();
      set({ conversations: data, conversationsLoading: false });
    } catch (err) {
      console.error('Log fetch error:', err);
      set({ conversationsLoading: false });
    }
  },

  fetchLog: async (conversationId) => {
    set({ selectedConversationId: conversationId, eventsLoading: true, events: [] });
    try {
      const res = await fetch(`${API_BASE}/api/logs/${conversationId}`, {
        credentials: 'include',
      });
      if (!res.ok) throw new Error('Failed to fetch log');
      const data = await res.json();
      set({
        events: data.events || [],
        conversationTitle: data.title,
        eventsLoading: false,
      });
    } catch (err) {
      console.error('Log detail fetch error:', err);
      set({ eventsLoading: false });
    }
  },

  clearSelection: () =>
    set({ selectedConversationId: null, events: [], conversationTitle: null }),
}));

export default useLogStore;
