// "Why this song?" explanations computed only from evidence stored for the two recordings.
import type { Candidate } from "./recommend";
import type { Manifest, MethodInfo, RecordRow } from "./types";
import { TIER_AUDIO } from "./types";

/** "Spectral energy (MFCC 0)" -> "spectral energy (MFCC 0)": lowercase words, keep all-caps acronyms. */
export function lowerKeepAcronyms(label: string): string {
  return label.split(/(\s+)/).map((w) => (/[A-Z]{2,}/.test(w) && w === w.toUpperCase() ? w : w.toLowerCase())).join("");
}

export const KEY_NAMES = ["C", "C♯", "D", "E♭", "E", "F", "F♯", "G", "A♭", "A", "B♭", "B"];

export function keyName(code: number | null | undefined): string | null {
  if (code === null || code === undefined || code < 0) return null;
  return `${KEY_NAMES[Math.floor(code / 2)]} ${code % 2 ? "minor" : "major"}`;
}

export function fmtValue(v: number | null | undefined, decimals: number, unit: string): string {
  if (v === null || v === undefined || Number.isNaN(v)) return "unknown";
  const s = v.toFixed(decimals);
  return unit ? `${s} ${unit}` : s;
}

export interface FeatureComparison {
  key: string;
  label: string;
  unit: string;
  description: string;
  seed: number | null;
  pick: number | null;
  seedText: string;
  pickText: string;
  verdict: "close" | "similar" | "different" | "unknown";
  dz: number; // |difference| in catalog-spread units
  p10: number;
  p90: number;
}

export interface Explanation {
  method: MethodInfo | undefined;
  seed: RecordRow;
  supporting: { rec: RecordRow; sim: number }[];
  headline: string;
  tempo: string | null;
  key: string | null;
  features: FeatureComparison[];
  sharedTags: string[];
  coListeners: number;
  notes: string[];
}

function relation(a: number, b: number): string {
  // key codes: pitch*2 + minor
  const pa = Math.floor(a / 2), pb = Math.floor(b / 2), ma = a % 2, mb = b % 2;
  if (a === b) return `Same key: ${keyName(a)}`;
  const relMaj = (p: number, m: number) => (m ? (p + 3) % 12 : p);
  if (relMaj(pa, ma) === relMaj(pb, mb)) return `Relative keys: ${keyName(a)} and ${keyName(b)} share the same notes`;
  if (pa === pb) return `Parallel keys: ${keyName(a)} and ${keyName(b)} (same tonic, different mode)`;
  const fifths = [0, 7, 2, 9, 4, 11, 6, 1, 8, 3, 10, 5];
  const d = Math.abs(fifths[relMaj(pa, ma)] - fifths[relMaj(pb, mb)]);
  if (Math.min(d, 12 - d) === 1) return `Neighboring keys on the circle of fifths: ${keyName(a)} and ${keyName(b)}`;
  return `Different keys: ${keyName(a)} vs ${keyName(b)}`;
}

function tempoText(s: number | null, p: number | null): string | null {
  if (!s || !p) return null;
  const r = p / s;
  const near = (x: number) => Math.abs(r - x) / x <= 0.04;
  if (near(1)) return `Both near ${Math.round((s + p) / 2)} BPM (${s.toFixed(1)} vs ${p.toFixed(1)} BPM)`;
  if (near(2) || near(0.5))
    return `Half/double-time pair: ${s.toFixed(1)} vs ${p.toFixed(1)} BPM (automatic tempo estimates often land on either)`;
  return `Tempo differs: ${s.toFixed(1)} vs ${p.toFixed(1)} BPM`;
}

const AB = "AcousticBrainz (the open project that measured songs' audio)";

/** Plain-language reason when a tempo/key comparison is missing: which song lacks measured audio, and why. */
export function audioNotes(seed: RecordRow, pick: RecordRow, method: MethodInfo | undefined): string[] {
  if (!(seed.tier & TIER_AUDIO)) {
    const when = seed.year && seed.year >= 2022 ? ` (it is from ${seed.year}, and ${AB} stopped in 2022)` : "";
    const via = method?.key === "tags" ? "shared genre tags" : "what listeners played together";
    return [`Your favorite “${seed.title}” has no measured audio${when}, so its matches come from ${via}, not from tempo or key.`];
  }
  if (!(pick.tier & TIER_AUDIO)) {
    return [pick.year && pick.year >= 2022
      ? `No tempo or key comparison: “${pick.title}” is from ${pick.year}, and ${AB} stopped in 2022.`
      : `No tempo or key comparison: ${AB} never analyzed “${pick.title}”.`];
  }
  return [];
}

export function explain(c: Candidate, seeds: RecordRow[], m: Manifest): Explanation {
  const seed = seeds[c.best];
  const pick = c.rec;
  const method = m.methods.find((x) => x.code === seed.method);
  const supporting = seeds
    .map((rec, i) => ({ rec, sim: c.sims[i] ?? 0 }))
    .filter((s) => s.sim > 0)
    .sort((a, b) => b.sim - a.sim);
  const features: FeatureComparison[] = [];
  let tempo = null as string | null, key = null as string | null;
  const bothAudio = (seed.tier & TIER_AUDIO) && (pick.tier & TIER_AUDIO);
  if (bothAudio) {
    m.features.forEach((f, i) => {
      const a = seed.feats[i], b = pick.feats[i];
      if (f.key === "key") {
        if (a !== null && b !== null && a !== undefined && b !== undefined) key = relation(a, b);
        return;
      }
      if (!f.z) return;
      const spread = Math.max(1e-9, f.p90 - f.p10);
      const dz = a !== null && b !== null ? Math.abs(a - b) / spread : Infinity;
      const verdict = !Number.isFinite(dz) ? "unknown" : dz < 0.1 ? "close" : dz < 0.3 ? "similar" : "different";
      features.push({
        key: f.key, label: f.label, unit: f.unit, description: f.description, seed: a, pick: b,
        seedText: fmtValue(a, f.decimals, f.unit), pickText: fmtValue(b, f.decimals, f.unit), verdict, dz,
        p10: f.p10, p90: f.p90,
      });
      if (f.key === "bpm") tempo = tempoText(a, b);
    });
  }
  const sharedTags = pick.tags.filter((t) => seed.tags.includes(t)).map((t) => m.tags[t]).slice(0, 6);
  const coListeners = c.cos[c.best] ?? 0;
  const close = features.filter((f) => f.verdict === "close").sort((a, b) => a.dz - b.dz).map((f) => lowerKeepAcronyms(f.label));
  const parts: string[] = [];
  if (close.length) parts.push(close.slice(0, 3).join(", "));
  if (key && key.startsWith("Same key")) parts.push("key");
  if (sharedTags.length) parts.push(`shared tags (${sharedTags.slice(0, 2).join(", ")})`);
  if (coListeners >= m.model.coFloor) parts.push(`${coListeners} shared listeners`);
  const headline = parts.length
    ? `Closest to “${seed.title}” — similar ${parts.join("; ")}`
    : `Closest to “${seed.title}” in the ${method?.short ?? "model"} space`;
  const notes = audioNotes(seed, pick, method);
  if (method?.key === "tags" && !notes.some((n) => n.includes("genre tags"))) notes.push("Fallback: matched on shared MusicBrainz tags only (no audio or listening evidence for the favorite).");
  return { method, seed, supporting, headline, tempo, key, features, sharedTags, coListeners, notes };
}
