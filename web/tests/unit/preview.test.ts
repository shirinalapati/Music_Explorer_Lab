import { afterEach, describe, expect, it } from "vitest";
import { appleMusicSearchUrl, appleRedirects, artistMatches, baseTitle, fold, lookupPreview, pickMatch, previewTiming, primaryArtist, resetPreviewState, versionMarkers, type ItunesTrack } from "../../src/lib/preview";

const T = (trackName: string, artistName: string, extra: Partial<ItunesTrack> = {}): ItunesTrack => ({
  kind: "song",
  trackName,
  artistName,
  collectionName: "Album",
  previewUrl: `https://audio.example/${encodeURIComponent(`${artistName}-${trackName}`)}.m4a`,
  trackViewUrl: "https://music.apple.com/us/album/x?i=1",
  releaseDate: "2000-01-01T08:00:00Z",
  ...extra,
});
const q = (title: string, artist: string, version: string | null = null) => ({ title, artist, version });

describe("title and version normalization", () => {
  it("folds accents, apostrophes and ampersands", () => {
    expect(fold("Beyoncé")).toBe("beyonce");
    expect(fold("Don’t Stop Me Now")).toBe(fold("Don't Stop Me Now"));
    expect(fold("Simon & Garfunkel")).toBe("simon and garfunkel");
    expect(fold("Florence + the Machine")).toBe("florence and the machine");
  });
  it("base title drops bracketed parts, dash suffixes and feat. credits", () => {
    expect(baseTitle("Smells Like Teen Spirit (Remastered 2011)")).toBe("smells like teen spirit");
    expect(baseTitle("Levels - Radio Edit")).toBe("levels");
    expect(baseTitle("Silence feat. Khalid")).toBe("silence");
    expect(baseTitle("(I Can't Get No) Satisfaction")).toBe("satisfaction");
    expect(baseTitle("Exit Music (for a Film)")).toBe(baseTitle("Exit Music (For a Film)"));
  });
  it("finds version markers only outside the base title", () => {
    expect(versionMarkers("Levels (Skrillex Remix)")).toEqual(["remix"]);
    expect(versionMarkers("Live Forever (Remastered)")).toEqual([]);
    expect(versionMarkers("Creep (Live) [MTV Unplugged, 11/17/93]")).toEqual(["live"]);
    expect(versionMarkers("Jolene (Karaoke Version Originally Performed by Dolly Parton)")).toContain("karaoke");
    expect(versionMarkers("Billie Jean (long version)")).toEqual(["extended"]);
  });
  it("reads 'original mix', 'extended mix' and 'radio mix' as what they are, not remixes", () => {
    expect(versionMarkers("Sandstorm (original mix)")).toEqual([]);
    expect(versionMarkers("Levels (Extended Mix)")).toEqual(["extended"]);
    expect(versionMarkers("Song (Radio Mix)")).toEqual(["edit"]);
    expect(versionMarkers("Last Christmas (Pudding Mix)")).toEqual(["remix"]);
  });
});

describe("artist matching", () => {
  it("accepts the main artist and duo credits", () => {
    expect(primaryArtist("Marshmello feat. Khalid")).toBe("Marshmello");
    expect(primaryArtist("Simon & Garfunkel")).toBe("Simon & Garfunkel");
    expect(artistMatches("Marshmello feat. Khalid", "Marshmello & Khalid")).toBe(true);
    expect(artistMatches("Post Malone & Swae Lee", "Post Malone")).toBe(true);
    expect(artistMatches("The Beatles", "Beatles")).toBe(true);
    expect(artistMatches("Justice feat. Tame Impala, SZA", "Justice, SZA, King Gizzard & The Lizard Wizard & Tame Impala")).toBe(true);
  });
  it("rejects other artists, covers and karaoke acts", () => {
    expect(artistMatches("Simon & Garfunkel", "Paul Simon")).toBe(false);
    expect(artistMatches("Radiohead", "Vitamin String Quartet")).toBe(false);
    expect(artistMatches("Dolly Parton", "Karaoke Hits Band")).toBe(false);
  });
});

describe("pickMatch", () => {
  it("returns the song itself", () => {
    const m = pickMatch(q("One More Time", "Daft Punk"), [T("One More Time (Cover)", "Some Band"), T("One More Time", "Daft Punk")]);
    expect(m?.title).toBe("One More Time");
    expect(m?.versionNote).toBeNull();
  });
  it("never substitutes another song or artist", () => {
    expect(pickMatch(q("Creep", "Radiohead"), [T("Creep", "TLC"), T("Creep (Radiohead Cover)", "Daniel Chuer"), T("Karma Police", "Radiohead")])).toBeNull();
  });
  it("skips karaoke, instrumental and sped-up uploads even under the right artist name", () => {
    const m = pickMatch(q("Jolene", "Dolly Parton"), [T("Jolene (Instrumental)", "Dolly Parton"), T("Jolene (Sped Up)", "Dolly Parton"), T("Jolene", "Dolly Parton")]);
    expect(m?.title).toBe("Jolene");
    expect(pickMatch(q("Jolene", "Dolly Parton"), [T("Jolene (Instrumental)", "Dolly Parton")])).toBeNull();
    expect(pickMatch(q("Jolene", "Dolly Parton", "instrumental"), [T("Jolene (Instrumental)", "Dolly Parton")])?.versionNote).toBeNull();
  });
  it("prefers the original (or its radio edit) over a remix for an original recording", () => {
    const m = pickMatch(q("Levels", "Avicii"), [T("Levels (Skrillex Remix)", "Avicii"), T("Levels (Radio Edit)", "Avicii")]);
    expect(m?.title).toBe("Levels (Radio Edit)");
    expect(m?.versionNote).toBeNull();
  });
  it("prefers the same version and labels a different one", () => {
    expect(pickMatch(q("Creep", "Radiohead", "live"), [T("Creep", "Radiohead"), T("Creep (Live)", "Radiohead")])?.title).toBe("Creep (Live)");
    const m = pickMatch(q("Creep", "Radiohead", "live"), [T("Creep (Acoustic)", "Radiohead")]);
    expect(m?.title).toBe("Creep (Acoustic)");
    expect(m?.versionNote).toMatch(/live version/);
    expect(pickMatch(q("Last Christmas (Pudding mix)", "Wham!"), [T("Last Christmas", "Wham!"), T("Last Christmas (Pudding Mix)", "Wham!")])?.title).toBe("Last Christmas (Pudding Mix)");
  });
  it("plays the original for an 'original mix', not a remix", () => {
    const m = pickMatch(q("Sandstorm (original mix)", "Darude"), [T("Sandstorm (JS16 Remix)", "Darude"), T("Sandstorm", "Darude")]);
    expect(m?.title).toBe("Sandstorm");
    expect(m?.versionNote).toBeNull();
  });
  it("ignores results without a preview", () => {
    expect(pickMatch(q("Hello", "Adele"), [T("Hello", "Adele", { previewUrl: undefined })])).toBeNull();
  });
  it("treats a title word like 'Live' as part of the name, not a version", () => {
    expect(pickMatch(q("Live Forever", "Oasis"), [T("Live Forever (Remastered)", "Oasis")])?.versionNote).toBeNull();
  });
  it("keeps Apple's listing so the listener sees what plays", () => {
    const m = pickMatch(q("Take Five", "The Dave Brubeck Quartet"), [
      T("Take Five", "The Dave Brubeck Quartet", { collectionName: "Time Out", releaseDate: "1959-12-14T08:00:00Z", artworkUrl100: "https://img.example/a.jpg" }),
    ]);
    expect(m).toMatchObject({ title: "Take Five", album: "Time Out", year: 1959, artwork: "https://img.example/a.jpg", storeUrl: "https://music.apple.com/us/album/x?i=1" });
  });
});

describe("lookupPreview", () => {
  previewTiming.retryDelayMs = 5;
  afterEach(() => resetPreviewState());
  const json = (results: ItunesTrack[], status = 200) => new Response(JSON.stringify({ resultCount: results.length, results }), { status });

  it("searches artist + title, then the title alone, and remembers the answer", async () => {
    const calls: string[] = [];
    const f = (async (u: string) => {
      calls.push(u);
      return calls.length === 1 ? json([T("Alone", "Alan Walker")]) : json([T("Alone", "Marshmello")]);
    }) as unknown as typeof fetch;
    const r = await lookupPreview(q("Alone", "Marshmello feat. Someone"), f);
    expect(r.status).toBe("found");
    expect(calls).toHaveLength(2);
    expect(calls[0]).toContain("term=Marshmello+Alone");
    expect(calls[0]).toContain("entity=song");
    expect(calls[1]).toContain("attribute=songTerm");
    await lookupPreview(q("Alone", "Marshmello feat. Someone"), f);
    expect(calls).toHaveLength(2);
  });
  it("reports none when Apple has no matching song", async () => {
    const f = (async () => json([])) as unknown as typeof fetch;
    expect((await lookupPreview(q("Obscure", "Nobody"), f)).status).toBe("none");
  });
  it("reports errors without remembering them, so Try again works", async () => {
    let n = 0;
    const f = (async () => (++n === 1 ? json([], 403) : json([T("Hello", "Adele")]))) as unknown as typeof fetch;
    const first = await lookupPreview(q("Hello", "Adele"), f);
    expect(first.status).toBe("error");
    if (first.status === "error") expect(first.message).toMatch(/busy/);
    expect((await lookupPreview(q("Hello", "Adele"), f)).status).toBe("found");
  });
  it("retries once after a dropped request", async () => {
    let n = 0;
    const f = (async () => { if (++n === 1) throw new TypeError("Failed to fetch"); return json([T("Hello", "Adele")]); }) as unknown as typeof fetch;
    expect((await lookupPreview(q("Hello", "Adele"), f)).status).toBe("found");
    expect(n).toBe(2);
  });
  it("handles a network failure as a recoverable error", async () => {
    const f = (async () => { throw new TypeError("Failed to fetch"); }) as unknown as typeof fetch;
    const r = await lookupPreview(q("Hello", "Adele"), f);
    expect(r).toEqual({ status: "error", message: expect.stringMatching(/Couldn't reach/) });
  });
  it("stays under Apple's per-minute limit", async () => {
    const f = (async () => json([])) as unknown as typeof fetch;
    const results = [];
    for (let i = 0; i < 12; i++) results.push(await lookupPreview(q(`Song ${i}`, "Nobody"), f));
    // a miss costs two calls, so nine misses use 18 calls; after that lookups are refused locally
    expect(results.slice(0, 9).every((r) => r.status === "none")).toBe(true);
    expect(results.at(-1)).toEqual({ status: "error", message: expect.stringMatching(/20 preview lookups a minute/) });
  });
});

describe("devices and fallbacks", () => {
  it("knows which browsers Apple redirects to the Music app", () => {
    expect(appleRedirects("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148 Safari/604.1")).toBe(true);
    expect(appleRedirects("Mozilla/5.0 (iPad; CPU OS 15_0 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148 Safari/604.1")).toBe(true);
    expect(appleRedirects("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 Version/17.0 Safari/605.1.15")).toBe(false);
    expect(appleRedirects("Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 Chrome/130.0 Mobile Safari/537.36")).toBe(false);
  });
  it("builds an Apple Music title + artist search link", () => {
    expect(appleMusicSearchUrl({ title: "Silence (Remix)", artist: "Marshmello feat. Khalid" })).toBe("https://music.apple.com/us/search?term=Marshmello%20Silence");
  });
});
