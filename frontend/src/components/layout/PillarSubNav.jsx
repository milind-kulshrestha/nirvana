import { NavLink, useLocation } from 'react-router-dom';
import {
  BarChart3,
  Briefcase,
  LayoutDashboard,
  BookOpen,
  Bell,
  CalendarClock,
  Radar,
  CalendarDays,
} from 'lucide-react';

const PILLAR_GROUPS = [
  {
    id: 'investments',
    match: ['/watchlists', '/portfolio'],
    items: [
      { label: 'Watchlists', path: '/watchlists', icon: BarChart3 },
      { label: 'Portfolio', path: '/portfolio', icon: Briefcase },
    ],
  },
  {
    id: 'ops',
    match: ['/views', '/research', '/alerts', '/workflows'],
    items: [
      { label: 'Reports', path: '/views', icon: LayoutDashboard },
      { label: 'Research', path: '/research', icon: BookOpen },
      { label: 'Alerts', path: '/alerts', icon: Bell },
      { label: 'Schedules', path: '/workflows', icon: CalendarClock },
    ],
  },
  {
    id: 'markets',
    match: ['/radar', '/calendar'],
    items: [
      { label: 'Market Radar', path: '/radar', icon: Radar },
      { label: 'Calendar', path: '/calendar', icon: CalendarDays },
    ],
  },
];

export default function PillarSubNav() {
  const { pathname } = useLocation();
  const group = PILLAR_GROUPS.find((g) =>
    g.match.some((prefix) => pathname === prefix || pathname.startsWith(`${prefix}/`)),
  );
  if (!group) return null;

  return (
    <div className="h-9 px-4 border-b border-border/60 bg-surface-1/50 flex items-center gap-1 shrink-0">
      {group.items.map(({ label, path, icon: Icon }) => (
        <NavLink
          key={path}
          to={path}
          className={({ isActive }) =>
            `inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs font-medium transition-colors duration-fast ${
              isActive
                ? 'bg-primary/12 text-primary font-semibold'
                : 'text-muted-foreground hover:text-foreground hover:bg-accent/60'
            }`
          }
        >
          <Icon className="h-3.5 w-3.5 shrink-0" strokeWidth={1.8} />
          <span>{label}</span>
        </NavLink>
      ))}
    </div>
  );
}
