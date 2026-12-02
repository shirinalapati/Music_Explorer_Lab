#!/usr/bin/env bash
# Rebuild everything from the public dumps (streams ~33 GB; needs ~4 GB free disk, ~4 GB RAM, ~2 h).
# LOW_DISK=1 deletes the 1.6 GB MusicBrainz recording table once the catalog universe has been extracted.
#   bash pipeline/run_all.sh            # full rebuild
#   SKIP_INGEST=1 bash pipeline/run_all.sh   # reuse data/interim (after a successful ingest)
set -euo pipefail
cd "$(dirname "$0")/.."
PY=.venv/bin/python
mkdir -p logs data/raw/checksums data/interim data/processed data/served results/audit
RELEASE_TABLES=l_recording_url,link,link_type,medium,release,release_country,release_unknown_country,release_group,release_group_primary_type,release_group_secondary_type,release_group_secondary_type_join,release_status,track,url
if [ -z "${SKIP_INGEST:-}" ]; then
  bash pipeline/run_ab_features.sh                       # AcousticBrainz low-level dumps (CC0) -> ab_features.parquet
  FETCH_PARALLEL=${FETCH_PARALLEL:-6} bash pipeline/run_mb_core.sh   # MusicBrainz pass 1: recordings, credits, artists, ISRCs (CC0)
  bash pipeline/run_mb_derived.sh                        # MusicBrainz tags (CC BY-NC-SA 3.0)
  $PY pipeline/run_lb_window.py --max-days 14            # ListenBrainz incremental listens (CC0), provenance-filtered
  $PY pipeline/build_catalog.py --scan-only ${LOW_DISK:+--free-disk}  # catalog universe -> data/interim/universe.parquet
  MB_ONLY=$RELEASE_TABLES FETCH_PARALLEL=${FETCH_PARALLEL:-6} bash pipeline/run_mb_core.sh  # pass 2: release info + links, universe only
fi
$PY pipeline/build_catalog.py        # identity, versions, ISRC corroboration, ListenBrainz key maps
$PY pipeline/build_interactions.py   # pseudonymous (user, version, period) counts; train/test split
$PY pipeline/build_features.py       # served catalog, tiers, scaled audio features, audio + tag kNN
$PY pipeline/evaluate.py             # pre-registered time-split evaluation (docs/analysis-plan.md)
$PY pipeline/build_neighbors.py      # final neighbor lists with the configuration chosen on validation
$PY pipeline/probes.py               # smoke-test songs + verified demo sets
$PY pipeline/figures.py              # static figures + results/findings.json
$PY pipeline/export_site.py          # static data bundle -> data/served/data/v1
$PY pipeline/export_csv.py           # cleaned CSV (gz) + source manifest for the release
echo "done: data/served/data/v1, results/, data/releases/"
