import { useCallback, useEffect, useRef, useState } from "react";
import { useManifest } from "../hooks/useRecommendations";
import { useFindings } from "../hooks/useFindings";
import { navigate, useRoute } from "../lib/router";
import { deckKey, elapsedMs, fmtClock, loadTimer, openChannel, saveTimer, toggleFullscreen, type DeckChannel, type TimerState } from "./channel";
import { clampSlide, ScaledStage } from "./Deck";
import { fmtSec, SLIDES, SlideFrame, type SlideCtx } from "./slides";

const TALK_SECONDS = 7 * 60;

export function Presenter() {
  const route = useRoute();
  const { manifest } = useManifest();
  const { findings } = useFindings();
  const [slide, setSlide] = useState(() => clampSlide(Number(route.params.get("s") ?? 1) - 1));
  const [timer, setTimer] = useState<TimerState>(() => loadTimer());
  const [now, setNow] = useState(Date.now());
  const chan = useRef<DeckChannel | null>(null);
  const slideRef = useRef(slide);
  slideRef.current = slide;

  const go = useCallback((n: number, broadcast = true) => {
    const c = clampSlide(n);
    setSlide(c);
    navigate("/presenter", { s: c + 1 }, true);
    if (broadcast) chan.current?.post({ type: "goto", slide: c });
  }, []);

  useEffect(() => {
    const c = openChannel((m) => {
      if (m.type === "goto" || m.type === "state") go(m.slide, false);
    });
    chan.current = c;
    c.post({ type: "hello" });
    return () => c.close();
  }, [go]);

  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), 500);
    return () => clearInterval(id);
  }, []);

  const updateTimer = (t: TimerState) => {
    setTimer(t);
    saveTimer(t);
  };
  const running = timer.startedAt !== null;
  const toggleTimer = () =>
    updateTimer(running ? { startedAt: null, accumulated: elapsedMs(timer) } : { startedAt: Date.now(), accumulated: timer.accumulated });
  const resetTimer = () => updateTimer({ startedAt: null, accumulated: 0 });

  const openAudience = () => {
    window.open(`#/presentation?s=${slideRef.current + 1}`, "music-explorer-audience");
  };

  useEffect(() => {
    const on = (e: KeyboardEvent) => {
      const a = deckKey(e);
      if (!a) return;
      e.preventDefault();
      if (a === "next") go(slideRef.current + 1);
      else if (a === "prev") go(slideRef.current - 1);
      else if (a === "first") go(0);
      else if (a === "last") go(SLIDES.length - 1);
      else if (a === "fullscreen") toggleFullscreen();
    };
    window.addEventListener("keydown", on);
    return () => window.removeEventListener("keydown", on);
  }, [go]);

  useEffect(() => {
    document.title = `Presenter · ${slide + 1}/${SLIDES.length} · Music Explorer`;
  }, [slide]);

  const s = SLIDES[slide];
  const next = SLIDES[slide + 1];
  const el = elapsedMs(timer, now);
  const elS = Math.floor(el / 1000);
  const status = !running && el === 0 ? "Timer not started" : elS < s.start ? "Ahead of plan" : elS > s.end ? `Behind: this slide was due to end at ${fmtSec(s.end)}` : "On time";
  const ctxStage: SlideCtx = { findings, manifest, mode: "thumb" };

  return (
    <div className="presenter" data-testid="presenter">
      <header className="pr-head">
        <div className="pr-timer">
          <span className={`pr-clock ${elS > TALK_SECONDS ? "over" : ""}`} aria-live="off" data-testid="presenter-timer">{fmtClock(el)}</span>
          <span className="pr-of">/ {fmtSec(TALK_SECONDS)}</span>
          <button onClick={toggleTimer} data-testid="timer-toggle">{running ? "Pause" : el ? "Resume" : "Start"}</button>
          <button onClick={resetTimer} data-testid="timer-reset">Reset</button>
        </div>
        <div className="pr-status" role="status">
          <strong>Slide {slide + 1}/{SLIDES.length}</strong> · planned {fmtSec(s.start)}–{fmtSec(s.end)} · <span className="pr-cue">{status}</span>
        </div>
        <div className="pr-actions">
          <button onClick={() => go(slide - 1)} disabled={slide === 0}>‹ Back</button>
          <button onClick={() => go(slide + 1)} disabled={slide === SLIDES.length - 1} className="pr-next-btn">Next ›</button>
          <button onClick={openAudience} title="Opens or focuses the projector window">Open audience window</button>
        </div>
      </header>
      <div className="pr-body">
        <section className="pr-current" aria-label="Current slide">
          <h2 className="pr-label">Now: {s.title}</h2>
          <div className="pr-stage" inert>
            <ScaledStage><SlideFrame index={slide} ctx={ctxStage} /></ScaledStage>
          </div>
        </section>
        <section className="pr-notes" aria-label="Speaker notes">
          <h2 className="pr-label">Notes</h2>
          <ul data-testid="presenter-notes">
            {s.notes.map((n, i) => <li key={i}>{n}</li>)}
          </ul>
        </section>
        <section className="pr-next" aria-label="Next slide">
          <h2 className="pr-label">Next: {next ? next.title : "End of talk"}</h2>
          {next && (
            <div className="pr-stage pr-stage-small" inert>
              <ScaledStage><SlideFrame index={slide + 1} ctx={ctxStage} /></ScaledStage>
            </div>
          )}
          <ol className="pr-plan">
            {SLIDES.map((x, i) => (
              <li key={x.id} className={i === slide ? "now" : ""}>
                <button onClick={() => go(i)}>{fmtSec(x.start)} {x.title}</button>
              </li>
            ))}
          </ol>
        </section>
      </div>
      <p className="pr-help">Keys: → / Space next · ← back · Home / End · F fullscreen. The projector window never shows these notes.</p>
    </div>
  );
}
