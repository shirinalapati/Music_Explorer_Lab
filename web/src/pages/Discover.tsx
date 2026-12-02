import { useEffect, useMemo, useRef, useState } from "react";
import { ResultCard } from "../components/ResultCard";
import { SearchBox } from "../components/SearchBox";
import { TierBadges } from "../components/TierBadges";
import { useManifest, useRecommendations } from "../hooks/useRecommendations";
import { getRecords, searchCatalog } from "../lib/data";
import { listStats, rerank } from "../lib/recommend";
import { navigate, useRoute } from "../lib/router";
import { clearHidden, hideSong, setState, stateParams, unhideSong, useAppState, useHidden } from "../lib/store";
import type { RecordRow, SearchHit } from "../lib/types";
import { VarietyControls } from "../components/VarietyControls";

export function Discover() {
  const app = useAppState();
  const { manifest, error: mErr } = useManifest();
  const rec = useRecommendations();
  const hidden = useHidden();
  const [seedRows, setSeedRows] = useState<Map<number, RecordRow>>(new Map());
  const [alts, setAlts] = useState<Record<number, SearchHit[]>>({});
  const inputRef = useRef<HTMLInputElement>(null);
  const route = useRoute();

  // "Empty search" from the presentation lands here with the cursor in the search box.
  useEffect(() => {
    if (route.params.get("focus") === "1") inputRef.current?.focus();
  }, [route.params]);

  useEffect(() => {
    if (!app.seeds.length) return;
    getRecords(app.seeds).then(setSeedRows).catch(() => undefined);
  }, [app.seeds]);

  // Offer usable alternatives for favorites that cannot seed recommendations.
  useEffect(() => {
    for (const r of rec.unusable) {
      if (alts[r.idx]) continue;
      searchCatalog(r.artist, 20).then((hits) => {
        const usable = hits.filter((h) => h.tier > 0 && h.idx !== r.idx).slice(0, 5);
        setAlts((a) => ({ ...a, [r.idx]: usable }));
      }).catch(() => setAlts((a) => ({ ...a, [r.idx]: [] })));
    }
  }, [rec.unusable, alts]);

  const addSeed = (h: SearchHit) => {
    if (app.seeds.includes(h.idx) || app.seeds.length >= 5) return;
    setState({ seeds: [...app.seeds, h.idx], selected: null });
  };
  const removeSeed = (idx: number) => {
    const seeds = app.seeds.filter((s) => s !== idx);
    setState({ seeds, submitted: app.submitted && seeds.length > 0, selected: null });
  };
  const loadExample = (seeds: number[]) => {
    setState({ seeds, submitted: true, selected: null, variety: 0, differentArtists: false });
    navigate("/discover", stateParams());
  };
  const submit = () => {
    setState({ submitted: true });
    navigate("/discover", stateParams(), true);
  };
  const clearAll = () => {
    setState({ seeds: [], submitted: false, selected: null, variety: 0, differentArtists: false });
    navigate("/discover", {}, true);
    inputRef.current?.focus();
  };

  // sync URL when options change (shareable state)
  useEffect(() => {
    if (app.submitted) navigate("/discover", stateParams(), true);
  }, [app.variety, app.differentArtists, app.submitted, app.seeds]);

  const changed = useMemo(() => {
    if (!rec.result || !rec.ps || !rec.manifest || app.variety === 0) return null;
    const closeList = rerank(rec.result.pool, rec.seeds.length, { differentArtists: app.differentArtists, variety: 0, hidden: new Set(), n: 10 }, rec.ps).picks;
    const now = rec.result.picks;
    const a = listStats(closeList, rec.ps), b = listStats(now, rec.ps);
    const nowIds = new Set(now.map((p) => p.idx)), closeIds = new Set(closeList.map((p) => p.idx));
    return {
      entered: now.filter((p) => !closeIds.has(p.idx)),
      left: closeList.filter((p) => !nowIds.has(p.idx)),
      before: a,
      after: b,
    };
  }, [rec.result, rec.ps, rec.manifest, rec.seeds.length, app.variety, app.differentArtists]);

  const seedList = app.seeds.map((i) => seedRows.get(i)).filter((r): r is RecordRow => !!r);
  const unusableIds = new Set(rec.unusable.map((r) => r.idx));

  return (
    <div className="page discover">
      <section className="hero" aria-labelledby="hero-title">
        <h1 id="hero-title">Name a few songs you love. Hear what's next.</h1>
        <p className="lede">
          Pick 1–5 favorites. Music Explorer finds other recordings that are close in <strong>measured sound</strong> or
          <strong> independent listening</strong>, and tells you exactly why — no account needed.
        </p>
        <div className="search-row">
          <SearchBox onPick={addSeed} disabled={app.seeds.length >= 5} exclude={app.seeds} inputRef={inputRef} />
        </div>
        {manifest && manifest.examples.length > 0 && (
          <div className="examples" role="group" aria-label="Try an example">
            <span className="examples-label">Try an example:</span>
            {manifest.examples.map((ex) => (
              <button key={ex.id} type="button" className="btn-chip" onClick={() => loadExample(ex.seeds)} title={ex.note} data-testid={`example-${ex.id}`}>
                {ex.label}
              </button>
            ))}
            <span className="examples-note">Example sets are demo tracks chosen from the catalog, not anyone's personal favorites.</span>
          </div>
        )}
        {mErr && <p className="error-box">The catalog could not be loaded ({mErr}). Refresh to try again.</p>}
      </section>

      <section className="seeds-bar" aria-label="Your favorites">
        <div className="seeds-head">
          <h2 className="h-small">Your favorites <span className="dim">({app.seeds.length}/5)</span></h2>
          {app.seeds.length > 0 && <button type="button" className="btn-link" onClick={clearAll} data-testid="clear-button">Clear all</button>}
        </div>
        {app.seeds.length === 0 ? (
          <p className="empty">No favorites yet. Search above — three songs is a good start, and mixing styles works.</p>
        ) : (
          <ul className="chips">
            {app.seeds.map((i) => {
              const r = seedRows.get(i);
              return (
                <li key={i} className={`chip${unusableIds.has(i) ? " chip-warn" : ""}`} data-testid="seed-chip" data-artist={r?.artistKey}>
                  <span className="chip-text">
                    <strong>{r?.title ?? "…"}</strong> <span className="dim">{r?.artist}</span>
                    {r?.year ? <span className="dim"> · {r.year}</span> : null}
                    {r?.version ? <span className="version"> · {r.version}</span> : null}
                  </span>
                  {r && <TierBadges tier={r.tier} compact />}
                  <button type="button" className="chip-x" aria-label={`Remove ${r?.title ?? "favorite"}`} onClick={() => removeSeed(i)}>×</button>
                </li>
              );
            })}
          </ul>
        )}
        <div className="controls">
          <button type="button" className="btn-primary" disabled={!app.seeds.length || rec.loading} onClick={submit} data-testid="find-button">
            {rec.loading ? "Finding…" : "Find similar songs"}
          </button>
          <VarietyControls />
        </div>
      </section>

      {rec.unusable.length > 0 && (
        <section className="notice" role="status" data-testid="unusable-notice">
          {rec.unusable.map((r) => (
            <div key={r.idx}>
              <p>
                <strong>“{r.title}” by {r.artist} can't be used to find matches.</strong> It is in MusicBrainz, but this catalog has no
                measured audio for it, fewer than 5 independent listeners and no usable genre tags, so any “neighbors” would be invented.
              </p>
              {alts[r.idx]?.length ? (
                <p>
                  Usable songs by the same artist:{" "}
                  {alts[r.idx].map((h) => (
                    <button key={h.idx} type="button" className="btn-chip" onClick={() => { removeSeed(r.idx); addSeed(h); }}>
                      {h.title}{h.year ? ` (${h.year})` : ""}
                    </button>
                  ))}
                </p>
              ) : alts[r.idx] ? <p>No usable alternatives by this artist were found.</p> : null}
            </div>
          ))}
        </section>
      )}

      {rec.error && <p className="error-box" role="alert">{rec.error} <button className="btn-link" onClick={submit}>Retry</button></p>}

      {app.submitted && rec.result && rec.manifest && (
        <section className="results" aria-labelledby="results-title">
          <div className="results-head">
            <h2 id="results-title">
              {rec.result.picks.length} songs to try
              <span className="dim"> · from {seedList.length > 1 ? `${rec.seeds.length} favorites` : "1 favorite"}</span>
            </h2>
            <button type="button" className="btn-secondary" onClick={() => navigate("/explore", stateParams())} data-testid="open-map">
              Explore on the map →
            </button>
          </div>
          {rec.result.shortfall && <p className="notice" role="status">{rec.result.shortfall}</p>}
          {changed && (
            <div className="changed" aria-live="polite" data-testid="what-changed">
              <h3 className="h-small">What changed with more variety</h3>
              <p>
                Compared with “closest matches”: <strong>{changed.entered.length}</strong> new songs entered and{" "}
                <strong>{changed.left.length}</strong> left. Distinct artists {changed.before.artists} → {changed.after.artists}; average similarity
                among the picks {changed.before.intraSim.toFixed(2)} → {changed.after.intraSim.toFixed(2)} (lower = more varied);
                average closeness to your favorites {changed.before.meanRel.toFixed(2)} → {changed.after.meanRel.toFixed(2)}.
              </p>
              {changed.left.length > 0 && (
                <p className="dim">Left the list: {changed.left.map((p) => `“${p.rec.title}”`).join(", ")}.</p>
              )}
            </div>
          )}
          <ol className="result-list">
            {rec.result.picks.map((p) => (
              <ResultCard
                key={p.idx}
                pick={p}
                seeds={rec.seeds}
                manifest={rec.manifest!}
                recs={rec.recs}
                selected={app.selected === p.idx}
                showRankChange={app.variety > 0}
                onSelect={() => setState({ selected: p.idx })}
                onCompare={() => { setState({ selected: p.idx }); navigate("/explore", { ...stateParams(), sel: p.idx }); }}
                onHide={() => hideSong({ idx: p.idx, title: p.rec.title, artist: p.rec.artist, version: rec.manifest!.version })}
              />
            ))}
          </ol>
        </section>
      )}
      {app.submitted && !rec.loading && !rec.result && !rec.error && rec.unusable.length === 0 && app.seeds.length > 0 && (
        <p className="empty">Loading recommendations…</p>
      )}

      {hidden.length > 0 && (
        <details className="hidden-mgr">
          <summary>Hidden in this browser ({hidden.length})</summary>
          <p className="dim">Stored only on this device. Hidden songs never appear in results.</p>
          <ul>
            {hidden.map((h) => (
              <li key={h.idx}>
                {h.title} — {h.artist} <button type="button" className="btn-link" onClick={() => unhideSong(h.idx)}>Unhide</button>
              </li>
            ))}
          </ul>
          <button type="button" className="btn-link" onClick={clearHidden}>Unhide all</button>
        </details>
      )}
    </div>
  );
}
