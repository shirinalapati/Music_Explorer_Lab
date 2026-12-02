import { useLayoutEffect, useMemo, useRef, useState } from "react";
import { Plot } from "../components/Plot";
import { useFindings } from "../hooks/useFindings";
import { fitChart, NARROW_CHART_PX } from "../lib/chartLayout";
import type { FigureSpec } from "../lib/types";

/** Width of an element, kept current with a ResizeObserver (0 until measured). */
function useWidth<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  const [width, setWidth] = useState(0);
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    setWidth(Math.round(el.clientWidth));
    if (typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(() => setWidth(Math.round(el.clientWidth)));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  return { ref, width };
}

function FigureCard({ f }: { f: FigureSpec }) {
  const [showTable, setShowTable] = useState(false);
  const { ref, width } = useWidth<HTMLElement>();
  // Re-fit only when crossing the narrow breakpoint, not on every pixel of a resize.
  const size = width === 0 ? 0 : width < NARROW_CHART_PX ? 1 : NARROW_CHART_PX;
  const fit = useMemo(() => fitChart(f.data, f.layout, size), [f, size]);
  return (
    <figure className="panel fig-card" id={`fig-${f.id}`} data-testid={`figure-${f.id}`} ref={ref}>
      <h3>Figure {f.n}. {f.title}</h3>
      <p className="dim">{f.question}</p>
      <Plot data={fit.data} layout={fit.layout} ariaLabel={f.alt} height={Math.round(380 * fit.heightScale)} />
      <figcaption>
        <p><strong>What it shows:</strong> {f.insight}</p>
        <p><strong>Why this chart:</strong> {f.why}</p>
        <p><strong>Could be misread as:</strong> {f.misleading}</p>
        {f.access && <p><strong>Accessibility:</strong> {f.access}</p>}
        <p className="visually-hidden">Text alternative: {f.alt}</p>
      </figcaption>
      <button type="button" className="btn-link" aria-expanded={showTable} onClick={() => setShowTable((s) => !s)}>
        {showTable ? "Hide" : "Show"} the numbers as a table
      </button>
      {showTable && (
        <div className="table-wrap">
          <table className="data-table">
            <caption className="visually-hidden">Data for figure {f.n}: {f.title}</caption>
            <thead><tr>{f.table.columns.map((c) => <th key={c} scope="col">{c}</th>)}</tr></thead>
            <tbody>
              {f.table.rows.map((r, i) => (
                <tr key={i}>{r.map((v, j) => <td key={j}>{v === null ? "—" : typeof v === "number" ? v.toLocaleString() : v}</td>)}</tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </figure>
  );
}

export function Findings() {
  const { findings: f, error, retry } = useFindings();
  if (error) {
    return (
      <div className="page">
        <h1>Findings</h1>
        <p className="error-box" role="alert">The analysis results could not be loaded ({error}). <button className="btn-link" onClick={retry}>Try again</button></p>
      </div>
    );
  }
  if (!f) return <div className="page"><h1>Findings</h1><p className="empty" aria-busy="true">Loading results…</p></div>;
  return (
    <div className="page findings">
      <h1>Findings</h1>
      <p className="lede">{f.question}</p>

      <section aria-labelledby="cov-h">
        <h2 id="cov-h">What the catalog actually covers</h2>
        <div className="kpis">
          {f.kpis.map((k) => (
            <div className="kpi" key={k.id} data-testid={`kpi-${k.id}`}>
              <div className="kpi-v">{k.value}</div>
              <div className="kpi-l">{k.label}</div>
              {k.note && <div className="kpi-l dim">{k.note}</div>}
            </div>
          ))}
        </div>
      </section>

      <section aria-labelledby="clean-h">
        <h2 id="clean-h">Cleaning, step by step</h2>
        <div className="table-wrap">
          <table className="data-table">
            <thead><tr><th scope="col">Step</th><th scope="col">Before</th><th scope="col">After</th><th scope="col">Why</th></tr></thead>
            <tbody>
              {f.cleaning.map((c, i) => (
                <tr key={i}>
                  <td>{c.step}</td>
                  <td>{c.before === null ? "—" : c.before.toLocaleString()}</td>
                  <td>{c.after.toLocaleString()}</td>
                  <td>{c.note}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section aria-labelledby="fig-h">
        <h2 id="fig-h">Charts</h2>
        <div className="fig-grid">
          {f.figures.map((x) => <FigureCard key={x.id} f={x} />)}
        </div>
      </section>

      <section aria-labelledby="eval-h">
        <h2 id="eval-h">Does the recommender beat a simple baseline?</h2>
        <p>{f.evaluation.split}</p>
        <div className="table-wrap">
          <table className="data-table" data-testid="model-table">
            <thead>
              <tr>
                <th scope="col">Method</th><th scope="col">Recall@{f.evaluation.k} (95% CI)</th><th scope="col">NDCG@{f.evaluation.k} (95% CI)</th>
                <th scope="col">Distinct artists in top {f.evaluation.k}</th><th scope="col">Catalog coverage</th><th scope="col">Test users</th>
              </tr>
            </thead>
            <tbody>
              {f.models.map((m) => (
                <tr key={m.model} className={m.model === f.defaultModel ? "selected" : ""}>
                  <td>{m.label}{m.model === f.defaultModel ? " (default)" : ""}</td>
                  <td>{(m.recall * 100).toFixed(2)}% ({(m.recallLo * 100).toFixed(2)}–{(m.recallHi * 100).toFixed(2)})</td>
                  <td>{m.ndcg.toFixed(4)} ({m.ndcgLo.toFixed(4)}–{m.ndcgHi.toFixed(4)})</td>
                  <td>{m.artistDiversity.toFixed(1)}</td>
                  <td>{(m.coverage * 100).toFixed(1)}%</td>
                  <td>{m.users.toLocaleString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {f.evaluation.bySupport.length > 0 && (
          <>
            <h3 className="h-small">By how much evidence the favorites have</h3>
            <div className="table-wrap">
              <table className="data-table">
                <thead><tr><th scope="col">Support level</th><th scope="col">Test users</th><th scope="col">Default: Recall@{f.evaluation.k} (95% CI)</th><th scope="col">Popularity baseline</th></tr></thead>
                <tbody>
                  {f.evaluation.bySupport.map((b) => (
                    <tr key={b.level}><td>{b.level}</td><td>{b.users.toLocaleString()}</td><td>{(b.recall * 100).toFixed(2)}% ({(b.lo * 100).toFixed(2)}–{(b.hi * 100).toFixed(2)})</td><td>{b.baseline == null ? "—" : `${(b.baseline * 100).toFixed(2)}%`}</td></tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
        <ul>{f.evaluation.notes.map((n, i) => <li key={i}>{n}</li>)}</ul>
      </section>

      {f.test && (
        <section aria-labelledby="test-h" className="panel">
          <h2 id="test-h">Pre-registered statistical test</h2>
          <p><strong>{f.test.name}.</strong> {f.test.hypothesis}</p>
          <ul>
            <li>Sample: {f.test.n}</li>
            <li>Statistic: {f.test.statistic}; {f.test.p}</li>
            <li>Effect size: {f.test.effect}; 95% CI {f.test.ci}</li>
          </ul>
          <p>{f.test.conclusion}</p>
        </section>
      )}

      {f.probes.length > 0 && (
        <section aria-labelledby="probe-h">
          <h2 id="probe-h">Smoke-test songs</h2>
          <div className="table-wrap">
            <table className="data-table">
              <thead><tr><th scope="col">Searched for</th><th scope="col">Found</th><th scope="col">Can seed?</th><th scope="col">Evidence</th><th scope="col">Duplicate entries</th><th scope="col">Note</th></tr></thead>
              <tbody>
                {f.probes.map((p) => (
                  <tr key={p.query}><td>{p.query}</td><td>{p.found}</td><td>{p.usable ? "Yes" : "No"}</td><td>{p.tier}</td><td>{p.duplicates}</td><td>{p.note}</td></tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {f.performance && (f.performance.bundle || f.performance.runs.length > 0) && (
        <section aria-labelledby="perf-h" data-testid="performance">
          <h2 id="perf-h">Measured size and speed of the served site</h2>
          {f.performance.bundle && (
            <p>
              The site serves <strong>{f.performance.bundle.records.toLocaleString()}</strong> catalog entries as{" "}
              {f.performance.bundle.files.toLocaleString()} static files ({(f.performance.bundle.bytes / 1e6).toFixed(0)} MB in total). A visitor
              downloads only the few files a search or a recommendation needs, never the whole catalog.
            </p>
          )}
          {f.performance.runs.length > 0 && (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th scope="col">Where measured</th><th scope="col">Search, median (max)</th><th scope="col">Recommendations, first time (max)</th>
                    <th scope="col">Recommendations, repeated</th><th scope="col">Test size</th>
                  </tr>
                </thead>
                <tbody>
                  {f.performance.runs.map((r) => (
                    <tr key={r.label}>
                      <td>{r.label}<br /><span className="dim">{r.server}; {r.environment}; {new Date(r.measuredUtc).toUTCString()}</span></td>
                      <td>{r.searchMedianMs.toLocaleString()} ms ({r.searchMaxMs.toLocaleString()} ms)</td>
                      <td>{r.recColdMedianMs.toLocaleString()} ms ({r.recColdMaxMs.toLocaleString()} ms)</td>
                      <td>{r.recWarmMedianMs.toLocaleString()} ms</td>
                      <td>{r.queries} searches, {r.sets} favorite sets</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <p className="dim">Times are measured in a real browser from clicking to seeing results, including downloading the needed files. Search time includes the 120 ms pause the search box waits after the last keystroke.</p>
        </section>
      )}

      <section aria-labelledby="lim-h">
        <h2 id="lim-h">Limits, in plain language</h2>
        <ul>{f.limits.map((l, i) => <li key={i}>{l}</li>)}</ul>
      </section>
      <p className="dim">Results built {new Date(f.builtUtc).toUTCString()}.</p>
    </div>
  );
}
