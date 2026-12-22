import { ArrowDownRight, ArrowUpRight, Minus } from 'lucide-react';
import { formatValue } from './formatNumber';

const TREND = {
  up: { Icon: ArrowUpRight, cls: 'text-success' },
  down: { Icon: ArrowDownRight, cls: 'text-destructive' },
  flat: { Icon: Minus, cls: 'text-muted-foreground' },
};

// One metric value slot: static value, or a binding in one of three states —
// loading (no envelope yet), error envelope, or resolved data.
function MetricValue({ item, envelope }) {
  if (!item.binding) {
    return (
      <div className="text-sm font-mono text-foreground font-medium">
        {formatValue(item.value)}
      </div>
    );
  }
  if (envelope === undefined) {
    return <div className="h-5 w-16 rounded bg-muted animate-pulse" />;
  }
  if (envelope?.meta?.error) {
    return (
      <div
        className="text-xs text-muted-foreground italic truncate"
        title={envelope.meta.error}
      >
        unavailable
      </div>
    );
  }
  return (
    <div className="text-sm font-mono text-foreground font-medium">
      {formatValue(envelope?.data)}
    </div>
  );
}

// `resolved` is index-aligned with block.items: an envelope for items that
// carry a binding, anything (ignored) for static items.
export default function MetricGridBlock({ block, resolved }) {
  const items = Array.isArray(block?.items) ? block.items : [];
  if (!items.length) {
    return (
      <div className="text-xs text-muted-foreground italic py-2">
        No metrics.
      </div>
    );
  }

  return (
    <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 gap-2.5">
      {items.map((item, i) => {
        const trend = TREND[item.trend];
        return (
          <div key={i} className="surface-card rounded-xl px-3.5 py-2.5">
            <div className="flex items-center justify-between gap-1 text-[10.5px] font-semibold uppercase tracking-[0.06em] text-muted-foreground mb-1">
              <span className="truncate">{item.label}</span>
              {trend && (
                <trend.Icon
                  className={`h-3.5 w-3.5 shrink-0 ${trend.cls}`}
                  strokeWidth={2}
                />
              )}
            </div>
            <MetricValue item={item} envelope={resolved?.[i]} />
          </div>
        );
      })}
    </div>
  );
}
