# Cleaning and identity rules

This page explains every decision that changes what counts as a song in Music Explorer, and why.
The numbers each rule produced (before and after counts, with real examples) are generated from the
pipeline's audit files into [results.md](results.md) and [data-audit.md](data-audit.md), so they
always match the data that is served.

## 1. What one catalog entry means

- **Recording.** A MusicBrainz *recording* is one distinct performance or mix. The same recording can
  appear on many releases (album, single, compilation, remaster). Releases are never counted as songs.
- **Version group (one catalog entry).** A version group is all recordings of a song that share an
  artist, a song and a version label. Remasters and re-releases of one take collapse into a single
  entry. A live version, a remix, an acoustic version, a demo, an instrumental, an extended mix or an
  edit stays a separate, labeled entry. This is what the app counts and shows.
- **Song group.** A song group is all version groups of one song by one artist. The app never
  recommends two entries from the same song group, and it never recommends a version of a song you
  picked.

## 2. Canonical identifiers

| Rule | Why |
|---|---|
| The canonical ID is the current MusicBrainz recording MBID. | Stable, open (CC0) and shared by all three sources. |
| MBIDs that MusicBrainz has merged into another recording are followed through `recording_gid_redirect`. | AcousticBrainz (frozen in 2022) and ListenBrainz clients still use old IDs. Following merges recovers them instead of dropping them. |
| MBIDs that no longer exist (deleted, with no redirect) are dropped and counted. | Nothing would identify the song. |
| An ISRC merges two song groups **only** when the recordings have the same first credited artist and lengths within 2 seconds. | ISRCs are sometimes reused or entered wrongly. Requiring the same artist and length prevents merging covers or different songs. |
| No fuzzy matching anywhere. | A fuzzy match can silently merge a cover, a live version or a different song with the same title. Rejecting the match is safer than guessing. |

## 3. Titles, credits and versions

- **Base title.** Version text in parentheses or after a dash is removed only when it contains a
  version word: *live, remix, edit, version, remaster(ed), acoustic, demo, instrumental, mono, stereo,
  extended, radio, single, album, explicit, clean, bonus, reprise, karaoke, session, feat.* or a year.
  "Time (2011 - Remaster)" becomes "time", but "Hey Jude" and "Under Pressure (with David Bowie)" keep
  their real words (the second loses only the featured-artist part).
- **Version label.** The label is read from the same segments and the MusicBrainz disambiguation
  comment, checked in this order: live, remix, acoustic, demo, instrumental, extended, edit. A recording
  that only ever appears on live release groups is labeled live even if its title says nothing.
- **Search normalization.** Search folds case and accents, removes punctuation, writes "&" as "and" and
  drops "feat./ft./featuring" parts, so "Beyonce", "Beyoncé" and "BEYONCÉ" match. Search and display
  are separate: the app always shows the original MusicBrainz spelling.
- **Missing credit or empty title.** Rows without an artist credit or with an empty title after
  normalization are dropped and counted.

## 4. Choosing the representative recording of a version group

When several recordings collapse into one entry, one is shown and used for features. The tie-break
order is:

1. it has measured audio;
2. it has the most AcousticBrainz submissions;
3. it appears on an official studio album;
4. it has the earliest known release;
5. it has the lowest ID.

The entry's year is the **earliest** release year of any member recording. Its "appearances" count is
the number of tracks across all members, which gives a rough sense of how widely it was released.

## 5. AcousticBrainz (measured audio)

- **Repeat submissions.** One recording often has several submissions (up to hundreds). Numeric
  features use the **median** across submissions; the key and mode use the **most common** value, and
  the share of submissions that agree is kept as `key_agreement`.
- **Tempo disagreement.** When submissions disagree on tempo by more than 4%, the recording is flagged
  `tempo_disagree`. The median is still used. These disagreements are often half-time or double-time
  readings of the same song.
- **Impossible values become unknown, not zero.** Examples: a tempo of 0 or above 250 BPM, loudness
  outside 0–1, or tuning outside 400–480 Hz. A missing value is always shown as unknown.
- **Age.** AcousticBrainz stopped collecting in 2022, so no song released after that has measured audio.

## 6. ListenBrainz (co-listening and evaluation)

- **Window.** The window is 14 daily incremental dumps, listed with checksums in
  [data-sources.md](data-sources.md).
- **Provenance filter.** Before anything is counted, listens are removed if they were imported from
  Spotify, imported from Last.fm or added by the archive importer. This follows the brief's rule that
  Spotify-derived content must never reach the model.
- **Matching listens to catalog entries.** A listen is matched by its client-supplied recording MBID
  (following merges) when there is one. Otherwise an exact normalized key is used: (full artist credit,
  title), then (first artist, title). A key counts only if it resolves to exactly one version group,
  or, within one song group, to its single unmarked (studio) version. Every other key is **rejected as
  ambiguous**.
- **Privacy.** Users get pseudonymous numbers in a random order (seed 133). Raw histories and usernames
  are never written outside the pipeline's working files. Listener counts below 5 are published as 0.

## 7. Selecting the served catalog

**Placeholders are never served.** MusicBrainz uses special-purpose artists such as *[unknown]*, *[no artist]*,
*[traditional]*, *[dialogue]*, *[theatre]*, *[anonymous]*, *[data]*, *[Disney]* and *Various Artists*. It also uses
special-purpose track titles such as *[untitled]*, *[unknown]* and *[silence]*. Grouping by artist and title would pile
thousands of unrelated recordings into one "song". So entries whose first credited artist is a special-purpose artist (matched
by MBID, not by name, because real artists such as "[Alexandros]" also use brackets), or whose title is a special-purpose
title, are excluded. Real titles that only look generic ("Intro", "505", "1979") are kept. This rule was added after a first
scoring run; see the deviations in [results.md](results.md#deviations-from-the-pre-registered-plan).

Static hosting limits how much can be published, so the served catalog is a documented selection:

1. every version group with **at least 5 distinct ListenBrainz listeners** in the window;
2. version groups **with measured audio**, ranked by a popularity proxy, up to 520,000;
3. version groups **without audio** that have genre tags or at least one listener, up to 120,000
   (these are searchable; they can seed only through co-listening or genre tags).

The popularity proxy is
`2·log(1+listeners) + log(1+appearances) + 0.5·log(1+AcousticBrainz submissions) + 0.5·[release-level genre tag] + 0.25·[unmarked version]`.

This selection favors well-known songs. [results.md](results.md) reports how many audio versions were
left out, and the report discusses the popularity bias this creates.

## 8. Evidence tiers shown in the app

| Tier | Meaning | How it can seed |
|---|---|---|
| Measured audio | AcousticBrainz features exist | audio kNN (or hybrid with co-listening) |
| Co-listening | at least 5 ListenBrainz listeners | co-listening SVD (or hybrid) |
| Genre tags | MusicBrainz genre tags exist | tag fallback only, labeled as the weakest evidence |
| Lookup only | none of the above | cannot seed; the app says so and suggests real alternatives |

A song with no usable evidence never gets made-up neighbors.
