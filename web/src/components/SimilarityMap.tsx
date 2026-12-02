import { useMemo } from "react";
import { pca2 } from "../lib/pca";
import type { Candidate, PairSim, Pick } from "../lib/recommend";
import type { RecordRow } from "../lib/types";
import { Plot } from "./Plot";

interface Props {
  seeds: RecordRow[];
  picks: Pick[];
  closePicks: Pick[];
  pool: Candidate[];
  ps: PairSim;
  selected: number | null;
  onSelect: (idx: number) => void;
}

const C_SEED = "#d55e00", C_PICK = "#0072b2", C_DROP = "#cc79a7", C_POOL = "#9aa3b2";

export function SimilarityMap({ seeds, picks, closePicks, pool, ps, selected, onSelect }: Props) {
  const model = useMemo(() => {
    const pickIds = new Set(picks.map((p) => p.idx));
    const dropped = closePicks.filter((p) => !pickIds.has(p.idx));
    const droppedIds = new Set(dropped.map((p) => p.idx));
    const others = pool.filter((c) => !pickIds.has(c.idx) && !droppedIds.has(c.idx)).slice(0, 150);
    type Pt = { rec: RecordRow; kind: "seed" | "pick" | "drop" | "pool"; rank?: number };
    const pts: Pt[] = [
      ...others.map((c) => ({ rec: c.rec, kind: "pool" as const })),
      ...dropped.map((p) => ({ rec: p.rec, kind: "drop" as const, rank: p.rank })),
      ...picks.map((p) => ({ rec: p.rec, kind: "pick" as const, rank: p.rank })),
      ...seeds.map((s) => ({ rec: s, kind: "seed" as const })),
    ];
    const placed = pts.filter((p) => ps.vec(p.rec));
    const missing = pts.filter((p) => !ps.vec(p.rec) && p.kind !== "pool");
    const proj = pca2(placed.map((p) => ps.vec(p.rec)!));
    return { placed, missing, proj };
  }, [seeds, picks, closePicks, pool, ps]);

  const { placed, missing, proj } = model;
  const trace = (kind: string, name: string, marker: Record<string, unknown>, withText = false) => {
    const sel = placed.map((p, i) => ({ p, i })).filter(({ p }) => p.kind === kind);
    return {
      type: "scatter",
      mode: withText ? "markers+text" : "markers",
      name,
      x: sel.map(({ i }) => proj.xy[i][0]),
      y: sel.map(({ i }) => proj.xy[i][1]),
      text: sel.map(({ p }) => (p.rank ? String(p.rank) : "")),
      textposition: "top center",
      textfont: { size: 13, color: "#1b2333" },
      customdata: sel.map(({ p }) => p.rec.idx),
      hovertext: sel.map(({ p }) => `${p.rec.title} — ${p.rec.artist}${p.rec.year ? ` (${p.rec.year})` : ""}`),
      hoverinfo: "text",
      marker: {
        ...marker,
        line: {
          width: sel.map(({ p }) => (p.rec.idx === selected ? 3 : (marker.line as { width?: number } | undefined)?.width ?? 1)),
          color: sel.map(({ p }) => (p.rec.idx === selected ? "#111" : (marker.line as { color?: string } | undefined)?.color ?? "#fff")),
        },
        size: sel.map(({ p }) => (p.rec.idx === selected ? ((marker.size as number) ?? 10) + 6 : marker.size)),
      },
    };
  };
  const data = [
    trace("pool", "Other candidates", { color: C_POOL, size: 7, opacity: 0.55, symbol: "circle" }),
    trace("drop", "Left the list (vs. closest)", { color: "rgba(0,0,0,0)", size: 12, symbol: "circle-open", line: { color: C_DROP, width: 2.5 } }),
    trace("pick", "Recommendations", { color: C_PICK, size: 13, symbol: "circle" }, true),
    trace("seed", "Your favorites", { color: C_SEED, size: 20, symbol: "star" }),
  ];
  const layout = {
    xaxis: { title: { text: "Map axis 1 (PCA)" }, zeroline: false, showgrid: true, gridcolor: "#e6e9ef" },
    yaxis: { title: { text: "Map axis 2 (PCA)" }, zeroline: false, showgrid: true, gridcolor: "#e6e9ef", scaleanchor: "x" },
    legend: { orientation: "h", y: -0.18 },
    dragmode: "pan",
    hovermode: "closest",
  };
  const label = `Similarity map of ${placed.length} songs: ${seeds.length} favorites, ${picks.length} recommendations. Projection keeps ${Math.round(proj.explained * 100)} percent of their feature variance.`;
  return (
    <div className="map">
      <Plot data={data} layout={layout} ariaLabel={label} onPointClick={(cd) => typeof cd === "number" && onSelect(cd)} height={460} />
      <p className="map-note">
        Each dot is a song placed by a 2-D principal-component projection of <em>only the {placed.length} songs shown</em>{" "}
        (it keeps {Math.round(proj.explained * 100)} % of their measured-audio variance). Distances on this map are approximate;
        ranking always uses the full feature space. Scroll or use the toolbar to zoom; click a dot to select it.
        {missing.length > 0 && ` Not placed (no measured audio): ${missing.map((p) => `“${p.rec.title}”`).join(", ")}.`}
      </p>
    </div>
  );
}
