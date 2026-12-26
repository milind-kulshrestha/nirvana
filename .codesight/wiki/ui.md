# UI

> **Navigation aid.** Component inventory and prop signatures extracted via AST. Read the source files before adding props or modifying component logic.

**94 components** (react)

## Components

- **AgentHub** — `frontend/src/App.jsx`
- **CandlestickChart** — props: symbol, ohlcv, defaultType — `frontend/src/components/CandlestickChart.jsx`
- **CommandPalette** — `frontend/src/components/CommandPalette.jsx`
- **ConfirmDialog** — props: open, onOpenChange, title, description, confirmLabel, onConfirm — `frontend/src/components/ConfirmDialog.jsx`
- **Earnings** — props: data, symbol — `frontend/src/components/Earnings.jsx`
- **EarningsThisWeekWidget** — props: events, tickers — `frontend/src/components/EarningsThisWeekWidget.jsx`
- **ErrorBoundary** — `frontend/src/components/ErrorBoundary.jsx`
- **Fundamentals** — props: data — `frontend/src/components/Fundamentals.jsx`
- **InsiderTrades** — props: data — `frontend/src/components/InsiderTrades.jsx`
- **OnboardingWizard** — props: missingKeys, onComplete — `frontend/src/components/OnboardingWizard.jsx`
- **PageHeader** — props: title, subtitle, actions — `frontend/src/components/PageHeader.jsx`
- **PerformanceTiles** — props: performance, compact — `frontend/src/components/PerformanceTiles.jsx`
- **PortfolioRow** — props: position, liveQuote, isExpanded, onToggle, isTradeable — `frontend/src/components/PortfolioRow.jsx`
- **ResearchPanel** — props: symbol — `frontend/src/components/ResearchPanel.jsx`
- **SendToAIButton** — props: componentId, label — `frontend/src/components/SendToAIButton.jsx`
- **StartupScreen** — props: onReady — `frontend/src/components/StartupScreen.jsx`
- **StockRow** — props: item, onRemove, onToggle, isExpanded — `frontend/src/components/StockRow.jsx`
- **BlockRenderer** — props: block, resolved — `frontend/src/components/blocks/BlockRenderer.jsx`
- **ChartBlock** — props: block, resolved — `frontend/src/components/blocks/ChartBlock.jsx`
- **ComputeBlock** — props: block — `frontend/src/components/blocks/ComputeBlock.jsx`
- **MarkdownBlock** — props: block — `frontend/src/components/blocks/MarkdownBlock.jsx`
- **MetricGridBlock** — props: block, resolved — `frontend/src/components/blocks/MetricGridBlock.jsx`
- **QuoteCardBlock** — props: block, resolved — `frontend/src/components/blocks/QuoteCardBlock.jsx`
- **RawCollapsible** — props: value, label — `frontend/src/components/blocks/RawCollapsible.jsx`
- **TableBlock** — props: block, resolved — `frontend/src/components/blocks/TableBlock.jsx`
- **AttachmentChip** — props: context — `frontend/src/components/canvas/AttachmentChip.jsx`
- **CanvasBlock** — props: block — `frontend/src/components/canvas/CanvasBlock.jsx`
- **CanvasStream** — `frontend/src/components/canvas/CanvasStream.jsx`
- **ThreadMemoryDrawer** — `frontend/src/components/canvas/ThreadMemoryDrawer.jsx`
- **WelcomeState** — `frontend/src/components/canvas/WelcomeState.jsx`
- **WorkingIndicator** — `frontend/src/components/canvas/WorkingIndicator.jsx`
- **MessageBlock** — props: block — `frontend/src/components/canvas/blocks/MessageBlock.jsx`
- **MutationResult** — props: toolCall — `frontend/src/components/canvas/blocks/MutationResult.jsx`
- **NoteBlock** — props: block — `frontend/src/components/canvas/blocks/NoteBlock.jsx`
- **VerifierDisclosureBlock** — props: block, disclosure, onVerify — `frontend/src/components/canvas/blocks/VerifierDisclosureBlock.jsx`
- **ProvenanceAnnotated** — `frontend/src/components/canvas/blocks/annotateUnverifiedFigures.jsx`
- **ChartArtifact** — props: data — `frontend/src/components/canvas/blocks/artifacts/ChartArtifact.jsx`
- **ExecArtifact** — props: artifact — `frontend/src/components/canvas/blocks/artifacts/ExecArtifact.jsx`
- **ExecArtifacts** — props: toolCall — `frontend/src/components/canvas/blocks/artifacts/ExecArtifacts.jsx`
- **HtmlArtifact** — props: artifact — `frontend/src/components/canvas/blocks/artifacts/HtmlArtifact.jsx`
- **QuoteCardArtifact** — props: data — `frontend/src/components/canvas/blocks/artifacts/QuoteCardArtifact.jsx`
- **TableArtifact** — props: data — `frontend/src/components/canvas/blocks/artifacts/TableArtifact.jsx`
- **ToolResultArtifact** — props: toolCall — `frontend/src/components/canvas/blocks/artifacts/ToolResultArtifact.jsx`
- **ChatMessageList** — `frontend/src/components/chat/ChatMessageList.jsx`
- **PendingActionsBar** — `frontend/src/components/chat/PendingActionsBar.jsx`
- **CompositionChips** — props: agent, onAgentChange, model, onModelChange, skills, instructions, onToolsChange, disabled — `frontend/src/components/composer/CompositionChips.jsx`
- **ConfigureToolsModal** — props: open, onOpenChange, skills, instructions, onApply — `frontend/src/components/composer/ConfigureToolsModal.jsx`
- **AgentDrawer** — `frontend/src/components/layout/AgentDrawer.jsx`
- **ComposeBar** — props: compact — `frontend/src/components/layout/ComposeBar.jsx`
- **GlobalTopNav** — `frontend/src/components/layout/GlobalTopNav.jsx`
- **LeftSidebar** — `frontend/src/components/layout/LeftSidebar.jsx`
- **PillarSubNav** — `frontend/src/components/layout/PillarSubNav.jsx`
- **TopBar** — props: mode, onModeChange — `frontend/src/components/layout/TopBar.jsx`
- **PinMenu** — props: isPinned, onPin, onUnpin — `frontend/src/components/layout/sidebar/SidebarFilesTree.jsx`
- **ThreadRow** — props: conversation, active, onSelect, collapsed, onHover, onLeave, preview, isHovered — `frontend/src/components/layout/sidebar/SidebarThreadRow.jsx`
- **UserPopover** — props: collapsed — `frontend/src/components/layout/sidebar/SidebarUserPopover.jsx`
- **ConversationLogList** — `frontend/src/components/log-inspector/ConversationLogList.jsx`
- **LogTimeline** — `frontend/src/components/log-inspector/LogTimeline.jsx`
- **UsageInsights** — `frontend/src/components/log-inspector/UsageInsights.jsx`
- **PositionInspector** — props: position, liveQuote, isTradeable, portfolioTotal, accountLabel, activeTab, onTabChange, ohlcv, ohlcvLoading, tabData — `frontend/src/components/portfolio/PositionInspector.jsx`
- **AboutPage** — `frontend/src/components/settings/AboutPage.jsx`
- **ApiKeysPage** — `frontend/src/components/settings/ApiKeysPage.jsx`
- **AppearancePage** — `frontend/src/components/settings/AppearancePage.jsx`
- **DefaultsPage** — `frontend/src/components/settings/DefaultsPage.jsx`
- **PermissionsPage** — `frontend/src/components/settings/PermissionsPage.jsx`
- **PrivacyPage** — `frontend/src/components/settings/PrivacyPage.jsx`
- **ContextChipPicker** — `frontend/src/components/topbar/ContextChipPicker.jsx`
- **ContextChips** — `frontend/src/components/topbar/ContextChips.jsx`
- **ScheduleEditor** — props: value, options, onChange, disabled — `frontend/src/components/views/ScheduleEditor.jsx`
- **MarketPulseStrip** — props: stocks, scopeLabel, onSelectStock — `frontend/src/components/watchlists/MarketPulseStrip.jsx`
- **Sparkline** — props: points, dir, w, h, showDot — `frontend/src/components/watchlists/Sparkline.jsx`
- **StockInspector** — props: stock, watchlistName, activeTab, onTabChange, ohlcv, ohlcvLoading, tabData, tabLoading, onRemoveStock — `frontend/src/components/watchlists/StockInspector.jsx`
- **TickerTapePane** — props: watchlists, activeWlId, activeWatchlistObj, visibleStocks, selectedStock, onSelectKey, searchQuery, quickSymbol, onQuickSymbolChange, quickAdding — `frontend/src/components/watchlists/TickerTapePane.jsx`
- **WatchlistBoardsView** — props: watchlists, stocksMap, loadingMap, onInspectStock, onOpenWatchlist, onAddStock, onRenameWatchlist, onDeleteWatchlist, onCreateWatchlist — `frontend/src/components/watchlists/WatchlistBoardsView.jsx`
- **WatchlistModals** — props: watchlists, // Create
  showCreateModal, onCloseCreate, createName, onCreateNameChange, createError, onCreateSubmit, // Rename
  showRenameModal, onCloseRename, renameName — `frontend/src/components/watchlists/WatchlistModals.jsx`
- **ConfirmDialog** — props: open, title, description, confirmLabel, destructive, onConfirm, onClose — `frontend/src/components/workspace/ConfirmDialog.jsx`
- **FileEditor** — `frontend/src/components/workspace/FileEditor.jsx`
- **SlugDialog** — props: open, title, description, initialSlug, submitLabel, onSubmit, onClose — `frontend/src/components/workspace/SlugDialog.jsx`
- **AgentHub** — `frontend/src/pages/AgentHub.jsx`
- **AlertsDashboard** — `frontend/src/pages/AlertsDashboard.jsx`
- **CalendarDashboard** — `frontend/src/pages/CalendarDashboard.jsx`
- **Login** — `frontend/src/pages/Login.jsx`
- **Logs** — `frontend/src/pages/Logs.jsx`
- **MarketRadar** — `frontend/src/pages/MarketRadar.jsx`
- **Portfolio** — `frontend/src/pages/Portfolio.jsx`
- **ResearchIndex** — `frontend/src/pages/ResearchIndex.jsx`
- **ResearchViewer** — `frontend/src/pages/ResearchViewer.jsx`
- **Settings** — `frontend/src/pages/Settings.jsx`
- **ViewPage** — `frontend/src/pages/ViewPage.jsx`
- **ViewsLayout** — `frontend/src/pages/ViewsLayout.jsx`
- **Watchlists** — `frontend/src/pages/Watchlists.jsx`
- **WorkflowConfig** — `frontend/src/pages/WorkflowConfig.jsx`
- **WorkflowsDashboard** — `frontend/src/pages/WorkflowsDashboard.jsx`
- **Workspace** — `frontend/src/pages/Workspace.jsx`

---
_Back to [overview.md](./overview.md)_