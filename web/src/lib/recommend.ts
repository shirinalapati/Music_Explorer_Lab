// Multi-seed ranking, diversity re-ranking and per-pair similarity for the browser.
// The exact rules are documented on the Methods page and in docs/methods.md.
import type { Manifest, Neighbor, RecordRow } from "./types";
import { TIER_AUDIO } from "./types";

export interface SeedInput {
  rec: RecordRow;
  nbrs: Neighbor[];
  method: number;
}

export interface RankOptions {
  differentArtists: boolean;
  variety: number; // slider 0..1 (0 = closest matches)
  hidden: Set<number>;
  n: number;
}

export interface Candidate {
  idx: number;
  rec: RecordRow;
  sims: (number | null)[]; // closeness to each seed (null = not among that seed's neighbors)
  cos: number[]; // shared listeners with each seed (0 = n/a)
  best: number; // index of the closest seed
  rel: number; // relevance = best closeness + bonus * second-best closeness
}

export interface Pick extends Candidate {
  rank: number;
  objective: number;
  redundancy: number;
  redundantWith: number | null;
  closeRank: number | null;
}

export interface Removed {
  seeds: number;
  sameSong: number;
  hidden: number;
  sameArtist: number;
}

export interface RankResult {
  picks: Pick[];
  pool: Candidate[];
  removed: Removed;
  shortfall: string | null;
  lambda: number;
}

export const MAX_LAMBDA = 0.8;

// ------------------------------------------------------------------ acoustic vectors
const FIFTHS = [0, 7, 2, 9, 4, 11, 6, 1, 8, 3, 10, 5]; // pitch class -> position on circle of fifths

export function keyIndex(m: Manifest): number {
  return m.features.findIndex((f) => f.key === "key");
}

/** Standardized acoustic vector (NaN = unknown). Same transform as pipeline/model_content.py. */
export function zVector(rec: RecordRow, m: Manifest): Float64Array | null {
  if (!(rec.tier & TIER_AUDIO)) return null;
  const dims: number[] = [];
  m.features.forEach((f, i) => {
    if (!f.z) return;
    const x = rec.feats[i];
    if (x === null || x === undefined) {
      dims.push(NaN);
      return;
    }
    let v = x;
    if (f.z.transform === "log2") v = Math.log2(Math.max(v, 1e-6));
    else if (f.z.transform === "log1p") v = Math.log1p(Math.max(v, 0));
    else if (f.z.transform === "logit") {
      const p = Math.min(Math.max(v, 1e-4), 1 - 1e-4);
      v = Math.log(p / (1 - p));
    }
    let z = (v - f.z.center) / f.z.spread;
    z = Math.max(-4, Math.min(4, z));
    dims.push(z * f.z.weight);
  });
  const ki = keyIndex(m);
  const code = ki >= 0 ? rec.feats[ki] : null;
  if (code === null || code === undefined) {
    dims.push(NaN, NaN, NaN);
  } else {
    const pc = Math.floor(code / 2), minor = code % 2 === 1;
    const relMajor = minor ? (pc + 3) % 12 : pc; // A minor shares C major's position
    const ang = (2 * Math.PI * FIFTHS[relMajor]) / 12;
    dims.push(Math.cos(ang) * m.keyWeight, Math.sin(ang) * m.keyWeight, (minor ? -1 : 1) * m.modeWeight);
  }
  return Float64Array.from(dims);
}

export function zDistance(a: Float64Array, b: Float64Array): number {
  let s = 0, n = 0;
  for (let i = 0; i < a.length; i++) {
    const d = a[i] - b[i];
    if (Number.isNaN(d)) continue;
    s += d * d;
    n++;
  }
  if (n === 0) return Infinity;
  return Math.sqrt((s * a.length) / n);
}

function jaccard(a: number[], b: number[]): number {
  if (!a.length || !b.length) return 0;
  const sa = new Set(a);
  let inter = 0;
  for (const x of b) if (sa.has(x)) inter++;
  return inter / (sa.size + b.length - inter);
}

export class PairSim {
  private cache = new Map<number, Float64Array | null>();
  constructor(private m: Manifest) {}
  vec(r: RecordRow): Float64Array | null {
    if (!this.cache.has(r.idx)) this.cache.set(r.idx, zVector(r, this.m));
    return this.cache.get(r.idx) ?? null;
  }
  /** Similarity between two songs in 0..1 used for redundancy (variety) and the map. */
  sim(a: RecordRow, b: RecordRow): number {
    if (a.sg === b.sg) return 1;
    const va = this.vec(a), vb = this.vec(b);
    let s: number;
    if (va && vb) s = Math.exp(-zDistance(va, vb) / this.m.simTau);
    else s = 0.8 * jaccard(a.tags, b.tags);
    if (a.artistKey === b.artistKey) s = Math.max(s, 0.9);
    return s;
  }
}

// ------------------------------------------------------------------ candidate pool
export function buildPool(seeds: SeedInput[], recs: Map<number, RecordRow>, opts: RankOptions, m: Manifest) {
  const seedIdx = new Set(seeds.map((s) => s.rec.idx));
  const seedSg = new Set(seeds.map((s) => s.rec.sg));
  const seedArtists = new Set(seeds.map((s) => s.rec.artistKey));
  const removed: Removed = { seeds: 0, sameSong: 0, hidden: 0, sameArtist: 0 };
  const cands = new Map<number, Candidate>();
  seeds.forEach((s, si) => {
    for (const nb of s.nbrs) {
      const rec = recs.get(nb.idx);
      if (!rec) continue;
      let c = cands.get(nb.idx);
      if (!c) {
        c = { idx: nb.idx, rec, sims: seeds.map(() => null), cos: seeds.map(() => 0), best: si, rel: 0 };
        cands.set(nb.idx, c);
      }
      c.sims[si] = Math.max(c.sims[si] ?? 0, nb.sim);
      c.cos[si] = Math.max(c.cos[si], nb.co);
    }
  });
  const pool: Candidate[] = [];
  for (const c of cands.values()) {
    if (seedIdx.has(c.idx)) { removed.seeds++; continue; }
    if (seedSg.has(c.rec.sg)) { removed.sameSong++; continue; }
    if (opts.hidden.has(c.idx)) { removed.hidden++; continue; }
    if (opts.differentArtists && seedArtists.has(c.rec.artistKey)) { removed.sameArtist++; continue; }
    const ordered = c.sims.map((v, i) => [v ?? -1, i] as [number, number]).sort((a, b) => b[0] - a[0]);
    c.best = ordered[0][1];
    const second = ordered.length > 1 && ordered[1][0] > 0 ? ordered[1][0] : 0;
    c.rel = ordered[0][0] + m.model.multiSeedBonus * second;
    pool.push(c);
  }
  pool.sort((a, b) => b.rel - a.rel || a.idx - b.idx);
  return { pool, removed };
}

// ------------------------------------------------------------------ greedy diversity re-ranking
export function rerank(pool: Candidate[], nSeeds: number, opts: RankOptions, ps: PairSim): { picks: Pick[]; lambda: number } {
  const lambda = MAX_LAMBDA * Math.max(0, Math.min(1, opts.variety));
  const quota = Math.ceil(opts.n / Math.max(1, nSeeds));
  const artistCap = opts.differentArtists ? 1 : 2;
  const picks: Pick[] = [];
  const usedSg = new Set<number>();
  const artistCount = new Map<number, number>();
  const seedCount = new Array(nSeeds).fill(0);
  const remaining = pool.slice();
  while (picks.length < opts.n) {
    let bestI = -1, bestObj = -Infinity, bestRed = 0, bestWith: number | null = null;
    for (let i = 0; i < remaining.length; i++) {
      const c = remaining[i];
      if (usedSg.has(c.rec.sg)) continue;
      if ((artistCount.get(c.rec.artistKey) ?? 0) >= artistCap) continue;
      let red = 0, redWith: number | null = null;
      for (const p of picks) {
        const s = ps.sim(c.rec, p.rec);
        if (s > red) { red = s; redWith = p.idx; }
      }
      let obj = (1 - lambda) * c.rel - lambda * red;
      if (seedCount[c.best] >= quota) obj -= 10; // soft per-seed quota keeps each taste represented
      if (obj > bestObj) { bestObj = obj; bestI = i; bestRed = red; bestWith = redWith; }
    }
    if (bestI < 0) break;
    const c = remaining.splice(bestI, 1)[0];
    usedSg.add(c.rec.sg);
    artistCount.set(c.rec.artistKey, (artistCount.get(c.rec.artistKey) ?? 0) + 1);
    seedCount[c.best]++;
    picks.push({ ...c, rank: picks.length + 1, objective: bestObj, redundancy: bestRed, redundantWith: bestWith, closeRank: null });
  }
  return { picks, lambda };
}

export function recommend(seeds: SeedInput[], recs: Map<number, RecordRow>, opts: RankOptions, m: Manifest, ps: PairSim): RankResult {
  const { pool, removed } = buildPool(seeds, recs, opts, m);
  const { picks, lambda } = rerank(pool, seeds.length, opts, ps);
  if (opts.variety > 0) {
    const close = rerank(pool, seeds.length, { ...opts, variety: 0 }, ps).picks;
    const pos = new Map(close.map((p) => [p.idx, p.rank]));
    for (const p of picks) p.closeRank = pos.get(p.idx) ?? null;
  } else {
    for (const p of picks) p.closeRank = p.rank;
  }
  let shortfall: string | null = null;
  if (picks.length < opts.n) {
    const parts: string[] = [];
    if (removed.sameArtist) parts.push(`${removed.sameArtist} by your favorites' artists (Different artists only)`);
    if (removed.hidden) parts.push(`${removed.hidden} you hid`);
    if (removed.sameSong) parts.push(`${removed.sameSong} other versions of your favorites`);
    shortfall = `Only ${picks.length} distinct songs passed your filters from ${pool.length + removed.sameArtist + removed.hidden + removed.sameSong} neighbors` +
      (parts.length ? ` (removed: ${parts.join(", ")}).` : ".") + " Add another favorite or relax a filter for more.";
  }
  return { picks, pool, removed, shortfall, lambda };
}

/** Summary statistics used by the "What changed" panel. */
export function listStats(picks: Pick[], ps: PairSim) {
  const artists = new Set(picks.map((p) => p.rec.artistKey)).size;
  const meanRel = picks.length ? picks.reduce((s, p) => s + p.rel, 0) / picks.length : 0;
  let pairs = 0, simSum = 0;
  for (let i = 0; i < picks.length; i++)
    for (let j = i + 1; j < picks.length; j++) {
      simSum += ps.sim(picks[i].rec, picks[j].rec);
      pairs++;
    }
  return { artists, meanRel, intraSim: pairs ? simSum / pairs : 0 };
}
