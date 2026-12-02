import type { FeatureComparison } from "../lib/explain";

interface Props {
  features: FeatureComparison[];
  seedLabel: string;
  pickLabel: string;
  title?: string;
}

/** Dumbbell chart in real units; grey band = middle 80 % of the catalog (10th–90th percentile). */
export function CompareChart({ features, seedLabel, pickLabel, title }: Props) {
  const rows = features.filter((f) => f.seed !== null || f.pick !== null);
  if (!rows.length) return <p className="muted">No measured audio (tempo, key, loudness…) for this pair, so there is nothing to chart.</p>;
  const W = 560, rowH = 46, left = 150, right = 24, top = 34;
  const H = top + rows.length * rowH + 8;
  const summary = rows.map((f) => `${f.label}: ${seedLabel} ${f.seedText}, ${pickLabel} ${f.pickText}`).join("; ");
  return (
    <figure className="compare">
      {title && <figcaption className="compare-title">{title}</figcaption>}
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`Feature comparison. ${summary}`} className="compare-svg">
        <g className="compare-legend" transform={`translate(${left}, 14)`}>
          <path d="M0 -5 L5 0 L0 5 L-5 0 Z" className="mk-seed" />
          <text x="10" y="4">{truncate(seedLabel, 28)} (favorite)</text>
          <circle cx="230" cy="0" r="5" className="mk-pick" />
          <text x="240" y="4">{truncate(pickLabel, 26)} (pick)</text>
        </g>
        {rows.map((f, i) => {
          const vals = [f.p10, f.p90, f.seed, f.pick].filter((v): v is number => v !== null);
          let lo = Math.min(...vals), hi = Math.max(...vals);
          const pad = (hi - lo) * 0.08 || 1;
          lo -= pad;
          hi += pad;
          const x = (v: number) => left + ((v - lo) / (hi - lo)) * (W - left - right);
          const y = top + i * rowH + rowH / 2;
          return (
            <g key={f.key}>
              <text x={8} y={y - 4} className="compare-label">{f.label}</text>
              <text x={8} y={y + 11} className="compare-unit">{f.unit || "unitless"}</text>
              <rect x={x(f.p10)} y={y - 7} width={Math.max(1, x(f.p90) - x(f.p10))} height={14} className="compare-band" rx={3} />
              <line x1={left} x2={W - right} y1={y} y2={y} className="compare-axis" />
              {f.seed !== null && f.pick !== null && <line x1={x(f.seed)} x2={x(f.pick)} y1={y} y2={y} className="compare-link" />}
              {f.seed !== null && <path d={`M${x(f.seed)} ${y - 7} L${x(f.seed) + 7} ${y} L${x(f.seed)} ${y + 7} L${x(f.seed) - 7} ${y} Z`} className="mk-seed" />}
              {f.pick !== null && <circle cx={x(f.pick)} cy={y} r={6} className="mk-pick" />}
              <text x={W - right} y={y - 10} textAnchor="end" className="compare-vals">
                {f.seedText} → {f.pickText}
              </text>
            </g>
          );
        })}
      </svg>
      <details className="compare-table">
        <summary>Show as a table</summary>
        <table>
          <thead>
            <tr><th scope="col">Feature</th><th scope="col">{seedLabel}</th><th scope="col">{pickLabel}</th><th scope="col">Catalog middle 80 %</th></tr>
          </thead>
          <tbody>
            {rows.map((f) => (
              <tr key={f.key}>
                <th scope="row">{f.label}</th><td>{f.seedText}</td><td>{f.pickText}</td>
                <td>{f.p10.toFixed(2)} – {f.p90.toFixed(2)} {f.unit}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </figure>
  );
}

function truncate(s: string, n: number) {
  return s.length > n ? `${s.slice(0, n - 1)}…` : s;
}
