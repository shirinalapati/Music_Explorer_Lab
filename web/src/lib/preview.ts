// 30-second song previews from Apple's iTunes Search API, looked up only when a listener presses "Preview".
//
// Permission: the Search API terms (https://performance-partners.apple.com/search-api, section "Legal") allow
// song previews that promote the song, placed next to an Apple badge linking to the song's store page,
// attributed "provided courtesy of iTunes", streamed only (never downloaded, saved or cached) and not used for
// entertainment apart from that purpose. docs/previews.md lists how the app meets each condition.
//
// Nothing looked up here is stored or used by any model: it only feeds the in-page audio player.
// This file has no runtime imports so scripts/preview-coverage.mjs can load it directly with Node.

export const ITUNES_SEARCH = "https://itunes.apple.com/search";
/** Official "Listen on Apple Music" badge, served by Apple's marketing tools (not copied into this repo). */
export const APPLE_MUSIC_BADGE = "https://toolbox.marketingtools.apple.com/api/v2/badges/listen-on-apple-music/badge/en-us";
/** Apple: "The Search API is limited to approximately 20 calls per minute." Stay below it. */
export const CALLS_PER_MINUTE = 18;

export interface PreviewQuery {
  title: string;
  artist: string; // display credit, e.g. "Marshmello feat. Khalid"
  version: string | null; // "live", "remix", "edit", ... ; null or "" = the original recording
}

/** The fields of an iTunes Search API result that matching uses. */
export interface ItunesTrack {
  kind?: string;
  trackId?: number;
  trackName?: string;
  artistName?: string;
  collectionName?: string;
  previewUrl?: string;
  trackViewUrl?: string;
  artworkUrl100?: string;
  releaseDate?: string;
}

export interface PreviewMatch {
  previewUrl: string;
  storeUrl: string;
  title: string; // exactly as Apple lists it, so the listener sees what is playing
  artist: string;
  album: string | null;
  year: number | null;
  artwork: string | null;
  /** Set when the preview may be a different version (e.g. studio vs. live) than this catalog entry. */
  versionNote: string | null;
}

export type PreviewResult =
  | { status: "found"; match: PreviewMatch }
  | { status: "none" }
  | { status: "unsupported" } // this browser cannot use the Search API (see appleRedirects)
  | { status: "error"; message: string };

/**
 * iPhones, iPods and iPads that ask for mobile sites: Apple answers the Search API with a redirect to the Music app
 * (musics://...) instead of JSON there, so a web page cannot read it. Desktop browsers, Android and iPadOS's default
 * desktop mode get JSON.
 */
export function appleRedirects(userAgent: string): boolean {
  return /\b(iPhone|iPod|iPad)\b/.test(userAgent);
}

/** A title-and-artist search on Apple Music (a search link, not this exact recording). */
export function appleMusicSearchUrl(q: { title: string; artist: string }): string {
  return `https://music.apple.com/us/search?term=${encodeURIComponent(`${primaryArtist(q.artist)} ${q.title.replace(BRACKETS, " ").trim() || q.title}`)}`;
}

/** Lowercase, drop accents and punctuation: "Beyoncé" -> "beyonce", "Don’t" -> "dont", "&" and "+" -> "and". */
export function fold(s: string): string {
  return s
    .normalize("NFKD")
    .replace(/\p{M}+/gu, "")
    .toLowerCase()
    .replace(/['’‘`´]/g, "")
    .replace(/[&+]/g, " and ")
    .replace(/[^\p{L}\p{N}]+/gu, " ")
    .trim();
}

const BRACKETS = /\s*[([{][^)\]}]*[)\]}]/g;
const DASH_SUFFIX = /\s+[-–—]\s+.*$/;
const FEAT_SUFFIX = /\s+(?:feat\.?|ft\.|featuring)\s+.*$/i;

/** Title without bracketed parts, " - Radio Edit" style suffixes or "feat." credits, folded. */
export function baseTitle(s: string): string {
  return fold(s.replace(BRACKETS, " ").replace(DASH_SUFFIX, "").replace(FEAT_SUFFIX, "")) || fold(s);
}

const MARKERS: [string, RegExp][] = [
  ["live", /\blive\b|\bunplugged\b|\bin concert\b/],
  ["remix", /\bremix(?:ed)?\b|\bmix\b|\brework\b|\bdub\b|\bbootleg\b|\bvip\b/],
  ["edit", /\bedit\b/],
  ["extended", /\bextended\b|\blong version\b|\b12 ?inch\b|\bmaxi\b/],
  ["acoustic", /\bacoustic\b/],
  ["demo", /\bdemo\b/],
  ["instrumental", /\binstrumental\b/],
  ["karaoke", /\bkaraoke\b|\boriginally performed\b|\bmade famous\b|\bin the style of\b/],
  ["a cappella", /\ba ?cappella\b|\bacapella\b/],
  ["sped up", /\bslowed\b|\bsped up\b|\breverb\b|\bnightcore\b/],
  ["cover", /\bcover\b|\btribute\b/],
];
/** Versions we never play in place of a different recording: they are not the song as the artist released it. */
const HARD = new Set(["karaoke", "instrumental", "a cappella", "sped up", "cover"]);
/** Same recording, shortened or relabeled: no warning needed. */
const SOFT = new Set(["edit"]);

/** "Original mix" is the original; "extended mix" is an extended version; "radio mix" is an edit. Only other "… mix" is a remix. */
function neutralizeMixWords(f: string): string {
  return f
    .replace(/\b(?:original|album|single|main|clean|explicit|dirty) (?:mix|version)\b/g, " ")
    .replace(/\bradio (?:mix|version)\b/g, " edit ")
    .replace(/\b(?:extended|long) mix\b/g, " extended ");
}

function markersIn(text: string): string[] {
  const f = neutralizeMixWords(fold(text));
  return f.trim() ? MARKERS.filter(([, re]) => re.test(f)).map(([k]) => k) : [];
}

/** Version markers in a title's bracketed parts or dash suffix: "Levels (Skrillex Remix)" -> ["remix"]. */
export function versionMarkers(title: string): string[] {
  const extra = [...title.matchAll(/[([{]([^)\]}]*)[)\]}]/g)].map((m) => m[1]);
  const dash = title.match(/\s+[-–—]\s+(.*)$/);
  if (dash) extra.push(dash[1]);
  return markersIn(extra.join(" "));
}

/** "Marshmello feat. Khalid" -> "Marshmello"; "Simon & Garfunkel" stays whole. */
export function primaryArtist(credit: string): string {
  return credit.split(/\s+(?:feat\.?|ft\.|featuring|with|x|vs\.?)\s+/i)[0].trim() || credit;
}

function artistSegments(s: string): string[] {
  return s
    .split(/\s*(?:,|&|\+|\/|\band\b|\bfeat\.?|\bft\.|\bfeaturing\b|\bwith\b|\bx\b|\bvs\.?)\s*/i)
    .map((x) => fold(x).replace(/^the /, ""))
    .filter((x) => x.length >= 2);
}

/** True when the iTunes artist is this credit's main artist (or the same duo/group credit). */
export function artistMatches(credit: string, itunesArtist: string): boolean {
  const strip = (s: string) => fold(s).replace(/^the /, "");
  if (strip(credit) === strip(itunesArtist)) return true;
  if (strip(primaryArtist(credit)) === strip(primaryArtist(itunesArtist))) return true;
  const ours = artistSegments(credit), theirs = artistSegments(itunesArtist);
  return (!!ours[0] && theirs.includes(ours[0])) || (!!theirs[0] && ours.includes(theirs[0]));
}

/**
 * Pick the iTunes result that is this song: same artist, same title (ignoring bracketed parts), preferring the
 * same version. Returns null rather than a different song. Karaoke, cover, instrumental and sped-up uploads are
 * never chosen for a recording that is not one of those.
 */
export function pickMatch(q: PreviewQuery, results: ItunesTrack[]): PreviewMatch | null {
  const qBase = baseTitle(q.title);
  const ours = new Set([...versionMarkers(q.title), ...markersIn(q.version ?? "")]);
  let best: { t: ItunesTrack; score: number; theirs: string[] } | null = null;
  for (const [i, t] of results.entries()) {
    if (!t.previewUrl || !t.trackName || !t.artistName || (t.kind && t.kind !== "song")) continue;
    if (baseTitle(t.trackName) !== qBase || !artistMatches(q.artist, t.artistName)) continue;
    const theirs = versionMarkers(t.trackName);
    if (theirs.some((m) => HARD.has(m) && !ours.has(m))) continue;
    let score = -i * 0.01; // Apple's relevance order breaks ties
    for (const m of theirs) score += ours.has(m) ? 2 : SOFT.has(m) ? -0.2 : -1;
    for (const m of ours) if (!theirs.includes(m)) score -= SOFT.has(m) ? 0.2 : 1;
    if (fold(t.trackName) === fold(q.title)) score += 0.5;
    if (!best || score > best.score) best = { t, score, theirs };
  }
  if (!best) return null;
  const { t, theirs } = best;
  const differs = [...ours].some((m) => !SOFT.has(m) && !theirs.includes(m)) || theirs.some((m) => !SOFT.has(m) && !ours.has(m));
  const label = q.version || [...ours].find((m) => !SOFT.has(m)) || "original";
  const year = t.releaseDate ? Number(t.releaseDate.slice(0, 4)) : NaN;
  return {
    previewUrl: t.previewUrl!,
    storeUrl: t.trackViewUrl ?? `https://music.apple.com/us/search?term=${encodeURIComponent(`${t.artistName} ${t.trackName}`)}`,
    title: t.trackName!,
    artist: t.artistName!,
    album: t.collectionName ?? null,
    year: Number.isFinite(year) ? year : null,
    artwork: t.artworkUrl100 ?? null,
    versionNote: differs ? `this entry is the ${label} version; Apple's preview may be a different version` : null,
  };
}

class PreviewError extends Error {}

/** Timeout per request and the pause before the one automatic retry (tests shorten these). */
export const previewTiming = { timeoutMs: 12_000, retryDelayMs: 1500 };

const recentCalls: number[] = [];

function takeCall(): void {
  const now = Date.now();
  while (recentCalls.length && now - recentCalls[0] > 60_000) recentCalls.shift();
  if (recentCalls.length >= CALLS_PER_MINUTE) throw new PreviewError("Apple allows about 20 preview lookups a minute. Wait a few seconds, then try again.");
  recentCalls.push(now);
}

/** GET with a timeout and one quiet retry: Apple's API occasionally drops or stalls a request. */
async function get(url: string, fetchImpl: typeof fetch): Promise<Response> {
  for (let attempt = 0; ; attempt++) {
    takeCall();
    try {
      const signal = typeof AbortSignal !== "undefined" && "timeout" in AbortSignal ? AbortSignal.timeout(previewTiming.timeoutMs) : undefined;
      return await fetchImpl(url, { signal, credentials: "omit", referrerPolicy: "no-referrer" });
    } catch (e) {
      if (attempt >= 1) {
        throw new PreviewError((e as { name?: string })?.name === "TimeoutError"
          ? "Apple's preview service didn't answer in time. Try again."
          : "Couldn't reach Apple's preview service (offline or blocked).");
      }
      await new Promise((r) => setTimeout(r, previewTiming.retryDelayMs));
    }
  }
}

async function search(term: string, extra: Record<string, string>, fetchImpl: typeof fetch): Promise<ItunesTrack[]> {
  const params = new URLSearchParams({ term, media: "music", entity: "song", limit: "25", country: "US", ...extra });
  const res = await get(`${ITUNES_SEARCH}?${params}`, fetchImpl);
  if (!res.ok) {
    throw new PreviewError(res.status === 403 || res.status === 429
      ? "Apple's preview service is busy right now. Try again in a minute."
      : `Apple's preview service answered with an error (${res.status}). Try again.`);
  }
  const body = (await res.json()) as { results?: ItunesTrack[] };
  return Array.isArray(body.results) ? body.results : [];
}

const cache = new Map<string, Promise<PreviewResult>>();

/** Find a preview for one song: artist + title first, then the title alone filtered by artist. Errors are not cached. */
export function lookupPreview(q: PreviewQuery, fetchImpl: typeof fetch = (...a) => fetch(...a)): Promise<PreviewResult> {
  if (typeof navigator !== "undefined" && appleRedirects(navigator.userAgent ?? "")) return Promise.resolve({ status: "unsupported" });
  const key = `${q.artist}\u0000${q.title}\u0000${q.version ?? ""}`;
  const hit = cache.get(key);
  if (hit) return hit;
  const run = async (): Promise<PreviewResult> => {
    try {
      const title = q.title.replace(BRACKETS, " ").replace(/\s+/g, " ").trim() || q.title;
      let match = pickMatch(q, await search(`${primaryArtist(q.artist)} ${title}`, {}, fetchImpl));
      if (!match) match = pickMatch(q, await search(title, { attribute: "songTerm", limit: "50" }, fetchImpl));
      return match ? { status: "found", match } : { status: "none" };
    } catch (e) {
      return { status: "error", message: e instanceof PreviewError ? e.message : "Couldn't reach Apple's preview service (offline or blocked)." };
    }
  };
  const p = run();
  cache.set(key, p);
  p.then((r) => { if (r.status === "error") cache.delete(key); });
  return p;
}

/** Test hook: forget cached lookups and the per-minute call log. */
export function resetPreviewState(): void {
  cache.clear();
  recentCalls.length = 0;
}
