# Dependency Graph

## Most Imported Files (change these carefully)

- `frontend/src/config.js` — imported by **16** files
- `frontend/src/stores/chatStore.js` — imported by **13** files
- `frontend/src/stores/aiContextStore.js` — imported by **5** files
- `frontend/src/stores/canvasStore.js` — imported by **4** files
- `frontend/src/stores/etfStore.js` — imported by **4** files
- `frontend/src/stores/authStore.js` — imported by **3** files
- `frontend/src/stores/layoutStore.js` — imported by **3** files
- `frontend/src/components/ui/badge.jsx` — imported by **2** files
- `frontend/src/hooks/useAISerializable.js` — imported by **2** files
- `frontend/src/components/SendToAIButton.jsx` — imported by **2** files
- `frontend/src/components/StockRow.jsx` — imported by **2** files
- `frontend/src/components/ui/button.jsx` — imported by **2** files
- `frontend/src/components/ErrorBoundary.jsx` — imported by **2** files
- `frontend/src/pages/LoginNew.jsx` — imported by **1** files
- `frontend/src/pages/AgentHub.jsx` — imported by **1** files
- `frontend/src/pages/WatchlistsNew.jsx` — imported by **1** files
- `frontend/src/pages/WatchlistDetail.jsx` — imported by **1** files
- `frontend/src/pages/Settings.jsx` — imported by **1** files
- `frontend/src/pages/Discover.jsx` — imported by **1** files
- `frontend/src/pages/ETFDashboard.jsx` — imported by **1** files

## Import Map (who imports what)

- `frontend/src/config.js` ← `frontend/src/App.jsx`, `frontend/src/components/CalendarWidget.jsx`, `frontend/src/components/OnboardingWizard.jsx`, `frontend/src/components/StockRow.jsx`, `frontend/src/components/layout/TopBar.jsx` +11 more
- `frontend/src/stores/chatStore.js` ← `frontend/src/components/CommandPalette.jsx`, `frontend/src/components/SendToAIButton.jsx`, `frontend/src/components/canvas/CanvasStream.jsx`, `frontend/src/components/canvas/WelcomeState.jsx`, `frontend/src/components/canvas/blocks/MessageBlock.jsx` +8 more
- `frontend/src/stores/aiContextStore.js` ← `frontend/src/components/SendToAIButton.jsx`, `frontend/src/components/layout/ComposeBar.jsx`, `frontend/src/components/topbar/ContextChipPicker.jsx`, `frontend/src/components/topbar/ContextChips.jsx`, `frontend/src/hooks/useAISerializable.js`
- `frontend/src/stores/canvasStore.js` ← `frontend/src/components/CommandPalette.jsx`, `frontend/src/components/canvas/CanvasBlock.jsx`, `frontend/src/components/canvas/CanvasStream.jsx`, `frontend/src/components/canvas/blocks/NoteBlock.jsx`
- `frontend/src/stores/etfStore.js` ← `frontend/src/pages/ETFDashboard.jsx`, `frontend/src/stores/etfStore.test.js`, `frontend/src/stores/etfStore.test.js`, `frontend/src/stores/etfStore.test.js`
- `frontend/src/stores/authStore.js` ← `frontend/src/App.jsx`, `frontend/src/components/layout/LeftSidebar.jsx`, `frontend/src/pages/LoginNew.jsx`
- `frontend/src/stores/layoutStore.js` ← `frontend/src/components/layout/LeftSidebar.jsx`, `frontend/src/components/layout/RightRail.jsx`, `frontend/src/components/layout/TopBar.jsx`
- `frontend/src/components/ui/badge.jsx` ← `frontend/src/components/AnalystCoverage.jsx`, `frontend/src/components/InsiderTrades.jsx`
- `frontend/src/hooks/useAISerializable.js` ← `frontend/src/components/CandlestickChart.jsx`, `frontend/src/components/StockRow.jsx`
- `frontend/src/components/SendToAIButton.jsx` ← `frontend/src/components/CandlestickChart.jsx`, `frontend/src/components/StockRow.jsx`
