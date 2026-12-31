import { create } from 'zustand';

const useLayoutStore = create((set) => ({
  // Left sidebar
  sidebarCollapsed: false,
  toggleSidebar: () => set((s) => ({ sidebarCollapsed: !s.sidebarCollapsed })),
  collapseSidebar: () => set({ sidebarCollapsed: true }),
  expandSidebar: () => set({ sidebarCollapsed: false }),

  // Persistent Agent drawer (Cmd+J) accessible from any non-Desk page
  agentDrawerOpen: false,
  toggleAgentDrawer: () => set((s) => ({ agentDrawerOpen: !s.agentDrawerOpen })),
  openAgentDrawer: () => set({ agentDrawerOpen: true }),
  closeAgentDrawer: () => set({ agentDrawerOpen: false }),

  // Active Desk sub-view: 'desk' (Companion Desk overview) | 'thread' (active conversation stream)
  deskView: 'desk',
  setDeskView: (view) => set({ deskView: view }),
  showDesk: () => set({ deskView: 'desk' }),
  showThread: () => set({ deskView: 'thread' }),

  // Seamless drawer → Desk handoff return breadcrumb
  handoffReturnPath: null,
  handoffReturnLabel: null,
  setHandoffReturn: (path, label) =>
    set({ handoffReturnPath: path, handoffReturnLabel: label }),
  clearHandoffReturn: () =>
    set({ handoffReturnPath: null, handoffReturnLabel: null }),

  // Command palette (Cmd+K)
  commandPaletteOpen: false,
  openCommandPalette: () => set({ commandPaletteOpen: true }),
  closeCommandPalette: () => set({ commandPaletteOpen: false }),

  // Thread-memory drawer (chat-header button)
  memoryDrawerOpen: false,
  openMemoryDrawer: () => set({ memoryDrawerOpen: true }),
  closeMemoryDrawer: () => set({ memoryDrawerOpen: false }),
}));

export default useLayoutStore;
