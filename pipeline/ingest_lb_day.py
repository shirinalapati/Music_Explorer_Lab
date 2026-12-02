#!/usr/bin/env python3
"""Reduce one ListenBrainz incremental listens dump (JSON lines, CC0) to compact, private rows.

Usage:  fetch_stream.py URL | zstd -dc | ingest_lb_day.py --dump-id 2820

Provenance filter (docs/data-sources.md): a listen is DROPPED if its raw record
  * mentions Spotify anywhere (music_service spotify.com, spotify_id, origin_url, media
    player "Spotify", ...) -- Spotify-derived content must never reach the model;
  * was imported from Last.fm (Last.fm importer client, listening_from=lastfm, lastfm_* ids);
  * came from the ListenBrainz Archive Importer (bulk history files, e.g. streaming-service exports);
  * has a timestamp outside [dump start - 24 h, dump end + 1 h] (back-filled history imports).
Kept listens are reduced to (numeric user id, normalized artist+title hash, client-supplied
recording MBID if any, count, first/last timestamp) per user per day. Usernames and free text
are never written. Output stays in data/interim/lb/ (git-ignored, never published).
"""
import argparse
import array
import collections
import hashlib
import re
import sys
import tarfile
import time
from datetime import datetime
from pathlib import Path

import numpy as np
import orjson
import pyarrow as pa
import pyarrow.parquet as pq

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import INTERIM, norm_text, write_json  # noqa: E402

UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
OUT = INTERIM / "lb"
OUT.mkdir(parents=True, exist_ok=True)


def parse_ts(s: str) -> int:
    return int(datetime.fromisoformat(s.strip().replace(" ", "T")).timestamp())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dump-id", required=True)
    args = ap.parse_args()
    t0 = time.time()
    st = collections.Counter()
    clients = collections.Counter()
    users = array.array("i"); tss = array.array("i"); hs = array.array("Q"); mh = array.array("Q"); ml = array.array("Q")
    acache: dict = {}; tcache: dict = {}
    meta = {"dump_id": args.dump_id}
    tf = tarfile.open(fileobj=sys.stdin.buffer, mode="r|")
    lo_ts = hi_ts = None
    for m in tf:
        name = m.name.split("/")[-1]
        if not m.isfile():
            continue
        f = tf.extractfile(m)
        if name in ("START_TIMESTAMP", "END_TIMESTAMP", "SCHEMA_SEQUENCE"):
            meta[name] = f.read().decode().strip()
            if "START_TIMESTAMP" in meta and "END_TIMESTAMP" in meta:
                lo_ts = parse_ts(meta["START_TIMESTAMP"]) - 86400
                hi_ts = parse_ts(meta["END_TIMESTAMP"]) + 3600
            continue
        if not name.endswith(".listens"):
            continue
        assert lo_ts is not None, "timestamps must precede listens"
        for line in f:
            st["total"] += 1
            if b"potify" in line:
                st["excluded_spotify"] += 1; continue
            if b"lastfm" in line or b"last.fm" in line or b"Last.fm" in line or b"LastFM" in line:
                st["excluded_lastfm_import"] += 1; continue
            if b"Archive Importer" in line:
                st["excluded_archive_import"] += 1; continue
            try:
                d = orjson.loads(line)
            except orjson.JSONDecodeError:
                st["parse_error"] += 1; continue
            ts = d.get("timestamp") or 0
            if ts < lo_ts or ts > hi_ts:
                st["excluded_outside_time_window"] += 1; continue
            tm = d.get("track_metadata") or {}
            ai = tm.get("additional_info") or {}
            artist = tm.get("artist_name") or ""; title = tm.get("track_name") or ""
            a = acache.get(artist)
            if a is None:
                a = norm_text(artist, drop_feat=True)
                if len(acache) > 400_000:
                    acache.clear()
                acache[artist] = a
            t = tcache.get(title)
            if t is None:
                t = norm_text(title, drop_feat=True)
                if len(tcache) > 400_000:
                    tcache.clear()
                tcache[title] = t
            if not a or not t:
                st["excluded_empty_text"] += 1; continue
            clients[str(ai.get("submission_client") or ai.get("media_player") or "unspecified")[:60]] += 1
            h = int.from_bytes(hashlib.blake2b((a + "\x1f" + t).encode("utf-8"), digest_size=8).digest(), "big")
            mb = ai.get("recording_mbid")
            if isinstance(mb, str) and UUID_RE.match(mb.lower().strip()):
                x = mb.lower().strip().replace("-", "")
                mh.append(int(x[:16], 16)); ml.append(int(x[16:], 16)); st["kept_with_client_mbid"] += 1
            else:
                mh.append(0); ml.append(0)
            users.append(int(d.get("user_id") or 0)); tss.append(int(ts)); hs.append(h)
            st["kept"] += 1
            if st["total"] % 2_000_000 == 0:
                print(f"[lb {args.dump_id}] {st['total']:,} lines, kept {st['kept']:,} ({time.time()-t0:.0f}s)", flush=True)
    u = np.frombuffer(users, np.int32); tsa = np.frombuffer(tss, np.int32); ha = np.frombuffer(hs, np.uint64)
    mha = np.frombuffer(mh, np.uint64); mla = np.frombuffer(ml, np.uint64)
    order = np.lexsort((tsa, mla, mha, ha, u))
    u, tsa, ha, mha, mla = u[order], tsa[order], ha[order], mha[order], mla[order]
    new = np.r_[True, (u[1:] != u[:-1]) | (ha[1:] != ha[:-1]) | (mha[1:] != mha[:-1]) | (mla[1:] != mla[:-1])] if len(u) else np.array([], bool)
    starts = np.flatnonzero(new)
    cnt = np.diff(np.r_[starts, len(u)])
    last = np.maximum.reduceat(tsa, starts) if len(starts) else np.array([], np.int32)
    tbl = pa.table({"user_id": u[starts], "h": ha[starts], "mbid_hi": mha[starts], "mbid_lo": mla[starts],
                    "n": np.minimum(cnt, 65535).astype(np.uint16), "first_ts": tsa[starts], "last_ts": last.astype(np.int32)})
    path = OUT / f"day_{args.dump_id}.parquet"
    pq.write_table(tbl, path, compression="zstd")
    meta.update({"stats": dict(st), "top_clients_kept": clients.most_common(40), "rows_written": tbl.num_rows,
                 "distinct_users": int(len(np.unique(u))) if len(u) else 0, "seconds": round(time.time() - t0)})
    write_json(OUT / f"day_{args.dump_id}.json", meta)
    print(f"[lb {args.dump_id}] done: {dict(st)} rows={tbl.num_rows:,} in {time.time()-t0:.0f}s", flush=True)


if __name__ == "__main__":
    main()
