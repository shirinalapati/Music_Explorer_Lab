# Build status / checkpoints

Living checkpoint file so work can resume in a new session. Newest entries first.

## 2026-12-02 15:30 — 30-second previews; clearer missing-audio notes (deployed and verified)
- ADDED: **Preview** on every result (and the Explore panel) streams Apple's 30-second clip from the iTunes Search API,
  credited "provided courtesy of iTunes" next to the official "Listen on Apple Music" badge (Apple's Search API terms,
  "Legal" section; docs/previews.md maps each condition). Looked up only on click; at most 18 calls/min; one retry per request.
  Matching never substitutes a different song (same artist and base title; no karaoke/cover/instrumental/sped-up; same version
  preferred, otherwise labeled). iPhones get a labeled Apple Music search link: Apple redirects the Search API to musics:// there.
- Availability (results/preview_coverage.json, 106-song stratified sample, 0 failed requests): 87 found (82%); demo favorites 6/6,
  popular 35/40, 2023+ 21/30, older 25/30. All 20 demo results (both example sets) found a preview in a real browser.
- CHANGED: the "Audio" badge now reads "Audio features" (measured analysis, not playable sound). "Why this song?" notes now say
  which song lacks measured audio and why (released after AcousticBrainz stopped in 2022, or never analyzed).
- Tests: vitest 235, pytest 75, Playwright 22/22 on the local build (Apple mocked in E2E). Report re-rendered (9 pages).
- DEPLOYED and verified signed out: main 19c09ed → gh-pages; live build.json reported 19c09ed. Playwright 22/22 against
  https://shirinalapati.github.io/Music_Explorer_Lab/ (Apple mocked), plus one real preview on the live site: “Walk Thru Fire”
  played (2.4 s of 30 s), badge loaded, store link to the Apple Music track page, Explore-panel preview worked, no console errors.
- Outstanding human steps (unchanged): peer usability sessions, rehearsal, presenting on Thursday, December 3, 2026, and
  submitting the report on Canvas.

## 2026-12-02 08:55 — deployed and verified signed out
- Pushed main (02c9906..d68acbc, fast-forward). GitHub Pages serves gh-pages from https://shirinalapati.github.io/Music_Explorer_Lab/
  (build.json reports the deployed main commit). Release `data-v1` holds the site data tarball, the cleaned CSV, their
  SHA-256 files and SOURCES.json; download URLs and checksums verified without signing in.
- Playwright 19/19 against the live site (`E2E_BASE_URL=https://shirinalapati.github.io/Music_Explorer_Lab/`).
- Fresh clone: all 29 README repository links resolve; `bash scripts/quickstart.sh` downloaded the bundle, verified its checksum,
  installed and built (its final serve step only failed because port 4173 was busy); that build passed 19/19 on another port.
- Live latency (results/latency_live.json): search median 288 ms, recommendations 673 ms first time / 36 ms repeated.
- Outstanding human steps: peer usability sessions (docs/usability/), rehearsal, presenting on Thursday, December 3, 2026,
  and submitting the report on Canvas.

## 2026-12-02 08:50 — app verified, report and slides printed (resumable checkpoint)
- FIXED (app): clicking "Find similar songs" after typing favorites froze Discover in an infinite render loop
  (URL → state → URL; parsing the URL always produced a new seeds array). The store now ignores no-op updates
  (unit test `tests/unit/store.test.ts`). Found by the E2E suite on the production build.
- FIXED (charts): long category labels were clipped (catalog funnel on the slide and Findings page); charts now
  wrap labels to the space they get, stack two-panel figures on phones, and fig5 shows two-decimal values above
  the dots. Deck captions and the limits slide fit the 1600×900 stage; the results slide states p = 0.217, not significant.
- DONE: production build; vitest 208, pytest 75, Playwright 19/19 (desktop, mobile, projector) on the local build.
  Local latency (results/latency_local.json): search median 182 ms (incl. 120 ms typing pause), recommendations
  212 ms first time / 28 ms repeated. Report PDF 9 pages; slides PDF 9 pages; screenshots in docs/report/img.
- NOTE: figures.py took 11–33 min under heavy machine load (normally ~20 s). Limits text was corrected in figures.py
  and applied to both findings.json copies to avoid another run; a rebuild reproduces the same text.
- NEXT: commit → push main → deploy gh-pages → enable Pages → data-v1 release → verify live site signed out →
  live latency → fresh-clone link check.

## 2026-12-02 02:30 — models evaluated, placeholders removed, export fixed
- DONE build_features → evaluate → build_neighbors → probes → figures → audit_tables on the final served catalog
  (792,179 entries; 778,375 can seed). Validation chose M3 co-listening SVD (k=128). Test: M3 Recall@10 0.82%
  vs popularity 0.74%; pre-registered Wilcoxon p = 0.217 (not significant), reported as found.
- FIXED: MusicBrainz placeholders ([unknown]/[no artist]… artists by MBID, [untitled]/[silence] titles) were being served;
  23,102 placeholder version groups are now excluded. First-run numbers kept in results/eval/evaluation_run1_with_placeholders.json
  and disclosed as a deviation.
- FIXED: export_site search-index splitter looped forever on keys with characters above U+FFFF (sentinel bug) and grew to
  a 24 GB footprint; sentinel is now U+10FFFF with a no-progress guard. Watchdog now tracks memory footprint, not RSS.
- Disk: deleted regenerable intermediates (MB core/release tables, universe, AB extract, audio/tag neighbor matrices) to make
  room; `pipeline/run_all.sh` rebuilds them.
- NEXT: export_site/export_csv → make_docs → web build → E2E → latency → report/deck PDFs → commit/push → deploy → release → verify.

## 2026-12-02 01:58 — catalog built (resumable checkpoint)
- MusicBrainz ingest is now two passes (disk/RAM): pass 1 core tables → `build_catalog.py --scan-only
  [--free-disk]` writes data/interim/universe.parquet + universe_ids.npy (9,746,270 candidate recordings)
  → pass 2 `MB_ONLY=<release tables> pipeline/run_mb_core.sh` streams release info + listening links for
  the universe only (peak 0.9 GB). mb_recording.parquet was deleted after the scan (--free-disk).
- DONE build_catalog.py: 6,959,449 version groups (6,029,763 with audio), 52 s, peak RSS 5.0 GB.
- DONE build_interactions.py: 8,698,114 kept listens, 76.9% matched, 30,528 users, 152,215 versions ≥5 listeners.
- Laptop limits: keep each job < ~6 GB RSS (scratchpad watchdog.sh kills above the limit); disk ~3 GB free.
  data/interim/mb_*, ab_features.parquet and universe.parquet can be deleted once catalog_full.parquet is final.
- NEXT: build_features → evaluate → build_neighbors → probes → figures → export_site → export_csv → web build → e2e → deploy.

## 2026-12-02 01:17 — pipeline stage 2 (resumable checkpoint)
- DONE ListenBrainz window: 14 dumps (2796..2824, files 2026-11-19..2026-12-02), 8.7M kept listens,
  31,595 users, 2.56M distinct (artist,title) keys; outputs data/interim/lb/day_*.parquet.
- DONE MB derived (tags): mb_tag / mb_recording_tag / mb_release_group_tag / mb_artist_tag / rg_meta.
- MB core run 1 wrote recording, redirect, artist(+credit, alias), isrc, genre tables but stalled
  in the `url` table (per-line np.searchsorted copied the array each call). Fixed (Python set) and
  re-running ONLY the release/url tables with `MB_ONLY=... FETCH_PARALLEL=6 pipeline/run_mb_core.sh`
  (fetch_stream.py gained an ordered parallel-range mode; ~7 MB/s vs ~1.7 MB/s single).
- Pre-registered docs/analysis-plan.md (commit 42b07e0, 2026-12-02T01:00-08:00) before any scoring.
- Spotify checked (docs/spotify.md): dev mode = 5 allow-listed users + Premium owner → ship OFF.
- Tests: `cd web && npx vitest run` (197 pass incl. TS↔Python parity), `.venv/bin/python -m pytest tests` (74 pass).
- NEXT (in order): build_catalog.py → build_interactions.py → build_features.py → evaluate.py →
  build_neighbors.py → figures/findings → probes/examples → export_site.py → web build → e2e → deploy.

## 2026-12-02 (night) — data ingest
- Disk on the build laptop is tight (~4 GB free) and RAM is shared with other apps: every bulk
  dump is **streamed** (pipeline/fetch_stream.py → zstd/bzip2 → parser); never store raw dumps.
- DONE `pipeline/run_ab_features.sh` → data/interim/ab_features.parquet (7,564,215 recordings from
  29,460,584 AcousticBrainz submissions; SHA-256 of all three dumps verified against sha256sums).
- RUNNING `pipeline/run_lb_window.py --max-days 14` → data/interim/lb/day_*.parquet (ListenBrainz
  incremental dumps 2026-11-19..2026-12-02; provenance filter drops Spotify/Last.fm/archive imports).
- RUNNING `pipeline/run_mb_core.sh` (MB full export 20261202-002233) → data/interim/mb_*.parquet
- RUNNING `pipeline/run_mb_derived.sh` → MB tags (CC BY-NC-SA) → data/interim/mb_*tag.parquet
- NEXT: pipeline/build_catalog.py (join, version groups, tiers) → models → evaluation → export → web.
