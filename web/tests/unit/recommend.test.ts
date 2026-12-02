import { describe, expect, it } from "vitest";
import fx from "../fixtures/rank_cases.json";
import { PairSim, recommend, zVector, type SeedInput } from "../../src/lib/recommend";
import type { Manifest, RecordRow } from "../../src/lib/types";

const manifest = fx.manifest as unknown as Manifest;
const records = fx.records as unknown as RecordRow[];
const recs = new Map<number, RecordRow>(records.map((r) => [r.idx, r]));

describe("zVector matches the Python port", () => {
  for (const z of fx.zvecs) {
    it(`record ${z.idx}`, () => {
      const v = zVector(recs.get(z.idx)!, manifest)!;
      expect(v).not.toBeNull();
      z.z.forEach((x, i) => {
        if (x === null) expect(Number.isNaN(v[i])).toBe(true);
        else expect(v[i]).toBeCloseTo(x, 9);
      });
    });
  }
});

describe("recommend() reproduces pipeline/rank.py picks", () => {
  fx.cases.forEach((c, k) => {
    it(`case ${k}: ${c.seeds.length} seeds, variety ${c.variety}, differentArtists ${c.differentArtists}`, () => {
      const seeds: SeedInput[] = c.seeds.map((s, i) => ({
        rec: recs.get(s)!,
        method: 1,
        nbrs: c.nbrs[i].idx.map((idx, j) => ({ idx, sim: c.nbrs[i].sim[j], co: 0 })),
      }));
      const ps = new PairSim(manifest);
      const out = recommend(seeds, recs, { differentArtists: c.differentArtists, variety: c.variety, hidden: new Set(), n: 10 }, manifest, ps);
      expect(out.picks.map((p) => p.idx)).toEqual(c.expected);
    });
  });
});

describe("ranking rules", () => {
  const c = fx.cases[2];
  const seeds: SeedInput[] = c.seeds.map((s, i) => ({
    rec: recs.get(s)!, method: 1, nbrs: c.nbrs[i].idx.map((idx, j) => ({ idx, sim: c.nbrs[i].sim[j], co: 0 })),
  }));
  const ps = new PairSim(manifest);
  it("never returns a favorite, a favorite's song group, or two entries from one song group", () => {
    const out = recommend(seeds, recs, { differentArtists: false, variety: 0, hidden: new Set(), n: 10 }, manifest, ps);
    const seedSg = new Set(seeds.map((s) => s.rec.sg));
    const sgs = out.picks.map((p) => p.rec.sg);
    expect(out.picks.some((p) => c.seeds.includes(p.idx))).toBe(false);
    expect(sgs.some((g) => seedSg.has(g))).toBe(false);
    expect(new Set(sgs).size).toBe(sgs.length);
  });
  it("respects hidden songs and the artist cap", () => {
    const first = recommend(seeds, recs, { differentArtists: false, variety: 0, hidden: new Set(), n: 10 }, manifest, ps);
    const hide = new Set([first.picks[0].idx]);
    const out = recommend(seeds, recs, { differentArtists: true, variety: 0, hidden: hide, n: 10 }, manifest, ps);
    expect(out.picks.some((p) => hide.has(p.idx))).toBe(false);
    const arts = out.picks.map((p) => p.rec.artistKey);
    expect(new Set(arts).size).toBe(arts.length);
    const seedArts = new Set(seeds.map((s) => s.rec.artistKey));
    expect(arts.some((a) => seedArts.has(a))).toBe(false);
  });
  it("explains a shortfall instead of padding the list", () => {
    const tiny: SeedInput[] = [{ rec: seeds[0].rec, method: 1, nbrs: seeds[0].nbrs.slice(0, 3) }];
    const out = recommend(tiny, recs, { differentArtists: false, variety: 0, hidden: new Set(), n: 10 }, manifest, ps);
    expect(out.picks.length).toBeLessThan(10);
    expect(out.shortfall).toMatch(/Only \d+ distinct songs/);
  });
  it("similarity is 1 within a song group and at least 0.9 for the same artist", () => {
    const a = records[0];
    const b = { ...records[1], idx: 999, sg: a.sg, artistKey: 99 };
    expect(ps.sim(a, b)).toBe(1);
    const sameArtist = records.filter((r) => r.artistKey === 3);
    expect(ps.sim(sameArtist[0], sameArtist[1])).toBeGreaterThanOrEqual(0.9);
  });
});

import { lowerKeepAcronyms } from "../../src/lib/explain";
describe("explanation wording", () => {
  it("lowercases feature names but keeps acronyms", () => {
    expect(lowerKeepAcronyms("Spectral energy (MFCC 0)")).toBe("spectral energy (MFCC 0)");
    expect(lowerKeepAcronyms("Danceability score")).toBe("danceability score");
    expect(lowerKeepAcronyms("Tempo BPM")).toBe("tempo BPM");
  });
});

import { audioNotes } from "../../src/lib/explain";
describe("missing-audio notes say which song and why", () => {
  const base = records[0];
  const withAudio = { ...base, title: "Old Song", year: 2010, tier: 1 | 2 };
  const recentNoAudio = { ...base, title: "New Song", year: 2024, tier: 2 };
  const oldNoAudio = { ...base, title: "Rare Song", year: 1999, tier: 4 };
  const colisten = { code: 2, key: "colisten", label: "Co-listening", short: "co-listening", description: "" };
  it("is silent when both songs have measured audio", () => {
    expect(audioNotes(withAudio, withAudio, colisten)).toEqual([]);
  });
  it("names a recent pick and the 2022 end of AcousticBrainz", () => {
    expect(audioNotes(withAudio, recentNoAudio, colisten)[0]).toMatch(/“New Song” is from 2024.*stopped in 2022/);
  });
  it("names an older pick that AcousticBrainz never analyzed", () => {
    expect(audioNotes(withAudio, oldNoAudio, colisten)[0]).toMatch(/never analyzed “Rare Song”/);
  });
  it("explains what a favorite without audio is matched on instead", () => {
    const [note] = audioNotes(recentNoAudio, withAudio, colisten);
    expect(note).toMatch(/Your favorite “New Song” has no measured audio \(it is from 2024/);
    expect(note).toMatch(/what listeners played together/);
  });
});
