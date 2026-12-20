// Unified Obsidian Terminal page header: crisp title + subtitle + actions slot.
export default function PageHeader({ title, subtitle, actions }) {
  return (
    <header className="flex items-center justify-between gap-4 mb-5 flex-wrap">
      <div className="min-w-0">
        <h1 className="text-[22px] font-bold tracking-[-0.025em] text-foreground truncate">
          {title}
        </h1>
        {subtitle && (
          <p className="text-xs text-muted-foreground mt-0.5 truncate">{subtitle}</p>
        )}
      </div>
      {actions && <div className="flex items-center gap-2 shrink-0 flex-wrap">{actions}</div>}
    </header>
  );
}
