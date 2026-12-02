import { describe, expect, it } from "vitest";
import { getState, replaceFromParams, setState, stateParams } from "../../src/lib/store";

describe("app state store", () => {
  it("ignores patches that change nothing (prevents the URL <-> state sync loop)", () => {
    setState({ seeds: [3, 1, 2], submitted: true, variety: 0.4 });
    const before = getState();
    setState({ seeds: [3, 1, 2], submitted: true });
    expect(getState()).toBe(before);
  });

  it("reading back the URL it wrote is a no-op", () => {
    setState({ seeds: [10, 20, 30], submitted: true, variety: 0.25, differentArtists: true, selected: 20 });
    const before = getState();
    const q = new URLSearchParams();
    for (const [k, v] of Object.entries(stateParams())) if (v !== null) q.set(k, String(v));
    replaceFromParams(q);
    expect(getState()).toBe(before);
  });

  it("still applies real changes, including a reordered seed list", () => {
    setState({ seeds: [1, 2, 3] });
    const before = getState();
    setState({ seeds: [3, 2, 1] });
    expect(getState()).not.toBe(before);
    expect(getState().seeds).toEqual([3, 2, 1]);
  });
});
