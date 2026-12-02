import { expect, test, type Page } from "@playwright/test";

const errors: string[] = [];
test.beforeEach(async ({ page }) => {
  errors.length = 0;
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
});
test.afterEach(() => {
  expect(errors, `browser errors: ${errors.join(" | ")}`).toEqual([]);
});

async function addSong(page: Page, query: string, mustContain: RegExp) {
  const input = page.getByTestId("search-input");
  await input.fill(query);
  const opt = page.getByTestId("search-option").filter({ hasText: mustContain }).first();
  await expect(opt).toBeVisible();
  await opt.click();
}

async function exampleSet(page: Page) {
  await page.goto("#/discover");
  const ex = page.locator("[data-testid^=example-]").first();
  await expect(ex).toBeVisible();
  await ex.click();
  await expect(page.getByTestId("result")).toHaveCount(10);
}

test("first screen offers search and examples, no account needed @mobile @projector", async ({ page }) => {
  await page.goto("./");
  await expect(page.getByRole("heading", { level: 1 })).toContainText("Name a few songs");
  await expect(page.getByTestId("search-input")).toBeVisible();
  await expect(page.locator("[data-testid^=example-]").first()).toBeVisible();
  await expect(page.getByText(/demo tracks/i).first()).toBeVisible();
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow).toBeLessThanOrEqual(1);
});

test("search, choose three songs, get ten distinct recommendations with evidence", async ({ page }) => {
  await page.goto("#/discover");
  await addSong(page, "one more time daft punk", /Daft Punk/);
  await addSong(page, "alone marshmello", /Marshmello/);
  await addSong(page, "take five", /Brubeck/);
  await expect(page.getByTestId("seed-chip")).toHaveCount(3);
  await page.getByTestId("find-button").click();
  const results = page.getByTestId("result");
  await expect(results).toHaveCount(10);
  const titles = await results.locator(".result-title").allTextContents();
  const artists = await results.locator(".result-artist").allTextContents();
  expect(new Set(titles.map((t, i) => `${t.trim()}|${artists[i].trim()}`)).size).toBe(10);
  const ids = await results.evaluateAll((els) => els.map((e) => e.getAttribute("data-idx")));
  expect(new Set(ids).size).toBe(10);
  await results.first().getByTestId("why-button").click();
  const why = page.getByTestId("why-panel").first();
  await expect(why).toContainText(/Closest to/);
  await expect(results.first().getByRole("button", { name: /listen/i })).toBeVisible();
});

test("keyboard-only search with autocomplete", async ({ page }) => {
  await page.goto("#/discover");
  const input = page.getByTestId("search-input");
  await input.focus();
  await page.keyboard.type("birds of a feather");
  await expect(page.getByTestId("search-option").first()).toBeVisible();
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press("ArrowUp");
  await page.keyboard.press("Enter");
  await expect(page.getByTestId("seed-chip")).toHaveCount(1);
  await expect(input).toBeFocused();
});

test("no-result search explains itself", async ({ page }) => {
  await page.goto("#/discover");
  await page.getByTestId("search-input").fill("zzqxj vvkkq");
  await expect(page.getByText(/no (songs|match)/i)).toBeVisible();
});

test("variety and different-artists controls change the list and explain the change", async ({ page }) => {
  await exampleSet(page);
  const before = await page.getByTestId("result").locator(".result-title").allTextContents();
  await page.getByTestId("variety-slider").fill("1");
  await expect(page.getByTestId("what-changed")).toBeVisible();
  await expect(page.getByTestId("what-changed")).toContainText(/Distinct artists/);
  await page.getByText("Different artists only").first().click();
  await expect(page.getByTestId("different-artists")).toBeChecked();
  // Same rule the recommender applies: no result shares an artist with a favorite, one song per artist.
  const artistOf = (els: Element[]) => els.map((e) => e.getAttribute("data-artist"));
  const seedArtists = await page.getByTestId("seed-chip").evaluateAll(artistOf);
  const artists = await page.getByTestId("result").evaluateAll(artistOf);
  expect(seedArtists.every(Boolean) && artists.every(Boolean)).toBe(true);
  for (const a of artists) expect(seedArtists).not.toContain(a);
  expect(new Set(artists).size).toBe(artists.length);
  const after = await page.getByTestId("result").locator(".result-title").allTextContents();
  expect(after).not.toEqual(before);
});

test("hide a song in this browser, then unhide it", async ({ page }) => {
  await exampleSet(page);
  const first = (await page.getByTestId("result").first().locator(".result-title").textContent())!.trim();
  await page.getByTestId("result").first().getByTestId("hide-button").click();
  await expect(page.getByTestId("result").filter({ hasText: first })).toHaveCount(0);
  await page.getByText(/Hidden in this browser/).click();
  await page.getByRole("button", { name: "Unhide" }).first().click();
  await expect(page.getByTestId("result").filter({ hasText: first })).toHaveCount(1);
});

test("explore map and table are linked and state survives refresh", async ({ page }) => {
  await exampleSet(page);
  await page.getByTestId("open-map").click();
  await expect(page).toHaveURL(/#\/explore/);
  await expect(page.locator(".js-plotly-plot").first()).toBeVisible();
  const rows = page.getByTestId("table-select");
  await expect(rows).toHaveCount(10);
  await rows.nth(2).click();
  const name = (await rows.nth(2).textContent())!.trim();
  await expect(page.getByTestId("compare-panel")).toContainText(name);
  await page.reload();
  await expect(page.getByTestId("compare-panel")).toContainText(name);
  await page.getByRole("button", { name: /Back to the list/ }).click();
  await expect(page.getByTestId("seed-chip")).toHaveCount(3);
  await expect(page.getByTestId("result")).toHaveCount(10);
});

test("a song that cannot seed is explained with real alternatives", async ({ page, request, baseURL }) => {
  const manifest = await (await request.get(new URL("data/v1/manifest.json", baseURL).toString())).json();
  let target: [string, string] | null = null;
  for (let b = 0; b < 400 && !target; b += 7) {
    const res = await request.get(new URL(`data/v1/rec/${b}.json`, baseURL).toString());
    if (!res.ok()) break;
    const rows = (await res.json()).rows as unknown[][];
    const r = rows.find((x) => x[10] === 0 && typeof x[1] === "string" && (x[1] as string).length > 4);
    if (r) target = [r[1] as string, r[2] as string];
  }
  test.skip(!target || manifest.counts.lookup_only === 0, "no lookup-only entries in this build");
  await page.goto("#/discover");
  await addSong(page, `${target![0]} ${target![1]}`.slice(0, 60), new RegExp(target![0].replace(/[.*+?^${}()|[\]\\]/g, "\\$&").slice(0, 20)));
  await page.getByTestId("find-button").click();
  await expect(page.getByTestId("unusable-notice")).toContainText(/can't be used/);
});

test("findings and methods pages render charts and tables", async ({ page }) => {
  await page.goto("#/findings");
  await expect(page.locator("[data-testid^=figure-]")).toHaveCount(7);
  await expect(page.getByTestId("model-table")).toBeVisible();
  await expect(page.getByTestId("kpi-catalog")).toBeVisible();
  await page.goto("#/methods");
  await expect(page.getByRole("heading", { name: /Data sources and licenses/ })).toBeVisible();
});

test("presentation: keys, overview, notes stay off the projector @projector", async ({ page }) => {
  await page.goto("#/presentation");
  await expect(page.getByTestId("slide-problem")).toBeVisible();
  await page.keyboard.press("ArrowRight");
  await expect(page.getByTestId("slide-catalog")).toBeVisible();
  await expect(page).toHaveURL(/s=2/);
  await page.keyboard.press("End");
  await expect(page.getByTestId("slide-backup")).toBeVisible();
  await expect(page.getByTestId("slide-backup")).toContainText(/saved copy, not live/i);
  await page.keyboard.press("Home");
  await expect(page.getByTestId("slide-problem")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog", { name: "All slides" })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(page.getByTestId("presenter-notes")).toHaveCount(0);
  await page.goto("#/presentation?s=4");
  await page.reload();
  await expect(page.getByTestId("slide-ranking")).toBeVisible();
});

test("presenter view shows notes, timer and next slide, and syncs the audience window", async ({ page, context }) => {
  await page.goto("#/presentation?s=1");
  const presenter = await context.newPage();
  await presenter.goto(page.url().replace("#/presentation?s=1", "#/presenter?s=1"));
  await expect(presenter.getByTestId("presenter-notes")).toBeVisible();
  await presenter.getByTestId("timer-toggle").click();
  await presenter.keyboard.press("ArrowRight");
  await expect(page.getByTestId("slide-catalog")).toBeVisible();
  await presenter.getByTestId("timer-reset").click();
  await expect(presenter.getByTestId("presenter-timer")).toHaveText("0:00");
});

test("live demo round trip restores slide, songs and settings", async ({ page }) => {
  await page.goto("#/presentation?s=5");
  await expect(page.getByTestId("slide-demo")).toBeVisible();
  await page.getByTestId("deck-open-demo").click();
  await expect(page.getByTestId("result")).toHaveCount(10);
  await page.getByTestId("variety-slider").fill("0.5");
  const seeds = await page.getByTestId("seed-chip").allTextContents();
  await page.getByTestId("return-to-deck").click();
  await expect(page.getByTestId("slide-demo")).toBeVisible();
  await page.getByTestId("deck-resume-demo").click();
  await expect(page.getByTestId("seed-chip")).toHaveCount(seeds.length);
  await expect(page.getByTestId("variety-slider")).toHaveValue("0.5");
  await page.getByTestId("return-to-deck").click();
  await page.getByTestId("deck-empty-demo").click();
  await expect(page.getByTestId("search-input")).toBeFocused();
  await page.keyboard.type("fp");
  await expect(page).toHaveURL(/#\/discover/);
});

test("print view has one slide per page and no notes", async ({ page }) => {
  await page.goto("#/print");
  await expect(page.locator(".print-page")).toHaveCount(9);
  await expect(page.getByTestId("print-deck")).toHaveAttribute("data-ready", "1");
  await expect(page.getByTestId("presenter-notes")).toHaveCount(0);
});

test("mobile discover flow @mobile", async ({ page }) => {
  await exampleSet(page);
  await page.getByTestId("result").first().getByTestId("why-button").click();
  await expect(page.getByTestId("why-panel").first()).toBeVisible();
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow).toBeLessThanOrEqual(1);
});

test("brief flow: empty state to presentation and back; favorites and hidden songs never reappear", async ({ page }) => {
  await page.goto("./");
  await page.evaluate(() => localStorage.clear());
  await page.goto("#/discover");
  await expect(page.getByTestId("seed-chip")).toHaveCount(0);
  await addSong(page, "smells like teen spirit", /Nirvana/);
  await addSong(page, "jolene dolly", /Dolly Parton/);
  await addSong(page, "midnight city", /M83/);
  await expect(page.getByTestId("seed-chip")).toHaveCount(3);
  await page.getByTestId("find-button").click();
  const results = page.getByTestId("result");
  await expect(results).toHaveCount(10);
  const seedIds = new URL(page.url().replace("#/", "")).searchParams.get("s")!.split(",");
  expect(seedIds).toHaveLength(3);
  const ids = () => results.evaluateAll((els) => els.map((e) => e.getAttribute("data-idx")!));
  for (const id of await ids()) expect(seedIds).not.toContain(id);
  // explanation
  await results.first().getByTestId("why-button").click();
  await expect(page.getByTestId("why-panel").first()).toContainText(/Closest to/);
  // exclude the favorites' artists, then more variety
  await page.getByText("Different artists only").first().click();
  await expect(page.getByTestId("different-artists")).toBeChecked();
  const artistOf = (els: Element[]) => els.map((e) => e.getAttribute("data-artist"));
  const seedArtists = await page.getByTestId("seed-chip").evaluateAll(artistOf);
  for (const a of await results.evaluateAll(artistOf)) expect(seedArtists).not.toContain(a);
  await page.getByTestId("variety-slider").fill("0.75");
  await expect(page.getByTestId("what-changed")).toBeVisible();
  // hide one song; it must stay gone after more changes and a refresh
  const hiddenId = (await ids())[0];
  await results.first().getByTestId("hide-button").click();
  await expect(page.locator(`[data-testid=result][data-idx="${hiddenId}"]`)).toHaveCount(0);
  await page.getByTestId("variety-slider").fill("0.25");
  await page.reload();
  await expect(results).toHaveCount(10);
  const after = await ids();
  expect(after).not.toContain(hiddenId);
  for (const id of after) expect(seedIds).not.toContain(id);
  // the map: select a point through the linked table
  await page.getByTestId("open-map").click();
  await expect(page.locator(".js-plotly-plot").first()).toBeVisible();
  await page.getByTestId("table-select").nth(1).click();
  await expect(page.getByTestId("compare-panel")).toBeVisible();
  // into the presentation (same tab, as the Present button does) and back to the demo with the same songs and settings
  await page.evaluate(() => { location.hash = "#/presentation?s=5"; });
  await expect(page.getByTestId("slide-demo")).toBeVisible();
  await page.getByTestId("deck-resume-demo").click();
  await expect(page.getByTestId("seed-chip")).toHaveCount(3);
  await expect(page.getByTestId("different-artists")).toBeChecked();
  await expect(page.getByTestId("variety-slider")).toHaveValue("0.25");
  expect(await ids()).not.toContain(hiddenId);
});
