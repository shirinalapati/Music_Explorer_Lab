# Build status / checkpoints

Living checkpoint file so work can resume in a new session. Newest entries first.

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
