import { useId } from "react";
import { setState, useAppState } from "../lib/store";

export function VarietyControls() {
  const app = useAppState();
  const id = useId();
  const pct = Math.round(app.variety * 100);
  const desc = pct === 0 ? "closest matches" : pct < 40 ? "a little more variety" : pct < 75 ? "more variety" : "most variety";
  return (
    <div className="variety">
      <label className="switch">
        <input
          type="checkbox"
          checked={app.differentArtists}
          onChange={(e) => setState({ differentArtists: e.target.checked })}
          data-testid="different-artists"
        />
        <span className="switch-track" aria-hidden="true"><span className="switch-thumb" /></span>
        <span>Different artists only</span>
      </label>
      <div className="slider">
        <label htmlFor={`${id}-v`} className="slider-label">Closer matches</label>
        <input
          id={`${id}-v`}
          type="range"
          min={0}
          max={1}
          step={0.05}
          value={app.variety}
          onChange={(e) => setState({ variety: Number(e.target.value) })}
          aria-valuetext={`${pct} percent toward more variety: ${desc}`}
          data-testid="variety-slider"
        />
        <span className="slider-label" aria-hidden="true">More variety</span>
        <output htmlFor={`${id}-v`} className="slider-value">{desc}</output>
      </div>
    </div>
  );
}
