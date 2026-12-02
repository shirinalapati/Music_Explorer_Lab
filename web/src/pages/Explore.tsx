import { useEffect, useMemo, useRef } from "react";
import { CompareChart } from "../components/CompareChart";
import { PreviewInline } from "../components/Preview";
import { SimilarityMap } from "../components/SimilarityMap";
import { VarietyControls } from "../components/VarietyControls";
import { useRecommendations } from "../hooks/useRecommendations";
import { explain, keyName } from "../lib/explain";
import { rerank } from "../lib/recommend";
import { navigate } from "../lib/router";
import { setState, stateParams, useAppState } from "../lib/store";

export function Explore() {
  const app = useAppState();
  const rec = useRecommendations();
  const listRef = useRef<HTMLTableSectionElement>(null);

  const closePicks = useMemo(() => {
    if (!rec.result || !rec.ps) return [];
    return rerank(rec.result.pool, rec.seeds.length, { differentArtists: app.differentArtists, variety: 0, hidden: new Set(), n: 10 }, rec.ps).picks;
  }, [rec.result, rec.ps, rec.seeds.length, app.differentArtists]);

  useEffect(() => {
    if (app.submitted) navigate("/explore", stateParams(), true);
  }, [app.selected, app.variety, app.differentArtists, app.submitted]);

  useEffect(() => {
    if (app.selected === null) return;
    const row = listRef.current?.querySelector(`[data-idx="${app.selected}"]`);
    row?.scrollIntoView({ block: "nearest", behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  }, [app.selected]);

  if (!app.seeds.length || !app.submitted) {
    return (
      <div className="page explore">
        <h1>Explore</h1>
        <p className="empty">Pick favorites and press <strong>Find similar songs</strong> on Discover first; the map shows that neighborhood.</p>
        <button className="btn-primary" onClick={() => navigate("/discover")}>Go to Discover</button>
      </div>
    );
  }
  if (rec.error) return <div className="page"><p className="error-box" role="alert">{rec.error}</p></div>;
  if (!rec.result || !rec.manifest || !rec.ps) return <div className="page"><p className="empty" aria-busy="true">Loading the neighborhood…</p></div>;

  const m = rec.manifest;
  const picks = rec.result.picks;
  const selPick = picks.find((p) => p.idx === app.selected) ?? picks[0];
  const ex = selPick ? explain(selPick, rec.seeds, m) : null;
  const bpmI = m.features.findIndex((f) => f.key === "bpm");
  const keyI = m.features.findIndex((f) => f.key === "key");
  const nowIds = new Set(picks.map((p) => p.idx));
  const left = closePicks.filter((p) => !nowIds.has(p.idx));

  return (
    <div className="page explore">
      <div className="explore-head">
        <div>
          <h1>Explore the neighborhood</h1>
          <p className="dim">
            Favorites: {rec.seeds.map((s) => `“${s.title}”`).join(", ")} ·{" "}
            <button className="btn-link" onClick={() => navigate("/discover", stateParams())}>Back to the list</button>
          </p>
        </div>
        <VarietyControls />
      </div>
      <div className="explore-grid">
        <section aria-label="Similarity map" className="panel">
          <SimilarityMap seeds={rec.seeds} picks={picks} closePicks={closePicks} pool={rec.result.pool} ps={rec.ps}
            selected={selPick?.idx ?? null} onSelect={(idx) => setState({ selected: idx })} />
        </section>
        <section aria-label="Comparison" className="panel" data-testid="compare-panel">
          {selPick && ex ? (
            <>
              <h2 className="h-small">#{selPick.rank} {selPick.rec.title} <span className="dim">— {selPick.rec.artist}</span></h2>
              <PreviewInline key={selPick.idx} rec={selPick.rec} />
              <p className="why-headline">{ex.headline}</p>
              {ex.tempo && <p><span className="fact-k">Tempo</span> {ex.tempo}</p>}
              {ex.key && <p><span className="fact-k">Key</span> {ex.key}</p>}
              {ex.coListeners >= m.model.coFloor && <p><span className="fact-k">Co-listening</span> {ex.coListeners} shared listeners ({m.window.label})</p>}
              {ex.sharedTags.length > 0 && <p><span className="fact-k">Shared tags</span> {ex.sharedTags.join(", ")}</p>}
              {ex.features.length > 0 || ex.notes.length === 0
                ? <CompareChart features={ex.features} seedLabel={ex.seed.title} pickLabel={selPick.rec.title} title="Measured audio, real units (grey band = middle 80 % of catalog)" />
                : ex.notes.map((n) => <p key={n} className="note-plain">{n}</p>)}
            </>
          ) : <p className="empty">Select a song on the map or in the table.</p>}
        </section>
      </div>
      {app.variety > 0 && (
        <section className="panel changed" aria-live="polite">
          <h2 className="h-small">Why the ranking changed</h2>
          <p>
            The list starts from the closest matches, then each next pick trades closeness to your favorites against similarity
            to songs already chosen (weight {Math.round(rec.result.lambda * 100)} %).{" "}
            {left.length > 0 ? <>Songs that left: {left.map((p) => `“${p.rec.title}” (was #${p.rank})`).join(", ")} — shown as open circles on the map.</> : "No songs left the list at this setting."}
          </p>
        </section>
      )}
      <section className="panel" aria-label="Recommendations table">
        <h2 className="h-small">Table view</h2>
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th scope="col">#</th><th scope="col">Song</th><th scope="col">Artist</th><th scope="col">Matched favorite</th>
                <th scope="col">Closeness</th><th scope="col">Tempo (BPM)</th><th scope="col">Key</th>
                {app.variety > 0 && <th scope="col">Closest-list rank</th>}
              </tr>
            </thead>
            <tbody ref={listRef}>
              {picks.map((p) => (
                <tr key={p.idx} data-idx={p.idx} className={p.idx === selPick?.idx ? "selected" : ""}>
                  <td>{p.rank}</td>
                  <td><button className="btn-link" onClick={() => setState({ selected: p.idx })} data-testid="table-select">{p.rec.title}</button></td>
                  <td>{p.rec.artist}</td>
                  <td>{rec.seeds[p.best]?.title}</td>
                  <td>{p.rel.toFixed(2)}</td>
                  <td>{bpmI >= 0 && p.rec.feats[bpmI] !== null ? (p.rec.feats[bpmI] as number).toFixed(1) : "—"}</td>
                  <td>{keyI >= 0 ? keyName(p.rec.feats[keyI]) ?? "—" : "—"}</td>
                  {app.variety > 0 && <td>{p.closeRank ?? "new"}</td>}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
