# Dependency Graph

## Most Imported Files (change these carefully)

- `frontend/src/stores/chatStore.js` — imported by **31** files
- `frontend/src/config.js` — imported by **21** files
- `frontend/src/stores/pinsStore.js` — imported by **9** files
- `frontend/src/stores/filesStore.js` — imported by **6** files
- `frontend/src/stores/layoutStore.js` — imported by **5** files
- `frontend/src/stores/aiContextStore.js` — imported by **5** files
- `frontend/src/stores/canvasStore.js` — imported by **4** files
- `frontend/src/stores/etfStore.js` — imported by **4** files
- `frontend/src/stores/authStore.js` — imported by **3** files
- `frontend/src/stores/themeStore.js` — imported by **3** files
- `frontend/src/components/ui/button.jsx` — imported by **3** files
- `frontend/src/components/ErrorBoundary.jsx` — imported by **3** files
- `frontend/src/components/canvas/blocks/artifacts/ToolResultArtifact.jsx` — imported by **3** files
- `frontend/src/stores/logStore.js` — imported by **3** files
- `frontend/src/hooks/useAISerializable.js` — imported by **2** files
- `frontend/src/components/SendToAIButton.jsx` — imported by **2** files
- `frontend/src/components/StockRow.jsx` — imported by **2** files
- `frontend/src/components/CandlestickChart.jsx` — imported by **2** files
- `frontend/src/components/InsiderTrades.jsx` — imported by **2** files
- `frontend/src/components/Fundamentals.jsx` — imported by **2** files

## Import Map (who imports what)

- `frontend/src/stores/chatStore.js` ← `frontend/src/components/CommandPalette.jsx`, `frontend/src/components/SendToAIButton.jsx`, `frontend/src/components/canvas/CanvasStream.jsx`, `frontend/src/components/canvas/ThreadMemoryDrawer.jsx`, `frontend/src/components/canvas/WelcomeState.jsx` +26 more
- `frontend/src/config.js` ← `frontend/src/App.jsx`, `frontend/src/components/OnboardingWizard.jsx`, `frontend/src/components/StockRow.jsx`, `frontend/src/components/canvas/ThreadMemoryDrawer.jsx`, `frontend/src/components/composer/CompositionChips.jsx` +16 more
- `frontend/src/stores/pinsStore.js` ← `frontend/src/components/layout/LeftSidebar.jsx`, `frontend/src/stores/pinsStore.test.js`, `frontend/src/stores/pinsStore.test.js`, `frontend/src/stores/pinsStore.test.js`, `frontend/src/stores/pinsStore.test.js` +4 more
- `frontend/src/stores/filesStore.js` ← `frontend/src/components/composer/CompositionChips.jsx`, `frontend/src/components/composer/ConfigureToolsModal.jsx`, `frontend/src/components/layout/LeftSidebar.jsx`, `frontend/src/components/settings/AboutPage.jsx`, `frontend/src/hooks/useFileEditor.js` +1 more
- `frontend/src/stores/layoutStore.js` ← `frontend/src/components/CommandPalette.jsx`, `frontend/src/components/canvas/ThreadMemoryDrawer.jsx`, `frontend/src/components/layout/LeftSidebar.jsx`, `frontend/src/components/layout/RightRail.jsx`, `frontend/src/components/layout/TopBar.jsx`
- `frontend/src/stores/aiContextStore.js` ← `frontend/src/components/SendToAIButton.jsx`, `frontend/src/components/layout/ComposeBar.jsx`, `frontend/src/components/topbar/ContextChipPicker.jsx`, `frontend/src/components/topbar/ContextChips.jsx`, `frontend/src/hooks/useAISerializable.js`
- `frontend/src/stores/canvasStore.js` ← `frontend/src/components/CommandPalette.jsx`, `frontend/src/components/canvas/CanvasBlock.jsx`, `frontend/src/components/canvas/CanvasStream.jsx`, `frontend/src/components/canvas/blocks/NoteBlock.jsx`
- `frontend/src/stores/etfStore.js` ← `frontend/src/pages/ETFDashboard.jsx`, `frontend/src/stores/etfStore.test.js`, `frontend/src/stores/etfStore.test.js`, `frontend/src/stores/etfStore.test.js`
- `frontend/src/stores/authStore.js` ← `frontend/src/App.jsx`, `frontend/src/components/layout/LeftSidebar.jsx`, `frontend/src/pages/LoginNew.jsx`
- `frontend/src/stores/themeStore.js` ← `frontend/src/components/CandlestickChart.jsx`, `frontend/src/components/settings/AppearancePage.jsx`, `frontend/src/main.jsx`
