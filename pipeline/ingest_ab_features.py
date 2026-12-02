#!/usr/bin/env python3
"""Ingest the three AcousticBrainz low-level feature CSV dumps in one memory-lean pass.

The 2022-06-23 feature dump ships three tar.zst files (rhythm, tonal, lowlevel), each with
29,460,584 rows -- one row per *submission* -- in the same row order. This script streams all
three at once (nothing bulky touches disk), stores the recording MBID once, verifies per row
that the three files really are aligned, and reduces submissions to one row per recording.

Deduplication rule (also in docs/cleaning.md):
  * numeric features: median across the recording's submissions (robust to a minority of
    mis-tagged files; with two submissions it is their mean). Values are held as float16 while
    streaming (relative precision ~0.05 %, far below measurement noise) and written as
    fixed-point integers with explicit scale factors.
  * key/scale: the most frequent (key, scale) pair; ties go to the pair of the lowest
    submission offset.
  * impossible values (bpm <= 0, NaN) are treated as missing, never as zero.
  * tempo_disagree = submissions disagree by more than 5 % in BPM (often half/double tempo).

Usage: ingest_ab_features.py [--pilot]
Output: data/interim/ab_features.parquet ; results/audit/ab_features_audit.json
"""
import subprocess
import sys
import tarfile
import time
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.csv as pacsv
import pyarrow.parquet as pq

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import INTERIM, RAW, RESULTS, ROOT, arrow_uuid_to_u64, log, write_json  # noqa: E402

BASE = "https://data.metabrainz.org/pub/musicbrainz/acousticbrainz/dumps/acousticbrainz-lowlevel-features-20220623"
N_EXPECTED = 29_460_584
KEYS = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
KEY_ALIASES = {"Db": "C#", "Eb": "D#", "Gb": "F#", "Ab": "G#", "Bb": "A#"}
# column -> (source kind, fixed-point scale, arrow type) for the output table
FEATURES = {
    "bpm": ("rhythm", 100, pa.uint16()),
    "bpm_histogram_first_peak_bpm_median": ("rhythm", 1, pa.uint16()),
    "bpm_histogram_second_peak_bpm_median": ("rhythm", 1, pa.uint16()),
    "danceability": ("rhythm", 10000, pa.uint16()),
    "onset_rate": ("rhythm", 1000, pa.uint16()),
    "tuning_frequency": ("tonal", 100, pa.uint16()),
    "tuning_equal_tempered_deviation": ("tonal", 10000, pa.uint16()),
    "average_loudness": ("lowlevel", 10000, pa.uint16()),
    "dynamic_complexity": ("lowlevel", 1000, pa.uint16()),
    "mfcc_zero_mean": ("lowlevel", 10, pa.int16()),
}
PILOT = "--pilot" in sys.argv


class Stream:
    def __init__(self, kind: str, py: str):
        url = f"{BASE}/acousticbrainz-lowlevel-features-20220623-{kind}.tar.zst"
        args = [py, str(Path(__file__).parent / "fetch_stream.py"), "--sha-out",
                str(RAW / "checksums" / f"ab_{kind}{'_pilot' if PILOT else ''}.json"), url]
        if PILOT:
            args[2:2] = ["--max-bytes", "4000000"]
        self.kind = kind
        self.fetch = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=open(ROOT / f"logs/ab_{kind}_fetch.log", "w"))
        self.zstd = subprocess.Popen(["zstd", "-dc"], stdin=self.fetch.stdout, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL)
        self.fetch.stdout.close()
        self.tar = tarfile.open(fileobj=self.zstd.stdout, mode="r|")
        member = next(m for m in self.tar if m.isfile() and m.name.endswith(".csv"))
        types = {"mbid": pa.string(), "submission_offset": pa.int32()}
        cols = ["mbid", "submission_offset"] + [c for c, (k, _, _) in FEATURES.items() if k == kind]
        if kind == "tonal":
            types.update({"key_key": pa.string(), "key_scale": pa.string()})
            cols += ["key_key", "key_scale"]
        for c in cols[2:]:
            types.setdefault(c, pa.float64())
        self.reader = pacsv.open_csv(
            pa.PythonFile(self.tar.extractfile(member), mode="r"),
            read_options=pacsv.ReadOptions(block_size=(1 << 20) if PILOT else (16 << 20)),
            convert_options=pacsv.ConvertOptions(column_types=types, include_columns=cols, strings_can_be_null=True))
        self.cursor = 0
        self.done = False

    def next_batch(self):
        try:
            return self.reader.read_next_batch()
        except StopIteration:
            self.done = True
            return None
        except Exception:  # noqa: BLE001  (pilot streams are truncated on purpose)
            if PILOT:
                self.done = True
                return None
            raise


def group_medians(v: np.ndarray, gid: np.ndarray, starts: np.ndarray):
    """Median per group (NaN = missing). Returns (median, count, min, max)."""
    o2 = np.lexsort((v, gid))  # NaN sorts last inside each group
    vs = v[o2]
    cnt = np.add.reduceat((~np.isnan(vs)).astype(np.int32), starts)
    i1 = starts + np.maximum(cnt - 1, 0) // 2
    i2 = starts + np.where(cnt > 0, cnt // 2, 0)
    med = (vs[i1] + vs[i2]) / 2
    med[cnt == 0] = np.nan
    vmin = np.where(cnt > 0, vs[starts], np.nan)
    vmax = np.where(cnt > 0, vs[starts + np.maximum(cnt - 1, 0)], np.nan)
    return med, cnt, vmin, vmax


def main():
    t0 = time.time()
    cap = 600_000 if PILOT else N_EXPECTED + 1000
    hi = np.zeros(cap, np.uint64); lo = np.zeros(cap, np.uint64)
    off = np.zeros(cap, np.int16)
    feats = {c: np.full(cap, np.nan, np.float16) for c in FEATURES}
    key = np.full(cap, -1, np.int8)
    chk = {"tonal": np.zeros(cap, np.uint16), "lowlevel": np.zeros(cap, np.uint16)}
    audit = {"source": BASE, "rows": {}, "null_counts": {}, "bad_mbid_rows": {}, "impossible": {}}
    streams = [Stream(k, sys.executable) for k in ("rhythm", "tonal", "lowlevel")]
    last_log = time.time()
    while not all(s.done for s in streams):
        s = min((s for s in streams if not s.done), key=lambda s: s.cursor)
        b = s.next_batch()
        if b is None:
            continue
        n = b.num_rows
        a, z = s.cursor, s.cursor + n
        if z > len(hi):
            raise RuntimeError("more rows than expected; increase capacity")
        h, l, valid = arrow_uuid_to_u64(b.column("mbid"))
        audit["bad_mbid_rows"][s.kind] = audit["bad_mbid_rows"].get(s.kind, 0) + int((~valid).sum())
        if s.kind == "rhythm":
            hi[a:z], lo[a:z] = h, l
            off[a:z] = np.clip(b.column("submission_offset").to_numpy(zero_copy_only=False), 0, 32767)
        else:
            chk[s.kind][a:z] = (l & np.uint64(0xFFFF)).astype(np.uint16)
        for c, (k, _, _) in FEATURES.items():
            if k != s.kind:
                continue
            col = b.column(c)
            audit["null_counts"][c] = audit["null_counts"].get(c, 0) + col.null_count
            feats[c][a:z] = col.to_numpy(zero_copy_only=False).astype(np.float16)
        if s.kind == "tonal":
            kk = b.column("key_key").to_pylist(); ks = b.column("key_scale").to_pylist()
            codes = np.full(n, -1, np.int8)
            for i, (kv, sv) in enumerate(zip(kk, ks)):
                if kv is None or sv is None:
                    continue
                kv = KEY_ALIASES.get(kv, kv)
                if kv in KEYS and sv in ("major", "minor"):
                    codes[i] = KEYS.index(kv) * 2 + (sv == "minor")
            key[a:z] = codes
        s.cursor = z
        if time.time() - last_log > 60:
            log("cursors " + ", ".join(f"{x.kind}={x.cursor:,}" for x in streams))
            last_log = time.time()
    for s in streams:
        audit["rows"][s.kind] = s.cursor
    log(f"streamed rows: {audit['rows']} in {time.time()-t0:.0f}s")
    n = min(s.cursor for s in streams)
    if len({s.cursor for s in streams}) != 1 and not PILOT:
        raise RuntimeError(f"row counts differ across files: {audit['rows']}")
    mism = {k: int((chk[k][:n] != (lo[:n] & np.uint64(0xFFFF)).astype(np.uint16)).sum()) for k in chk}
    audit["row_alignment_mismatches"] = mism
    if any(mism.values()):
        raise RuntimeError(f"files are not row-aligned: {mism}")
    del chk
    hi, lo, off, key = hi[:n], lo[:n], off[:n], key[:n]
    for c in feats:
        feats[c] = feats[c][:n]

    # impossible values -> missing (unknown), never zero
    for c in ("bpm", "bpm_histogram_first_peak_bpm_median", "bpm_histogram_second_peak_bpm_median"):
        bad = ~(feats[c] > 0)
        audit["impossible"][f"{c}_le0_or_nan"] = int(bad.sum())
        feats[c][bad] = np.nan
    audit["impossible"]["avg_loudness_outside_0_1"] = int(((feats["average_loudness"] < 0) | (feats["average_loudness"] > 1)).sum())
    audit["impossible"]["tuning_outside_400_480"] = int(((feats["tuning_frequency"] < 400) | (feats["tuning_frequency"] > 480)).sum())
    audit["impossible"]["key_unparsed"] = int((key < 0).sum())
    audit["impossible"]["bpm_gt_250"] = int((feats["bpm"] > 250).sum())

    log("sorting by MBID")
    order = np.lexsort((off, lo, hi))
    hi, lo, off, key = hi[order], lo[order], off[order], key[order]
    newgrp = np.r_[True, (hi[1:] != hi[:-1]) | (lo[1:] != lo[:-1])]
    starts = np.flatnonzero(newgrp)
    sizes = np.diff(np.r_[starts, n])
    gid = np.repeat(np.arange(len(starts), dtype=np.int32), sizes)
    G = len(starts)
    log(f"{G:,} distinct MBIDs; {int((sizes > 1).sum()):,} with >1 submission")
    out = {"mbid_hi": hi[starts], "mbid_lo": lo[starts], "n_sub": np.minimum(sizes, 65535).astype(np.uint16),
           "min_offset": off[starts].astype(np.int16)}
    del hi, lo
    medians = {}
    for c in FEATURES:
        v = feats[c][order].astype(np.float32)
        feats[c] = None
        med, cnt, vmin, vmax = group_medians(v, gid, starts)
        medians[c] = med
        if c == "bpm":
            with np.errstate(invalid="ignore", divide="ignore"):
                out["tempo_disagree"] = (cnt > 1) & ((vmax - vmin) / med > 0.05)
        del v
    del order
    # key mode with lowest-offset tie break (only multi-submission groups need work)
    kcode = key[starts].copy()
    votes = (kcode >= 0).astype(np.uint16)
    sel = np.repeat(sizes > 1, sizes)
    if sel.any():
        g_m, k_m, o_m = gid[sel], key[sel], off[sel]
        ok = k_m >= 0
        g_m, k_m, o_m = g_m[ok], k_m[ok], o_m[ok]
        o3 = np.lexsort((o_m, k_m, g_m))
        g_m, k_m, o_m = g_m[o3], k_m[o3], o_m[o3]
        new = np.r_[True, (g_m[1:] != g_m[:-1]) | (k_m[1:] != k_m[:-1])]
        rs = np.flatnonzero(new)
        rc = np.diff(np.r_[rs, len(g_m)])
        rg, rk, ro = g_m[rs], k_m[rs], o_m[rs]
        o4 = np.lexsort((ro, -rc, rg))
        rg, rk, rc2 = rg[o4], rk[o4], rc[o4]
        first = np.r_[True, rg[1:] != rg[:-1]]
        kcode[rg[first]] = rk[first]
        votes[rg[first]] = rc2[first]
    out["key_code"] = kcode
    out["key_votes"] = votes
    out["key_n"] = np.minimum(np.add.reduceat((key >= 0).astype(np.int32), starts), 65535).astype(np.uint16)
    cols = {k: pa.array(v) for k, v in out.items()}
    for c, (_, scale, typ) in FEATURES.items():
        m = medians[c]
        lim = (0, 65535) if typ == pa.uint16() else (-32768, 32767)
        mask = np.isnan(m)
        q = np.clip(np.round(np.where(mask, 0, m) * scale), *lim)
        cols[c] = pa.array(q.astype(np.uint16 if typ == pa.uint16() else np.int16), mask=mask)
    tbl = pa.table(cols)
    path = INTERIM / ("ab_features_pilot.parquet" if PILOT else "ab_features.parquet")
    pq.write_table(tbl, path, compression="zstd")
    audit.update({
        "distinct_mbids": G, "mbids_multi_submission": int((sizes > 1).sum()),
        "submissions_per_mbid_hist": {str(k): int(v) for k, v in zip(*np.unique(np.minimum(sizes, 6), return_counts=True))},
        "tempo_disagree_mbids": int(out["tempo_disagree"].sum()),
        "key_tie_or_split_mbids": int(((out["key_n"] > 1) & (votes < out["key_n"])).sum()),
        "fixed_point_scales": {c: s for c, (_, s, _) in FEATURES.items()},
        "output": str(path.name), "seconds": round(time.time() - t0, 1),
    })
    write_json(RESULTS / "audit" / ("ab_features_pilot_audit.json" if PILOT else "ab_features_audit.json"), audit)
    log(f"wrote {path} ({G:,} rows, {path.stat().st_size/1e6:.0f} MB)")


if __name__ == "__main__":
    main()
