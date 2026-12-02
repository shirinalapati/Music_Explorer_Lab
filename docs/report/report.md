<!-- Generated from report_template.md by pipeline/render_report.py; edit the template. -->

# Music Explorer: Personalized Music Discovery

<p class="byline">Final report · Shirin Alapati · CS 133 Introduction to Data Visualization · San José State University · December 3, 2026<br>
Live app: <a href="https://shirinalapati.github.io/Music_Explorer_Lab/">https://shirinalapati.github.io/Music_Explorer_Lab/</a> · Code and data: <a href="https://github.com/shirinalapati/Music_Explorer_Lab">https://github.com/shirinalapati/Music_Explorer_Lab</a></p>

## 1. Executive summary

**Question.** When I name several songs I like, which other songs are good candidates, what makes them similar, and what do I
trade for more variety?

**What I built.** Music Explorer is a public website. A visitor picks one to five favorite songs and gets ten other recordings,
each with the evidence behind the match. The ranking runs in the browser on precomputed neighbors. A variety control shows
what changes when the list is pushed away from the closest matches, and a linked map shows the neighborhood. It needs no
account. Spotify is not used for data, features or recommendations.

**Data.** I joined three open sources on MusicBrainz recording IDs:
- MusicBrainz, for identity, credits, versions and years;
- AcousticBrainz, for tempo, key, loudness and other measurements, collected until 2022;
- ListenBrainz, for 8,698,114 public listens by 30,528 pseudonymous users from 2026-11-17 to 2026-12-02.

The served catalog has **792,179 distinct recordings**. Versions are counted once and re-releases are collapsed.
**778,375 (98%)** of them can seed recommendations.

**Key findings.**
- **Co-listening ranks best on held-out listening, but not significantly.** A co-listening model (truncated SVD) was chosen on a
  validation period. On the later test week, it put 0.82% of each listener's next new songs in its top 10,
  against 0.74% for a popularity baseline. The pre-registered Wilcoxon test is not significant (p = 0.217).
- **Variety has a measurable cost.** Raising variety from 0 to 1 lowers similarity among the picks from 0.11 to
  0.04 and raises distinct artists from 8.1 to 9.6, while held-out recall falls from 0.76% to
  0.46%.

**Recommendation.** Use co-listening when a song has enough listeners, and measured sound when it doesn't. Always show the
evidence, and keep variety as the user's choice, not a hidden default.

## 2. Data preparation

**What counts as a song.** Most of the work was deciding when two rows are the same recording.
- A MusicBrainz *recording* is one performance or mix. The same recording appears on many releases.
- I group recordings into **version groups**: same artist credit, same title (after removing version words such as
  "2011 Remaster") and same version label. Re-releases collapse into one entry, while live, remix, acoustic, demo, instrumental,
  extended and edit versions stay separate, labeled entries.
- A **song group** holds all versions of one song by one artist. The app never recommends two entries of one song group, and never
  recommends a version of a favorite.
- An ISRC merges two song groups only when the first artist matches and the lengths are within two seconds.
- There is no fuzzy matching anywhere: a fuzzy match could silently merge a cover or a different song with the same title.

| Step | Before | After |
|---|---|---|
| AcousticBrainz submissions → distinct recordings (median of repeat measurements) | 29,460,584 | 7,564,215 |
| Recordings still in MusicBrainz, following merges (780,698 via redirects; 18,766 deleted) | 7,564,215 | 6,882,514 |
| MusicBrainz recordings → universe (has audio or appears in ListenBrainz) | 41,212,734 | 9,744,226 |
| Universe → version groups (re-releases collapsed) | 9,744,226 | 6,959,449 |
| Placeholder entries removed (23,102: [unknown] or [no artist] credits, [untitled] titles) | 6,959,449 | 6,936,347 |
| Served catalog (all songs with ≥ 5 listeners + audio songs by popularity + tagged songs) | 6,936,347 | 792,179 |

<span class="cap">Table 1. Cleaning funnel. Every count is generated from the pipeline's audit files ([docs/data-audit.md](https://github.com/shirinalapati/Music_Explorer_Lab/blob/main/docs/data-audit.md)).</span>

**Cleaning decisions and why.**
- **Repeat measurements.** 3,586,433 recordings were measured more than once by AcousticBrainz. I use the median of each
  numeric feature and the most common key. When tempo readings disagree by more than 4% (296,127 recordings,
  usually half- or double-time readings), the recording is flagged rather than dropped.
- **Missing and impossible values.** Impossible values (tempo ≤ 0 or above 250 BPM, loudness outside 0–1, tuning outside
  400–480 Hz) become *unknown*. A missing feature is never treated as zero: distances use only the features both songs have.
- **Listening data.** Before counting, listens imported from Spotify, from Last.fm or by the archive importer are removed.
  The rest are matched to version groups by the client's recording ID, or by an exact (artist, title) key that resolves to one
  version. 8,253 ambiguous keys were rejected instead of guessed, and 76.9% of kept listens matched.
- **Placeholders.** An audit example exposed MusicBrainz placeholders. The worst was “Unknown” credited to [unknown] (3,120 unrelated recordings), grouped as if
  it were one song. All 23,102 placeholder entries are excluded from the served catalog.
- **Privacy.** Users are numbered pseudonymously, no usernames or histories leave the pipeline, and listener counts below 5 are
  published as 0.

**Served catalog.** Static hosting limits how much can be published. I serve:
- every version with at least 5 listeners;
- the 520,000 most popular versions with audio;
- 120,000 versions without audio that have tags or listeners.

5,389,672 versions with audio were left out. This selection favors well-known songs (Section 8).

## 3. Descriptive statistics and exploratory findings

The 618,080 served recordings with audio have a median tempo of 123 BPM (IQR 103–140, range
56–207). 40% are in a minor key, and the median earliest release year is 2007
(IQR 1993–2017). Listening is very uneven: the median user has 97 listens in the window
(75th percentile 248, maximum 46,828). The most listened song has 758 distinct listeners,
while the 99th percentile has 43. These heavy tails are why I use medians, rank-based tests and per-listener
averages throughout.

**Genre and era (exploratory, as pre-registered).** Among the 10 most common genre tags, median tempo ranges from 100 BPM (hip hop) to 130 BPM (classical). Kruskal–Wallis H = 11,663, p < 0.001, ε² = 0.039 (small effect): genre accounts for little of the variation in tempo, so a song's genre says little about its tempo. Counting each artist once per genre (35,128 artist–genre medians) gives ε² = 0.060 (small), the same size of effect, so prolific artists do not drive it. By decade: Median tempo by decade stays between 120 BPM (1950s) and 125 BPM (1970s); Kruskal–Wallis H = 790, p < 0.001, ε² = 0.001 (negligible): release era explains almost none of the variation in tempo. Median loudness consistency rises from 0.67 in the 1950s to 0.87 in 2020–22 (peak 0.90, 2000s), and the intervals do not overlap: newer recordings in this catalog tend to have less dynamic range, in line with the widely reported "loudness war".
These tests were labeled exploratory and are not corrected for multiple testing. With samples this large, the p-values are
uninformative, so the effect sizes (ε²) carry the conclusion: a song's genre or decade says little about its tempo.

## 4. Visual story

The seven static figures follow the question. Each one has a written insight, a design rationale, accessibility notes and a way
it could be misread ([docs/figures.md](https://github.com/shirinalapati/Music_Explorer_Lab/blob/main/docs/figures.md)). The same charts are interactive on the site's
Findings page.

1. **Coverage funnel.** How many distinct recordings survive each step and have usable evidence.
2. **Tempo distribution.** Tempo estimates for 618,080 recordings peak around 128 BPM (median 123); 9% are below 90 BPM. Repeat measurements of the same recording disagreed by more than 4% for 296,127 of 7,564,215 recordings (4%), so tempo is compared on a log scale, where a song at 70 BPM and one at 140 BPM are a fixed step apart rather than 70 BPM apart.
3. **Tempo vs danceability (density).** Across 618,080 recordings the danceability score is highest around 92 BPM (median 1.15) and lower for slow and very fast tempos: the relationship is curved, not a straight line (Spearman ρ = -0.10). That's one reason the model uses several features instead of tempo alone.
4. **Tempo by genre tag**, with n and 95% intervals (Section 3).
5. **Models on held-out listening** (Section 6).
6. **What variety costs** (Section 6).
7. **Tempo and loudness by decade** (Section 3).

![Coverage funnel](../../results/figures/fig1_funnel.png)
<span class="cap">Figure 1. From raw measurements to distinct recordings (log scale). The last bar, in gray, is the served subset.</span>

![Tempo versus danceability density](../../results/figures/fig3_dance_tempo.png)
<span class="cap">Figure 3. Tempo vs danceability: a log-density heat map with the median danceability per tempo bin. A density plot is used because 600,000 dots would hide the structure.</span>

## 5. The interactive dashboard and what it reveals

The site has four pages:
- **Discover** is the listener's view: search, favorites, ten results, explanations and the variety controls. Each result can
  play Apple's 30-second preview (iTunes Search API, matched by artist and title, credited to iTunes) or open labeled listening links.
- **Explore** is a linked similarity map. It is a PCA of the songs on screen, and it reports how much variance the two axes keep.
  Clicking a point opens a side-by-side feature comparison.
- **Findings** holds the interactive charts, the model comparison, the probes and the measured site performance.
- **Methods** explains how the ranking works.

Presentation Mode (audience view, presenter view and print view) runs from the same build.

The interactions reveal things a static chart can't:
- **Why a song was picked.** Each "Why this song?" panel names the favorite it matched, the evidence (measured sound,
  co-listening or tags), shared tags, the shared-listener count when it is at least 5, and tempo and key in real units, for
  example "relative keys" or "half-time".
- **What variety changes.** Moving the variety control reports which songs entered and left the list, and how distinct artists
  and similarity changed.
- **Where the map misleads.** Two songs that look close on the map can be far apart in the full feature space. The page says so
  and reports how much variance the map keeps.

![Discover page with results and an explanation](img/discover.png)
<span class="cap">Screenshot. Discover: three demo tracks, ten results and one opened explanation.</span>

## 6. Recommendation models and evaluation

**Models.** The same ranking code combines favorites, applies exclusions and handles variety. Only the neighbor lists differ:

| Code | Model | Neighbors of a favorite |
|---|---|---|
| M0 | Popularity baseline | the most-listened songs in the training period (the same for everyone) |
| M1 | Genre-tag kNN | TF-IDF of MusicBrainz genre tags → SVD → cosine |
| M2 | Audio kNN | exact nearest neighbors in nine standardized audio dimensions; key placed on the circle of fifths |
| M3 | Co-listening SVD | truncated SVD of the users × songs matrix of log play counts; cosine of item factors |
| M4 | Hybrid | α · co-listening + (1 − α) · audio over both neighbor lists |

**Protocol (pre-registered before scoring).**
- **Split.** Training used listens before November 28, 2026; the test used listens after it. Hyperparameters were tuned on a
  validation split inside the training period (5,000 sampled listeners).
- **Test listeners.** 20,309 listeners had at least 3 songs in training and at least one new song in the test week.
- **Favorites and answers.** Each listener's favorites are their 3 most-played training songs. The answers are songs they played
  in the test week and never before (median 22 per listener).
- **Fairness.** All models share the same favorites, exclusions and catalog.

The validation period chose **M3 with SVD rank 128** (validation NDCG@10 0.0088, against 0.0078
for the best hybrid and 0.0013 for audio alone).

| Model | Recall@10 (95% CI) | NDCG@10 | Distinct artists | Coverage |
|---|---|---|---|---|
| M0 Popularity | 0.74% (0.69%–0.78%) | 0.0074 | 8.00 | 0.0% |
| M1 Genre tags | 0.71% (0.66%–0.77%) | 0.0082 | 6.70 | 11.4% |
| M2 Audio | 0.11% (0.09%–0.12%) | 0.0011 | 9.60 | 14.2% |
| **M3 Co-listening (default)** | **0.82% (0.76%–0.88%)** | 0.0090 | 8.12 | 7.2% |
| M4 Hybrid | 0.75% (0.69%–0.80%) | 0.0081 | 8.52 | 11.4% |

<span class="cap">Table 2. Held-out test, 20,309 listeners. Intervals are 95% bootstrap intervals over listeners. Coverage is the share of the served catalog recommended to at least one listener.</span>

**Confirmatory test.**
- **Unit of analysis.** The listener. Pairing removes differences between listeners, and each listener counts once.
- **Choice of test.** Per-listener recall is mostly zeros and very skewed, so I pre-registered a two-sided Wilcoxon signed-rank test.
- **Result.** W = 1,015,884, **p = 0.217**, n = 20,309.
- **Effect size.** Mean difference +0.09 percentage points (95% bootstrap CI +0.02 to +0.16);
  rank-biserial r = 0.035.
- **Conclusion.** Not statistically significant: the pre-registered Wilcoxon test gives p = 0.217, above α = 0.05. 90% of listeners get the same score from both methods (usually zero hits). Among the rest, 996 do better with the default and 1,050 do better with the baseline. The bootstrap interval for the mean difference (+0.02 to +0.16 points) is above zero, so the default's wins are larger on average. Still, because wins and losses are close to even, this is at most a small, inconsistent advantage.

In listener terms, the default's top ten contained fewer than one extra next-played song per hundred listeners, compared with
the popularity list. The difference is too inconsistent to call reliable.

**Why audio scored lowest.** The test rewards songs people actually played next, which favors co-listening and popularity. Audio
similarity finds songs that *sound* alike, which a listener may never have encountered. So a low score here does not show that
those songs are bad suggestions. This is the main limit of using held-out listening as a proxy for liking.

**By support level (descriptive).** Results depend on how much evidence a listener's favorites have:

| Favorites with both audio and ≥ 5 listeners | Listeners | Default | Baseline |
|---|---|---|---|
| All three | 4,543 | 0.80% | 1.01% |
| Some | 9,713 | 0.76% | 0.80% |
| None | 6,053 | 0.94% | 0.43% |

The popularity list does well for listeners whose favorites are mainstream. Co-listening helps most for listeners whose favorites
are newer or less measured.

![Model comparison](../../results/figures/fig5_models.png)
<span class="cap">Figure 5. Recall@10 with 95% intervals for each model on the held-out week.</span>

![What variety costs](../../results/figures/fig6_tradeoff.png)
<span class="cap">Figure 6. What variety costs (2,000 test listeners). At variety 0.5: recall 0.54%, 9.6 distinct artists, similarity 0.05.</span>

## 7. A success case, a weak match and an unavailable favorite

**Success.** The rehearsal set contains three labeled demo tracks: “One More Time” — Daft Punk · “Alone” — Marshmello · “Levels” — Avicii. It returns ten songs from 8
artists. The first is “Walk Thru Fire” — Vicetone feat. Meron Ryan, closest to Alone — Marshmello (similarity 0.99, evidence:
co-listening). With variety at 0.6, 8 of the ten change and the list covers
10 artists. A contrasting demo set (Take Five — The Dave Brubeck Quartet · Jolene — Dolly Parton · Smells Like Teen Spirit — Nirvana) starts with Come as You Are — Nirvana (1991); Tiny Dancer — Elton John (1971); An Ocean in Between the Waves — The War on Drugs (2014). It shares
no songs with the first set, so the two neighborhoods are distinct and each can be explained. Newer songs work too:
"BIRDS OF A FEATHER" (2024) has no measured audio, but it seeds through co-listening (listeners + tags). Its first results
are WILDFLOWER — Billie Eilish (2024); everything i wanted — Billie Eilish (2019); Forever With Me — Conan Gray (2024).

**Weak match.** "Take Five" by the Dave Brubeck Quartet seeds through co-listening, and its first results are
An Ocean in Between the Waves — The War on Drugs (2014); Quiet — The Smashing Pumpkins (1992); Business Time — Flight of the Conchords (2004). These are songs a few of the same listeners played, not jazz. With a small, self-selected group of
listeners, co-listening reflects personal playlists as much as musical kinship. The explanation panel labels the evidence, so
the user can see why.

**Unavailable favorite.** Some songs are in the catalog but have no measured audio, fewer than 5 listeners and no usable tags,
for example “My Boy Lollipop” — Millie Small. The app does not invent neighbors for them. It says the song can't be used and offers usable songs
by the same artist. If a song is not in the catalog, the app never substitutes a different song with the same name. All
18 of 18 smoke-test songs were found and 18 can seed. They cover mainstream and niche
artists, 1959 to 2024 releases, a cover that shares a title with the original ("Hurt") and several genres.

## 8. Bias, limitations and ethics

- **Age of the acoustic data.** AcousticBrainz stopped collecting in 2022. 84,244 of 92,466 served songs from 2023
  or later can still seed, almost all through co-listening, and their explanations can't compare sound.
- **Who the listeners are.** ListenBrainz users chose to publish their listening. They are not a sample of all listeners, and
  the co-listening neighbors carry their tastes.
- **Selection and popularity bias.** The served catalog keeps every co-listened song but only the most popular audio songs, so
  5,389,672 lesser-known versions with audio are missing. The popularity baseline is strong partly because the test
  rewards what people already play.
- **Artist and genre representation.** Genre tags are volunteer-entered and uneven, and many come only from the artist rather than
  the recording. Prolific artists contribute many songs: an artist-level check (one value per artist and genre) gives
  ε² = 0.060, against 0.039 per song.
- **Missing features.** 13,804 served entries can't seed at all (13,763 of them have no audio, listeners or tags), and many others rely on one kind of evidence.
- **Version ambiguity.** Version labels come from titles and comments, so an unlabeled live recording can pass as the studio take.
  Generic titles such as "Intro" can merge different tracks by one artist.
- **Projection distortion.** The 2-D map is a picture of the neighborhood, not the ranking, and it says how much variance it keeps.
- **Subjective taste.** Similarity is not enjoyment. The app never shows a probability of liking a song, and held-out listening is
  only a proxy.
- **Privacy and terms.** Only aggregated, pseudonymous counts are published. Spotify was not used because its developer terms forbid
  using its content in machine-learning models.

## 9. Recommendations and what I learned

**Recommendations.**
1. Use co-listening for songs with enough listeners, measured sound otherwise, and genre tags only as a labeled last resort.
2. Show the evidence for every pick.
3. Keep variety as an explicit control that reports what changed.
4. To learn whether people *like* the picks, run a blind, randomized listener study. Held-out listening can't answer that.

**What I learned.**
- Most of the effort went into identity: which rows are the same recording, which IDs were merged, and which "songs" are
  placeholders. One audit example (a "song" with thousands of recordings) changed the served catalog.
- Missing must stay missing; a zero would have invented matches.
- A simple popularity baseline is hard to beat on a next-listen test, and that result is worth reporting honestly.

## 10. Deviations, reproducibility and credits

**Deviations from the plan.**
- The listening window ran 2026-11-17 to 2026-12-02; the plan said "roughly" November 18 to December 1.
- Validation used a 5,000-listener sample.
- The served catalog includes songs with ≥ 5 listeners over the whole window, including the test week. All models share that
  catalog.
- Placeholders were removed after a first scoring run (default 0.84% vs baseline 0.74%, p = 0.096), and
  all models were re-scored. No model setting changed between the runs.

**Reproducibility.**
- One command (`bash scripts/quickstart.sh`) downloads the checked data bundle and serves the app.
- `pipeline/run_all.sh` rebuilds everything from the public dumps. Dependency versions are locked.
- The cleaned CSV (with SHA-256), source checksums, a data dictionary and tests are in the repository and its `data-v1` release.
- The site serves 792,179 entries as 3,977 static files (450 MB). Measured in Chrome against the GitHub Pages deployment (10 searches, 5 favorite sets, 2026-12-02): search median 288 ms (including the 120 ms pause after typing); recommendations median 673 ms the first time and 36 ms when repeated.

**Peer usability.** A usability kit is ready in `docs/usability/`: four tasks, an anonymous feedback template and a revision log.
The sessions have not been run yet, so no feedback is reported here.

**Data credits.** MusicBrainz (core data CC0; genre tags CC BY-NC-SA 3.0), AcousticBrainz (CC0) and ListenBrainz (CC0), all by the
MetaBrainz Foundation. Results built 2026-12-02.
