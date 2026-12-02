// Measure search and recommendation latency of the production build in a real browser (installed Chrome).
//   node scripts/measure-latency.mjs [baseUrl] [out.json]
// Default baseUrl: http://localhost:4173/ (vite preview of the production build). Each recommendation run
// uses a fresh browser context (cold cache) and then repeats the same request warm.
import { writeFileSync } from "node:fs";
import os from "node:os";
import { chromium } from "@playwright/test";

const base = process.argv[2] || "http://localhost:4173/";
const out = process.argv[3] || "../results/latency.json";
const QUERIES = ["one more time daft", "jolene", "midnight city m83", "take five", "billie eilish birds", "smells like teen",
  "ring of fire johnny", "levels avicii", "so what miles", "blinding lights"];

const manifest = await (await fetch(new URL("data/v1/manifest.json", base))).json();
// deterministic extra seed sets: seedable rows from a few record blocks spread over the catalog
const B = manifest.blockSize, nBlocks = Math.ceil(manifest.nRecords / B);
const seedSets = manifest.examples.map((e) => e.seeds);
for (const frac of [0.13, 0.41, 0.77]) {
  const b = Math.floor(frac * nBlocks);
  const rows = (await (await fetch(new URL(`data/v1/rec/${b}.json`, base))).json()).rows;
  const ok = rows.map((r, i) => [r, b * B + i]).filter(([r]) => r[10] > 0).map(([, i]) => i);
  if (ok.length >= 3) seedSets.push([ok[0], ok[Math.floor(ok.length / 2)], ok[ok.length - 1]]);
}

const browser = await chromium.launch({ channel: "chrome" });
const version = browser.version();
const median = (a) => { const s = [...a].sort((x, y) => x - y); return s.length % 2 ? s[(s.length - 1) / 2] : (s[s.length / 2 - 1] + s[s.length / 2]) / 2; };

async function timeRecommend(page, seeds) {
  await page.goto(`${base}#/discover?s=${seeds.join(",")}`, { waitUntil: "networkidle" });
  await page.getByTestId("find-button").waitFor();
  const t0 = Date.now();
  await page.getByTestId("find-button").click();
  await page.waitForFunction(() => document.querySelectorAll('[data-testid="result"]').length >= 1 &&
    !document.querySelector('[data-testid="find-button"]')?.textContent?.includes("Finding"), null, { timeout: 30000 });
  const ms = Date.now() - t0;
  const n = await page.getByTestId("result").count();
  return { ms, n };
}

const recCold = [], recWarm = [];
for (const seeds of seedSets) {
  const ctx = await browser.newContext();
  const page = await ctx.newPage();
  const cold = await timeRecommend(page, seeds);
  const warm = await timeRecommend(page, seeds);
  recCold.push({ seeds, ...cold });
  recWarm.push({ seeds, ...warm });
  await ctx.close();
}

const ctx = await browser.newContext();
const page = await ctx.newPage();
await page.goto(`${base}#/discover`, { waitUntil: "networkidle" });
const search = [];
for (const q of QUERIES) {
  const input = page.getByTestId("search-input");
  await input.fill("");
  const t0 = Date.now();
  await input.fill(q);
  await page.getByTestId("search-option").first().waitFor({ timeout: 15000 });
  search.push({ query: q, ms: Date.now() - t0 });
}
await ctx.close();
await browser.close();

const result = {
  measuredUtc: new Date().toISOString(),
  baseUrl: base,
  environment: { browser: `Chrome ${version} (Playwright)`, os: `${os.type()} ${os.release()} ${os.arch()}`, cpu: os.cpus()[0]?.model, cores: os.cpus().length,
    server: base.includes("localhost") ? "local production build (vite preview), no network latency" : "GitHub Pages over the internet" },
  servedRecords: manifest.nRecords,
  search: { queries: search.length, firstMs: search[0].ms, medianMs: median(search.map((s) => s.ms)), maxMs: Math.max(...search.map((s) => s.ms)), runs: search },
  recommend: { sets: seedSets.length, coldMedianMs: median(recCold.map((r) => r.ms)), warmMedianMs: median(recWarm.map((r) => r.ms)),
    coldMaxMs: Math.max(...recCold.map((r) => r.ms)), resultsPerRun: recCold.map((r) => r.n), cold: recCold, warm: recWarm },
};
writeFileSync(out, JSON.stringify(result, null, 1));
console.log(JSON.stringify({ search: result.search.medianMs, recCold: result.recommend.coldMedianMs, recWarm: result.recommend.warmMedianMs }));
