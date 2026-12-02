// Screenshots of the production build for the report (installed Chrome via Playwright).
//   node scripts/screenshots.mjs [baseUrl] [outDir]
// Default: http://localhost:4173/ (vite preview) → ../docs/report/img
import { mkdirSync } from "node:fs";
import { chromium } from "@playwright/test";

const base = process.argv[2] || "http://localhost:4173/";
const out = process.argv[3] || "../docs/report/img";
mkdirSync(out, { recursive: true });
const browser = await chromium.launch({ channel: "chrome" });
const page = await browser.newPage({ viewport: { width: 1280, height: 1000 }, deviceScaleFactor: 2 });
const errors = [];
page.on("pageerror", (e) => errors.push(String(e)));

// Discover: first example set, first explanation open
await page.goto(`${base}#/discover`, { waitUntil: "networkidle" });
await page.locator("[data-testid^=example-]").first().click();
await page.getByTestId("result").nth(9).waitFor();
await page.getByTestId("result").first().getByTestId("why-button").click();
await page.getByTestId("why-panel").first().waitFor();
await page.waitForTimeout(800);
const seeds = await page.locator(".seeds-bar").boundingBox();
const third = await page.getByTestId("result").nth(2).boundingBox();
await page.screenshot({ path: `${out}/discover.png`, clip: { x: 0, y: seeds.y - 8, width: 1280, height: third.y + third.height - seeds.y + 16 } });

// Explore: linked map with one selected song
await page.getByTestId("open-map").click();
await page.locator(".js-plotly-plot").first().waitFor();
await page.getByTestId("table-select").nth(0).click();
await page.getByTestId("compare-panel").waitFor();
await page.evaluate(() => window.scrollTo(0, 0));
await page.waitForTimeout(1200);
await page.screenshot({ path: `${out}/explore.png`, fullPage: false });

// Presentation title slide at projector size
await page.setViewportSize({ width: 1600, height: 900 });
await page.goto(`${base}#/presentation?s=2`, { waitUntil: "networkidle" });
await page.getByTestId("slide-catalog").waitFor();
await page.waitForTimeout(1500);
await page.screenshot({ path: `${out}/presentation.png` });

await browser.close();
if (errors.length) {
  console.error("page errors:\n" + errors.join("\n"));
  process.exit(1);
}
console.log(`wrote ${out}/discover.png, explore.png, presentation.png`);
