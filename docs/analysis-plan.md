# Analysis plan (pre-registered)

**Written and committed on 2026-12-02, before any model was scored on validation or test data.**
The commit that adds this file comes before the commit that adds the evaluation script's results. Any
change after that is listed under *Deviations* in the report.

## Question

> When I name several songs I like, which other songs are good candidates, what makes them similar,
> and what do I trade for more variety?

## Data used for evaluation

- ListenBrainz listens from the incremental dumps of 2026-11-19 to 2026-12-02 (listened_at roughly
  2026-11-18 to 2026-12-01). Before any counting, listens imported from Spotify, from Last.fm, or by the
  archive importer are removed (see `docs/cleaning.md`).
- Listens are mapped to catalog version groups by client-supplied MBID or by an exact normalized key
  that resolves to a single version group (see `pipeline/build_catalog.py`). Relevance is judged at the
  **song group** level, so another version of the same song counts as the same song.
- **Time split:** train = listened_at before 2026-11-28 00:00 UTC; test = from then on.
- **Validation split (tuning only):** inside the train period, train′ = before 2026-11-25 00:00 UTC and
  validation = 2026-11-25 to 2026-11-28. Hyperparameters are chosen on validation. Final models are
  refit on the full train period and scored **once** on test.

## Test users, favorites and hidden answers

- Candidates and answers are restricted to the served catalog: entries that can seed or be recommended.
- A user is a test user if they have **at least 3 distinct song groups** in the train period and **at
  least 1 relevant song group** in the test period.
- **Favorites (seeds):** the user's 3 most-played song groups in the train period (ties broken by the
  lower id), each represented by its most-played version. Every model gets the same favorites.
- **Relevant items:** song groups the user played in the test period and **never** in the train period,
  meaning new-to-them songs.

## Models compared

| Code | Model | Neighbors of a favorite |
|---|---|---|
| M0 | Popularity baseline | The same list for everyone: most distinct train-period listeners |
| M1 | Tag kNN | Cosine similarity of TF-IDF-weighted MusicBrainz genre tags |
| M2 | Content kNN (audio) | Distance in the scaled AcousticBrainz feature space (key on the circle of fifths) |
| M3 | Co-listening SVD | Cosine similarity of item factors from a truncated SVD of the train user × item matrix |
| M4 | Hybrid | α · co-listening similarity + (1 − α) · audio similarity over the union of both neighbor lists |

All models share the app's ranking:
- Favorites are combined as best similarity + 0.15 × second-best.
- The same exclusions apply: the favorites' own song groups, at most one entry per song group, and at most 2 per artist.
- Variety is set to 0 for the main comparison.
- When a model has fewer than 10 candidates, the remaining slots are filled from M0 (popularity backfill), so every model returns 10 songs.

Hyperparameters tuned on validation, with NDCG@10 as the selection metric:
- SVD rank k ∈ {32, 64, 128}
- Hybrid weight α ∈ {0.25, 0.5, 0.75}

**Default model:** whichever of M2, M3 and M4 has the highest validation NDCG@10.

## Metrics

- **Recall@10** = hits / min(10, number of relevant items), per user, then averaged.
- **NDCG@10** with binary relevance; the ideal DCG assumes min(10, |relevant|) hits.
- **Artist diversity** = distinct first-credited artists among the 10 picks (mean over users).
- **Catalog coverage** = share of served catalog entries recommended to at least one test user.
- **Uncertainty:** 95% percentile bootstrap intervals over users (2,000 resamples, seed 133).

## Primary inferential test (confirmatory)

- **H1:** the default model has higher per-user Recall@10 than the popularity baseline M0.
- **Test:** two-sided Wilcoxon signed-rank test on paired per-user differences, α = 0.05.
- **Effect size:** mean paired difference in Recall@10 with a 95% bootstrap CI, plus the matched-pairs rank-biserial correlation.

## Secondary and descriptive analyses (not confirmatory)

1. Results **by support level** of a user's favorites:
   - all 3 favorites have measured audio *and* ≥ 5 train listeners;
   - some do;
   - none do.
2. **Variety trade-off** for the default model, at variety settings 0, 0.25, 0.5, 0.75 and 1. Report:
   - Recall@10;
   - distinct artists;
   - mean pairwise similarity among the picks.
3. **Catalog description (exploratory):**
   - Tempo (BPM) by genre tag and by release decade: medians with bootstrap 95% CIs and n per group.
   - Kruskal–Wallis H with ε² effect size.
   - Labeled exploratory; no confirmatory claim.

## What will *not* be claimed

- No accuracy, enjoyment probability or mood claims for individual recommendations.
- Results describe ListenBrainz users in a two-week window, not listeners in general.

## Human-dependent steps (outcomes pending until they happen)

- Peer usability sessions (`docs/usability/`): planned, not yet run.
