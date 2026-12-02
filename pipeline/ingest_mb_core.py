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

# In-memory tables for the release-info computation
MEM: dict = {}


def h_track(f, meta):
    rec = np.empty(80_000_000, dtype=np.int32)
    med = np.empty(80_000_000, dtype=np.int32)
    n = 0
    for line in f:
        p = line.split(b"\t", 4)
        if n >= len(rec):
            rec = np.resize(rec, len(rec) * 2); med = np.resize(med, len(med) * 2)
        rec[n] = int(p[2]); med[n] = int(p[3]); n += 1
    MEM["track_rec"], MEM["track_med"] = rec[:n].copy(), med[:n].copy()
    meta["rows"]["track"] = n


def h_medium(f, meta):
    ids, rel, fmt = [], [], []
    for line in f:
        p = line.split(b"\t", 4)
        ids.append(int(p[0])); rel.append(int(p[1])); fmt.append(toint(p[3]))
    MEM["medium"] = (np.array(ids, np.int32), np.array(rel, np.int32), np.array(fmt, np.int32))
    meta["rows"]["medium"] = len(ids)


def h_release(f, meta):
    ids, rg, status, names = [], [], [], []
    for line in f:
        p = line.split(b"\t", 7)
        ids.append(int(p[0])); names.append(unesc(p[2])); rg.append(int(p[4])); status.append(toint(p[5]))
    MEM["release"] = (np.array(ids, np.int32), np.array(rg, np.int32), np.array(status, np.int16), names)
    meta["rows"]["release"] = len(ids)


def h_release_dates(key):
    def handler(f, meta):
        ids, years = [], []
        for line in f:
            p = line.rstrip(b"\n").split(b"\t")
            y = p[2] if key == "release_country" else p[1]
            if y != NULL:
                ids.append(int(p[0])); years.append(int(y))
        MEM[key] = (np.array(ids, np.int32), np.array(years, np.int16))
        meta["rows"][key] = len(ids)
    return handler


def h_release_group(f, meta):
    ids, ptype = [], []
    for line in f:
        p = line.split(b"\t", 6)
        ids.append(int(p[0])); ptype.append(toint(p[4]))
    MEM["release_group"] = (np.array(ids, np.int32), np.array(ptype, np.int16))
    meta["rows"]["release_group"] = len(ids)


def h_rg_sec_join(f, meta):
    rg, st = [], []
    for line in f:
        p = line.split(b"\t", 3)
        rg.append(int(p[0])); st.append(int(p[1]))
    MEM["rg_sec"] = (np.array(rg, np.int32), np.array(st, np.int16))
    meta["rows"]["release_group_secondary_type_join"] = len(rg)


def h_lookup(key):
    def handler(f, meta):
        d = {}
        for line in f:
            p = line.rstrip(b"\n").split(b"\t")
            d[int(p[0])] = unesc(p[1])
        MEM[key] = d
        meta["rows"][key] = len(d)
    return handler


def h_link_type(f, meta):
    d = {}
    for line in f:
        p = line.rstrip(b"\n").split(b"\t")
        d[int(p[0])] = (p[4].decode(), p[5].decode(), unesc(p[6]))  # entity_type0, entity_type1, name
    MEM["link_type"] = d
    meta["rows"]["link_type"] = len(d)


def h_link(f, meta):
    ids, lt = [], []
    for line in f:
        p = line.split(b"\t", 2)
        ids.append(int(p[0])); lt.append(int(p[1]))
    MEM["link"] = (np.array(ids, np.int32), np.array(lt, np.int32))
    meta["rows"]["link"] = len(ids)


def h_l_recording_url(f, meta):
    link, e0, e1 = [], [], []
    for line in f:
        p = line.split(b"\t", 4)
        link.append(int(p[1])); e0.append(int(p[2])); e1.append(int(p[3]))
    MEM["l_recording_url"] = (np.array(link, np.int32), np.array(e0, np.int32), np.array(e1, np.int32))
    meta["rows"]["l_recording_url"] = len(link)


def h_url(f, meta):
    if "l_recording_url" not in MEM:
        log("WARNING: url table arrived before l_recording_url; skipping url extraction")
        for _ in f:
            pass
        return
    want = np.unique(MEM["l_recording_url"][2])
    ids, urls = [], []
    n = 0
    for line in f:
        n += 1
        p = line.split(b"\t", 3)
        uid = int(p[0])
        j = np.searchsorted(want, uid)
        if j < len(want) and want[j] == uid:
            ids.append(uid); urls.append(unesc(p[2]))
    MEM["url"] = (np.array(ids, np.int32), urls)
    meta["rows"]["url_scanned"] = n
    meta["rows"]["url_kept"] = len(ids)


H.update({
    "track": h_track, "medium": h_medium, "release": h_release,
    "release_country": h_release_dates("release_country"),
    "release_unknown_country": h_release_dates("release_unknown_country"),
    "release_group": h_release_group,
    "release_group_secondary_type_join": h_rg_sec_join,
    "release_group_secondary_type": h_lookup("rg_secondary_type"),
    "release_group_primary_type": h_lookup("rg_primary_type"),
    "release_status": h_lookup("release_status"),
    "medium_format": h_lookup("medium_format"),
    "link_type": h_link_type, "link": h_link, "l_recording_url": h_l_recording_url, "url": h_url,
})

SEC_FLAGS = {"Compilation": 1, "Live": 2, "Soundtrack": 4, "Remix": 8, "DJ-mix": 16, "Mixtape/Street": 32,
             "Demo": 64, "Spokenword": 128, "Interview": 256, "Audiobook": 512, "Audio drama": 1024, "Field recording": 2048}


def dense(ids, vals, fill, dtype):
    arr = np.full(int(ids.max()) + 1 if len(ids) else 1, fill, dtype=dtype)
    arr[ids] = vals
    return arr


def build_release_info(meta):
    log("computing per-recording release info")
    rec, med = MEM["track_rec"], MEM["track_med"]
    m_ids, m_rel, _ = MEM["medium"]
    r_ids, r_rg, r_status, r_names = MEM["release"]
    med2rel = dense(m_ids, m_rel, -1, np.int32)
    rel = med2rel[med]
    # earliest known year per release (any country)
    years = []
    for key in ("release_country", "release_unknown_country"):
        if key in MEM:
            years.append(MEM[key])
    ry_ids = np.concatenate([y[0] for y in years]); ry = np.concatenate([y[1] for y in years])
    order = np.lexsort((ry, ry_ids))
    ry_ids, ry = ry_ids[order], ry[order]
    first = np.r_[True, ry_ids[1:] != ry_ids[:-1]]
    rel_year = np.zeros(int(max(r_ids.max(), ry_ids.max() if len(ry_ids) else 0)) + 1, dtype=np.int16)
    rel_year[ry_ids[first]] = ry[first]
    rel2rg = dense(r_ids, r_rg, -1, np.int32)
    rel2status = dense(r_ids, r_status, -1, np.int16)
    g_ids, g_ptype = MEM["release_group"]
    rg2ptype = dense(g_ids, g_ptype, -1, np.int16)
    sec_names = MEM.get("rg_secondary_type", {})
    rg_flags = np.zeros(len(rg2ptype), dtype=np.int32)
    if "rg_sec" in MEM:
        s_rg, s_type = MEM["rg_sec"]
        fl = np.array([SEC_FLAGS.get(sec_names.get(int(t), ""), 4096) for t in range(int(s_type.max()) + 1)], np.int32)
        np.bitwise_or.at(rg_flags, s_rg, fl[s_type])
    ok = rel >= 0
    rec, rel = rec[ok], rel[ok]
    year = rel_year[rel]
    rg = rel2rg[rel]
    ptype = rg2ptype[rg]
    flags = rg_flags[rg]
    status = rel2status[rel]
    pnames = MEM.get("rg_primary_type", {})
    album_id = next((k for k, v in pnames.items() if v == "Album"), 1)
    single_id = next((k for k, v in pnames.items() if v == "Single"), 2)
    ep_id = next((k for k, v in pnames.items() if v == "EP"), 3)
    snames = MEM.get("release_status", {})
    official_id = next((k for k, v in snames.items() if v == "Official"), 1)
    bootleg_id = next((k for k, v in snames.items() if v == "Bootleg"), 3)
    # priority for representative release (lower is better)
    prio = np.full(len(rec), 5, np.int8)
    clean = flags == 0
    prio[(ptype == album_id) & clean & (status == official_id)] = 0
    prio[(ptype == ep_id) & clean & (status == official_id) & (prio > 1)] = 1
    prio[(ptype == single_id) & clean & (status == official_id) & (prio > 2)] = 2
    prio[(status == official_id) & (prio > 3)] = 3
    prio[(status == bootleg_id)] = 6
    yr_sort = np.where(year > 0, year, 9999).astype(np.int16)
    order = np.lexsort((yr_sort, prio, rec))
    rec_s = rec[order]
    first = np.r_[True, rec_s[1:] != rec_s[:-1]]
    starts = np.flatnonzero(first)
    counts = np.diff(np.r_[starts, len(rec_s)])
    uniq = rec_s[starts]
    rep_rel = rel[order][starts]
    rep_prio = prio[order][starts]
    # first year: min over all appearances with a known year (MusicBrainz's own definition)
    yr_known = np.where(year > 0, year, 9999)
    min_year = np.minimum.reduceat(yr_known[order], starts)
    min_year = np.where(min_year == 9999, 0, min_year).astype(np.int16)
    or_flags = np.bitwise_or.reduceat(flags[order], starts)
    and_flags = np.bitwise_and.reduceat(np.where(flags[order] == 0, 0, flags[order]), starts)
    any_album = np.maximum.reduceat(((ptype[order] == album_id) & (flags[order] == 0)).astype(np.int8), starts)
    rel_name_map = {int(i): n for i, n in zip(r_ids.tolist(), r_names)}
    rep_names = [rel_name_map.get(int(r)) for r in rep_rel.tolist()]
    tbl = pa.table({
        "recording": uniq.astype(np.int32), "first_year": min_year, "appearances": counts.astype(np.int32),
        "flags_any": or_flags.astype(np.int32), "flags_all": and_flags.astype(np.int32),
        "on_clean_album": any_album.astype(bool), "rep_release": rep_rel.astype(np.int32),
        "rep_release_group": rel2rg[rep_rel].astype(np.int32),
        "rep_release_name": rep_names, "rep_priority": rep_prio.astype(np.int8)})
    pq.write_table(tbl, INTERIM / "mb_recording_release_info.parquet", compression="zstd")
    meta["rows"]["recording_release_info"] = tbl.num_rows
    meta["secondary_type_flags"] = SEC_FLAGS
    log(f"release info for {tbl.num_rows:,} recordings")


def build_urls(meta):
    if not all(k in MEM for k in ("l_recording_url", "link", "link_type", "url")):
        log("url tables incomplete; skipping recording urls")
        return
    link, e0, e1 = MEM["l_recording_url"]
    l_ids, l_lt = MEM["link"]
    link2lt = dense(l_ids, l_lt, -1, np.int32)
    lt = link2lt[link]
    names = {k: v[2] for k, v in MEM["link_type"].items()}
    u_ids, u_urls = MEM["url"]
    umap = dict(zip(u_ids.tolist(), u_urls))
    rows = {"recording": [], "link_type": [], "url": []}
    for r, t, u in zip(e0.tolist(), lt.tolist(), e1.tolist()):
        url = umap.get(u)
        if url is None:
            continue
        rows["recording"].append(r); rows["link_type"].append(names.get(t, str(t))); rows["url"].append(url)
    pq.write_table(pa.table(rows), INTERIM / "mb_recording_url.parquet", compression="zstd")
    meta["rows"]["recording_url"] = len(rows["url"])
    meta["recording_url_link_types"] = {n: rows["link_type"].count(n) for n in set(rows["link_type"])}


def main():
    meta = {"rows": {}, "members_seen": [], "started": time.strftime("%Y-%m-%dT%H:%M:%S")}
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
        if name in H:
            t1 = time.time()
            log(f"table {name} ({m.size/1e6:,.0f} MB)")
            H[name](f, meta)
            log(f"  {name}: {meta['rows'].get(name, '?')} rows in {time.time()-t1:.0f}s (elapsed {time.time()-t0:.0f}s)")
    build_release_info(meta)
    build_urls(meta)
    meta["seconds"] = round(time.time() - t0)
    write_json(INTERIM / "mb_dump_meta.json", meta)
    write_json(RESULTS / "audit" / "mb_core_extract.json", meta)
    log("done")


if __name__ == "__main__":
    main()
