# Build status / checkpoints

Living checkpoint file so work can resume in a new session. Newest entries first.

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
