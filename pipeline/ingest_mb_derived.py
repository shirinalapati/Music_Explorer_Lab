#!/usr/bin/env python3
"""Extract community tags from the MusicBrainz *derived* dump (mbdump-derived.tar.bz2).

Licensing: tags are MusicBrainz "supplementary data" under CC BY-NC-SA 3.0 (not CC0).
Any published table derived from them carries the same licence (see docs/data-sources.md).

Usage:  fetch_stream.py .../mbdump-derived.tar.bz2 | bzip2 -dc | ingest_mb_derived.py
Outputs: data/interim/mb_tag.parquet, mb_recording_tag.parquet, mb_release_group_tag.parquet,
         mb_artist_tag.parquet, mb_release_group_meta.parquet (first release year per release group)
"""
import sys
import tarfile
import time
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import INTERIM, RESULTS, log, write_json  # noqa: E402

NULL = b"\\N"


def unesc(b):
    if b == NULL:
        return None
    s = b.decode("utf-8", "replace")
    if "\\" in s:
        s = s.replace("\\\\", "\x00").replace("\\t", "\t").replace("\\n", "\n").replace("\x00", "\\")
    return s


def toint(b):
    return None if b == NULL else int(b)


TABLES = {
    # name: (output, [(col, idx, type, conv)])
    "tag": ("mb_tag", [("id", 0, pa.int32(), int), ("name", 1, pa.string(), unesc), ("ref_count", 2, pa.int32(), int)]),
    "recording_tag": ("mb_recording_tag", [("recording", 0, pa.int32(), int), ("tag", 1, pa.int32(), int), ("count", 2, pa.int32(), int)]),
    "release_group_tag": ("mb_release_group_tag", [("release_group", 0, pa.int32(), int), ("tag", 1, pa.int32(), int), ("count", 2, pa.int32(), int)]),
    "artist_tag": ("mb_artist_tag", [("artist", 0, pa.int32(), int), ("tag", 1, pa.int32(), int), ("count", 2, pa.int32(), int)]),
    "release_group_meta": ("mb_release_group_meta", [("id", 0, pa.int32(), int), ("release_count", 1, pa.int32(), int),
                                                     ("first_year", 2, pa.int16(), toint), ("rating", 5, pa.int16(), toint),
                                                     ("rating_count", 6, pa.int32(), toint)]),
}


def main():
    meta = {"members_seen": [], "rows": {}}
    t0 = time.time()
    tf = tarfile.open(fileobj=sys.stdin.buffer, mode="r|")
    for m in tf:
        name = m.name.split("/")[-1]
        meta["members_seen"].append(name)
        if not m.isfile():
            continue
        f = tf.extractfile(m)
        if name in ("TIMESTAMP", "SCHEMA_SEQUENCE", "REPLICATION_SEQUENCE"):
            meta[name] = f.read().decode().strip()
            continue
        if name not in TABLES:
            continue
        out, cols = TABLES[name]
        buf = {c[0]: [] for c in cols}
        for line in f:
            p = line.rstrip(b"\n").split(b"\t")
            for c, i, _, conv in cols:
                buf[c].append(conv(p[i]) if i < len(p) else None)
        tbl = pa.table({c: pa.array(buf[c], type=t) for c, _, t, _ in cols})
        pq.write_table(tbl, INTERIM / f"{out}.parquet", compression="zstd")
        meta["rows"][name] = tbl.num_rows
        log(f"{name}: {tbl.num_rows:,} rows")
    meta["seconds"] = round(time.time() - t0)
    write_json(INTERIM / "mb_derived_meta.json", meta)
    write_json(RESULTS / "audit" / "mb_derived_extract.json", meta)
    log("done")


if __name__ == "__main__":
    main()
