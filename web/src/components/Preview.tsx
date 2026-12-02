import { useEffect, useRef, useState, type SyntheticEvent } from "react";
import { APPLE_MUSIC_BADGE, appleMusicSearchUrl, lookupPreview, type PreviewMatch, type PreviewResult } from "../lib/preview";
import type { RecordRow } from "../lib/types";

export interface PreviewHandle {
  rec: RecordRow;
  open: boolean;
  result: PreviewResult | null; // null while looking up
  toggle: () => void;
  retry: () => void;
}

/** Looks the preview up only after the listener opens it (Apple's API is rate-limited; nothing is prefetched). */
export function usePreview(rec: RecordRow): PreviewHandle {
  const [open, setOpen] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [result, setResult] = useState<PreviewResult | null>(null);
  useEffect(() => {
    if (!open) return;
    let live = true;
    setResult(null);
    lookupPreview({ title: rec.title, artist: rec.artist, version: rec.version }).then((r) => { if (live) setResult(r); });
    return () => { live = false; };
  }, [open, attempt, rec.title, rec.artist, rec.version]);
  return { rec, open, result, toggle: () => setOpen((o) => !o), retry: () => setAttempt((a) => a + 1) };
}

export function PreviewButton({ p }: { p: PreviewHandle }) {
  return (
    <button
      type="button"
      className="btn-small btn-preview"
      aria-expanded={p.open}
      onClick={(e) => { e.stopPropagation(); p.toggle(); }}
      title="Play a 30-second preview, looked up on Apple's iTunes by title and artist"
      data-testid="preview-button"
    >
      {p.open ? "Close preview" : (<><svg aria-hidden="true" width="10" height="10" viewBox="0 0 10 10" className="play-icon"><path d="M2 1 L9 5 L2 9 Z" /></svg> Preview</>)}
    </button>
  );
}

/** One preview plays at a time. */
function pauseOthers(e: SyntheticEvent<HTMLAudioElement>) {
  document.querySelectorAll("audio").forEach((a) => { if (a !== e.currentTarget) a.pause(); });
}

function Found({ m }: { m: PreviewMatch }) {
  const ref = useRef<HTMLAudioElement>(null);
  const [problem, setProblem] = useState<"blocked" | "failed" | null>(null);
  // Start playing right away; some browsers (Safari) block that after a lookup, so say how to start it instead.
  useEffect(() => {
    setProblem(null);
    ref.current?.play().catch((e: unknown) => {
      const name = (e as { name?: string })?.name;
      if (name === "NotAllowedError") setProblem("blocked");
      else if (name === "NotSupportedError") setProblem("failed");
    });
  }, [m.previewUrl]);
  return (
    <div className="preview-found">
      {m.artwork && <img className="preview-art" src={m.artwork} alt={`Cover of ${m.album ?? m.title} (from iTunes)`} width={56} height={56} />}
      <div className="preview-main">
        <p className="preview-what">
          <strong>“{m.title}”</strong> · {m.artist}
          {m.album && <span className="dim"> · {m.album}{m.year ? ` (${m.year})` : ""}</span>}
        </p>
        <audio ref={ref} className="preview-audio" controls preload="auto" src={m.previewUrl} data-testid="preview-audio"
          onPlay={(e) => { setProblem(null); pauseOthers(e); }} onError={() => setProblem("failed")}>
          Your browser can't play this preview.
        </audio>
        {problem === "blocked" && <p className="preview-hint">Press play on the player to start the preview.</p>}
        {problem === "failed" && <p className="preview-hint">This preview didn't load. Use the Apple Music link or <strong>Listen ▾</strong>.</p>}
        <p className="preview-credit">
          30-second preview provided courtesy of iTunes. Matched by title and artist{m.versionNote ? `; ${m.versionNote}` : ""}.
        </p>
      </div>
      <a className="preview-badge" href={m.storeUrl} target="_blank" rel="noopener noreferrer" data-testid="preview-store">
        <img src={APPLE_MUSIC_BADGE} alt="Listen on Apple Music" width={141} height={41} />
      </a>
    </div>
  );
}

export function PreviewPanel({ p }: { p: PreviewHandle }) {
  if (!p.open) return null;
  const r = p.result;
  return (
    <div className="preview" data-testid="preview-panel" onClick={(e) => e.stopPropagation()}>
      <div aria-live="polite">
        {!r && <p className="preview-status" aria-busy="true">Finding a 30-second preview of “{p.rec.title}”…</p>}
        {r?.status === "none" && (
          <p className="preview-status">
            No preview: Apple's iTunes catalog has no song matching “{p.rec.title}” by {p.rec.artist}, and the app won't play a
            different song instead. <strong>Listen ▾</strong> has other ways to hear it.
          </p>
        )}
        {r?.status === "unsupported" && (
          <p className="preview-status">
            Previews can't load in iPhone browsers: Apple sends its preview search to the Music app instead of answering web pages.
            They work on computers, Android phones and iPads.{" "}
            <a href={appleMusicSearchUrl(p.rec)} target="_blank" rel="noopener noreferrer">Search Apple Music for “{p.rec.title}”</a> (title + artist search).
          </p>
        )}
        {r?.status === "error" && (
          <p className="preview-status">
            {r.message} <button type="button" className="btn-link" onClick={p.retry}>Try again</button>
            {" · "}<a href={appleMusicSearchUrl(p.rec)} target="_blank" rel="noopener noreferrer">Search Apple Music instead</a> (title + artist search)
          </p>
        )}
      </div>
      {r?.status === "found" && <Found m={r.match} />}
    </div>
  );
}

/** Button and panel together, for places with one song at a time (the Explore comparison panel). */
export function PreviewInline({ rec }: { rec: RecordRow }) {
  const p = usePreview(rec);
  return (
    <div className="preview-inline">
      <PreviewButton p={p} />
      <PreviewPanel p={p} />
    </div>
  );
}
