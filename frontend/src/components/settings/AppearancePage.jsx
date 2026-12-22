import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Separator } from '@/components/ui/separator';
import { Sun, Moon, Monitor, Maximize2, Minimize2 } from 'lucide-react';
import useThemeStore from '../../stores/themeStore';

const THEMES = [
  { value: 'light', label: 'Light', icon: Sun },
  { value: 'dark', label: 'Dark', icon: Moon },
  { value: 'system', label: 'System', icon: Monitor },
];

const DENSITIES = [
  { value: 'comfortable', label: 'Comfortable', icon: Maximize2 },
  { value: 'compact', label: 'Compact', icon: Minimize2 },
];

export default function AppearancePage() {
  const mode = useThemeStore((s) => s.mode);
  const density = useThemeStore((s) => s.density);
  const setMode = useThemeStore((s) => s.setMode);
  const setDensity = useThemeStore((s) => s.setDensity);

  return (
    <Card>
      <CardHeader>
        <CardTitle>Appearance</CardTitle>
        <CardDescription>
          Preferences live on this device; they don't sync.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-6">
        <Group title="Theme">
          {THEMES.map(({ value, label, icon: Icon }) => (
            <OptionButton
              key={value}
              active={mode === value}
              onClick={() => setMode(value)}
              icon={Icon}
              label={label}
            />
          ))}
        </Group>

        <Separator />

        <Group title="Density">
          {DENSITIES.map(({ value, label, icon: Icon }) => (
            <OptionButton
              key={value}
              active={density === value}
              onClick={() => setDensity(value)}
              icon={Icon}
              label={label}
            />
          ))}
          <p className="text-xs text-muted-foreground/70 italic w-full mt-1">
            Compact mode is a stored preference; full UI tightening is wired
            up in a follow-up pass.
          </p>
        </Group>
      </CardContent>
    </Card>
  );
}

function Group({ title, children }) {
  return (
    <div className="space-y-2">
      <p className="text-sm font-medium text-foreground">{title}</p>
      <div className="flex flex-wrap gap-2">{children}</div>
    </div>
  );
}

function OptionButton({ active, onClick, icon: Icon, label }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={`
        flex items-center gap-2 px-3.5 py-2 rounded-lg text-xs font-medium border transition-all duration-fast active:scale-[0.98]
        ${active
          ? 'border-primary/40 bg-primary/15 text-primary ring-1 ring-inset ring-primary/30 font-semibold'
          : 'border-border/80 bg-surface-1/60 text-muted-foreground hover:text-foreground hover:bg-accent/70'}
      `}
    >
      <Icon className="h-3.5 w-3.5" strokeWidth={1.75} />
      {label}
    </button>
  );
}
