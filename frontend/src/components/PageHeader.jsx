// One page header for the dashboards (#115): title + optional subtitle + an
// actions slot on the right. Replaces the bespoke per-page header markup so
// every route reads the same. Title 22px tracking-tight, subtitle 12px muted.
export default function PageHeader({ title, subtitle, actions }) {
  return (
    <header className="flex items-center justify-between gap-4 mb-4">
      <div className="min-w-0">
        <h1 className="text-[22px] font-semibold tracking-tight text-foreground truncate">
          {title}
        </h1>
        {subtitle && (
          <p className="text-xs text-muted-foreground mt-0.5 truncate">{subtitle}</p>
        )}
      </div>
      {actions && <div className="flex items-center gap-2 shrink-0">{actions}</div>}
    </header>
  );
}
