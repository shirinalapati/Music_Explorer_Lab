# Music Explorer: Personalized Music Discovery

<p class="byline">Final report · Shirin Alapati · CS 133 Introduction to Data Visualization · San José State University · December 3, 2026<br>
Live app: <a href="{{url}}">{{url}}</a> · Code and data: <a href="{{repo}}">{{repo}}</a></p>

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
- ListenBrainz, for {{lb_kept}} public listens by {{lb_users}} pseudonymous users from {{lb_start}} to {{lb_end}}.

The served catalog has **{{catalog_n}} distinct recordings**. Versions are counted once and re-releases are collapsed.
**{{seedable_n}} ({{seedable_pct}})** of them can seed recommendations.

**Key findings.**
- **Co-listening ranks best on held-out listening, but not significantly.** A co-listening model (truncated SVD) was chosen on a
  validation period. On the later test week, it put {{default_recall}} of each listener's next new songs in its top 10,
  against {{M0_recall}} for a popularity baseline. The pre-registered Wilcoxon test is {{significant}} (p = {{p_value}}).
- **Variety has a measurable cost.** Raising variety from 0 to 1 lowers similarity among the picks from {{tr0_sim}} to
  {{tr1_sim}} and raises distinct artists from {{tr0_art}} to {{tr1_art}}, while held-out recall falls from {{tr0_recall}} to
  {{tr1_recall}}.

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
| AcousticBrainz submissions → distinct recordings (median of repeat measurements) | {{ab_subs}} | {{ab_mbids}} |
| Recordings still in MusicBrainz, following merges ({{ab_via_merge}} via redirects; {{ab_deleted}} deleted) | {{ab_mbids}} | {{ab_after_merge}} |
| MusicBrainz recordings → universe (has audio or appears in ListenBrainz) | {{mb_total}} | {{universe_n}} |
| Universe → version groups (re-releases collapsed) | {{universe_n}} | {{vgroups_n}} |
| Placeholder entries removed ({{placeholders_n}}: [unknown] or [no artist] credits, [untitled] titles) | {{vgroups_full}} | {{vgroups_clean}} |
| Served catalog (all songs with ≥ 5 listeners + audio songs by popularity + tagged songs) | {{vgroups_clean}} | {{catalog_n}} |

<span class="cap">Table 1. Cleaning funnel. Every count is generated from the pipeline's audit files ([docs/data-audit.md]({{repo}}/blob/main/docs/data-audit.md)).</span>

**Cleaning decisions and why.**
- **Repeat measurements.** {{ab_multi}} recordings were measured more than once by AcousticBrainz. I use the median of each
  numeric feature and the most common key. When tempo readings disagree by more than 4% ({{tempo_disagree}} recordings,
  usually half- or double-time readings), the recording is flagged rather than dropped.
- **Missing and impossible values.** Impossible values (tempo ≤ 0 or above 250 BPM, loudness outside 0–1, tuning outside
  400–480 Hz) become *unknown*. A missing feature is never treated as zero: distances use only the features both songs have.
- **Listening data.** Before counting, listens imported from Spotify, from Last.fm or by the archive importer are removed.
  The rest are matched to version groups by the client's recording ID, or by an exact (artist, title) key that resolves to one
  version. {{amb_keys}} ambiguous keys were rejected instead of guessed, and {{lb_match}} of kept listens matched.
- **Placeholders.** An audit example exposed MusicBrainz placeholders. The worst was {{placeholder_example}}, grouped as if
  it were one song. All {{placeholders_n}} placeholder entries are excluded from the served catalog.
- **Privacy.** Users are numbered pseudonymously, no usernames or histories leave the pipeline, and listener counts below 5 are
  published as 0.

**Served catalog.** Static hosting limits how much can be published. I serve:
- every version with at least 5 listeners;
- the 520,000 most popular versions with audio;
- 120,000 versions without audio that have tags or listeners.

{{not_served_audio}} versions with audio were left out. This selection favors well-known songs (Section 8).

## 3. Descriptive statistics and exploratory findings

The {{feat_n}} served recordings with audio have a median tempo of {{bpm_median}} BPM (IQR {{bpm_q1}}–{{bpm_q3}}, range
{{bpm_min}}–{{bpm_max}}). {{minor_pct}} are in a minor key, and the median earliest release year is {{year_median}}
(IQR {{year_q1}}–{{year_q3}}). Listening is very uneven: the median user has {{listens_median}} listens in the window
(75th percentile {{listens_q3}}, maximum {{listens_max}}). The most listened song has {{listeners_max}} distinct listeners,
while the 99th percentile has {{listeners_p99}}. These heavy tails are why I use medians, rank-based tests and per-listener
averages throughout.

**Genre and era (exploratory, as pre-registered).** {{fig_genre_insight}} By decade: {{fig_era_insight}}
These tests were labeled exploratory and are not corrected for multiple testing. With samples this large, the p-values are
uninformative, so the effect sizes (ε²) carry the conclusion: a song's genre or decade says little about its tempo.

## 4. Visual story

The seven static figures follow the question. Each one has a written insight, a design rationale, accessibility notes and a way
it could be misread ([docs/figures.md]({{repo}}/blob/main/docs/figures.md)). The same charts are interactive on the site's
Findings page.

1. **Coverage funnel.** How many distinct recordings survive each step and have usable evidence.
2. **Tempo distribution.** {{fig_tempo_insight}}
3. **Tempo vs danceability (density).** {{fig_dance_tempo_insight}}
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
  validation split inside the training period ({{val_users}} sampled listeners).
- **Test listeners.** {{test_users}} listeners had at least 3 songs in training and at least one new song in the test week.
- **Favorites and answers.** Each listener's favorites are their 3 most-played training songs. The answers are songs they played
  in the test week and never before (median {{relevant_median}} per listener).
- **Fairness.** All models share the same favorites, exclusions and catalog.

The validation period chose **M3 with SVD rank {{svd_k}}** (validation NDCG@10 {{val_best_ndcg}}, against {{val_hybrid_best}}
for the best hybrid and {{val_audio_ndcg}} for audio alone).

| Model | Recall@10 (95% CI) | NDCG@10 | Distinct artists | Coverage |
|---|---|---|---|---|
| M0 Popularity | {{M0_recall}} ({{M0_lo}}–{{M0_hi}}) | {{M0_ndcg}} | {{M0_div}} | {{M0_cov}} |
| M1 Genre tags | {{M1_recall}} ({{M1_lo}}–{{M1_hi}}) | {{M1_ndcg}} | {{M1_div}} | {{M1_cov}} |
| M2 Audio | {{M2_recall}} ({{M2_lo}}–{{M2_hi}}) | {{M2_ndcg}} | {{M2_div}} | {{M2_cov}} |
| **M3 Co-listening (default)** | **{{M3_recall}} ({{M3_lo}}–{{M3_hi}})** | {{M3_ndcg}} | {{M3_div}} | {{M3_cov}} |
| M4 Hybrid | {{M4_recall}} ({{M4_lo}}–{{M4_hi}}) | {{M4_ndcg}} | {{M4_div}} | {{M4_cov}} |

<span class="cap">Table 2. Held-out test, {{test_users}} listeners. Intervals are 95% bootstrap intervals over listeners. Coverage is the share of the served catalog recommended to at least one listener.</span>

**Confirmatory test.**
- **Unit of analysis.** The listener. Pairing removes differences between listeners, and each listener counts once.
- **Choice of test.** Per-listener recall is mostly zeros and very skewed, so I pre-registered a two-sided Wilcoxon signed-rank test.
- **Result.** W = {{W}}, **p = {{p_value}}**, n = {{test_users}}.
- **Effect size.** Mean difference {{mean_diff}} percentage points (95% bootstrap CI {{mean_diff_lo}} to {{mean_diff_hi}});
  rank-biserial r = {{rbc}}.
- **Conclusion.** {{test_conclusion}}

In listener terms, the default's top ten contained fewer than one extra next-played song per hundred listeners, compared with
the popularity list. The difference is too inconsistent to call reliable.

**Why audio scored lowest.** The test rewards songs people actually played next, which favors co-listening and popularity. Audio
similarity finds songs that *sound* alike, which a listener may never have encountered. So a low score here does not show that
those songs are bad suggestions. This is the main limit of using held-out listening as a proxy for liking.

**By support level (descriptive).** Results depend on how much evidence a listener's favorites have:

| Favorites with both audio and ≥ 5 listeners | Listeners | Default | Baseline |
|---|---|---|---|
| All three | {{sup_all_users}} | {{sup_all_recall}} | {{sup_all_base}} |
| Some | {{sup_some_users}} | {{sup_some_recall}} | {{sup_some_base}} |
| None | {{sup_none_users}} | {{sup_none_recall}} | {{sup_none_base}} |

The popularity list does well for listeners whose favorites are mainstream. Co-listening helps most for listeners whose favorites
are newer or less measured.

![Model comparison](../../results/figures/fig5_models.png)
<span class="cap">Figure 5. Recall@10 with 95% intervals for each model on the held-out week.</span>

![What variety costs](../../results/figures/fig6_tradeoff.png)
<span class="cap">Figure 6. What variety costs ({{tr_users}} test listeners). At variety 0.5: recall {{trmid_recall}}, {{trmid_art}} distinct artists, similarity {{trmid_sim}}.</span>

## 7. A success case, a weak match and an unavailable favorite

**Success.** The rehearsal set contains three labeled demo tracks: {{snap_seeds}}. It returns ten songs from {{snap_art0}}
artists. The first is {{snap_first}}, closest to {{snap_first_matched}} (similarity {{snap_first_close}}, evidence:
{{snap_first_evidence}}). With variety at {{snap_variety}}, {{snap_entered}} of the ten change and the list covers
{{snap_art1}} artists. A contrasting demo set ({{ex2_seeds}}) starts with {{ex2_first3}}. It shares
{{ex_overlap}} with the first set, so the two neighborhoods are distinct and each can be explained. Newer songs work too:
"BIRDS OF A FEATHER" (2024) has no measured audio, but it seeds through co-listening ({{probe_birds_tier}}). Its first results
are {{probe_birds_top3}}.

**Weak match.** "Take Five" by the Dave Brubeck Quartet seeds through co-listening, and its first results are
{{probe_takefive_top3}}. These are songs a few of the same listeners played, not jazz. With a small, self-selected group of
listeners, co-listening reflects personal playlists as much as musical kinship. The explanation panel labels the evidence, so
the user can see why.

**Unavailable favorite.** Some songs are in the catalog but have no measured audio, fewer than 5 listeners and no usable tags,
for example {{lookup_example}}. The app does not invent neighbors for them. It says the song can't be used and offers usable songs
by the same artist. If a song is not in the catalog, the app never substitutes a different song with the same name. All
{{probes_found}} of {{probes_n}} smoke-test songs were found and {{probes_usable}} can seed. They cover mainstream and niche
artists, 1959 to 2024 releases, a cover that shares a title with the original ("Hurt") and several genres.

## 8. Bias, limitations and ethics

- **Age of the acoustic data.** AcousticBrainz stopped collecting in 2022. {{recent_n}} of {{recent_total}} served songs from 2023
  or later can still seed, almost all through co-listening, and their explanations can't compare sound.
- **Who the listeners are.** ListenBrainz users chose to publish their listening. They are not a sample of all listeners, and
  the co-listening neighbors carry their tastes.
- **Selection and popularity bias.** The served catalog keeps every co-listened song but only the most popular audio songs, so
  {{not_served_audio}} lesser-known versions with audio are missing. The popularity baseline is strong partly because the test
  rewards what people already play.
- **Artist and genre representation.** Genre tags are volunteer-entered and uneven, and many come only from the artist rather than
  the recording. Prolific artists contribute many songs: an artist-level check (one value per artist and genre) gives
  ε² = {{genre_eps_artist}}, against {{genre_eps}} per song.
- **Missing features.** {{noseed_n}} served entries can't seed at all ({{lookup_n}} of them have no audio, listeners or tags), and many others rely on one kind of evidence.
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
- The listening window ran {{lb_start}} to {{lb_end}}; the plan said "roughly" November 18 to December 1.
- Validation used a {{val_users}}-listener sample.
- The served catalog includes songs with ≥ 5 listeners over the whole window, including the test week. All models share that
  catalog.
- Placeholders were removed after a first scoring run (default {{run1_default}} vs baseline {{run1_base}}, p = {{run1_p}}), and
  all models were re-scored. No model setting changed between the runs.

**Reproducibility.**
- One command (`bash scripts/quickstart.sh`) downloads the checked data bundle and serves the app.
- `pipeline/run_all.sh` rebuilds everything from the public dumps. Dependency versions are locked.
- The cleaned CSV (with SHA-256), source checksums, a data dictionary and tests are in the repository and its `data-v1` release.
- The site serves {{bundle_text}}. {{latency_text}}

**Peer usability.** A usability kit is ready in `docs/usability/`: four tasks, an anonymous feedback template and a revision log.
The sessions have not been run yet, so no feedback is reported here.

**Data credits.** MusicBrainz (core data CC0; genre tags CC BY-NC-SA 3.0), AcousticBrainz (CC0) and ListenBrainz (CC0), all by the
MetaBrainz Foundation. Results built {{built}}.
