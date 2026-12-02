#!/usr/bin/env bash
# Stream the MusicBrainz derived dump (tags: CC BY-NC-SA 3.0) and keep tag tables only.
set -euo pipefail
cd "$(dirname "$0")/.."
PY=.venv/bin/python
DUMP=${MB_DUMP:-$(cat data/raw/checksums/mb_fullexport_dump_id.txt)}
BASE=https://data.metabrainz.org/pub/musicbrainz/data/fullexport/$DUMP
$PY pipeline/fetch_stream.py --sha-out data/raw/checksums/mb_derived.json "$BASE/mbdump-derived.tar.bz2" 2>logs/mb_derived_fetch.log \
  | bzip2 -dc | $PY pipeline/ingest_mb_derived.py
