import { create } from 'zustand';

const useLayoutStore = create((set) => ({
  // Left sidebar
  sidebarCollapsed: false,
  toggleSidebar: () => set((s) => ({ sidebarCollapsed: !s.sidebarCollapsed })),
  collapseSidebar: () => set({ sidebarCollapsed: true }),
  expandSidebar: () => set({ sidebarCollapsed: false }),

  // Right rail
  rightRailOpen: false,
  rightRailTab: 'steps', // 'steps' | 'sources' | 'skills'
  toggleRightRail: () => set((s) => ({ rightRailOpen: !s.rightRailOpen })),
  openRightRail: (tab) => set({ rightRailOpen: true, ...(tab ? { rightRailTab: tab } : {}) }),
  closeRightRail: () => set({ rightRailOpen: false }),
  setRightRailTab: (tab) => set({ rightRailTab: tab }),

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
