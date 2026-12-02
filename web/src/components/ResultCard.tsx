import { useState } from "react";
import { explain } from "../lib/explain";
import type { Pick } from "../lib/recommend";
import type { Manifest, RecordRow } from "../lib/types";
import { CompareChart } from "./CompareChart";
import { PreviewButton, PreviewPanel, usePreview } from "./Preview";
import { TierBadges } from "./TierBadges";

interface Props {
  pick: Pick;
  seeds: RecordRow[];
  manifest: Manifest;
  recs: Map<number, RecordRow>;
  selected: boolean;
  showRankChange: boolean;
  onSelect: () => void;
  onCompare: () => void;
  onHide: () => void;
}

export function listenLinks(r: RecordRow) {
  const q = encodeURIComponent(`${r.artist} ${r.title}`);
  const links: { href: string; label: string; kind: "direct" | "search" | "info" }[] = [];
  if (r.url) {
    let host = "";
    try {
      host = new URL(r.url).hostname.replace(/^www\./, "");
    } catch {
      host = "external page";
    }
    links.push({ href: r.url, label: `Direct page for this recording (${host}, listed on MusicBrainz)`, kind: "direct" });
  }
  links.push({ href: `https://listenbrainz.org/player/?recording_mbids=${r.mbid}`, label: "ListenBrainz player — looks up this exact recording ID", kind: "direct" });
  links.push({ href: `https://www.youtube.com/results?search_query=${q}`, label: "Search YouTube for title + artist (may show other versions)", kind: "search" });
  links.push({ href: `https://musicbrainz.org/recording/${r.mbid}`, label: "MusicBrainz recording page (credits, releases)", kind: "info" });
  return links;
}

export function ResultCard({ pick, seeds, manifest, recs, selected, showRankChange, onSelect, onCompare, onHide }: Props) {
  const [open, setOpen] = useState(false);
  const [listen, setListen] = useState(false);
  const r = pick.rec;
  const preview = usePreview(r);
  const ex = explain(pick, seeds, manifest);
  let change: { cls: string; text: string; why: string } | null = null;
  if (showRankChange) {
    const other = pick.redundantWith !== null ? recs.get(pick.redundantWith) : undefined;
    if (pick.closeRank === null) change = { cls: "new", text: "New", why: `Not in the closest-matches list. Added because it is less similar to songs already picked (max similarity ${pick.redundancy.toFixed(2)}).` };
    else if (pick.closeRank > pick.rank) change = { cls: "up", text: `▲ ${pick.closeRank - pick.rank}`, why: `Moved up from #${pick.closeRank}: it adds variety relative to the songs above it.` };
    else if (pick.closeRank < pick.rank) change = { cls: "down", text: `▼ ${pick.rank - pick.closeRank}`, why: `Moved down from #${pick.closeRank}${other ? `: similar to “${other.title}” already listed (similarity ${pick.redundancy.toFixed(2)})` : ""}.` };
    else change = { cls: "same", text: "=", why: "Same position as in the closest-matches list." };
  }
  return (
    <li className={`result${selected ? " selected" : ""}`} data-testid="result" data-idx={r.idx} data-artist={r.artistKey} onClick={onSelect}>
      <div className="result-rank" aria-hidden="true">{pick.rank}</div>
      <div className="result-body">
        <div className="result-head">
          <div className="result-titles">
            <h3 className="result-title">{r.title}</h3>
            <p className="result-artist">
              {r.artist}
              {r.year ? <span className="dim"> · {r.year}</span> : null}
              {r.version ? <span className="version"> · {r.version}</span> : null}
            </p>
          </div>
          {change && (
            <span className={`rank-change ${change.cls}`} title={change.why} aria-label={change.why}>{change.text}</span>
          )}
        </div>
        <p className="result-match">
          Matched to <strong>“{ex.seed.title}”</strong>
          {ex.supporting.length > 1 && <span className="dim"> · also near {ex.supporting.slice(1).map((s) => `“${s.rec.title}”`).join(", ")}</span>}
        </p>
        <div className="result-meta">
          <TierBadges tier={r.tier} compact />
          <span className="closeness" title="Closeness in the model's feature space relative to other candidates (not a probability of liking).">
            <span className="closeness-bar"><span style={{ width: `${Math.round(Math.min(1, pick.rel) * 100)}%` }} /></span>
            <span className="closeness-label">closeness</span>
          </span>
        </div>
        <div className="result-actions" onClick={(e) => e.stopPropagation()}>
          <PreviewButton p={preview} />
          <button type="button" className="btn-small" aria-expanded={open} onClick={() => { setOpen(!open); onSelect(); }} data-testid="why-button">
            Why this song?
          </button>
          <button type="button" className="btn-small" onClick={onCompare} data-testid="compare-button">Compare</button>
          <div className="listen">
            <button type="button" className="btn-small" aria-expanded={listen} aria-haspopup="true" onClick={() => setListen(!listen)}>Listen ▾</button>
            {listen && (
              <ul className="listen-menu">
                {listenLinks(r).map((l) => (
                  <li key={l.href}>
                    <a href={l.href} target="_blank" rel="noopener noreferrer" className={`listen-${l.kind}`}>
                      <span className="listen-kind">{l.kind === "direct" ? "Exact recording" : l.kind === "search" ? "Search" : "Info"}</span> {l.label}
                    </a>
                  </li>
                ))}
              </ul>
            )}
          </div>
          <button type="button" className="btn-small btn-ghost" onClick={onHide} title="Hide this song from future results in this browser" data-testid="hide-button">
            Already know / Hide
          </button>
        </div>
        <PreviewPanel p={preview} />
        {open && (
          <div className="why" data-testid="why-panel">
            <p className="why-headline">{ex.headline}</p>
            <ul className="why-facts">
              {ex.method && <li><span className="fact-k">Evidence used</span> {ex.method.label}</li>}
              {ex.tempo && <li><span className="fact-k">Tempo</span> {ex.tempo}</li>}
              {ex.key && <li><span className="fact-k">Key</span> {ex.key}</li>}
              {ex.sharedTags.length > 0 && <li><span className="fact-k">Shared MusicBrainz tags</span> {ex.sharedTags.join(", ")}</li>}
              {ex.coListeners >= manifest.model.coFloor && (
                <li><span className="fact-k">Co-listening</span> {ex.coListeners >= 255 ? "255+" : ex.coListeners} listeners played both in {manifest.window.label}</li>
              )}
              {ex.supporting.length > 1 && (
                <li><span className="fact-k">Supported by</span> {ex.supporting.map((s) => `“${s.rec.title}” (${s.sim.toFixed(2)})`).join(", ")}</li>
              )}
              {change && <li><span className="fact-k">Ranking</span> {change.why}</li>}
              {ex.notes.map((n) => <li key={n} className="note">{n}</li>)}
            </ul>
            {ex.features.length > 0 && <CompareChart features={ex.features} seedLabel={ex.seed.title} pickLabel={r.title} />}
          </div>
        )}
      </div>
    </li>
  );
}
