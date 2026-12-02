# 30-second previews

Each result on **Discover**, and the selected song on **Explore**, has a **Preview** button. Pressing it looks the song up
on Apple's [iTunes Search API](https://performance-partners.apple.com/search-api) and streams Apple's 30-second clip in
the page. The brief allows previews "only if permission/availability is established". This page records both.

Previews are **not data**. Nothing Apple returns is stored, joined to the catalog, or used for ranking, evaluation or
charts. The recommendations, explanations and every number in the report come only from MusicBrainz, AcousticBrainz
and ListenBrainz.

## Permission: Apple's terms and how the app meets them

The Search API page says developers "may use promotional content in the API, including previews of songs … only to
promote store content and not for entertainment purposes". Its **Legal** section allows previews if they meet six
conditions:

| Apple's condition (Search API, "Legal") | How Music Explorer meets it |
|---|---|
| (i) placed only on pages that promote the content the preview is based on | The clip appears only inside that song's own result card (or the Explore panel for that song), next to its title and artist. It is there to help a listener decide whether to try the song. |
| (ii) next to an Apple badge that links directly to the store page for the content | Apple's official **Listen on Apple Music** badge sits beside the player and links to the song's Apple Music page (`trackViewUrl`). The badge image is loaded unmodified from Apple's marketing tools and is not copied into this repository. |
| (iii) attributed as "provided courtesy of iTunes" | Under the player: "30-second preview provided courtesy of iTunes." |
| (iv) streamed only; not downloaded, saved, cached or synchronized with video | The browser's audio element streams the clip from Apple's URL. The app never downloads or stores audio: there is no service worker, and no audio in the repository or the data bundle. Only the lookup answer (a URL and the listing text) is kept in memory until the page closes. |
| (v) not used for independent entertainment value | Nothing plays on its own. A clip plays only after **Preview** is pressed, one at a time (starting one pauses any other), with no playlist or radio mode. |
| (vi) not used to promote other goods or services | The panel shows only that song, its album and the badge. |

The API page also says: "The Search API is limited to approximately 20 calls per minute." The app looks a song up only
when Preview is pressed (nothing is prefetched). Each song takes at most two searches (artist + title, then the title alone),
and a request that drops or stalls is retried once. Above 18 calls a minute the app refuses locally and asks the listener to wait.
Apple can ask for previews to be removed. They live in one component (`web/src/components/Preview.tsx`), so removing them
leaves the rest of the app unchanged.

## Never a different song

`web/src/lib/preview.ts` picks a result only if all of these hold. Unit tests are in `web/tests/unit/preview.test.ts`.

- **Same artist.** Apple's artist must be the catalog credit's main artist, or the same duo or group credit. "Marshmello
  feat. Khalid" matches "Marshmello & Khalid"; "Simon & Garfunkel" does not match "Paul Simon".
- **Same title.** The base titles must be equal after ignoring case, accents, punctuation, bracketed parts such as
  "(Remastered 2011)", " - Radio Edit" suffixes and "feat." credits.
- **Not a stand-in.** Karaoke, cover, tribute, instrumental, a cappella and sped-up/slowed uploads are never chosen,
  unless the catalog entry is itself that version.
- **Same version first.** A live entry prefers Apple's live recording, and a remix entry prefers the remix. If Apple only has another
  version, the panel says: "this entry is the live version; Apple's preview may be a different version".

The panel always shows Apple's own title, artist, album and year, so the listener can see what is playing. If nothing
matches, it says so ("the app won't play a different song instead") and points to **Listen ▾**.

## Availability (measured)

`results/preview_coverage.json` records a fixed, stratified sample of 106 served songs (seed 133). Each was looked up with the
app's own matching code against Apple's US storefront, 4 seconds apart.

<!-- coverage:start -->
Measured 2026-12-02 23:12 UTC: 128 calls to Apple, 0 failed requests.

| Stratum | Songs | Preview found | No match | Error | Different version |
|---|---|---|---|---|---|
| demo examples | 6 | 6 (100%) | 0 | 0 | 0 |
| popular (20+ listeners) | 40 | 35 (88%) | 5 | 0 | 0 |
| recent (2023+, can seed) | 30 | 21 (70%) | 9 | 0 | 0 |
| older with measured audio | 30 | 25 (83%) | 5 | 0 | 2 |
| **All sampled songs** | 106 | **87 (82%)** | 19 | 0 | 2 |
<!-- coverage:end -->

"Different version" counts previews found for a version other than the catalog entry (for example studio vs live). Those
are labeled in the panel. A song without a preview still has **Listen ▾**: the exact-recording links (a page MusicBrainz lists,
the ListenBrainz player) and a labeled YouTube title-and-artist search.

Rebuild:

```bash
.venv/bin/python scripts/preview_sample.py      # draws the sample -> results/preview_sample.json
node web/scripts/preview-coverage.mjs           # looks each song up -> results/preview_coverage.json (~10 min)
```

## Devices

On **iPhones** (and iPads set to request mobile websites), Apple answers the Search API with a redirect to the Music app
(`musics://…`) instead of data, so no web page can read it. On those devices the app does not attempt the lookup. It says
so and offers a labeled "Search Apple Music" title-and-artist link instead. Computers, Android phones and iPads in their
default desktop mode get previews. Some browsers (Safari) block sound that starts after a lookup. The panel then says
"Press play on the player", and the native player works as usual.

## Privacy

Pressing Preview sends that song's title and artist to Apple, and nothing is sent before that. Requests carry no cookies or
credentials (`credentials: "omit"`) and no referrer. Clicking the badge opens Apple Music in a new tab.

## Why Apple's API

- It is documented, free, needs no account or key, and answers browsers directly (CORS), so the static site needs no server.
- Spotify is excluded by the project rules (see [spotify.md](spotify.md)).
- Deezer's public API does not allow browser requests (no CORS header). It would need JSONP, which runs Deezer's response
  as a script inside the page.
- Finding a specific YouTube video needs a YouTube Data API key and quota. The YouTube link in **Listen ▾** stays a labeled search.
