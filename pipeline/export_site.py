#!/usr/bin/env python3
"""Write the static data bundle the web app reads (data/served/data/v1/):

  manifest.json          catalog-wide metadata (features, scaling, methods, examples, counts)
  rec/{b}.json           record blocks: rows of [mbid, title, artist, artistKey, year, version, release,
                         tier, listeners, sg, method, feats, tags, url]; idx = b * blockSize + row
  nbr/{b}.bin            neighbor blocks (little-endian): u32 count, u32 total, u32 offsets[count+1],
                         u8 methods[count] (padded to 4), u32 idx[total], u8 sim[total], u8 co[total]
  search/index.json      prefix -> file id maps (leaves = complete, tops = most popular under a prefix)
  search/l/{id}.json     search rows [idx, title, artist, year, version, tier, listeners, keyType]
  search/t/{id}.json
  findings.json          analysis results and chart specs (copied from results/findings.json)

Listener counts below the privacy floor are published as 0. No usernames or histories exist here.
"""
import json
import shutil
import struct
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import polars as pl

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import PROCESSED, RESULTS, SERVED, log, norm_text, u64_pairs_to_uuid_strings, write_json  # noqa: E402

BLOCK = 500
NBR_BLOCK = 1000
SEARCH_CAP = 2000
TOPN = 100
MAXDEPTH = 16
OUT = SERVED / "data" / "v1"

METHODS = [
    dict(code=1, key="audio", label="Measured sound", short="measured-sound",
         description="Nearest recordings in the scaled AcousticBrainz feature space (tempo, key, danceability, onsets, loudness)."),
    dict(code=2, key="colisten", label="Co-listening", short="co-listening",
         description="Recordings played by the same ListenBrainz listeners (truncated SVD of the listening matrix)."),
    dict(code=3, key="hybrid", label="Sound + co-listening", short="sound + co-listening",
         description="Weighted mix of measured-sound similarity and co-listening similarity."),
    dict(code=4, key="tags", label="Genre tags only (fallback)", short="genre-tag",
         description="Fallback for songs with no audio and too few listeners: shared MusicBrainz genre tags. Weakest evidence."),
]


def clean_json(obj, path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False))


def main():
    t0 = time.time()
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    s = pl.read_parquet(PROCESSED / "served.parquet")
    fm = json.loads((PROCESSED / "feature_meta.json").read_text())
    nb = np.load(PROCESSED / "nbr_final.npz")
    N = s.height
    floor = fm["coFloor"]

    # ---------------------------------------------------------------- records
    mbids = u64_pairs_to_uuid_strings(s["gid_hi"].to_numpy(), s["gid_lo"].to_numpy())
    feats_cols = []
    for f in fm["features"]:
        if f["key"] == "key":
            feats_cols.append(("key", s["key_code"].to_numpy().astype(float), 0))
        else:
            feats_cols.append((f["key"], s[f["key"]].cast(pl.Float64).to_numpy() / f["scale"], f["decimals"]))
    has_audio = s["has_audio"].to_numpy()
    method_of = np.zeros(N, dtype=np.int64)
    method_of[nb["src"]] = nb["method"]
    titles = s["name"].to_list()
    credits = s["credit"].to_list()
    years = s["group_first_year"].to_list()
    versions = s["version"].to_list()
    releases = s["rep_release_name"].to_list()
    tiers = s["tier"].to_numpy()
    listeners = s["listeners_all"].to_numpy()
    sgs = s["song_group"].to_numpy()
    arts = s["first_artist"].to_numpy()
    tags = s["tag_ids"].to_list()
    urls = s["direct_url"].to_list()
    # dense song-group ids (smaller numbers in JSON)
    _, sg_dense = np.unique(sgs, return_inverse=True)
    _, art_dense = np.unique(arts, return_inverse=True)
    for b in range(0, (N + BLOCK - 1) // BLOCK):
        rows = []
        for i in range(b * BLOCK, min(N, (b + 1) * BLOCK)):
            fv = []
            for key, col, dec in feats_cols:
                v = col[i]
                if not has_audio[i] or v is None or np.isnan(v):
                    fv.append(None)
                else:
                    fv.append(int(v) if key == "key" else round(float(v), dec))
            y = years[i]
            rows.append([mbids[i], titles[i], credits[i], int(art_dense[i]), int(y) if y else None, versions[i] or None,
                         releases[i] or None, int(tiers[i]), int(listeners[i]) if listeners[i] >= floor else 0, int(sg_dense[i]),
                         int(method_of[i]), fv, list(tags[i] or []), urls[i] or None])
        clean_json({"rows": rows}, OUT / "rec" / f"{b}.json")
    log(f"records: {N:,} in {(N + BLOCK - 1) // BLOCK} blocks ({time.time()-t0:.0f}s)")

    # ---------------------------------------------------------------- neighbors
    lists_i = {int(src): r for r, src in enumerate(nb["src"])}
    NI, NS, NC, NM = nb["idx"], nb["sim"], nb["co"], nb["method"]
    for b in range(0, (N + NBR_BLOCK - 1) // NBR_BLOCK):
        lo, hi = b * NBR_BLOCK, min(N, (b + 1) * NBR_BLOCK)
        cnt = hi - lo
        offs = [0]
        meth = []
        ids, sims, cos = [], [], []
        for i in range(lo, hi):
            r = lists_i.get(i)
            if r is None:
                meth.append(0)
            else:
                m = NI[r] >= 0
                ids.extend(NI[r][m].tolist())
                sims.extend(np.clip(np.round(NS[r][m] * 255), 0, 255).astype(int).tolist())
                c = NC[r][m]
                cos.extend(np.where(c >= floor, np.minimum(c, 255), 0).astype(int).tolist())
                meth.append(int(NM[r]))
            offs.append(len(ids))
        total = len(ids)
        pad = (4 - cnt % 4) % 4
        buf = struct.pack("<II", cnt, total) + np.array(offs, dtype="<u4").tobytes() + bytes(meth) + b"\0" * pad + \
            np.array(ids, dtype="<u4").tobytes() + bytes(sims) + bytes(cos)
        p = OUT / "nbr" / f"{b}.bin"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(buf)
    log(f"neighbors written ({time.time()-t0:.0f}s)")
    appearances = s["group_appearances"].fill_null(0).to_numpy()
    del lists_i, NI, NS, NC, NM, nb, feats_cols, mbids, releases, tags, urls, sgs, arts, sg_dense, art_dense, s
    import gc
    gc.collect()

    # ---------------------------------------------------------------- search trie (files are written as they are built)
    pop = np.log1p(listeners) * 3 + np.log1p(appearances) + (tiers > 0) * 1.0
    keys = []
    tn = [norm_text(t or "", True) for t in titles]
    an = [norm_text(a or "", True) for a in credits]
    for i in range(N):
        if not tn[i]:
            continue
        keys.append((f"{tn[i]} {an[i]}".strip(), i, 0))
        if an[i]:
            keys.append((f"{an[i]} {tn[i]}".strip(), i, 1))
    keys.sort()
    karr = [k for k, _, _ in keys]
    leaves, tops = {}, {}
    n_leaf, n_top = 0, 0
    (OUT / "search" / "l").mkdir(parents=True, exist_ok=True)
    (OUT / "search" / "t").mkdir(parents=True, exist_ok=True)

    def hit(i, kt):
        y = years[i]
        return [int(i), titles[i], credits[i], int(y) if y else None, versions[i] or None, int(tiers[i]),
                int(listeners[i]) if listeners[i] >= floor else 0, kt]

    import bisect

    TOP_CHAR = chr(0x10FFFF)  # sorts after every code point (U+FFFF does not: rare CJK and other astral characters exceed it)

    def span(prefix, lo, hi):
        a = bisect.bisect_left(karr, prefix, lo, hi)
        b = bisect.bisect_left(karr, prefix + TOP_CHAR, a, hi)
        return a, b

    stack = [("", 0, len(keys))]
    pending = []  # (prefix, lo, hi) children to pack into leaf files
    while stack:
        prefix, lo, hi = stack.pop()
        n = hi - lo
        if n <= SEARCH_CAP or len(prefix) >= MAXDEPTH:
            pending.append((prefix, lo, hi))
            continue
        if len(prefix) >= 2:
            ids_ = np.fromiter((keys[j][1] for j in range(lo, hi)), dtype=np.int64, count=n)
            sel = (lo + np.argsort(-pop[ids_], kind="stable")[:TOPN]).tolist()
            tops[prefix] = n_top
            clean_json({"rows": [hit(keys[j][1], keys[j][2]) for j in sel]}, OUT / "search" / "t" / f"{n_top}.json")
            n_top += 1
        # children by next character
        j = lo
        children = []
        while j < hi:
            k = karr[j]
            if len(k) <= len(prefix):
                j += 1
                continue
            c = k[len(prefix)]
            a, b = span(prefix + c, j, hi)
            if b <= j:  # never loop without progress
                raise RuntimeError(f"search index: no progress at prefix {prefix + c!r}")
            children.append((prefix + c, a, b))
            j = b
        # pack small consecutive siblings into one leaf file; recurse into big ones
        group, gsize = [], 0
        for child in children:
            cn = child[2] - child[1]
            if cn > SEARCH_CAP and len(child[0]) < MAXDEPTH:
                stack.append(child)
                continue
            if gsize + cn > SEARCH_CAP and group:
                pending.append(("__group__", group, None))
                group, gsize = [], 0
            group.append(child)
            gsize += cn
        if group:
            pending.append(("__group__", group, None))
    for item in pending:
        if item[0] == "__group__":
            group = item[1]
        else:
            group = [item]
        fid = n_leaf
        rows = []
        for prefix, lo, hi in group:
            leaves[prefix] = fid
            sel = range(lo, hi)
            if hi - lo > SEARCH_CAP:  # only at MAXDEPTH: keep the most popular
                sel = sorted(sel, key=lambda j: -pop[keys[j][1]])[:SEARCH_CAP]
            rows.extend(hit(keys[j][1], keys[j][2]) for j in sel)
        clean_json({"rows": rows}, OUT / "search" / "l" / f"{fid}.json")
        n_leaf += 1
    leaves.pop("", None)
    clean_json({"leaves": leaves, "tops": tops, "maxDepth": MAXDEPTH}, OUT / "search" / "index.json")
    log(f"search: {len(keys):,} keys, {n_leaf} leaf files, {n_top} top files ({time.time()-t0:.0f}s)")

    # ---------------------------------------------------------------- manifest
    feat_audit = json.loads((RESULTS / "audit" / "features_audit.json").read_text())
    lb_audit = json.loads((RESULTS / "audit" / "lb_match_audit.json").read_text())
    examples = json.loads((PROCESSED / "examples.json").read_text()) if (PROCESSED / "examples.json").exists() else []
    ev = json.loads((RESULTS / "eval" / "evaluation.json").read_text()) if (RESULTS / "eval" / "evaluation.json").exists() else {}
    start = lb_audit["window_first_listen_utc"][:10]
    end = lb_audit["window_last_listen_utc"][:10]
    counts = {
        "served": N,
        "with_audio": int((tiers & 1 > 0).sum()),
        "colisten": int((tiers & 2 > 0).sum()),
        "tags": int((tiers & 4 > 0).sum()),
        "lookup_only": int((method_of == 0).sum()),
        "seedable": int((method_of > 0).sum()),
    }
    manifest = dict(
        version="v1", builtUtc=datetime.now(timezone.utc).isoformat(timespec="seconds"), blockSize=BLOCK, nbrBlockSize=NBR_BLOCK, nRecords=N,
        features=fm["features"], keyWeight=fm["keyWeight"], modeWeight=fm["modeWeight"], simTau=round(fm["simTau"], 6), tags=fm["tags"],
        methods=METHODS, examples=examples, window=dict(start=start, end=end, label=f"ListenBrainz, {start} to {end}"),
        counts=counts, search=dict(files=n_leaf + n_top, cap=SEARCH_CAP),
        model=dict(name=ev.get("test", {}).get("default_model", "hybrid"), K=fm["K"], multiSeedBonus=0.15, coFloor=floor),
    )
    clean_json(manifest, OUT / "manifest.json")
    fpath = RESULTS / "findings.json"
    if fpath.exists():
        shutil.copy(fpath, OUT / "findings.json")
    total = sum(p.stat().st_size for p in OUT.rglob("*") if p.is_file())
    nfiles = sum(1 for p in OUT.rglob("*") if p.is_file())
    write_json(RESULTS / "audit" / "bundle_audit.json", {"bytes": total, "files": nfiles, "records": N, "seconds": round(time.time() - t0)})
    log(f"bundle: {nfiles:,} files, {total/1e6:.1f} MB ({time.time()-t0:.0f}s)")


if __name__ == "__main__":
    main()
