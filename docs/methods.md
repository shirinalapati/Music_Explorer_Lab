# Methods

How Music Explorer turns favorite songs into ten recommendations, and how the method was evaluated.
For identity and cleaning rules see [cleaning.md](cleaning.md). For every number see
[results.md](results.md). The evaluation protocol was fixed in advance in
[analysis-plan.md](analysis-plan.md).

## Pipeline at a glance

```
MusicBrainz dump ─┐                         ┌─ audio kNN (faiss, exact)
AcousticBrainz  ──┼─ catalog of versions ───┼─ co-listening SVD ──┐
ListenBrainz    ──┘  (build_catalog.py)     ├─ genre-tag kNN      ├─ evaluate.py (time split) ─ chosen default
                                            └─ (build_features.py)┘
                     build_neighbors.py: top-40 neighbors per entry with the chosen model
                     export_site.py: static, sharded JSON/binary files → GitHub Pages
                     web app: multi-seed ranking + variety re-ranking + explanations in the browser
```

Nothing is trained or crawled when someone opens the site. The browser downloads only the small
files it needs: the search shard for what you type, and the record and neighbor blocks of your
favorites and their candidates.

## Measured audio features

| Feature (AcousticBrainz) | Unit | Model transform | Weight |
|---|---|---|---|
| Tempo (`bpm`) | BPM | log2, so half/double time are a fixed step apart | 1.0 |
| Danceability (Essentia) | score, ~0–3 | none | 1.0 |
| Onset rate | onsets per second | none | 0.8 |
| Loudness consistency (`average_loudness`) | 0–1 | logit | 0.6 |
| Loudness variation (`dynamic_complexity`) | dB | log(1 + x) | 0.8 |
| Spectral energy (MFCC 0 mean) | relative | none | 0.6 |
| Key and mode | — | circle of fifths (below) | 0.7 (key), 0.35 (mode) |
| Tuning reference | Hz | shown for context only | — |

- **Scaling.** Each transformed feature is robustly standardized as (x − median) / (IQR / 1.349),
  clipped to ±4 and multiplied by its weight. The medians and IQRs are computed over the served
  recordings with audio and published in `manifest.json`. The browser recomputes the same vectors, and
  a unit test checks that the Python and TypeScript versions agree.
- **Key.** Raw key codes are never used as numbers. Each key is mapped to its relative major (A minor
  becomes C major) and placed on the circle of fifths as (cos θ, sin θ) × 0.7. A mode term of ±0.35 is
  added. Keys a fifth apart are therefore close, and C major and A minor differ only in mode.
- **Missing values** are unknown, not zero. A distance uses only the dimensions both songs have,
  rescaled to the full dimension count: d = √(Σ Δ² · D / n_known).
- **Similarity.** Similarity is exp(−d / τ). τ is set so that the median recording's 40th-nearest
  neighbor has similarity 0.5 (τ = median 40th-neighbor distance / ln 2).

## Neighbor models

| Code | Model | How a favorite's neighbors are found |
|---|---|---|
| M0 | Popularity baseline | The same list for everyone: most distinct train-period listeners |
| M1 | Genre-tag kNN | TF-IDF of MusicBrainz genre tags (recording 1.0, release group 0.7, artist 0.4 weights) → truncated SVD (64) → cosine |
| M2 | Audio kNN (content) | Exact L2 search (faiss) in the scaled feature space above |
| M3 | Co-listening SVD | Users × songs matrix of log(1 + listens), songs with ≥ 5 listeners; randomized truncated SVD; item factors scaled by singular values, L2-normalized; cosine |
| M4 | Hybrid | Union of the M2 and M3 lists, scored α · co-listening cosine + (1 − α) · audio similarity |

Every neighbor list excludes the song's own song group and keeps at most 6 songs by one artist, so
one prolific artist cannot fill a list. The served lists hold 40 neighbors per song. Each entry uses
the default model when its evidence allows it. Otherwise it falls back in a fixed, labeled order:
hybrid → co-listening → audio → genre tags (labeled "weakest evidence") → cannot seed.

## From several favorites to ten picks (in the browser)

1. **Candidate pool.** All neighbors of all favorites. For each candidate, its closeness to each
   favorite is the neighbor similarity (missing = not a neighbor).
2. **Combining favorites.** relevance = best closeness + 0.15 × second-best closeness. A song close to
   one favorite can win; a song close to two gets a small bonus. Averaging would pull a ballad and a
   dance track toward a bland middle, so it is not used.
3. **Exclusions.** These are removed: the favorites themselves; other versions of a favorite (same
   song group); songs you hid on this device; and, with **Different artists only**, the favorites'
   artists.
4. **Re-ranking for variety (greedy, maximal marginal relevance).** At each step the app picks the
   candidate maximizing (1 − λ) · relevance − λ · redundancy, where λ = 0.8 × the variety setting.
   Redundancy is the highest similarity to a song already picked:
   - audio similarity when both have audio, otherwise 0.8 × genre-tag Jaccard;
   - at least 0.9 for the same artist;
   - 1 for the same song.
   Further rules: at most one entry per song, at most 2 per artist (1 with Different artists only),
   and a soft quota of ⌈10 / favorites⌉ picks per favorite so that every taste stays represented.
5. **Shortfall.** If filters exhaust the pool, the app returns fewer than ten and says which filter
   removed how many. It never pads the list with unrelated songs.

Moving the variety control re-runs only step 4. The app then shows which songs entered or left and
how each pick's rank changed.

## Explanations

Each "Why this song?" panel is computed for that pair only:
- which favorite it is closest to, and the similarity;
- tempo, key and the other features in real units, side by side (for example "123 BPM vs 125 BPM",
  "A minor vs C major: relative keys");
- genre tags the two share;
- how many ListenBrainz listeners played both, shown only at 5 or more;
- which evidence the match came from (measured sound, co-listening, both, or genre tags).

It never shows a probability of enjoyment, an accuracy score or a mood.

## Listening links

- **Exact recording.** A streaming or free-download page that MusicBrainz lists for that recording,
  plus the ListenBrainz player looked up by the recording's MBID.
- **Search.** A YouTube search for title and artist, labeled as a search because it may show another
  version.
- **30-second preview.** The **Preview** button asks Apple's iTunes Search API for the song by artist and title
  and streams Apple's clip in the page, credited to iTunes, next to a "Listen on Apple Music" badge. It plays
  only a clip whose artist and title match (preferring the same version), shows Apple's exact listing, and
  never plays a different song. Previews are not data: nothing from Apple is stored or used for ranking.
  Terms, matching rules and measured availability: [previews.md](previews.md).

## Similarity map

The map projects only the songs on screen to 2-D with PCA: the favorites, the picks and a sample of
their nearby neighbors. It reports the share of variance the two axes keep. The map is a picture of
the neighborhood, not the ranking. Ranking always uses full-dimensional distances, and two songs that
look close on the map can be farther apart in the full space.

## Evaluation (summary)

The time-split protocol, the models, the metrics and the confirmatory Wilcoxon test are described in
[analysis-plan.md](analysis-plan.md), which was committed before any model was scored. Results,
including confidence intervals and results by support level, are in [results.md](results.md) and on
the app's Findings page.
