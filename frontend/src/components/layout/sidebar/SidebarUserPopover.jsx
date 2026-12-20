import { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { FileText, LogOut, Settings as SettingsIcon } from 'lucide-react';
import useAuthStore from '../../../stores/authStore';

export default function UserPopover({ collapsed }) {
  const user = useAuthStore((s) => s.user);
  const logout = useAuthStore((s) => s.logout);
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const ref = useRef(null);

  useEffect(() => {
    if (!open) return;
    const handler = (e) => {
      if (ref.current && !ref.current.contains(e.target)) setOpen(false);
    };
    document.addEventListener('mousedown', handler);
    return () => document.removeEventListener('mousedown', handler);
  }, [open]);

  const initials = (user?.email || '?').slice(0, 1).toUpperCase();
  const display = user?.email || 'Signed in';

  return (
    <div ref={ref} className="relative">
      <button
        onClick={() => setOpen((o) => !o)}
        className={`
          flex items-center ${collapsed ? 'justify-center px-2' : 'gap-2 px-3'} py-2 rounded-md text-sm w-full text-left
          text-muted-foreground hover:text-foreground hover:bg-muted transition-colors duration-fast
        `}
        title={collapsed ? display : undefined}
      >
        <span className="flex items-center justify-center w-7 h-7 rounded-full bg-primary/15 text-primary text-xs font-semibold shrink-0">
          {initials}
        </span>
        {!collapsed && (
          <span className="flex-1 truncate text-foreground">{display}</span>
        )}
      </button>
      {open && (
        <div className={`
          absolute bottom-full mb-1 z-20 bg-popover border border-border rounded-lg shadow-lg overflow-hidden
          ${collapsed ? 'left-full ml-2 bottom-0 w-44' : 'left-2 right-2'}
        `}>
          <button
            onClick={() => { setOpen(false); navigate('/logs'); }}
            className="flex items-center gap-2 px-3 py-2 w-full text-left text-sm text-foreground hover:bg-muted"
          >
            <FileText className="h-4 w-4 text-muted-foreground" strokeWidth={1.75} />
            Agent Logs
          </button>
          <button
            onClick={() => { setOpen(false); navigate('/settings'); }}
            className="flex items-center gap-2 px-3 py-2 w-full text-left text-sm text-foreground hover:bg-muted"
          >
            <SettingsIcon className="h-4 w-4 text-muted-foreground" strokeWidth={1.75} />
            Settings
          </button>
          <button
            onClick={() => { setOpen(false); logout(); }}
            className="flex items-center gap-2 px-3 py-2 w-full text-left text-sm text-foreground hover:bg-muted"
          >
            <LogOut className="h-4 w-4 text-muted-foreground" strokeWidth={1.75} />
            Sign out
          </button>
        </div>
      )}
    </div>
  );
}
