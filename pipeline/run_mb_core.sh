#!/usr/bin/env bash
# Stream the MusicBrainz core dump (CC0) and keep only the tables Music Explorer needs.
set -euo pipefail
cd "$(dirname "$0")/.."
PY=.venv/bin/python
DUMP=${MB_DUMP:-$(curl -sS https://data.metabrainz.org/pub/musicbrainz/data/fullexport/LATEST)}
BASE=https://data.metabrainz.org/pub/musicbrainz/data/fullexport/$DUMP
echo "$DUMP" > data/raw/checksums/mb_fullexport_dump_id.txt
curl -sS "$BASE/SHA256SUMS" -o data/raw/checksums/mb_fullexport_SHA256SUMS.txt
$PY pipeline/fetch_stream.py --parallel ${FETCH_PARALLEL:-1} --sha-out data/raw/checksums/mb_core.json "$BASE/mbdump.tar.bz2" 2>logs/mb_core_fetch.log \
  | bzip2 -dc | $PY pipeline/ingest_mb_core.py
