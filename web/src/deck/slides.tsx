// The 7-minute talk: six content slides, a live-demo slide and a closing Q&A slide.
// Every number on a slide is read from findings.json / manifest.json (computed by the pipeline).
import { wrapCategoryLabels } from "../lib/chartLayout";
import type { ReactNode } from "react";
import { Plot } from "../components/Plot";
import { PUBLIC_URL, TALK_DATE } from "../config";
import type { FigureSpec, Findings, Manifest } from "../lib/types";

export type SlideMode = "stage" | "print" | "thumb";

export interface SlideCtx {
  findings: Findings | null;
  manifest: Manifest | null;
  mode: SlideMode;
  demo?: { open: () => void; empty: () => void; resume: (() => void) | null };
}

export interface SlideDef {
  id: string;
  title: string;
  start: number; // seconds into the talk
  end: number;
  notes: string[];
  render: (ctx: SlideCtx) => ReactNode;
}

const fig = (f: Findings | null, id: string): FigureSpec | undefined => f?.figures.find((x) => x.id === id);
const kpi = (f: Findings | null, id: string) => f?.kpis.find((k) => k.id === id);
/** First sentence of a figure insight: projected captions must fit under the chart. */
const firstSentence = (s: string) => {
  const i = s.indexOf(". ");
  return i > 0 ? s.slice(0, i + 1) : s;
};
/** Three limits fit the slide: data age, who the listeners are, and what "similar" means. */
function deckLimits(f: Findings | null): string[] {
  const all = f?.limits ?? [];
  const similar = all.find((l) => l.startsWith("“Similar”"));
  return [all[0], all[1], similar].filter((l): l is string => !!l);
}
function vizCaption(f: Findings | null, spec: FigureSpec): string {
  const g = f?.genreTest;
  if (spec.id !== "genre" || !g) return firstSentence(spec.insight);
  return `${firstSentence(spec.insight)} Genre accounts for only about ${Math.round(g.epsilon2 * 100)}% of the variation in tempo ranks (ε² = ${g.epsilon2.toFixed(3)}, a small effect).`;
}

function DeckChart({ spec, mode, height, layout, wrapLabels }: { spec?: FigureSpec; mode: SlideMode; height: number; layout?: Record<string, unknown>; wrapLabels?: boolean }) {
  if (!spec) return <div className="sl-chart-missing" style={{ height }}>Chart data not loaded.</div>;
  if (mode === "thumb") {
    return (
      <div className="sl-chart-thumb" style={{ height }} aria-hidden="true">
        <span>{spec.title}</span>
      </div>
    );
  }
  return (
    <Plot
      data={wrapLabels ? wrapCategoryLabels(spec.data, 34) : spec.data}
      layout={{
        ...spec.layout,
        font: { size: 22, color: "#14213d", family: "Inter, system-ui, sans-serif" },
        margin: { l: 90, r: 30, t: 20, b: 80 },
        ...layout,
      }}
      config={{ staticPlot: true }}
      ariaLabel={spec.alt}
      height={height}
    />
  );
}

function Foot({ n, total }: { n: number; total: number }) {
  return (
    <div className="sl-foot" aria-hidden="true">
      <span>Music Explorer · Shirin Alapati · CS 133</span>
      <span>{n} / {total}</span>
    </div>
  );
}

export const SLIDES: SlideDef[] = [
  {
    id: "problem",
    title: "The question",
    start: 0,
    end: 35,
    notes: [
      "Hi, I'm Shirin. Streaming apps say “because you liked X” but never show why.",
      "My question: when I name several songs I like, which other songs are good candidates, what makes them similar, and what do I give up when I ask for more variety?",
      "I built a website that answers it with open music data. It needs no account, so anyone here can try it with their own songs.",
      "Cue: by 0:35, move on to the data.",
    ],
    render: () => (
      <div className="sl sl-title">
        <svg className="sl-rings" viewBox="0 0 400 400" aria-hidden="true">
          {[190, 160, 130, 100, 70].map((r) => <circle key={r} cx="200" cy="200" r={r} fill="none" stroke="currentColor" strokeWidth="2" />)}
          <circle cx="200" cy="200" r="38" fill="#e8743b" />
        </svg>
        <p className="sl-kicker">CS 133 final project · {TALK_DATE}</p>
        <h1 className="sl-h1">Music Explorer</h1>
        <p className="sl-question">
          When I name several songs I like, <strong>which other songs are good candidates</strong>, <strong>what makes them similar</strong>,
          and <strong>what do I trade for more variety</strong>?
        </p>
        <p className="sl-byline">Shirin Alapati · San José State University</p>
      </div>
    ),
  },
  {
    id: "catalog",
    title: "Building a catalog of distinct recordings",
    start: 35,
    end: 85,
    notes: [
      "Three open sources: MusicBrainz says who recorded what, AcousticBrainz measured the sound, and ListenBrainz shows what people played together.",
      "I streamed the full dumps and never stored them. Each step removes something: duplicate submissions, merged IDs, and re-releases of the same take.",
      "Say the one number: the catalog counts distinct recordings, not raw rows.",
      "Cleaning rule to mention: when one recording was measured several times, I take the median of each value; missing means unknown, never zero.",
      "Cue: 1:25, go to the chart.",
    ],
    render: ({ findings, mode }) => {
      const main = kpi(findings, "catalog");
      const first = findings?.cleaning?.[0]?.before;
      const headline = first ? `From ${(first / 1e6).toFixed(1)} million measurements to one catalog` : "From raw measurements to one catalog";
      return (
        <div className="sl sl-split">
          <div className="sl-col">
            <h2 className="sl-h2">{headline}</h2>
            {main ? (
              <div className="sl-bignum">
                <span className="sl-bignum-v">{main.value}</span>
                <span className="sl-bignum-l">{main.label}</span>
              </div>
            ) : <p className="sl-body">Loading counts…</p>}
            <ul className="sl-list">
              <li><strong>MusicBrainz</strong>: who recorded what (identity, credits, years)</li>
              <li><strong>AcousticBrainz</strong>: measured tempo, key, loudness… (stopped in 2022)</li>
              <li><strong>ListenBrainz</strong>: who played what, within a recent dated window</li>
            </ul>
          </div>
          <div className="sl-col sl-col-wide">
            <DeckChart spec={fig(findings, "funnel")} mode={mode} height={560} wrapLabels
              layout={{ margin: { l: 20, r: 40, t: 10, b: 60 }, xaxis: { ...(fig(findings, "funnel")?.layout.xaxis as object | undefined), dtick: 1 } }} />
            {fig(findings, "funnel") && <p className="sl-caption">{fig(findings, "funnel")!.insight}</p>}
          </div>
        </div>
      );
    },
  },
  {
    id: "viz",
    title: "What the measurements show",
    start: 85,
    end: 130,
    notes: [
      "This chart shows what the measured features look like across the catalog, with sample sizes and uncertainty.",
      "Point out the one pattern in the caption. It is the reason tempo and key are matched with care: half-time and double-time are related, and keys sit on a circle.",
      "Cue: 2:10, ranking.",
    ],
    render: ({ findings, mode }) => {
      const spec = fig(findings, "genre") ?? fig(findings, "dance_tempo");
      return (
        <div className="sl sl-chartslide">
          <h2 className="sl-h2">{spec?.title ?? "What the measurements show"}</h2>
          <DeckChart spec={spec} mode={mode} height={520} />
          {spec && <p className="sl-caption">{vizCaption(findings, spec)}</p>}
        </div>
      );
    },
  },
  {
    id: "ranking",
    title: "How songs are ranked",
    start: 130,
    end: 170,
    notes: [
      "Each favorite gets its 40 nearest recordings in measured-sound space, or by co-listening when there is no audio.",
      "Several favorites are combined as best match plus a small bonus for matching a second favorite, so different tastes are kept instead of being averaged away.",
      "The variety control re-ranks greedily, trading closeness for being different from songs already picked.",
      "Compare with the baseline: the table shows the held-out test and its uncertainty. Say the numbers plainly; don't oversell.",
      "Cue: 2:50, switch to the demo.",
    ],
    render: ({ findings }) => {
      const rows = findings?.models ?? [];
      return (
        <div className="sl sl-split sl-split-table">
          <div className="sl-col">
            <h2 className="sl-h2">Ranking, in three steps</h2>
            <ol className="sl-steps">
              <li><strong>Neighbors per favorite</strong>: nearest recordings by measured sound, or by co-listening</li>
              <li><strong>Combine favorites</strong>: best match + 0.15 × second-best, so different tastes survive</li>
              <li><strong>Variety</strong>: each next pick trades closeness against repeating what's already listed</li>
            </ol>
          </div>
          <div className="sl-col sl-col-wide">
            <h3 className="sl-h3">Held-out test: does it beat a popularity baseline?</h3>
            {rows.length ? (
              <table className="sl-table">
                <thead><tr><th>Method</th><th>Recall@10</th><th>95% CI</th><th>Distinct artists</th></tr></thead>
                <tbody>
                  {rows.map((r) => (
                    <tr key={r.model} className={r.model === findings?.defaultModel ? "sl-hl" : ""}>
                      <td>{r.label}</td>
                      <td className="sl-num">{(r.recall * 100).toFixed(2)}%</td>
                      <td className="sl-num">{(r.recallLo * 100).toFixed(2)}–{(r.recallHi * 100).toFixed(2)}</td>
                      <td className="sl-num">{r.artistDiversity.toFixed(1)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : <p className="sl-body">Evaluation results not loaded.</p>}
            {findings?.evaluation && (
              <p className="sl-caption">
                {findings.evaluation.users.toLocaleString("en-US")} listeners: favorites are their 3 most-played songs before the test week; answers are new
                songs they played in it.{" "}
                {findings.test && (
                  <strong>
                    Default vs baseline: {findings.test.p}, {findings.test.conclusion.startsWith("Not") ? "not significant" : "significant"} (pre-registered Wilcoxon).
                  </strong>
                )}
              </p>
            )}
          </div>
        </div>
      );
    },
  },
  {
    id: "demo",
    title: "Live demo",
    start: 170,
    end: 280,
    notes: [
      "Press “Open live demo”. Three demo tracks are preloaded and results appear.",
      "Click result #1, then “Why this song?”: read the matched favorite plus tempo and key in real units.",
      "Press “Preview” on result #1 and let a few seconds play (Apple's 30-second clip), then “Close preview”.",
      "Drag the slider toward “More variety” and read the “What changed” line.",
      "Turn on “Different artists only”.",
      "Press “Explore on the map”, click a blue dot, and show the comparison chart.",
      "If there's time, take a song from the audience: “Return to presentation”, then “Empty search”.",
      "If Wi-Fi fails: run `npm run demo` on the laptop (same flow at http://localhost:4173), or press End for the cached backup slide and walk through it.",
      "Cue: back by 4:40.",
    ],
    render: ({ findings, mode, demo }) => (
      <div className="sl sl-demo">
        <h2 className="sl-h2">Live demo</h2>
        <p className="sl-body">Three songs in → ten other recordings out, each with its evidence.</p>
        {mode === "stage" && demo ? (
          <div className="sl-demo-actions">
            <button className="sl-btn sl-btn-primary" onClick={demo.open} data-testid="deck-open-demo">Open live demo</button>
            <button className="sl-btn" onClick={demo.empty} data-testid="deck-empty-demo">Empty search for your songs</button>
            {demo.resume && <button className="sl-btn" onClick={demo.resume} data-testid="deck-resume-demo">Resume where we left off</button>}
          </div>
        ) : (
          <p className="sl-url">
            <a href={`${PUBLIC_URL}#/discover`}>{PUBLIC_URL.replace(/^https:\/\//, "")}</a>
          </p>
        )}
        <p className="sl-caption">
          {findings ? "Try it yourself: no account, no sign-in. Spotify is not used for recommendations." : ""}
        </p>
      </div>
    ),
  },
  {
    id: "tradeoff",
    title: "What variety costs",
    start: 280,
    end: 335,
    notes: [
      "This is the trade-off from the question. Moving the control toward variety gives more distinct artists and less similar picks, but fewer held-out songs are recovered.",
      "Read the two endpoints from the caption, then say which default I chose and why.",
      "Cue: 5:35, limits.",
    ],
    render: ({ findings, mode }) => {
      const spec = fig(findings, "tradeoff") ?? fig(findings, "models");
      return (
        <div className="sl sl-chartslide">
          <h2 className="sl-h2">{spec?.title ?? "What variety costs"}</h2>
          <DeckChart spec={spec} mode={mode} height={520} />
          {spec && <p className="sl-caption">{firstSentence(spec.insight)}</p>}
        </div>
      );
    },
  },
  {
    id: "limits",
    title: "Limits and what I learned",
    start: 335,
    end: 380,
    notes: [
      "Be honest: AcousticBrainz stopped in 2022, so newer songs fall back to co-listening or tags, and the app labels that.",
      "ListenBrainz users chose to publish their listening, so they are not typical listeners. Listens imported from Spotify, Last.fm and the archive importer were removed before counting.",
      "Similarity is not enjoyment; the app never claims a probability that you'll like a song.",
      "Learning: most of the work was identity and cleaning, not the model.",
      "Cue: 6:20, open questions.",
    ],
    render: ({ findings }) => (
      <div className="sl sl-split">
        <div className="sl-col sl-col-wide">
          <h2 className="sl-h2">Limits</h2>
          <ul className="sl-list">
            {deckLimits(findings).map((l, i) => <li key={i}>{l}</li>)}
          </ul>
        </div>
        <div className="sl-col">
          <h2 className="sl-h2">What I learned</h2>
          <ul className="sl-list">
            <li>Most of the work is identity: which rows are really the same recording</li>
            <li>“Missing” must stay missing; a zero would invent a match</li>
            <li>A simple baseline keeps the model honest</li>
          </ul>
        </div>
      </div>
    ),
  },
  {
    id: "qa",
    title: "Questions",
    start: 380,
    end: 420,
    notes: [
      "Thank you. Questions?",
      "Likely questions: Why not Spotify? (Its terms forbid using its data for ML, and its audio-features API is closed to new apps.) How big is the catalog? (Use the number on slide 2.) How do you know it works? (Held-out test on slide 4, plus peer usability testing that is still pending.)",
    ],
    render: () => (
      <div className="sl sl-qa">
        <h2 className="sl-h1">Thank you — questions?</h2>
        <p className="sl-url"><a href={`${PUBLIC_URL}#/discover`}>{PUBLIC_URL.replace(/^https:\/\//, "")}</a></p>
        <p className="sl-body">Code, report and data sources are linked from the site's Methods page.</p>
      </div>
    ),
  },
  {
    id: "backup",
    title: "Backup: the demo as computed at build time",
    start: 170,
    end: 280,
    notes: [
      "Only if the live demo can't run. Say: “This is a saved copy of what the same demo returned when the site was built; the live site recomputes it.”",
      "Point at one row: which favorite it matched and the evidence. Then read the variety line at the bottom.",
      "Afterwards press Esc and pick slide 6, “What variety costs”.",
    ],
    render: ({ findings }) => {
      const d = findings?.demoSnapshot;
      if (!d) return <div className="sl sl-chartslide"><h2 className="sl-h2">Backup demo</h2><p className="sl-body">No cached demo in this build.</p></div>;
      return (
        <div className="sl sl-backup">
          <p className="sl-kicker">Backup · saved copy, not live</p>
          <h2 className="sl-h2">{d.set} demo tracks → ten recommendations</h2>
          <p className="sl-seeds">Favorites: {d.seeds.map((x) => `${x.title} — ${x.artist}`).join(" · ")}</p>
          <table className="sl-table sl-table-compact">
            <thead><tr><th>#</th><th>Recommended</th><th>Closest favorite</th><th>Evidence</th></tr></thead>
            <tbody>
              {d.closest.map((r, i) => (
                <tr key={i}>
                  <td>{i + 1}</td>
                  <td><strong>{r.title}</strong> — {r.artist}{r.year ? ` (${r.year})` : ""}{r.version ? ` · ${r.version}` : ""}</td>
                  <td>{r.matched.split(" — ")[0]}</td>
                  <td>{r.evidence}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="sl-caption">
            With variety at {d.variety}: {d.entered} of 10 songs change and distinct artists go from {d.artistsClosest} to {d.artistsVaried}.
            {findings?.builtUtc ? ` Saved ${findings.builtUtc.slice(0, 10)}.` : ""}
          </p>
        </div>
      );
    },
  },
];

export function SlideFrame({ index, ctx }: { index: number; ctx: SlideCtx }) {
  const s = SLIDES[index];
  return (
    <section className={`slide slide-${s.id}`} aria-label={`Slide ${index + 1} of ${SLIDES.length}: ${s.title}`} data-testid={`slide-${s.id}`}>
      {s.render(ctx)}
      <Foot n={index + 1} total={SLIDES.length} />
    </section>
  );
}

export const fmtSec = (s: number) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
