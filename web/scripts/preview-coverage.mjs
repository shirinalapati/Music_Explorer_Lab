// Preview availability check: looks up each song in results/preview_sample.json with the app's own matching
// code and writes results/preview_coverage.json (found / not found / error, by stratum).
// Calls are spaced 3.6 s apart to stay under Apple's ~20 calls per minute.
//   node web/scripts/preview-coverage.mjs        (Node 22.18+ loads the TypeScript module directly)
import { readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { lookupPreview } from "../src/lib/preview.ts";

const root = join(dirname(fileURLToPath(import.meta.url)), "..", "..");
const { seed, songs } = JSON.parse(readFileSync(join(root, "results/preview_sample.json"), "utf8"));
let last = 0, calls = 0, failures = 0;
// Space calls 4 s apart (15 a minute). The timeout starts after the wait, so waiting never counts against it.
const spaced = async (url, init = {}) => {
  const wait = Math.max(0, last + 4000 - Date.now());
  await new Promise((r) => setTimeout(r, wait));
  last = Date.now();
  calls++;
  try {
    return await fetch(url, { ...init, signal: AbortSignal.timeout(12_000) });
  } catch (e) {
    failures++;
    console.error(`  request failed: ${e?.name} ${e?.cause?.code ?? e?.cause?.name ?? ""} ${e?.message ?? ""}`);
    throw e;
  }
};

const rows = [];
for (const s of songs) {
  const r = await lookupPreview({ title: s.title, artist: s.artist, version: s.version }, spaced);
  const row = { ...s, status: r.status };
  if (r.status === "found") Object.assign(row, { matchedTitle: r.match.title, matchedArtist: r.match.artist, versionNote: r.match.versionNote });
  if (r.status === "error") row.error = r.message;
  rows.push(row);
  console.log(`${r.status.padEnd(5)} ${s.stratum} | ${s.title} — ${s.artist}${row.matchedTitle ? `  =>  ${row.matchedTitle} — ${row.matchedArtist}` : ""}`);
}
const byStratum = {};
for (const r of rows) {
  const b = (byStratum[r.stratum] ??= { songs: 0, found: 0, none: 0, error: 0, differentVersion: 0 });
  b.songs++;
  b[r.status]++;
  if (r.versionNote) b.differentVersion++;
}
const total = rows.reduce((a, r) => ({ songs: a.songs + 1, found: a.found + (r.status === "found"), error: a.error + (r.status === "error") }), { songs: 0, found: 0, error: 0 });
const out = {
  measuredUtc: new Date().toISOString(),
  source: "Apple iTunes Search API (US storefront), matched by src/lib/preview.ts",
  sampleSeed: seed,
  calls,
  failedRequests: failures,
  total,
  byStratum,
  rows,
};
writeFileSync(join(root, "results/preview_coverage.json"), JSON.stringify(out, null, 1) + "\n");
console.log(JSON.stringify({ total, byStratum }, null, 1));
