import { describe, expect, it } from "vitest";
import { fitChart, stackPanels, wrapCategoryLabels, wrapLabel } from "../../src/lib/chartLayout";

describe("chart label wrapping", () => {
  it("leaves short labels alone and prefers breaking before a parenthesis", () => {
    expect(wrapLabel("hip hop", 16)).toBe("hip hop");
    expect(wrapLabel("alternative rock (n=22,820)", 16)).toBe("alternative rock<br>(n=22,820)");
    expect(wrapLabel("AcousticBrainz submissions (raw rows, not songs)", 34)).toBe("AcousticBrainz submissions<br>(raw rows, not songs)");
  });
  it("word-wraps when no parenthesis split fits, never exceeding the width unless a word is longer", () => {
    const w = wrapLabel("Still in MusicBrainz after following merges", 16);
    for (const line of w.split("<br>")) expect(line.length).toBeLessThanOrEqual(16);
    expect(w.replace(/<br>/g, " ")).toBe("Still in MusicBrainz after following merges");
  });
  it("wraps only horizontal category axes", () => {
    const out = wrapCategoryLabels([
      { type: "bar", orientation: "h", y: ["Distinct versions with audio (re-releases collapsed)"], x: [1] },
      { type: "bar", y: [1, 2], x: ["a long vertical category label", "b"] },
      { type: "scatter", y: ["Co-listening SVD (k=128)"], x: [0.8] },
    ], 16) as { y: unknown[] }[];
    expect(out[0].y[0]).toContain("<br>");
    expect(out[1].y).toEqual([1, 2]);
    expect(out[2].y[0]).toBe("Co-listening SVD<br>(k=128)");
  });
});

describe("narrow charts", () => {
  const two = { xaxis: { domain: [0, 0.42] }, xaxis2: { domain: [0.58, 1], anchor: "y2" }, yaxis: {}, yaxis2: { anchor: "x2" } };
  it("stacks side-by-side panels", () => {
    const s = stackPanels(two)!;
    expect((s.xaxis2 as { domain: number[] }).domain).toEqual([0, 1]);
    expect((s.yaxis as { domain: number[] }).domain).toEqual([0.6, 1]);
    expect((s.yaxis2 as { domain: number[]; anchor: string }).anchor).toBe("x2");
    expect(stackPanels({ xaxis: {} })).toBeNull();
  });
  it("keeps the designed layout when wide or unmeasured", () => {
    expect(fitChart([], two, 0).layout).toBe(two);
    expect(fitChart([], two, 900).heightScale).toBe(1);
    const n = fitChart([], two, 300);
    expect(n.heightScale).toBeGreaterThan(1);
    expect((n.layout.font as { size: number }).size).toBe(12);
  });
});

describe("height for wrapped labels", () => {
  const funnel = [{ type: "bar", orientation: "h", x: [1, 2, 3, 4, 5],
    y: ["Served with measured audio (popularity budget)", "Distinct versions with audio (re-releases collapsed)",
      "Still in MusicBrainz after following merges", "Distinct recording IDs measured", "AcousticBrainz submissions (raw rows, not songs)"] }];
  it("grows a narrow chart so multi-line labels have room", () => {
    expect(fitChart(funnel, {}, 300).heightScale).toBeGreaterThan(1.1);
  });
  it("wraps a long x-axis title on narrow charts only", () => {
    const layout = { xaxis: { title: { text: "Median tempo (BPM), 95% CI" } } };
    const narrowTitle = (fitChart([], layout, 300).layout.xaxis as { title: { text: string } }).title.text;
    expect(narrowTitle).toContain("<br>");
    expect(fitChart([], layout, 900).layout).toBe(layout);
  });
});
