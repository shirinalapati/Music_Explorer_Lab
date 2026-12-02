# Spotify: why the optional saved-song filter is turned off

The proposal described an **optional, read-only** feature: a visitor could connect Spotify so that songs
already in their Liked Songs would be hidden from the recommendation list. The filter would be applied
after ranking and would never feed the model. Before building it, I checked Spotify's current developer
terms and quota rules (pages read on **2026-12-02**). Conclusion: it cannot serve this project's audience,
so the deployed site ships **without** it. No Spotify control appears anywhere in the app, so there are
no dead buttons.

## What the official pages say

| Topic | What the page says (short quote) | Source |
|---|---|---|
| Who can use a development-mode app | "Up to 5 authenticated Spotify users can use an app that is in development mode" | [Quota modes](https://developer.spotify.com/documentation/web-api/concepts/quota-modes) |
| Allowlist | "Each Spotify user who installs your app will need to be added to your app's allowlist before they can use it." | same page |
| Owner requirement | "All Development Mode apps require the app owner to have an active Spotify Premium subscription." | [February 2026 migration guide](https://developer.spotify.com/documentation/web-api/tutorials/february-2026-migration-guide) |
| Extended access (more users) | "as of May 15th 2025, Spotify only accepts applications from organizations (not individuals)"; requirements include "at least 250k MAUs" | [Quota modes](https://developer.spotify.com/documentation/web-api/concepts/quota-modes) |
| Machine learning | Developers must not use "the Spotify Platform or any Spotify Content to train a machine learning or AI model" or ingest it into one | [Developer Terms, Version 10, effective 15 May 2025](https://developer.spotify.com/terms), §IV.2.1 |
| Personal data | Explicit consent is required "before using it for any purpose other than displaying it back to the user" | Developer Terms §V.4 |
| Storage | "Do not store Spotify Content indefinitely." | Developer Terms §IV.3.1.1 |
| The endpoint itself | `GET /me/tracks` (scope `user-library-read`, at most 50 items per request) is listed as still available after the February 2026 changes | [Get User's Saved Tracks](https://developer.spotify.com/documentation/web-api/reference/get-users-saved-tracks); [February 2026 changelog](https://developer.spotify.com/documentation/web-api/references/changes/february-2026) |
| Audio features | Audio Features, Audio Analysis, Recommendations and Related Artists were withdrawn for new apps on November 27, 2024 | [Changes to the Web API (Nov 27, 2024)](https://developer.spotify.com/blog/2024-11-27-changes-to-the-web-api) |

## Decision

- **The class audience can't use it.** A development-mode app works for at most five people, and the
  developer must add each one by hand. A classmate visiting the public site would get an error, and an
  individual student cannot get extended access.
- **The core demo needs no account.** Music Explorer's recommendations come entirely from MusicBrainz,
  AcousticBrainz and ListenBrainz. Nothing from Spotify is used anywhere in the data, the model or the site.
- **"Hide" covers the need without an account.** The browser-local *Already know this / Hide* button
  keeps songs out of future results on that device, with no account and no data leaving the browser.

## If it were ever enabled (design kept for the record)

- **Scope:** Authorization Code with PKCE in the browser, requesting only `user-library-read`.
- **Use:** read saved track IDs page by page, then match them to catalog entries via MusicBrainz-listed
  Spotify URLs only. Remove those entries *after* ranking.
- **Storage:** keep everything in memory for the current tab only. Offer a visible **Disconnect** that
  forgets the token. Never write tokens to logs, storage or Git.
- **Wording:** label hidden songs "already in your Liked Songs" and never imply that an unsaved song is unheard.
- **Excluded from ML:** Spotify data would never enter the model, the evaluation or any published file.
