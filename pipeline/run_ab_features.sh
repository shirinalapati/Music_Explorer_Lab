#!/usr/bin/env bash
# Stream the three AcousticBrainz low-level feature dumps (2022-06-23, CC0) and reduce them to
# one row per recording MBID (data/interim/ab_features.parquet). Nothing bulky is stored.
set -euo pipefail
cd "$(dirname "$0")/.."
curl -sS https://data.metabrainz.org/pub/musicbrainz/acousticbrainz/dumps/acousticbrainz-lowlevel-features-20220623/sha256sums \
  -o data/raw/checksums/ab_features_sha256sums.txt
.venv/bin/python pipeline/ingest_ab_features.py
