#!/usr/bin/env python3
"""Extract the MusicBrainz core tables we need from a streamed mbdump.tar.bz2.

Usage:  fetch_stream.py .../mbdump.tar.bz2 | bzip2 -dc | ingest_mb_core.py

MusicBrainz core data is CC0. Tables are PostgreSQL COPY text (tab separated, \\N = NULL).
Outputs (data/interim/):
  mb_recording.parquet            id, gid (hi/lo u64), name, artist_credit, length_ms, comment, video
  mb_recording_redirect.parquet   old gid (hi/lo) -> new recording id   (merged recordings)
  mb_artist_credit.parquet        id, name (display credit, e.g. "Marshmello feat. Khalid")
  mb_artist_credit_name.parquet   artist_credit, position, artist, name, join_phrase
  mb_artist.parquet               id, gid, name, sort_name, type, begin_year, area, comment
  mb_artist_alias.parquet         artist, name, locale, type, primary_for_locale
  mb_isrc.parquet                 recording, isrc
  mb_recording_release_info.parquet  per recording: first_year, appearances, flags, representative release
  mb_recording_url.parquet        recording, link_type name, url  (streaming / download pages)
  mb_genre.parquet, mb_genre_alias.parquet
  mb_dump_meta.json               TIMESTAMP, SCHEMA_SEQUENCE, row counts
"""
import json
import os
import sys
import tarfile
import time
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import INTERIM, RESULTS, log, uuid_bytes_to_u64, write_json  # noqa: E402

NULL = b"\\N"
CHUNK = 500_000


def unesc(b: bytes):
    if b == NULL:
        return None
    s = b.decode("utf-8", "replace")
    if "\\" in s:
        s = s.replace("\\\\", "\x00").replace("\\t", "\t").replace("\\n", "\n").replace("\\r", "\r").replace("\x00", "\\")
    return s


def toint(b: bytes, default=-1):
    return default if b == NULL else int(b)


def gids_to_u64(gids: list) -> tuple[np.ndarray, np.ndarray]:
    raw = np.frombuffer(b"".join(gids), dtype=np.uint8).reshape(-1, 36)
    hi, lo, valid = uuid_bytes_to_u64(raw)
    assert valid.all(), "invalid gid in dump"
    return hi, lo


class ChunkWriter:
    def __init__(self, name: str, schema: pa.Schema):
        self.path = INTERIM / f"{name}.parquet"
        self.tmp = self.path.with_suffix(".parquet.tmp")
        self.schema = schema
        self.writer = pq.ParquetWriter(self.tmp, schema, compression="zstd")
        self.rows = 0

    def write(self, cols: dict):
        tbl = pa.table(cols, schema=self.schema)
        self.writer.write_table(tbl)
        self.rows += tbl.num_rows

    def close(self):
        self.writer.close()
        self.tmp.replace(self.path)
        return self.rows


# ------------------------------------------------------------------ table handlers
def h_recording(f, meta):
    w = ChunkWriter("mb_recording", pa.schema([
        ("id", pa.int32()), ("gid_hi", pa.uint64()), ("gid_lo", pa.uint64()), ("name", pa.string()),
        ("artist_credit", pa.int32()), ("length_ms", pa.int32()), ("comment", pa.string()), ("video", pa.bool_())]))
    ids, gids, names, acs, lens, comments, videos = [], [], [], [], [], [], []

    def flush():
        hi, lo = gids_to_u64(gids)
        w.write({"id": ids, "gid_hi": hi, "gid_lo": lo, "name": names, "artist_credit": acs,
                 "length_ms": lens, "comment": comments, "video": videos})
        for lst in (ids, gids, names, acs, lens, comments, videos):
            lst.clear()

    for line in f:
        p = line.rstrip(b"\n").split(b"\t")
        ids.append(int(p[0])); gids.append(p[1]); names.append(unesc(p[2])); acs.append(int(p[3]))
        lens.append(None if p[4] == NULL else int(p[4]))
        c = unesc(p[5]); comments.append(c if c else None)
        videos.append(p[8] == b"t")
        if len(ids) >= CHUNK:
            flush()
    if ids:
        flush()
    meta["rows"]["recording"] = w.close()


def h_recording_gid_redirect(f, meta):
    gids, new = [], []
    for line in f:
        p = line.rstrip(b"\n").split(b"\t")
        gids.append(p[0]); new.append(int(p[1]))
    hi, lo = gids_to_u64(gids) if gids else (np.array([], np.uint64), np.array([], np.uint64))
    pq.write_table(pa.table({"gid_hi": hi, "gid_lo": lo, "new_id": pa.array(new, pa.int32())}),
                   INTERIM / "mb_recording_redirect.parquet", compression="zstd")
    meta["rows"]["recording_gid_redirect"] = len(new)


def simple_table(name, out, cols, types, convert):
    def handler(f, meta):
        w = ChunkWriter(out, pa.schema(list(zip(cols, types))))
        buf = {c: [] for c in cols}
        n = 0
        for line in f:
            p = line.rstrip(b"\n").split(b"\t")
            row = convert(p)
            if row is None:
                continue
            for c, v in zip(cols, row):
                buf[c].append(v)
            n += 1
            if n % CHUNK == 0:
                w.write(buf); buf = {c: [] for c in cols}
        if buf[cols[0]]:
            w.write(buf)
        meta["rows"][name] = w.close()
    return handler


H = {
    "recording": h_recording,
    "recording_gid_redirect": h_recording_gid_redirect,
    "artist_credit": simple_table("artist_credit", "mb_artist_credit", ["id", "name"], [pa.int32(), pa.string()],
                                  lambda p: (int(p[0]), unesc(p[1]))),
    "artist_credit_name": simple_table(
        "artist_credit_name", "mb_artist_credit_name", ["artist_credit", "position", "artist", "name", "join_phrase"],
        [pa.int32(), pa.int16(), pa.int32(), pa.string(), pa.string()],
        lambda p: (int(p[0]), int(p[1]), int(p[2]), unesc(p[3]), unesc(p[4]))),
    "artist": simple_table(
        "artist", "mb_artist", ["id", "gid", "name", "sort_name", "begin_year", "type", "area", "gender", "comment"],
        [pa.int32(), pa.string(), pa.string(), pa.string(), pa.int16(), pa.int16(), pa.int32(), pa.int16(), pa.string()],
        lambda p: (int(p[0]), p[1].decode(), unesc(p[2]), unesc(p[3]), toint(p[4], None), toint(p[10], None),
                   toint(p[11], None), toint(p[12], None), unesc(p[13]) or None)),
    "artist_alias": simple_table(
        "artist_alias", "mb_artist_alias", ["artist", "name", "locale", "type", "sort_name", "primary_for_locale"],
        [pa.int32(), pa.string(), pa.string(), pa.int16(), pa.string(), pa.bool_()],
        lambda p: (int(p[1]), unesc(p[2]), unesc(p[3]), toint(p[6], None), unesc(p[7]), p[14] == b"t")),
    "isrc": simple_table("isrc", "mb_isrc", ["recording", "isrc"], [pa.int32(), pa.string()],
                         lambda p: (int(p[1]), p[2].decode())),
    "genre": simple_table("genre", "mb_genre", ["id", "gid", "name"], [pa.int32(), pa.string(), pa.string()],
                          lambda p: (int(p[0]), p[1].decode(), unesc(p[2]))),
    "genre_alias": simple_table("genre_alias", "mb_genre_alias", ["genre", "name"], [pa.int32(), pa.string()],
                                lambda p: (int(p[1]), unesc(p[2]))),
}

# ------------------------------------------------------------------ release info and listening links
# The release tables are read in a second pass, after `build_catalog.py --scan-only` has written the
# catalog universe (data/interim/universe_ids.npy). Tables arrive in alphabetical order: l_recording_url,
# link, link_type, medium, release*, track, url. Every lookup is a dense id-indexed numpy array, and track
# rows are aggregated per universe recording as they stream past, so nothing the size of the track table
# (59M rows) is ever held in memory.
MEM: dict = {}
WANT_IDS = None  # sorted int32 recording ids of the catalog universe
CORE_TABLES = {"recording", "recording_gid_redirect", "artist_credit", "artist_credit_name", "artist", "artist_alias",
               "isrc", "genre", "genre_alias"}
RELEASE_TABLES = {"l_recording_url", "link", "link_type", "medium", "release", "release_country", "release_unknown_country",
                  "release_group", "release_group_primary_type", "release_group_secondary_type",
                  "release_group_secondary_type_join", "release_status", "track", "url"}
URL_TYPES = {"free streaming", "streaming", "download for free"}  # recording-url relationship types the app links to


class Dense:
    """Growable id-indexed array; ids outside the array read as `fill`."""

    def __init__(self, fill, dtype):
        self.fill = fill
        self.a = np.full(1 << 20, fill, dtype)

    def _grow(self, n):
        if n > len(self.a):
            b = np.full(max(n, 2 * len(self.a)), self.fill, self.a.dtype)
            b[: len(self.a)] = self.a
            self.a = b

    def put(self, ids, vals):
        if len(ids):
            self._grow(int(ids.max()) + 1)
            self.a[ids] = vals

    def put_min(self, ids, vals):
        if len(ids):
            self._grow(int(ids.max()) + 1)
            np.minimum.at(self.a, ids, vals)

    def get(self, ids):
        out = np.full(len(ids), self.fill, self.a.dtype)
        ok = (ids >= 0) & (ids < len(self.a))
        out[ok] = self.a[ids[ok]]
        return out


def int_chunks(f, cols, maxsplit, chunk=1_000_000):
    """Parse integer columns of a COPY stream into numpy int64 chunks (NULL -> -1)."""
    bufs = [[] for _ in cols]
    for line in f:
        p = line.split(b"\t", maxsplit)
        for b, i in zip(bufs, cols):
            v = p[i]
            b.append(-1 if v == NULL else int(v))
        if len(bufs[0]) >= chunk:
            yield [np.array(b, np.int64) for b in bufs]
            bufs = [[] for _ in cols]
    if bufs[0]:
        yield [np.array(b, np.int64) for b in bufs]


def want_pos(rec: np.ndarray) -> np.ndarray:
    """Position of each recording id in the universe, or -1."""
    pos = np.minimum(np.searchsorted(WANT_IDS, rec), len(WANT_IDS) - 1)
    return np.where(WANT_IDS[pos] == rec, pos, -1)


def h_l_recording_url(f, meta):
    L, E0, E1, n = [], [], [], 0
    for link, e0, e1 in int_chunks(f, (1, 2, 3), 4):
        n += len(link)
        k = want_pos(e0) >= 0
        L.append(link[k]); E0.append(e0[k]); E1.append(e1[k])
    MEM["l_recording_url"] = tuple(np.concatenate(x) if x else np.zeros(0, np.int64) for x in (L, E0, E1))
    meta["rows"]["l_recording_url"] = n
    meta["rows"]["l_recording_url_universe"] = len(MEM["l_recording_url"][0])


def h_link(f, meta):
    d, n = Dense(-1, np.int32), 0
    for ids, lt in int_chunks(f, (0, 1), 2):
        d.put(ids, lt); n += len(ids)
    MEM["link2lt"] = d
    meta["rows"]["link"] = n


def h_link_type(f, meta):
    d = {}
    for line in f:
        p = line.rstrip(b"\n").split(b"\t")
        d[int(p[0])] = (p[4].decode(), p[5].decode(), unesc(p[6]))  # entity_type0, entity_type1, name
    MEM["link_type"] = d
    meta["rows"]["link_type"] = len(d)


def h_medium(f, meta):
    d, n = Dense(-1, np.int32), 0
    for ids, rel in int_chunks(f, (0, 1), 2):
        d.put(ids, rel); n += len(ids)
    MEM["med2rel"] = d
    meta["rows"]["medium"] = n


def h_release(f, meta):
    rg, st = Dense(-1, np.int32), Dense(-1, np.int16)
    id_parts, name_parts = [], []
    ids, names, rgs, sts = [], [], [], []

    def flush():
        a = np.array(ids, np.int64)
        rg.put(a, np.array(rgs, np.int32)); st.put(a, np.array(sts, np.int16))
        id_parts.append(a); name_parts.append(pa.array(names, pa.string()))
        for lst in (ids, names, rgs, sts):
            lst.clear()

    for line in f:
        p = line.split(b"\t", 6)
        ids.append(int(p[0])); names.append(unesc(p[2])); rgs.append(int(p[4])); sts.append(toint(p[5]))
        if len(ids) >= CHUNK:
            flush()
    if ids:
        flush()
    MEM["rel2rg"], MEM["rel2status"] = rg, st
    MEM["rel_names"] = (np.concatenate(id_parts), pa.chunked_array(name_parts, pa.string()))
    meta["rows"]["release"] = len(MEM["rel_names"][0])


def h_release_dates(key, col, maxsplit):
    def handler(f, meta):
        d = MEM.setdefault("rel_year", Dense(9999, np.int16))  # 9999 = no known date
        n = 0
        for rel, yr in int_chunks(f, (0, col), maxsplit):
            ok = yr > 0
            d.put_min(rel[ok], yr[ok].astype(np.int16)); n += int(ok.sum())
        meta["rows"][key] = n
    return handler


def h_release_group(f, meta):
    d, n = Dense(-1, np.int16), 0
    for ids, pt in int_chunks(f, (0, 4), 5):
        d.put(ids, pt.astype(np.int16)); n += len(ids)
    MEM["rg2ptype"] = d
    meta["rows"]["release_group"] = n


def h_rg_sec_join(f, meta):
    rg, st = [], []
    for a, b in int_chunks(f, (0, 1), 2):
        rg.append(a); st.append(b)
    MEM["rg_sec"] = (np.concatenate(rg), np.concatenate(st)) if rg else (np.zeros(0, np.int64), np.zeros(0, np.int64))
    meta["rows"]["release_group_secondary_type_join"] = len(MEM["rg_sec"][0])


def h_lookup(key):
    def handler(f, meta):
        d = {}
        for line in f:
            p = line.rstrip(b"\n").split(b"\t")
            d[int(p[0])] = unesc(p[1])
        MEM[key] = d
        meta["rows"][key] = len(d)
    return handler


SEC_FLAGS = {"Compilation": 1, "Live": 2, "Soundtrack": 4, "Remix": 8, "DJ-mix": 16, "Mixtape/Street": 32,
             "Demo": 64, "Spokenword": 128, "Interview": 256, "Audiobook": 512, "Audio drama": 1024, "Field recording": 2048}


def release_context():
    """Type ids and per-release-group secondary-type flags, built once every release table has been read."""
    if "ctx" in MEM:
        return MEM["ctx"]
    missing = [k for k in ("med2rel", "rel2rg", "rel2status", "rel_year", "rg2ptype") if k not in MEM]
    if missing:
        raise RuntimeError(f"track table arrived before {missing}; cannot compute release info")
    pnames, snames = MEM.get("rg_primary_type", {}), MEM.get("release_status", {})
    sec_names = MEM.get("rg_secondary_type", {})
    flags = Dense(0, np.int32)
    flags._grow(len(MEM["rg2ptype"].a))
    s_rg, s_type = MEM.get("rg_sec", (np.zeros(0, np.int64), np.zeros(0, np.int64)))
    if len(s_rg):
        fl = np.array([SEC_FLAGS.get(sec_names.get(t, ""), 4096) for t in range(int(s_type.max()) + 1)], np.int32)
        flags._grow(int(s_rg.max()) + 1)
        np.bitwise_or.at(flags.a, s_rg, fl[s_type])
    ctx = {"album": next((k for k, v in pnames.items() if v == "Album"), 1),
           "single": next((k for k, v in pnames.items() if v == "Single"), 2),
           "ep": next((k for k, v in pnames.items() if v == "EP"), 3),
           "official": next((k for k, v in snames.items() if v == "Official"), 1),
           "bootleg": next((k for k, v in snames.items() if v == "Bootleg"), 3),
           "rg_flags": flags}
    MEM["ctx"] = ctx
    return ctx


REL_BITS = 40  # representative key = priority << 56 | year << 40 | release id (min wins)


def h_track(f, meta):
    n_u = len(WANT_IDS)
    agg = {"min_year": np.full(n_u, 9999, np.int16), "count": np.zeros(n_u, np.int32), "f_or": np.zeros(n_u, np.int32),
           "f_and": np.full(n_u, -1, np.int32), "album": np.zeros(n_u, np.int8),
           "best": np.full(n_u, np.iinfo(np.int64).max, np.int64)}
    ctx, n, kept = None, 0, 0
    for rec, med in int_chunks(f, (2, 3), 4):
        ctx = ctx or release_context()
        n += len(rec)
        pos = want_pos(rec)
        k = pos >= 0
        pos, rel = pos[k], MEM["med2rel"].get(med[k]).astype(np.int64)
        k = rel >= 0
        pos, rel = pos[k], rel[k]
        kept += len(pos)
        year = MEM["rel_year"].get(rel)
        rg = MEM["rel2rg"].get(rel).astype(np.int64)
        ptype = MEM["rg2ptype"].get(rg)
        flags = ctx["rg_flags"].get(rg)
        status = MEM["rel2status"].get(rel)
        clean, off = flags == 0, status == ctx["official"]
        prio = np.full(len(pos), 5, np.int64)  # lower = better representative release
        prio[off] = 3
        prio[(ptype == ctx["single"]) & clean & off] = 2
        prio[(ptype == ctx["ep"]) & clean & off] = 1
        prio[(ptype == ctx["album"]) & clean & off] = 0
        prio[status == ctx["bootleg"]] = 6
        np.minimum.at(agg["best"], pos, (prio << 56) | (year.astype(np.int64) << REL_BITS) | rel)
        np.minimum.at(agg["min_year"], pos, year)
        np.add.at(agg["count"], pos, 1)
        np.bitwise_or.at(agg["f_or"], pos, flags)
        np.bitwise_and.at(agg["f_and"], pos, flags)
        np.maximum.at(agg["album"], pos, ((ptype == ctx["album"]) & clean).astype(np.int8))
    MEM["agg"] = agg
    meta["rows"]["track"] = n
    meta["rows"]["track_universe"] = kept


def h_url(f, meta):
    if "l_recording_url" not in MEM or "link2lt" not in MEM or "link_type" not in MEM:
        log("WARNING: url table arrived before the relationship tables; skipping url extraction")
        for _ in f:
            pass
        return
    link, e0, e1 = MEM["l_recording_url"]
    lt = MEM["link2lt"].get(link)
    ok_types = {k for k, (t0, t1, name) in MEM["link_type"].items() if t0 == "recording" and t1 == "url" and name in URL_TYPES}
    k = np.isin(lt, list(ok_types))
    MEM["l_recording_url"] = (link[k], e0[k], e1[k])
    # A Python set: a per-line np.searchsorted with a Python int copies the whole array each call.
    want = set(np.unique(e1[k]).tolist())
    ids, urls, n = [], [], 0
    for line in f:
        n += 1
        p = line.split(b"\t", 3)
        uid = int(p[0])
        if uid in want:
            ids.append(uid); urls.append(unesc(p[2]))
    MEM["url"] = (np.array(ids, np.int64), urls)
    meta["rows"]["url_scanned"] = n
    meta["rows"]["url_kept"] = len(ids)


H.update({
    "track": h_track, "medium": h_medium, "release": h_release,
    "release_country": h_release_dates("release_country", 2, 3),
    "release_unknown_country": h_release_dates("release_unknown_country", 1, 2),
    "release_group": h_release_group,
    "release_group_secondary_type_join": h_rg_sec_join,
    "release_group_secondary_type": h_lookup("rg_secondary_type"),
    "release_group_primary_type": h_lookup("rg_primary_type"),
    "release_status": h_lookup("release_status"),
    "link_type": h_link_type, "link": h_link, "l_recording_url": h_l_recording_url, "url": h_url,
})


def build_release_info(meta):
    agg = MEM["agg"]
    have = np.flatnonzero(agg["count"] > 0)
    best = agg["best"][have]
    rep_rel = best & ((1 << REL_BITS) - 1)
    min_year = agg["min_year"][have]
    rel_ids, names = MEM["rel_names"]
    pos = Dense(-1, np.int32)
    pos.put(rel_ids, np.arange(len(rel_ids), dtype=np.int32))
    p = pos.get(rep_rel)
    rep_names = names.take(pa.array(np.where(p >= 0, p, 0), mask=p < 0))
    tbl = pa.table({
        "recording": WANT_IDS[have].astype(np.int32),
        "first_year": np.where(min_year == 9999, 0, min_year).astype(np.int16),  # earliest known release year, 0 = unknown
        "appearances": agg["count"][have],
        "flags_any": agg["f_or"][have], "flags_all": agg["f_and"][have],
        "on_clean_album": agg["album"][have].astype(bool),
        "rep_release": rep_rel.astype(np.int32),
        "rep_release_group": MEM["rel2rg"].get(rep_rel).astype(np.int32),
        "rep_release_name": rep_names,
        "rep_priority": (best >> 56).astype(np.int8)})
    tmp = INTERIM / "mb_recording_release_info.parquet.tmp"
    pq.write_table(tbl, tmp, compression="zstd")
    tmp.replace(INTERIM / "mb_recording_release_info.parquet")
    meta["rows"]["recording_release_info"] = tbl.num_rows
    meta["universe_recordings"] = len(WANT_IDS)
    meta["secondary_type_flags"] = SEC_FLAGS
    log(f"release info for {tbl.num_rows:,} of {len(WANT_IDS):,} universe recordings")


def build_urls(meta):
    link, e0, e1 = MEM["l_recording_url"]
    names = {k: v[2] for k, v in MEM["link_type"].items()}
    lt = MEM["link2lt"].get(link)
    u_ids, u_urls = MEM["url"]
    umap = dict(zip(u_ids.tolist(), u_urls))
    rows = {"recording": [], "link_type": [], "url": []}
    for r, t, u in zip(e0.tolist(), lt.tolist(), e1.tolist()):
        url = umap.get(u)
        if url is not None:
            rows["recording"].append(r); rows["link_type"].append(names.get(t, str(t))); rows["url"].append(url)
    tbl = pa.table({"recording": pa.array(rows["recording"], pa.int32()), "link_type": rows["link_type"], "url": rows["url"]})
    pq.write_table(tbl, INTERIM / "mb_recording_url.parquet", compression="zstd")
    meta["rows"]["recording_url"] = tbl.num_rows
    meta["recording_url_link_types"] = {n: rows["link_type"].count(n) for n in set(rows["link_type"])}
    log(f"listening links: {tbl.num_rows:,}")


# MB_ONLY=table1,table2 restricts a run to some tables. Release tables are only read when asked for
# explicitly (MB_ONLY), because they need the catalog universe from `build_catalog.py --scan-only`.
ONLY = set(t for t in os.environ.get("MB_ONLY", "").split(",") if t)


def main():
    global WANT_IDS
    wanted_tables = ONLY or CORE_TABLES
    if wanted_tables & RELEASE_TABLES:
        up = INTERIM / "universe_ids.npy"
        if not up.exists():
            sys.exit("release tables need data/interim/universe_ids.npy: run `build_catalog.py --scan-only` first")
        WANT_IDS = np.load(up).astype(np.int64)
        assert np.all(np.diff(WANT_IDS) > 0), "universe ids must be sorted and unique"
        log(f"universe: {len(WANT_IDS):,} recordings")
    mpath = INTERIM / "mb_dump_meta.json"
    meta = json.loads(mpath.read_text()) if mpath.exists() else {}
    meta.setdefault("rows", {})
    meta.setdefault("runs", []).append({"started": time.strftime("%Y-%m-%dT%H:%M:%S"), "tables": sorted(wanted_tables)})
    meta["members_seen"] = []
    tf = tarfile.open(fileobj=sys.stdin.buffer, mode="r|")
    t0 = time.time()
    for m in tf:
        name = m.name.split("/")[-1]
        meta["members_seen"].append(name)
        if not m.isfile():
            continue
        f = tf.extractfile(m)
        if name in ("TIMESTAMP", "SCHEMA_SEQUENCE", "REPLICATION_SEQUENCE"):
            meta[name] = f.read().decode().strip()
            continue
        if name not in wanted_tables or name not in H:
            continue
        t1 = time.time()
        log(f"table {name} ({m.size/1e6:,.0f} MB)")
        H[name](f, meta)
        log(f"  {name}: {meta['rows'].get(name, '?')} rows in {time.time()-t1:.0f}s (elapsed {time.time()-t0:.0f}s)")
    if "agg" in MEM:
        build_release_info(meta)
    if "url" in MEM:
        build_urls(meta)
    meta["runs"][-1]["seconds"] = round(time.time() - t0)
    write_json(mpath, meta)
    write_json(RESULTS / "audit" / "mb_core_extract.json", meta)
    log("done")


if __name__ == "__main__":
    main()
