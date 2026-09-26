import { NavLink } from 'react-router-dom';
import {
  Bot,
  BarChart3,
  Briefcase,
  PieChart,
  CalendarDays,
  Compass,
  ScrollText,
  LayoutDashboard,
  BookOpen,
  Bell,
  TrendingUp,
  CalendarClock,
  Radar,
} from 'lucide-react';
import { selectedClasses } from '../../lib/selectedState';

const NAV_ITEMS = [
  { label: 'Agent', path: '/', icon: Bot, exact: true },
  { label: 'Watchlists', path: '/watchlists', icon: BarChart3 },
  { label: 'Portfolio', path: '/portfolio', icon: Briefcase },
  { label: 'ETF', path: '/etf', icon: PieChart },
  { label: 'Calendar', path: '/calendar', icon: CalendarDays },
  { label: 'Radar', path: '/radar', icon: Radar },
  { label: 'Alerts', path: '/alerts', icon: Bell },
  { label: 'Predictions', path: '/predictions', icon: TrendingUp },
  { label: 'Views', path: '/views', icon: LayoutDashboard },
  { label: 'Workflows', path: '/workflows', icon: CalendarClock },
  { label: 'Research', path: '/research', icon: BookOpen },
  { label: 'Discover', path: '/discover', icon: Compass },
  { label: 'Logs', path: '/logs', icon: ScrollText },
];

function navItemClasses(active) {
  const base = `group inline-flex items-center gap-2 rounded-xl px-3.5 py-2 text-sm font-medium transition-colors
    text-muted-foreground hover:text-foreground hover:bg-muted/60 focus-visible:outline-none focus-visible:ring-2
    focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background`;
  return `${base} ${active ? selectedClasses : ''}`;
}

export default function GlobalTopNav() {
  return (
    <header className="flex items-center justify-between h-14 px-6 border-b border-border/70 bg-background/85 backdrop-blur-sm shadow-sm">
      <nav className="flex items-center gap-1.5 overflow-x-auto">
        {NAV_ITEMS.map(({ label, path, icon: Icon, exact }) => (
          <NavLink
            key={path}
            to={path}
            end={Boolean(exact)}
            className={({ isActive }) => navItemClasses(isActive)}
          >
            {({ isActive }) => (
              <>
                <Icon className={`h-4 w-4 shrink-0 transition-colors ${isActive ? 'text-primary' : 'text-muted-foreground/80 group-hover:text-foreground'}`} />
                <span className="whitespace-nowrap">{label}</span>
              </>
            )}
          </NavLink>
        ))}
      </nav>
      <div className="hidden md:flex items-center gap-3 text-xs text-muted-foreground/60">
        <span className="font-medium tracking-wide uppercase">Navigation</span>
      </div>
    </header>
  );
}
