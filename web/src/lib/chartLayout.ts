// Fit the pipeline's chart specs to the space they get: wrap long category labels and stack
// side-by-side panels on narrow screens. Pure functions, so they are unit-tested.

type Obj = Record<string, unknown>;

/** Break a label into lines of at most `max` characters (Plotly uses <br>). Prefers breaking before "(". */
export function wrapLabel(s: string, max: number): string {
  if (s.length <= max) return s;
  const p = s.indexOf(" (");
  if (p > 0 && p <= max && s.length - p - 1 <= max) return `${s.slice(0, p)}<br>${s.slice(p + 1)}`;
  const lines: string[] = [];
  let cur = "";
  for (const w of s.split(" ")) {
    if (cur && cur.length + 1 + w.length > max) {
      lines.push(cur);
      cur = w;
    } else cur = cur ? `${cur} ${w}` : w;
  }
  if (cur) lines.push(cur);
  return lines.join("<br>");
}

/** Wrap the category labels of horizontal charts (bars with orientation "h", dot plots with text y values). */
export function wrapCategoryLabels(data: unknown[], max: number): unknown[] {
  return data.map((t) => {
    const tr = t as Obj & { type?: string; orientation?: string; y?: unknown };
    if (!Array.isArray(tr.y)) return t;
    const y = tr.y as unknown[];
    const horizontal = (tr.type === "bar" && tr.orientation === "h") || (tr.type === "scatter" && y.length > 0 && y.every((v) => typeof v === "string"));
    if (!horizontal) return t;
    return { ...tr, y: y.map((v) => (typeof v === "string" ? wrapLabel(v, max) : v)) };
  });
}

/** Two panels side by side (xaxis/xaxis2 domains) -> one above the other. Null if the chart has one panel. */
export function stackPanels(layout: Obj): Obj | null {
  if (!layout.xaxis2) return null;
  return {
    ...layout,
    xaxis: { ...(layout.xaxis as Obj | undefined), domain: [0, 1] },
    xaxis2: { ...(layout.xaxis2 as Obj), domain: [0, 1] },
    yaxis: { ...(layout.yaxis as Obj | undefined), domain: [0.6, 1] },
    yaxis2: { ...(layout.yaxis2 as Obj | undefined), domain: [0, 0.4] },
  };
}

export const NARROW_CHART_PX = 420;
const BASE_HEIGHT = 380;

/** Height (px) a horizontal category axis needs so wrapped labels do not collide. */
function categoryHeight(data: unknown[], lineH: number): number {
  let need = 0;
  for (const t of data) {
    const y = (t as { y?: unknown }).y;
    if (!Array.isArray(y) || !y.every((v) => typeof v === "string")) continue;
    const lines = Math.max(1, ...(y as string[]).map((v) => v.split("<br>").length));
    need = Math.max(need, y.length * (lines * lineH + 12) + 110);
  }
  return need;
}

/** Wrap an axis title that would not fit on one line of a narrow chart. */
function wrapAxisTitle(axis: unknown, max: number): Obj | undefined {
  const a = axis as (Obj & { title?: { text?: unknown } }) | undefined;
  const text = a?.title?.text;
  if (!a || typeof text !== "string" || text.length <= max) return a;
  return { ...a, title: { ...a.title, text: wrapLabel(text, max) } };
}

/** Data and layout for a chart drawn `width` pixels wide (0 = not measured yet: leave as designed). */
export function fitChart(data: unknown[], layout: Obj, width: number): { data: unknown[]; layout: Obj; heightScale: number } {
  const narrow = width > 0 && width < NARROW_CHART_PX;
  const fitted = wrapCategoryLabels(data, narrow ? 16 : 26);
  const byLabels = Math.max(1, categoryHeight(fitted, narrow ? 15 : 17) / BASE_HEIGHT);
  if (!narrow) return { data: fitted, layout, heightScale: byLabels };
  const stacked = stackPanels(layout);
  const base = stacked ?? layout;
  return {
    data: fitted,
    layout: {
      ...base,
      font: { ...(layout.font as Obj | undefined), size: 12 },
      xaxis: wrapAxisTitle(base.xaxis, 22),
      ...(base.xaxis2 ? { xaxis2: wrapAxisTitle(base.xaxis2, 22) } : {}),
    },
    heightScale: Math.max(stacked ? 1.9 : 1, byLabels),
  };
}
