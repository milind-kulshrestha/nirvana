import { useEffect, useState, lazy, Suspense } from 'react';
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import useAuthStore from './stores/authStore';
import { API_BASE } from './config';

// Eager — needed before auth resolves or tiny enough to not matter
import LoginNew from './pages/LoginNew';
import StartupScreen from './components/StartupScreen';
import OnboardingWizard from './components/OnboardingWizard';
import Workspace from './pages/Workspace';

// Lazy — each becomes its own chunk, loaded only when the route is visited
const AgentHub = lazy(() => import('./pages/AgentHub'));
const WatchlistsNew = lazy(() => import('./pages/WatchlistsNew'));
const WatchlistDetail = lazy(() => import('./pages/WatchlistDetail'));
const Settings = lazy(() => import('./pages/Settings'));
const ApiKeysPage = lazy(() => import('./components/settings/ApiKeysPage'));
const PermissionsPage = lazy(() => import('./components/settings/PermissionsPage'));
const PrivacyPage = lazy(() => import('./components/settings/PrivacyPage'));
const DefaultsPage = lazy(() => import('./components/settings/DefaultsPage'));
const AppearancePage = lazy(() => import('./components/settings/AppearancePage'));
const AboutPage = lazy(() => import('./components/settings/AboutPage'));
const Discover = lazy(() => import('./pages/Discover'));
const ETFDashboard = lazy(() => import('./pages/ETFDashboard'));
const CalendarDashboard = lazy(() => import('./pages/CalendarDashboard'));
const AlertsDashboard = lazy(() => import('./pages/AlertsDashboard'));
const MarketRadar = lazy(() => import('./pages/MarketRadar'));
const PredictionMarkets = lazy(() => import('./pages/PredictionMarkets'));
const WorkflowsDashboard = lazy(() => import('./pages/WorkflowsDashboard'));
const WorkflowConfig = lazy(() => import('./pages/WorkflowConfig'));
const Portfolio = lazy(() => import('./pages/Portfolio'));
const FileEditor = lazy(() => import('./components/workspace/FileEditor'));
const ViewPage = lazy(() => import('./pages/ViewPage'));
const ViewsLayout = lazy(() => import('./pages/ViewsLayout'));
const ViewsIndex = lazy(() => import('./pages/ViewsLayout').then(m => ({ default: m.ViewsIndex })));
const ResearchIndex = lazy(() => import('./pages/ResearchIndex'));
const ResearchViewer = lazy(() => import('./pages/ResearchViewer'));
const Logs = lazy(() => import('./pages/Logs'));

function ProtectedRoute({ children }) {
  const { user, loading } = useAuthStore();

  if (loading) {
    return (
      <div className="min-h-screen bg-background flex items-center justify-center">
        <div className="text-muted-foreground">Loading...</div>
      </div>
    );
  }

  return user ? children : <Navigate to="/login" replace />;
}

function AuthenticatedApp() {
  const { user } = useAuthStore();
  const [showOnboarding, setShowOnboarding] = useState(false);
  const [missingKeys, setMissingKeys] = useState([]);
  const [onboardingChecked, setOnboardingChecked] = useState(false);

  useEffect(() => {
    if (!user || onboardingChecked) return;

    const checkOnboarding = async () => {
      try {
        const response = await fetch(`${API_BASE}/api/settings/status`, {
          credentials: 'include',
        });
        if (response.ok) {
          const data = await response.json();
          if (data.missing_keys && data.missing_keys.length > 0) {
            setMissingKeys(data.missing_keys);
            setShowOnboarding(true);
          }
        }
      } catch (error) {
        console.error('Error checking settings status:', error);
      } finally {
        setOnboardingChecked(true);
      }
    };

    checkOnboarding();
  }, [user, onboardingChecked]);

  return (
    <>
      {showOnboarding && (
        <OnboardingWizard
          missingKeys={missingKeys}
          onComplete={() => setShowOnboarding(false)}
        />
      )}
      <Workspace />
    </>
  );
}

function App() {
  const [backendReady, setBackendReady] = useState(false);
  const { checkAuth } = useAuthStore();

  useEffect(() => {
    if (backendReady) {
      checkAuth();
    }
  }, [backendReady, checkAuth]);

  if (!backendReady) {
    return <StartupScreen onReady={() => setBackendReady(true)} />;
  }

  return (
    <BrowserRouter>
      <Routes>
        <Route path="/login" element={<LoginNew />} />
        <Route
          element={
            <ProtectedRoute>
              <AuthenticatedApp />
            </ProtectedRoute>
          }
        >
          <Route index element={<AgentHub />} />
          <Route path="watchlists" element={<WatchlistsNew />} />
          <Route path="watchlists/:id" element={<WatchlistDetail />} />
          <Route path="discover" element={<Discover />} />
          <Route path="etf" element={<ETFDashboard />} />
          <Route path="calendar" element={<CalendarDashboard />} />
          <Route path="radar" element={<MarketRadar />} />
          <Route path="alerts" element={<AlertsDashboard />} />
          <Route path="predictions" element={<PredictionMarkets />} />
          <Route path="workflows" element={<WorkflowsDashboard />} />
          <Route path="workflows/:slug" element={<WorkflowConfig />} />
          <Route path="portfolio" element={<Portfolio />} />
          <Route path="settings" element={<Settings />}>
            <Route index element={<Navigate to="api-keys" replace />} />
            <Route path="api-keys" element={<ApiKeysPage />} />
            <Route path="permissions" element={<PermissionsPage />} />
            <Route path="privacy" element={<PrivacyPage />} />
            <Route path="defaults" element={<DefaultsPage />} />
            <Route path="appearance" element={<AppearancePage />} />
            <Route path="about" element={<AboutPage />} />
          </Route>
          <Route path="files/:kind/:slug" element={<FileEditor />} />
          <Route path="views" element={<ViewsLayout />}>
            <Route index element={<ViewsIndex />} />
            <Route path=":slug" element={<ViewPage />} />
          </Route>
          <Route path="research" element={<ResearchIndex />} />
          <Route path="research/:slug" element={<ResearchViewer />} />
          <Route path="logs" element={<Logs />} />
        </Route>
      </Routes>
    </BrowserRouter>
  );
}

export default App;
