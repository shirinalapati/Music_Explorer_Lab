// Print a page to PDF with the installed Chrome (Playwright), e.g.
//   node scripts/print-pdf.mjs file:///…/report.html ../docs/report/music-explorer-report.pdf letter
//   node scripts/print-pdf.mjs "http://localhost:4173/#/print" ../docs/presentation/music-explorer-slides.pdf slides
// Mode "slides" waits for the print deck to report data-ready and uses its 1600×900 page size.
import { chromium } from "@playwright/test";

const [url, out, mode = "letter"] = process.argv.slice(2);
if (!url || !out) {
  console.error("usage: node scripts/print-pdf.mjs <url> <out.pdf> [letter|slides]");
  process.exit(2);
}
const browser = await chromium.launch({ channel: "chrome" });
const page = await browser.newPage({ viewport: mode === "slides" ? { width: 1600, height: 900 } : { width: 1100, height: 1400 } });
const errors = [];
page.on("pageerror", (e) => errors.push(String(e)));
page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
await page.goto(url, { waitUntil: "networkidle" });
if (mode === "slides") {
  await page.waitForSelector('[data-testid="print-deck"][data-ready="1"]', { timeout: 60000 });
  await page.waitForTimeout(1500); // let Plotly finish drawing
  await page.emulateMedia({ media: "print" });
  await page.pdf({ path: out, width: "1600px", height: "900px", printBackground: true, preferCSSPageSize: true });
} else {
  await page.emulateMedia({ media: "print" });
  await page.pdf({ path: out, format: "Letter", printBackground: true, margin: { top: "0.7in", bottom: "0.7in", left: "0.75in", right: "0.75in" },
    displayHeaderFooter: true, headerTemplate: "<span></span>",
    footerTemplate: '<div style="font-size:8px;width:100%;text-align:center;color:#666"><span class="pageNumber"></span> / <span class="totalPages"></span></div>' });
}
await browser.close();
if (errors.length) {
  console.error("page errors:\n" + errors.join("\n"));
  process.exit(1);
}
console.log(`wrote ${out}`);
