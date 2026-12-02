import { useEffect, useRef, useState } from "react";

type PlotlyLib = typeof import("plotly.js-cartesian-dist-min").default;
let plotlyP: Promise<PlotlyLib> | null = null;
export function loadPlotly(): Promise<PlotlyLib> {
  if (!plotlyP) plotlyP = import("plotly.js-cartesian-dist-min").then((m) => (m.default ?? m) as PlotlyLib);
  return plotlyP;
}

export interface PlotProps {
  data: unknown[];
  layout: Record<string, unknown>;
  config?: Record<string, unknown>;
  className?: string;
  ariaLabel: string;
  onPointClick?: (customdata: unknown) => void;
  height?: number;
}

/** Minimal Plotly wrapper: lazy-loads the library, re-renders with Plotly.react, forwards clicks. */
export function Plot({ data, layout, config, className, ariaLabel, onPointClick, height = 420 }: PlotProps) {
  const ref = useRef<HTMLDivElement>(null);
  const [err, setErr] = useState<string | null>(null);
  const clickRef = useRef(onPointClick);
  clickRef.current = onPointClick;

  useEffect(() => {
    let alive = true;
    const el = ref.current;
    loadPlotly()
      .then((Plotly) => {
        if (!alive || !el) return;
        const reduce = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
        Plotly.react(
          el,
          data,
          {
            paper_bgcolor: "rgba(0,0,0,0)",
            plot_bgcolor: "rgba(0,0,0,0)",
            margin: { l: 56, r: 16, t: 24, b: 48 },
            transition: reduce ? { duration: 0 } : { duration: 250 },
            height,
            ...layout,
            font: {
              family: "Inter, system-ui, -apple-system, Segoe UI, Roboto, sans-serif", size: 14, color: "#1b2333",
              ...(layout.font as object | undefined),
            },
            // Long category labels grow the margin instead of being clipped (e.g. the catalog funnel).
            xaxis: { automargin: true, ...(layout.xaxis as object | undefined) },
            yaxis: { automargin: true, ...(layout.yaxis as object | undefined) },
          },
          { responsive: true, displaylogo: false, modeBarButtonsToRemove: ["lasso2d", "select2d", "toImage"], ...config },
        ).then(() => {
          const anyEl = el as unknown as { on?: (ev: string, cb: (e: { points: { customdata: unknown }[] }) => void) => void; removeAllListeners?: (ev: string) => void };
          anyEl.removeAllListeners?.("plotly_click");
          anyEl.on?.("plotly_click", (e) => {
            const p = e.points?.[0];
            if (p && clickRef.current) clickRef.current(p.customdata);
          });
        });
      })
      .catch((e) => alive && setErr(String(e?.message ?? e)));
    return () => {
      alive = false;
    };
  }, [data, layout, config, height]);

  useEffect(() => {
    const el = ref.current;
    return () => {
      if (el) loadPlotly().then((P) => P.purge(el)).catch(() => undefined);
    };
  }, []);

  if (err) return <p className="error-box">Chart failed to load ({err}). The table below shows the same data.</p>;
  return <div ref={ref} className={className} role="img" aria-label={ariaLabel} style={{ minHeight: height }} />;
}
