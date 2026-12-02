import { useEffect } from "react";
import { useManifest } from "../hooks/useRecommendations";
import { useFindings } from "../hooks/useFindings";
import { SLIDES, SlideFrame, type SlideCtx } from "./slides";

/** One slide per page at 16:9, for printing or saving a PDF backup. Speaker notes are not printed. */
export function PrintDeck() {
  const { manifest } = useManifest();
  const { findings, error } = useFindings();
  const ctx: SlideCtx = { findings, manifest, mode: "print" };
  useEffect(() => {
    document.documentElement.classList.add("print-deck");
    return () => document.documentElement.classList.remove("print-deck");
  }, []);
  return (
    <div className="print-root" data-testid="print-deck" data-ready={findings && manifest ? "1" : "0"}>
      <p className="print-hint no-print">
        {error ? `Findings could not be loaded (${error}).` : "Use your browser's Print → Save as PDF (landscape, no margins, background graphics on)."}{" "}
        <a href="#/presentation">Back to the presentation</a>
      </p>
      {SLIDES.map((s, i) => (
        <div className="print-page" key={s.id}>
          <SlideFrame index={i} ctx={ctx} />
        </div>
      ))}
    </div>
  );
}
