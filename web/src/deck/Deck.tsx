import { useCallback, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { useManifest } from "../hooks/useRecommendations";
import { useFindings } from "../hooks/useFindings";
import { navigate, useRoute } from "../lib/router";
import { getState, setDeckReturn, setState, stateParams } from "../lib/store";
import { deckKey, openChannel, toggleFullscreen, type DeckChannel } from "./channel";
import { SLIDES, SlideFrame, type SlideCtx } from "./slides";

export const STAGE_W = 1600;
export const STAGE_H = 900;

export function clampSlide(n: number) {
  return Math.max(0, Math.min(SLIDES.length - 1, Number.isFinite(n) ? n : 0));
}

/** Scales a fixed 1600×900 stage to fit its container (16:9, letterboxed). */
export function ScaledStage({ children, className }: { children: ReactNode; className?: string }) {
  const outer = useRef<HTMLDivElement>(null);
  const [scale, setScale] = useState(1);
  useLayoutEffect(() => {
    const el = outer.current;
    if (!el) return;
    const fit = () => setScale(Math.min(el.clientWidth / STAGE_W, el.clientHeight / STAGE_H) || 1);
    fit();
    const ro = new ResizeObserver(fit);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  return (
    <div ref={outer} className={`stage-outer ${className ?? ""}`}>
      <div className="stage" style={{ width: STAGE_W, height: STAGE_H, transform: `translate(-50%, -50%) scale(${scale})` }}>
        {children}
      </div>
    </div>
  );
}

export function Deck() {
  const route = useRoute();
  const { manifest } = useManifest();
  const { findings } = useFindings();
  const [slide, setSlide] = useState(() => clampSlide(Number(route.params.get("s") ?? 1) - 1));
  const [overview, setOverview] = useState(false);
  const [toast, setToast] = useState<string | null>(null);
  const chan = useRef<DeckChannel | null>(null);
  const slideRef = useRef(slide);
  slideRef.current = slide;

  // URL -> slide (direct links, back/forward)
  useEffect(() => {
    const s = route.params.get("s");
    if (s) setSlide(clampSlide(Number(s) - 1));
  }, [route.params]);

  const go = useCallback((n: number, broadcast = true) => {
    const c = clampSlide(n);
    setSlide(c);
    navigate("/presentation", { s: c + 1 }, true);
    if (broadcast) chan.current?.post({ type: "goto", slide: c });
  }, []);

  useEffect(() => {
    const c = openChannel((m) => {
      if (m.type === "goto") go(m.slide, false);
      if (m.type === "hello") c.post({ type: "state", slide: slideRef.current });
    });
    chan.current = c;
    c.post({ type: "state", slide: slideRef.current });
    return () => c.close();
  }, [go]);

  const openPresenter = useCallback(() => {
    const w = window.open(`#/presenter?s=${slideRef.current + 1}`, "music-explorer-presenter", "popup,width=1280,height=820");
    if (!w) setToast("Pop-up blocked. Open the presenter view yourself: add #/presenter to this address in a second window.");
  }, []);

  useEffect(() => {
    const on = (e: KeyboardEvent) => {
      const a = deckKey(e);
      if (!a) return;
      e.preventDefault();
      if (a === "next") go(slideRef.current + 1);
      else if (a === "prev") go(slideRef.current - 1);
      else if (a === "first") go(0);
      else if (a === "last") go(SLIDES.length - 1);
      else if (a === "overview") setOverview((o) => !o);
      else if (a === "fullscreen") toggleFullscreen();
      else if (a === "presenter") openPresenter();
    };
    window.addEventListener("keydown", on);
    return () => window.removeEventListener("keydown", on);
  }, [go, openPresenter]);

  useEffect(() => {
    document.title = `Slide ${slide + 1}: ${SLIDES[slide].title} · Music Explorer`;
  }, [slide]);

  useEffect(() => {
    if (!toast) return;
    const t = setTimeout(() => setToast(null), 8000);
    return () => clearTimeout(t);
  }, [toast]);

  const demoIndex = SLIDES.findIndex((s) => s.id === "demo");
  const prior = getState();
  const ctx: SlideCtx = {
    findings,
    manifest,
    mode: "stage",
    demo: {
      open: () => {
        const ex = manifest?.examples[0];
        setDeckReturn(demoIndex);
        if (ex) setState({ seeds: ex.seeds, submitted: true, variety: 0, differentArtists: false, selected: null });
        navigate("/discover", stateParams());
      },
      empty: () => {
        setDeckReturn(demoIndex);
        setState({ seeds: [], submitted: false, variety: 0, differentArtists: false, selected: null });
        navigate("/discover", { focus: 1 });
      },
      resume: prior.seeds.length
        ? () => {
            setDeckReturn(demoIndex);
            navigate("/discover", stateParams());
          }
        : null,
    },
  };

  return (
    <div className="deck" data-testid="deck">
      <ScaledStage>
        <SlideFrame index={slide} ctx={ctx} />
      </ScaledStage>
      <div className="deck-progress" aria-hidden="true">
        <div className="deck-progress-bar" style={{ width: `${((slide + 1) / SLIDES.length) * 100}%` }} />
      </div>
      <nav className="deck-controls" aria-label="Slide controls">
        <button onClick={() => go(slide - 1)} disabled={slide === 0} aria-label="Previous slide">‹</button>
        <span className="deck-count" aria-live="polite">{slide + 1} / {SLIDES.length}</span>
        <button onClick={() => go(slide + 1)} disabled={slide === SLIDES.length - 1} aria-label="Next slide">›</button>
        <button onClick={() => setOverview(true)} title="Overview (Esc)">Overview</button>
        <button onClick={toggleFullscreen} title="Fullscreen (F)">Fullscreen</button>
        <button onClick={openPresenter} title="Presenter view (P)" data-testid="open-presenter">Presenter</button>
        <a href="#/discover" className="deck-exit">Exit</a>
      </nav>
      {overview && (
        <div className="deck-overview" role="dialog" aria-modal="true" aria-label="All slides">
          <div className="deck-overview-head">
            <h2>All slides</h2>
            <button onClick={() => setOverview(false)}>Close (Esc)</button>
          </div>
          <ol className="deck-overview-grid">
            {SLIDES.map((s, i) => (
              <li key={s.id}>
                <button className={i === slide ? "current" : ""} onClick={() => { go(i); setOverview(false); }} aria-label={`Go to slide ${i + 1}: ${s.title}`}>
                  <span className="ov-num">{i + 1}</span>
                  <span className="ov-title">{s.title}</span>
                </button>
              </li>
            ))}
          </ol>
        </div>
      )}
      {toast && <div className="deck-toast" role="status">{toast}</div>}
    </div>
  );
}
