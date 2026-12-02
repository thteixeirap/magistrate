import { labelIndexes, scaleOf, segments, type Series } from "@/lib/series";

const W = 560;
const H = 200;
const M = { left: 48, right: 12, top: 12, bottom: 36 };
const COLORS = ["var(--series-1)", "var(--series-2)"];

function ticks(min: number, max: number): number[] {
  return [min, (min + max) / 2, max];
}

function short(value: number): string {
  return Math.abs(value) >= 100 ? value.toFixed(0) : Math.abs(value) >= 1 ? value.toFixed(2) : value.toFixed(3);
}

/** A line chart in plain SVG: gaps for null values, interval bars, a native tooltip per point. */
export function LineChart({
  title,
  series,
  format = short,
}: {
  title: string;
  series: Series[];
  format?: (value: number) => string;
}) {
  const scale = scaleOf(series);
  const count = Math.max(1, ...series.map((s) => s.points.length));
  const x = (i: number) =>
    M.left + (count === 1 ? (W - M.left - M.right) / 2 : (i * (W - M.left - M.right)) / (count - 1));
  const y = (v: number) => M.top + ((scale.max - v) / (scale.max - scale.min)) * (H - M.top - M.bottom);
  const labels = series[0]?.points ?? [];

  return (
    <figure className="card" style={{ margin: 0 }}>
      <figcaption>
        <strong>{title}</strong>
        {series.length > 1 ? (
          <span className="muted">
            {" "}
            {series.map((s, i) => (
              <span key={s.name} style={{ color: COLORS[i % COLORS.length], marginLeft: 8 }}>
                ● {s.name}
              </span>
            ))}
          </span>
        ) : null}
      </figcaption>
      <svg
        className="chart"
        role="img"
        aria-label={title}
        viewBox={`0 0 ${W} ${H}`}
        width="100%"
        preserveAspectRatio="xMidYMid meet"
      >
        <line className="axis" x1={M.left} x2={M.left} y1={M.top} y2={H - M.bottom} />
        <line className="axis" x1={M.left} x2={W - M.right} y1={H - M.bottom} y2={H - M.bottom} />
        {ticks(scale.min, scale.max).map((t) => (
          <text key={t} x={M.left - 6} y={y(t) + 4} textAnchor="end">
            {format(t)}
          </text>
        ))}
        {labelIndexes(labels.length).map((i) => (
          <text key={labels[i]?.runId} x={x(i)} y={H - M.bottom + 16} textAnchor="middle">
            {labels[i]?.label}
          </text>
        ))}
        {series.map((s, si) => {
          const color = COLORS[si % COLORS.length];
          return (
            <g key={s.name} data-series={s.name}>
              {segments(s.points).map((segment) =>
                segment.length > 1 ? (
                  <polyline
                    key={segment[0]}
                    fill="none"
                    stroke={color}
                    strokeWidth={2}
                    points={segment.map((i) => `${x(i)},${y(s.points[i]?.value ?? 0)}`).join(" ")}
                  />
                ) : null,
              )}
              {s.points.map((p, i) =>
                p.value === null ? null : (
                  <g key={p.runId}>
                    {p.low != null && p.high != null ? (
                      <line className="ci" stroke={color} strokeWidth={4} x1={x(i)} x2={x(i)} y1={y(p.low)} y2={y(p.high)} />
                    ) : null}
                    <circle cx={x(i)} cy={y(p.value)} r={4} fill={color}>
                      <title>{`${p.label}: ${format(p.value)}${p.low != null && p.high != null ? ` [${format(p.low)}, ${format(p.high)}]` : ""}`}</title>
                    </circle>
                  </g>
                ),
              )}
            </g>
          );
        })}
      </svg>
    </figure>
  );
}
