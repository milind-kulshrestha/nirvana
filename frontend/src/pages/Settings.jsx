import { NavLink, Outlet } from 'react-router-dom';
import { Key, Shield, Eye, Sliders, Palette, Info } from 'lucide-react';

/**
 * Settings layout — sub-nav on the left, active sub-page in <Outlet />.
 *
 * Nested routes live in App.jsx under `/settings/*`. The root `/settings`
 * redirects to `/settings/api-keys` (see App.jsx index route).
 */
const SECTIONS = [
  { to: 'api-keys', label: 'API Keys', icon: Key },
  { to: 'permissions', label: 'Permissions', icon: Shield },
  { to: 'privacy', label: 'Privacy & Memory', icon: Eye },
  { to: 'defaults', label: 'Model Defaults', icon: Sliders },
  { to: 'appearance', label: 'Appearance', icon: Palette },
  { to: 'about', label: 'About', icon: Info },
];

export default function Settings() {
  return (
    <div className="min-h-screen bg-background">
      <div className="max-w-5xl mx-auto px-4 py-8">
        <h1 className="text-2xl font-semibold tracking-tight mb-6">Settings</h1>

        <div className="grid grid-cols-[200px_1fr] gap-8">
          {/* Sub-nav */}
          <nav className="space-y-0.5">
            {SECTIONS.map(({ to, label, icon: Icon }) => (
              <NavLink
                key={to}
                to={to}
                className={({ isActive }) => `
                  flex items-center gap-2 px-3 py-1.5 rounded-md text-sm transition-colors duration-fast
                  ${isActive
                    ? 'bg-primary/10 text-primary font-medium'
                    : 'text-muted-foreground hover:text-foreground hover:bg-muted'
                  }
                `}
              >
                <Icon className="h-4 w-4" strokeWidth={1.75} />
                {label}
              </NavLink>
            ))}
          </nav>

          {/* Active sub-page */}
          <main>
            <Outlet />
          </main>
        </div>
      </div>
    </div>
  );
}
