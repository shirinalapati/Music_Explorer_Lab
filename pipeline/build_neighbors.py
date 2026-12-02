#!/usr/bin/env python3
"""Final neighbor lists served by the app, using the model configuration chosen on validation data
(results/eval/evaluation.json). Co-listening factors are refit on the full window for serving.

Method per entry (code): 3 hybrid (audio + co-listening), 2 co-listening only, 1 audio only,
4 genre-tag fallback, 0 cannot seed. Shared-listener counts per pair are attached for explanations
and published only when >= the privacy floor.
Output: data/processed/nbr_final.npz (src, idx[K], sim[K], co[K], method)
"""
import json
import sys
import time
from pathlib import Path

import numpy as np
import polars as pl
from scipy.sparse import csr_matrix

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import PROCESSED, RESULTS, log, write_json  # noqa: E402
from evaluate import Neighbors, SVDModel, audio_sim, load  # noqa: E402

K = 40
ARTIST_CAP = 6


def cap_artist(ids, sims, artist, cap=ARTIST_CAP, k=K):
    out_i, out_s, cnt = [], [], {}
    for i, s in zip(ids, sims):
        a = int(artist[i])
        if cnt.get(a, 0) >= cap:
            continue
        cnt[a] = cnt.get(a, 0) + 1
        out_i.append(int(i)); out_s.append(float(s))
        if len(out_i) == k:
            break
    return out_i, out_s


def main():
    t0 = time.time()
    served, cat, v2i, fm = load()
    N = served.height
    ev = json.loads((RESULTS / "eval" / "evaluation.json").read_text())
    ch = ev["validation"]["chosen"]
    k_svd, alpha, default = ch["svd_k"], ch["alpha"], ch["default_model"]
    inter = pl.read_parquet(PROCESSED / "interactions.parquet")
    vg = pl.DataFrame({"vgroup": list(v2i.keys()), "idx": list(v2i.values())}, schema={"vgroup": pl.UInt32, "idx": pl.Int64})
    d = inter.join(vg, on="vgroup", how="inner").group_by(["user", "idx"]).agg(pl.col("n").sum())
    nu = int(d["user"].max()) + 1
    X = csr_matrix((np.log1p(d["n"].to_numpy().astype(np.float32)), (d["user"].to_numpy(), d["idx"].to_numpy())), shape=(nu, N))
    B = (X > 0).astype(np.float32).tocsc()
    svd = SVDModel(X, k_svd)
    log(f"serving SVD: k={k_svd}, {len(svd.items):,} items with >= floor listeners ({time.time()-t0:.0f}s)")
    audio = Neighbors(PROCESSED / "nbr_audio.npz")
    tags = Neighbors(PROCESSED / "nbr_tags.npz")
    tiers = served["tier"].to_numpy()
    has_tagvec = np.zeros(N, dtype=bool)
    has_tagvec[np.load(PROCESSED / "tagvec_idx.npy")] = True

    src, I, S, M = [], [], [], []
    stats = {1: 0, 2: 0, 3: 0, 4: 0, 0: 0}
    for i in range(N):
        a = bool(cat.has_audio[i]); c = svd.has(i)
        if a and c and default in ("M4",):
            ids, sims = svd.neighbors(i, cat, K)
            ai, _ = audio.get(i)
            cand = np.unique(np.concatenate([ai, ids])) if (len(ai) or len(ids)) else np.zeros(0, np.int64)
            sc = alpha * svd.sim(i, cand) + (1 - alpha) * audio_sim(cat, i, cand)
            o = np.lexsort((cand, -sc))
            ids, sims = cap_artist(cand[o], sc[o], cat.artist)
            meth = 3
        elif c and (default in ("M3", "M4") or not a):
            ids, sims = svd.neighbors(i, cat, K * 2)
            ids, sims = cap_artist(ids, sims, cat.artist)
            meth = 2
        elif a:
            ids, sims = audio.get(i)
            ids, sims = list(ids), list(sims)
            meth = 1
        elif has_tagvec[i] and (tiers[i] & 4):
            ids, sims = tags.get(i)
            ids, sims = list(ids), list(sims)
            meth = 4
        else:
            stats[0] += 1
            continue
        if not ids:
            stats[0] += 1
            continue
        stats[meth] += 1
        row_i = np.full(K, -1, np.int32); row_s = np.zeros(K, np.float32)
        row_i[:len(ids)] = ids[:K]; row_s[:len(sims)] = sims[:K]
        src.append(i); I.append(row_i); S.append(row_s); M.append(meth)
        if len(src) % 100000 == 0:
            log(f"  {len(src):,} lists ({time.time()-t0:.0f}s)")
    src = np.array(src, np.int64); I = np.stack(I); S = np.stack(S); M = np.array(M, np.int8)

    # shared listeners per (src, neighbor) pair, full window. Only pairs where both songs reach the privacy
    # floor can show a count, so only those are computed: mark the source's listeners, count marks per neighbor.
    CO = np.zeros(I.shape, dtype=np.int32)
    listeners = np.diff(B.indptr)  # B is CSC: listeners per item
    floor = fm["coFloor"]
    mark = np.zeros(B.shape[0], dtype=bool)
    for r in np.where(listeners[src] >= floor)[0]:
        a0, a1 = B.indptr[src[r]], B.indptr[src[r] + 1]
        us = B.indices[a0:a1]
        mark[us] = True
        for t, j in enumerate(I[r]):
            if j >= 0 and listeners[j] >= floor:
                CO[r, t] = int(mark[B.indices[B.indptr[j]:B.indptr[j + 1]]].sum())
        mark[us] = False
    np.savez_compressed(PROCESSED / "nbr_final.npz", src=src, idx=I, sim=S, co=CO, method=M)
    write_json(RESULTS / "audit" / "neighbors_audit.json", {
        "default_model": default, "svd_k": k_svd, "alpha": alpha, "lists_by_method": {str(k): v for k, v in stats.items()},
        "pairs_with_co_at_floor": int((CO >= fm["coFloor"]).sum()), "seconds": round(time.time() - t0)})
    log(f"final neighbors: {len(src):,} lists {stats} ({time.time()-t0:.0f}s)")


if __name__ == "__main__":
    main()
