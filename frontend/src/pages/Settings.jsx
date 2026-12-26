import { NavLink, Outlet } from 'react-router-dom';
import { Key, Shield, Plug, Eye, Sliders, Palette, Info } from 'lucide-react';
import PageHeader from '../components/PageHeader';
import { selectedClasses } from '../lib/selectedState';

const SECTIONS = [
  { to: 'api-keys', label: 'API Keys', icon: Key },
  { to: 'permissions', label: 'Permissions', icon: Shield },
  { to: 'mcp-servers', label: 'MCP Servers', icon: Plug },
  { to: 'privacy', label: 'Privacy & Memory', icon: Eye },
  { to: 'defaults', label: 'Model Defaults', icon: Sliders },
  { to: 'appearance', label: 'Appearance', icon: Palette },
  { to: 'about', label: 'About', icon: Info },
];

export default function Settings() {
  return (
    <div className="min-h-full obsidian-grid-bg">
      <div className="max-w-5xl mx-auto px-5 py-6">
        <PageHeader
          title="Settings"
          subtitle="Configure providers, permissions, appearance, and workspace defaults"
        />

        <div className="grid grid-cols-1 md:grid-cols-[220px_1fr] gap-6">
          {/* Sub-nav */}
          <nav className="surface-card rounded-xl p-2 space-y-0.5 self-start md:sticky md:top-5">
            <div className="px-2.5 pt-1 pb-1.5 text-[10px] font-mono font-semibold uppercase tracking-[0.09em] text-muted-foreground/75">
              Configuration
            </div>
            {SECTIONS.map(({ to, label, icon: Icon }) => (
              <NavLink
                key={to}
                to={to}
                className={({ isActive }) => `
                  flex items-center gap-2.5 px-3 py-2 rounded-lg text-[13px] transition-all duration-fast
                  ${isActive
                    ? `${selectedClasses} font-semibold`
                    : 'text-muted-foreground hover:text-foreground hover:bg-accent/70'
                  }
                `}
              >
                <Icon className="h-3.5 w-3.5 shrink-0" strokeWidth={1.75} />
                {label}
              </NavLink>
            ))}
          </nav>

          {/* Active sub-page */}
          <main className="min-w-0">
            <Outlet />
          </main>
        </div>
      </div>
    </div>
  );
}
