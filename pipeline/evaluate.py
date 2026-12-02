#!/usr/bin/env python3
"""Time-split evaluation exactly as pre-registered in docs/analysis-plan.md.

1. Validation (inside the train period): tune SVD rank k and hybrid weight alpha by NDCG@10.
2. Choose the default model among M2 (audio), M3 (SVD), M4 (hybrid) by validation NDCG@10.
3. Refit on the full train period; score M0-M4 once on the test period.
4. Primary test: Wilcoxon signed-rank on paired per-user Recall@10 (default vs M0), effect sizes.
5. Secondary: results by support level; variety trade-off for the default model.
Outputs: results/eval/evaluation.json, results/eval/per_user_test.parquet
"""
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import faiss
import numpy as np
import polars as pl
from scipy.sparse import csr_matrix
from scipy.stats import wilcoxon
from sklearn.utils.extmath import randomized_svd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import PROCESSED, RESULTS, log, write_json  # noqa: E402
from rank import Catalog, pair_sim_matrix, recommend  # noqa: E402

K = 40
N = 10
SEED = 133
BOOT = 2000
VAL_SPLIT = int(datetime(2026, 11, 25, tzinfo=timezone.utc).timestamp())
TEST_SPLIT = int(datetime(2026, 11, 28, tzinfo=timezone.utc).timestamp())
CO_FLOOR = 5
OUT = RESULTS / "eval"


# ---------------------------------------------------------------------------------------------- data
def load():
    served = pl.read_parquet(PROCESSED / "served.parquet", columns=["idx", "vgroup", "song_group", "first_artist", "has_audio", "tag_ids", "tier"])
    fm = json.loads((PROCESSED / "feature_meta.json").read_text())
    Z = np.load(PROCESSED / "zvec.npy")
    cat = Catalog(sg=served["song_group"].to_numpy(), artist=served["first_artist"].to_numpy(), zvec=Z,
                  has_audio=served["has_audio"].to_numpy(), tags=[np.array(t or [], dtype=np.int64) for t in served["tag_ids"].to_list()],
                  sim_tau=fm["simTau"])
    v2i = dict(zip(served["vgroup"].to_list(), served["idx"].to_list()))
    return served, cat, v2i, fm


def interactions_by_time(v2i):
    """Re-read the per-day LB files to split at arbitrary timestamps (interactions.parquet only has train/test).
    Keeps every mapped listen, including version groups outside the served catalog (idx = null), so that
    "already heard in train" covers songs the app cannot serve."""
    import glob
    from common import INTERIM
    hmap = pl.read_parquet(PROCESSED / "lb_hmap.parquet").select(["h", pl.col("vgroup").alias("vg_key")])
    mmap = pl.read_parquet(PROCESSED / "lb_mbidmap.parquet").rename({"vgroup": "vg_mbid"})
    parts = []
    for f in sorted(glob.glob(str(INTERIM / "lb" / "day_*.parquet"))):
        d = pl.read_parquet(f).join(mmap, on=["mbid_hi", "mbid_lo"], how="left").join(hmap, on="h", how="left")
        d = d.with_columns(pl.coalesce(["vg_mbid", "vg_key"]).alias("vgroup")).filter(pl.col("vgroup").is_not_null())
        parts.append(d.select(["user_id", pl.col("vgroup").cast(pl.UInt32), pl.col("n").cast(pl.Int32), "first_ts"]))
    d = pl.concat(parts)
    vsg = pl.read_parquet(PROCESSED / "vgroup_sg.parquet").select([pl.col("vgroup").cast(pl.UInt32), pl.col("song_group").cast(pl.Int64).alias("sg")])
    vg = pl.DataFrame({"vgroup": list(v2i.keys()), "idx": list(v2i.values())}, schema={"vgroup": pl.UInt32, "idx": pl.Int64})
    return d.join(vsg, on="vgroup", how="inner").join(vg, on="vgroup", how="left")


def matrix(d: pl.DataFrame, n_items: int):
    """users x items (served idx) with log1p(listens); returns (X csr, user ids)."""
    g = d.group_by(["user_id", "idx"]).agg(pl.col("n").sum())
    users = g["user_id"].unique().sort()
    um = pl.DataFrame({"user_id": users, "u": np.arange(len(users))})
    g = g.join(um, on="user_id")
    X = csr_matrix((np.log1p(g["n"].to_numpy().astype(np.float32)), (g["u"].to_numpy(), g["idx"].to_numpy())), shape=(len(users), n_items))
    return X, um


# ---------------------------------------------------------------------------------------------- models
class SVDModel:
    def __init__(self, X: csr_matrix, k: int, floor=CO_FLOOR):
        B = (X > 0).astype(np.float32)
        listeners = np.asarray(B.sum(axis=0)).ravel()
        self.items = np.where(listeners >= floor)[0]
        Xi = X[:, self.items]
        U, S, Vt = randomized_svd(Xi, n_components=k, random_state=SEED, n_iter=5)
        V = (Vt.T * S).astype(np.float32)
        V /= np.maximum(np.linalg.norm(V, axis=1, keepdims=True), 1e-9)
        self.V = V
        self.pos = {int(i): p for p, i in enumerate(self.items)}
        self.index = faiss.IndexFlatIP(V.shape[1])
        self.index.add(V)

    def has(self, i):
        return int(i) in self.pos

    def neighbors(self, i, cat, k=K):
        key = (int(i), k)
        if not hasattr(self, "_cache"):
            self._cache = {}
        if key not in self._cache:
            self._cache[key] = self._neighbors(i, cat, k)
        return self._cache[key]

    def _neighbors(self, i, cat, k=K):
        p = self.pos.get(int(i))
        if p is None:
            return np.zeros(0, np.int64), np.zeros(0)
        D, I = self.index.search(self.V[p:p + 1], k * 3)
        out_i, out_s = [], []
        for d, j in zip(D[0], I[0]):
            if j < 0:
                continue
            g = int(self.items[j])
            if g == int(i) or cat.sg[g] == cat.sg[int(i)]:
                continue
            out_i.append(g); out_s.append(max(0.0, float(d)))
            if len(out_i) == k:
                break
        return np.array(out_i, np.int64), np.array(out_s)

    def sim(self, i, js):
        p = self.pos.get(int(i))
        out = np.zeros(len(js))
        if p is None:
            return out
        for t, j in enumerate(js):
            q = self.pos.get(int(j))
            if q is not None:
                out[t] = max(0.0, float(self.V[p] @ self.V[q]))
        return out


def audio_sim(cat, i, js):
    zi = cat.zvec[int(i)].astype(np.float64)
    if not cat.has_audio[int(i)]:
        return np.zeros(len(js))
    zj = cat.zvec[np.asarray(js, dtype=np.int64)].astype(np.float64)
    diff = zj - zi
    valid = ~np.isnan(diff)
    D = zi.shape[0]
    sq = np.where(valid, diff * diff, 0).sum(axis=1)
    cnt = valid.sum(axis=1)
    dist = np.where(cnt > 0, np.sqrt(sq * D / np.maximum(cnt, 1)), np.inf)
    s = np.exp(-dist / cat.sim_tau)
    return np.where(cat.has_audio[np.asarray(js, dtype=np.int64)], s, 0.0)


class Neighbors:
    def __init__(self, path):
        z = np.load(path)
        self.map = {int(s): r for r, s in enumerate(z["src"])}
        self.idx = z["idx"]
        self.sim = z["sim"]

    def get(self, i):
        r = self.map.get(int(i))
        if r is None:
            return np.zeros(0, np.int64), np.zeros(0)
        m = self.idx[r] >= 0
        return self.idx[r][m].astype(np.int64), self.sim[r][m].astype(np.float64)


def hybrid_neighbors(i, cat, audio: Neighbors, svd: SVDModel, alpha, k=K):
    ai, _ = audio.get(i)
    si, _ = svd.neighbors(i, cat, k)
    cand = np.unique(np.concatenate([ai, si])) if (len(ai) or len(si)) else np.zeros(0, np.int64)
    if len(cand) == 0:
        return cand, np.zeros(0)
    s = alpha * svd.sim(i, cand) + (1 - alpha) * audio_sim(cat, i, cand)
    o = np.lexsort((cand, -s))[:k]
    return cand[o], s[o]


def model_neighbors(name, i, cat, audio, tags, svd, alpha):
    if name == "M1":
        return tags.get(i)
    if name == "M2":
        return audio.get(i)
    if name == "M3":
        return svd.neighbors(i, cat)
    if name == "M4":
        if cat.has_audio[int(i)] and svd.has(i):
            return hybrid_neighbors(i, cat, audio, svd, alpha)
        if svd.has(i):
            return svd.neighbors(i, cat)
        return audio.get(i)
    raise ValueError(name)


# ---------------------------------------------------------------------------------------------- protocol
def make_tasks(d: pl.DataFrame, split_ts: int, cat, end_ts=None):
    """Favorites from before split_ts, relevant = new song groups in [split_ts, end_ts).
    Favorites and answers are served entries; "new" means the user played no version of that song
    (served or not) before split_ts."""
    tr_all = d.filter(pl.col("first_ts") < split_ts)
    te = d.filter((pl.col("first_ts") >= split_ts) & pl.col("idx").is_not_null())
    if end_ts is not None:
        te = te.filter(pl.col("first_ts") < end_ts)
    tr = tr_all.filter(pl.col("idx").is_not_null())
    # per user: song-group play counts in train; most-played version per song group
    tsg = tr.group_by(["user_id", "sg"]).agg(pl.col("n").sum().alias("plays"))
    tver = tr.group_by(["user_id", "sg", "idx"]).agg(pl.col("n").sum().alias("vp")).sort(["user_id", "sg", "vp", "idx"], descending=[False, False, True, False]) \
        .unique(["user_id", "sg"], keep="first").select(["user_id", "sg", "idx"])
    top = tsg.sort(["user_id", "plays", "sg"], descending=[False, True, False]).group_by("user_id", maintain_order=True).head(3) \
        .join(tver, on=["user_id", "sg"])
    nfav = top.group_by("user_id").len()
    ok_users = nfav.filter(pl.col("len") == 3).select("user_id")
    seen = tr_all.select(["user_id", "sg"]).unique()
    rel = te.select(["user_id", "sg"]).unique().join(seen, on=["user_id", "sg"], how="anti")
    rel = rel.join(ok_users, on="user_id")
    rel_g = rel.group_by("user_id").agg(pl.col("sg").alias("rel"))
    fav = top.join(ok_users, on="user_id").sort(["user_id", "plays", "sg"], descending=[False, True, False]) \
        .group_by("user_id", maintain_order=True).agg(pl.col("idx").alias("seeds"))
    tasks = fav.join(rel_g, on="user_id", how="inner").sort("user_id")
    return tasks, tr


def popularity(tr: pl.DataFrame, n_items):
    c = tr.group_by("idx").agg(pl.col("user_id").n_unique().alias("u")).sort(["u", "idx"], descending=[True, False])
    return c["idx"].to_numpy()


def score_lists(lists, tasks_rel, cat):
    rec, ndcg, divs = [], [], []
    for picks, rel in zip(lists, tasks_rel):
        rs = set(rel)
        hits = [1 if int(cat.sg[p]) in rs else 0 for p in picks[:N]]
        denom = min(N, len(rs))
        rec.append(sum(hits) / denom if denom else 0.0)
        dcg = sum(h / np.log2(r + 2) for r, h in enumerate(hits))
        idcg = sum(1 / np.log2(r + 2) for r in range(denom))
        ndcg.append(dcg / idcg if idcg else 0.0)
        divs.append(len(set(int(cat.artist[p]) for p in picks[:N])))
    return np.array(rec), np.array(ndcg), np.array(divs)


def boot_ci(x, rng, B=BOOT):
    n = len(x)
    if n == 0:
        return (float("nan"), float("nan"))
    means = np.empty(B)
    for b in range(B):
        means[b] = x[rng.integers(0, n, n)].mean()
    return float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5))


def run_model(name, tasks, cat, audio, tags, svd, alpha, pop, variety=0.0):
    out = []
    for seeds in tasks["seeds"].to_list():
        if name == "M0":
            picks = recommend(seeds, [], cat, n=N, backfill=pop)
        else:
            nbrs = [model_neighbors(name, s, cat, audio, tags, svd, alpha) for s in seeds]
            picks = recommend(seeds, nbrs, cat, n=N, variety=variety, backfill=pop)
        out.append(picks)
    return out


def main():
    t0 = time.time()
    OUT.mkdir(parents=True, exist_ok=True)
    served, cat, v2i, fm = load()
    n_items = served.height
    d = interactions_by_time(v2i)
    audio = Neighbors(PROCESSED / "nbr_audio.npz")
    tags = Neighbors(PROCESSED / "nbr_tags.npz")
    rng = np.random.default_rng(SEED)
    res = {"protocol": "docs/analysis-plan.md (committed before scoring)", "n_served": n_items}

    # ---------------- validation
    vtasks, vtr = make_tasks(d, VAL_SPLIT, cat, end_ts=TEST_SPLIT)
    if vtasks.height > 5000:  # tuning detail: a fixed random 5,000-user validation sample bounds run time
        vtasks = vtasks.sample(n=5000, seed=SEED)
    Xv, _ = matrix(vtr, n_items)
    vpop = popularity(vtr, n_items)
    vrel = vtasks["rel"].to_list()
    val = {"users": vtasks.height, "svd": {}, "hybrid": {}}
    best_k, best_nd = None, -1
    svds = {}
    for k in (32, 64, 128):
        svds[k] = SVDModel(Xv, k)
        lists = run_model("M3", vtasks, cat, audio, tags, svds[k], 0.5, vpop)
        r, nd, _ = score_lists(lists, vrel, cat)
        val["svd"][k] = {"recall": float(r.mean()), "ndcg": float(nd.mean())}
        log(f"val SVD k={k}: recall {r.mean():.4f} ndcg {nd.mean():.4f}")
        if nd.mean() > best_nd:
            best_k, best_nd = k, nd.mean()
    best_a, best_and = None, -1
    for a in (0.25, 0.5, 0.75):
        lists = run_model("M4", vtasks, cat, audio, tags, svds[best_k], a, vpop)
        r, nd, _ = score_lists(lists, vrel, cat)
        val["hybrid"][a] = {"recall": float(r.mean()), "ndcg": float(nd.mean())}
        log(f"val hybrid a={a}: recall {r.mean():.4f} ndcg {nd.mean():.4f}")
        if nd.mean() > best_and:
            best_a, best_and = a, nd.mean()
    lists = run_model("M2", vtasks, cat, audio, tags, svds[best_k], best_a, vpop)
    r, nd, _ = score_lists(lists, vrel, cat)
    val["audio"] = {"recall": float(r.mean()), "ndcg": float(nd.mean())}
    cand = {"M2": val["audio"]["ndcg"], "M3": best_nd, "M4": best_and}
    default = max(cand, key=lambda m: (cand[m], m))
    val["chosen"] = {"svd_k": best_k, "alpha": best_a, "default_model": default, "by": "validation NDCG@10"}
    res["validation"] = val
    del svds, Xv
    log(f"validation done: k={best_k}, alpha={best_a}, default={default} ({time.time()-t0:.0f}s)")

    # ---------------- test (refit on full train period)
    tasks, tr = make_tasks(d, TEST_SPLIT, cat)
    X, _ = matrix(tr, n_items)
    svd = SVDModel(X, best_k)
    pop = popularity(tr, n_items)
    rel = tasks["rel"].to_list()
    names = {"M0": "Popularity baseline", "M1": "Genre-tag kNN", "M2": "Audio kNN (content)", "M3": f"Co-listening SVD (k={best_k})",
             "M4": f"Hybrid (α={best_a})"}
    per_user = {"user": np.arange(tasks.height)}
    models = []
    all_lists = {}
    for m in ["M0", "M1", "M2", "M3", "M4"]:
        lists = run_model(m, tasks, cat, audio, tags, svd, best_a, pop)
        all_lists[m] = lists
        r, nd, dv = score_lists(lists, rel, cat)
        per_user[f"{m}_recall"] = r
        per_user[f"{m}_ndcg"] = nd
        rlo, rhi = boot_ci(r, rng)
        nlo, nhi = boot_ci(nd, rng)
        cov = len(set(p for l in lists for p in l)) / n_items
        models.append(dict(model=m, label=names[m], recall=float(r.mean()), recallLo=rlo, recallHi=rhi, ndcg=float(nd.mean()), ndcgLo=nlo, ndcgHi=nhi,
                           artistDiversity=float(dv.mean()), coverage=cov, users=int(tasks.height)))
        log(f"test {m}: recall {r.mean():.4f} [{rlo:.4f},{rhi:.4f}] ndcg {nd.mean():.4f} div {dv.mean():.2f} cov {cov:.4f}")
    res["test"] = {"users": int(tasks.height), "models": models, "default_model": default,
                   "split": "train < 2026-11-28 00:00 UTC <= test", "relevant_per_user_median": float(np.median([len(x) for x in rel]))}

    # ---------------- primary test
    a = per_user[f"{default}_recall"]; b = per_user["M0_recall"]
    diff = a - b
    nz = diff[diff != 0]
    if len(nz):
        w = wilcoxon(a, b, zero_method="wilcox", alternative="two-sided")
        ranks = np.argsort(np.argsort(np.abs(nz))) + 1
        rpos = ranks[nz > 0].sum(); rneg = ranks[nz < 0].sum()
        rbc = float((rpos - rneg) / (rpos + rneg))
        stat, p = float(w.statistic), float(w.pvalue)
    else:
        stat, p, rbc = float("nan"), 1.0, 0.0
    dlo, dhi = boot_ci(diff, rng)
    res["primary_test"] = {"comparison": f"{default} vs M0, per-user Recall@10", "n_users": int(len(a)), "n_nonzero_pairs": int(len(nz)),
                           "wilcoxon_W": stat, "p_value": p, "mean_difference": float(diff.mean()), "mean_difference_ci95": [dlo, dhi],
                           "rank_biserial": rbc, "wins": int((diff > 0).sum()), "losses": int((diff < 0).sum()), "ties": int((diff == 0).sum())}
    log(f"primary test: {res['primary_test']}")

    # ---------------- by support level (favorites' evidence, train-period)
    tl = np.zeros(n_items, dtype=np.int64)
    trc = tr.group_by("idx").agg(pl.col("user_id").n_unique().alias("u"))
    tl[trc["idx"].to_numpy()] = trc["u"].to_numpy()
    levels = []
    for seeds in tasks["seeds"].to_list():
        full = sum(1 for s in seeds if cat.has_audio[s] and tl[s] >= CO_FLOOR)
        levels.append("all 3 favorites: audio + ≥5 listeners" if full == 3 else ("none of the favorites" if full == 0 else "some favorites"))
    levels = np.array(levels)
    by = []
    for lv in ["all 3 favorites: audio + ≥5 listeners", "some favorites", "none of the favorites"]:
        mask = levels == lv
        if mask.sum() == 0:
            continue
        x = per_user[f"{default}_recall"][mask]
        lo, hi = boot_ci(x, rng)
        x0 = per_user["M0_recall"][mask]
        by.append(dict(level=lv, users=int(mask.sum()), recall=float(x.mean()), lo=lo, hi=hi, baseline=float(x0.mean())))
    res["by_support"] = by

    # ---------------- variety trade-off (default model)
    sample = np.random.default_rng(SEED).choice(tasks.height, size=min(2000, tasks.height), replace=False)
    sub = tasks[sample.tolist()]
    srel = sub["rel"].to_list()
    trade = []
    for v in (0.0, 0.25, 0.5, 0.75, 1.0):
        lists = run_model(default, sub, cat, audio, tags, svd, best_a, pop, variety=v)
        r, nd, dv = score_lists(lists, srel, cat)
        intra = []
        for l in lists:
            if len(l) > 1:
                S = pair_sim_matrix(cat, np.array(l, dtype=np.int64))
                iu = np.triu_indices(len(l), 1)
                intra.append(S[iu].mean())
        lo, hi = boot_ci(r, rng, 1000)
        trade.append(dict(variety=v, recall=float(r.mean()), lo=lo, hi=hi, ndcg=float(nd.mean()), artists=float(dv.mean()), intraSim=float(np.mean(intra))))
        log(f"trade-off v={v}: recall {r.mean():.4f} artists {dv.mean():.2f} intra {np.mean(intra):.3f}")
    res["tradeoff"] = {"users": int(len(sample)), "model": default, "points": trade}
    res["seconds"] = round(time.time() - t0)
    write_json(OUT / "evaluation.json", res)
    pl.DataFrame({k: v for k, v in per_user.items()}).with_columns(pl.Series("support", levels)).write_parquet(OUT / "per_user_test.parquet")
    log(f"evaluation done in {time.time()-t0:.0f}s")


if __name__ == "__main__":
    main()
