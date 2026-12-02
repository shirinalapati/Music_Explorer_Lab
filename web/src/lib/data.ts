// Static data access: everything is precomputed and sharded; nothing loads the whole catalog.
import { normText, tokens } from "./normalize";
import type { Findings, Manifest, NeighborList, RecordRow, SearchHit } from "./types";

export const DATA_BASE = `${import.meta.env.BASE_URL}data/v1/`;

async function fetchJson<T>(path: string): Promise<T> {
  const res = await fetch(DATA_BASE + path);
  if (!res.ok) throw new DataError(`Could not load ${path} (HTTP ${res.status})`, res.status);
  return (await res.json()) as T;
}

export class DataError extends Error {
  status: number;
  constructor(msg: string, status = 0) {
    super(msg);
    this.status = status;
  }
}

let manifestP: Promise<Manifest> | null = null;
export function getManifest(): Promise<Manifest> {
  if (!manifestP) {
    manifestP = fetchJson<Manifest>("manifest.json").catch((e) => {
      manifestP = null;
      throw e;
    });
  }
  return manifestP;
}

let findingsP: Promise<Findings> | null = null;
export function getFindings(): Promise<Findings> {
  if (!findingsP) {
    findingsP = fetchJson<Findings>("findings.json").catch((e) => {
      findingsP = null;
      throw e;
    });
  }
  return findingsP;
}

// ------------------------------------------------------------------ records
type RawRow = [string, string, string, number, number | null, string | null, string | null, number, number, number, number,
  (number | null)[], number[], string | null];

const recBlocks = new Map<number, Promise<RecordRow[]>>();

function loadRecBlock(b: number, blockSize: number): Promise<RecordRow[]> {
  let p = recBlocks.get(b);
  if (!p) {
    p = fetchJson<{ rows: RawRow[] }>(`rec/${b}.json`).then((j) =>
      j.rows.map((r, i) => ({
        idx: b * blockSize + i,
        mbid: r[0], title: r[1], artist: r[2], artistKey: r[3], year: r[4], version: r[5], release: r[6],
        tier: r[7], listeners: r[8], sg: r[9], method: r[10], feats: r[11], tags: r[12], url: r[13],
      })),
    );
    p.catch(() => recBlocks.delete(b));
    recBlocks.set(b, p);
  }
  return p;
}

export async function getRecords(idxs: Iterable<number>): Promise<Map<number, RecordRow>> {
  const m = await getManifest();
  const B = m.blockSize;
  const wanted = Array.from(new Set(idxs));
  const blocks = Array.from(new Set(wanted.map((i) => Math.floor(i / B))));
  const loaded = await Promise.all(blocks.map((b) => loadRecBlock(b, B)));
  const byBlock = new Map(blocks.map((b, i) => [b, loaded[i]]));
  const out = new Map<number, RecordRow>();
  for (const i of wanted) {
    const row = byBlock.get(Math.floor(i / B))?.[i % B];
    if (row) out.set(i, row);
  }
  return out;
}

export async function getRecord(idx: number): Promise<RecordRow | undefined> {
  return (await getRecords([idx])).get(idx);
}

// ------------------------------------------------------------------ neighbors (binary)
interface NbrBlock {
  offsets: Uint32Array;
  methods: Uint8Array;
  idx: Uint32Array;
  sim: Uint8Array;
  co: Uint8Array;
}
const nbrBlocks = new Map<number, Promise<NbrBlock>>();

function loadNbrBlock(b: number): Promise<NbrBlock> {
  let p = nbrBlocks.get(b);
  if (!p) {
    p = fetch(`${DATA_BASE}nbr/${b}.bin`).then(async (res) => {
      if (!res.ok) throw new DataError(`Could not load neighbors block ${b}`, res.status);
      const buf = await res.arrayBuffer();
      const dv = new DataView(buf);
      const count = dv.getUint32(0, true);
      const total = dv.getUint32(4, true);
      let o = 8;
      const offsets = new Uint32Array(buf.slice(o, o + 4 * (count + 1)));
      o += 4 * (count + 1);
      const methods = new Uint8Array(buf.slice(o, o + count));
      o += count + ((4 - (count % 4)) % 4);
      const idx = new Uint32Array(buf.slice(o, o + 4 * total));
      o += 4 * total;
      const sim = new Uint8Array(buf.slice(o, o + total));
      o += total;
      const co = new Uint8Array(buf.slice(o, o + total));
      return { offsets, methods, idx, sim, co };
    });
    p.catch(() => nbrBlocks.delete(b));
    nbrBlocks.set(b, p);
  }
  return p;
}

export async function getNeighbors(i: number): Promise<NeighborList> {
  const m = await getManifest();
  const B = m.nbrBlockSize;
  const blk = await loadNbrBlock(Math.floor(i / B));
  const r = i % B;
  const a = blk.offsets[r], z = blk.offsets[r + 1];
  const list = [];
  for (let k = a; k < z; k++) list.push({ idx: blk.idx[k], sim: blk.sim[k] / 255, co: blk.co[k] });
  return { method: blk.methods[r], list };
}

// ------------------------------------------------------------------ search
// Entries: [idx, title, artist, year, version, tier, listeners, keyType(0 title-first, 1 artist-first)]
type RawHit = [number, string, string, number | null, string | null, number, number, number];
interface SearchIndex {
  leaves: Record<string, number>;
  tops: Record<string, number>;
  maxDepth: number;
}
interface PreparedHit {
  raw: RawHit;
  key: string;
  toks: string[];
}
let searchIndexP: Promise<SearchIndex> | null = null;
const leafCache = new Map<string, Promise<PreparedHit[]>>();

function getSearchIndex(): Promise<SearchIndex> {
  if (!searchIndexP) {
    searchIndexP = fetchJson<SearchIndex>("search/index.json").catch((e) => {
      searchIndexP = null;
      throw e;
    });
  }
  return searchIndexP;
}

function prepare(rows: RawHit[]): PreparedHit[] {
  return rows.map((raw) => {
    const t = normText(raw[1], true), a = normText(raw[2], true);
    const key = raw[7] === 0 ? `${t} ${a}` : `${a} ${t}`;
    return { raw, key, toks: tokens(`${t} ${a}`) };
  });
}

function loadSearchFile(kind: "l" | "t", id: number): Promise<PreparedHit[]> {
  const k = `${kind}${id}`;
  let p = leafCache.get(k);
  if (!p) {
    p = fetchJson<{ rows: RawHit[] }>(`search/${kind}/${id}.json`).then((j) => prepare(j.rows));
    p.catch(() => leafCache.delete(k));
    leafCache.set(k, p);
  }
  return p;
}

export async function searchCatalog(query: string, limit = 12): Promise<SearchHit[]> {
  const q = normText(query, true);
  if (q.length < 2) return [];
  const idx = await getSearchIndex();
  let file: Promise<PreparedHit[]> | null = null;
  for (let n = Math.min(q.length, idx.maxDepth); n >= 1; n--) {
    const id = idx.leaves[q.slice(0, n)];
    if (id !== undefined) {
      file = loadSearchFile("l", id);
      break;
    }
  }
  if (!file) {
    for (let n = q.length; n >= 1; n--) {
      const id = idx.tops[q.slice(0, n)];
      if (id !== undefined) {
        file = loadSearchFile("t", id);
        break;
      }
    }
  }
  if (!file) return [];
  const rows = await file;
  return rankHits(rows, q, limit);
}

export function rankHits(rows: PreparedHit[], q: string, limit: number): SearchHit[] {
  const qt = tokens(q);
  const best = new Map<number, SearchHit>();
  for (const h of rows) {
    let score = 0;
    if (h.key.startsWith(q)) score = 3;
    else if (qt.every((t, i) => (i === qt.length - 1 ? h.toks.some((x) => x.startsWith(t)) : h.toks.includes(t) || h.toks.some((x) => x.startsWith(t) && t.length >= 3)))) score = 2;
    if (!score) continue;
    const r = h.raw;
    const s = score * 1e6 + Math.log1p(r[6]) * 1e4 + (r[5] ? 500 : 0) - r[1].length;
    const prev = best.get(r[0]);
    if (!prev || prev.score < s) {
      best.set(r[0], { idx: r[0], title: r[1], artist: r[2], year: r[3], version: r[4], tier: r[5], listeners: r[6], score: s });
    }
  }
  return Array.from(best.values()).sort((a, b) => b.score - a.score).slice(0, limit);
}
