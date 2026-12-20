import { useId } from 'react';

const UP_COLOR = 'hsl(var(--success))';
const DOWN_COLOR = 'hsl(var(--destructive))';

/**
 * Smooth gradient area sparkline with a luminous terminal dot.
 */
export default function Sparkline({ points, dir = 0, w = 72, h = 24, showDot = true }) {
  const gradId = useId();
  if (!points?.length) return null;

  const n = points.length;
  const padX = showDot ? 3 : 1;
  const padY = 3;
  const innerW = w - padX * 2;
  const innerH = h - padY * 2;
  const stepX = innerW / Math.max(1, n - 1);

  const coords = points.map((p, i) => [
    padX + i * stepX,
    padY + (1 - p) * innerH,
  ]);

  // Smooth quadratic midpoint path
  let linePath = `M ${coords[0][0].toFixed(1)} ${coords[0][1].toFixed(1)}`;
  for (let i = 1; i < coords.length - 1; i++) {
    const midX = (coords[i][0] + coords[i + 1][0]) / 2;
    const midY = (coords[i][1] + coords[i + 1][1]) / 2;
    linePath += ` Q ${coords[i][0].toFixed(1)} ${coords[i][1].toFixed(1)}, ${midX.toFixed(1)} ${midY.toFixed(1)}`;
  }
  const last = coords[coords.length - 1];
  linePath += ` L ${last[0].toFixed(1)} ${last[1].toFixed(1)}`;

  const areaPath = `${linePath} L ${last[0].toFixed(1)} ${h} L ${coords[0][0].toFixed(1)} ${h} Z`;
  const color = dir >= 0 ? UP_COLOR : DOWN_COLOR;

  return (
    <svg
      viewBox={`0 0 ${w} ${h}`}
      width={w}
      height={h}
      className="block overflow-visible"
      aria-hidden="true"
    >
      <defs>
        <linearGradient id={gradId} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor={color} stopOpacity="0.28" />
          <stop offset="100%" stopColor={color} stopOpacity="0.0" />
        </linearGradient>
      </defs>
      <path d={areaPath} fill={`url(#${gradId})`} stroke="none" />
      <path
        d={linePath}
        fill="none"
        stroke={color}
        strokeWidth="1.5"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      {showDot && (
        <>
          <circle cx={last[0]} cy={last[1]} r="3.4" fill={color} fillOpacity="0.22" />
          <circle cx={last[0]} cy={last[1]} r="1.7" fill={color} />
        </>
      )}
    </svg>
  );
}
