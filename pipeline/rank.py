"""Python port of web/src/lib/recommend.ts (multi-seed pooling + greedy diversity re-ranking).

Used by the offline evaluation so that the scored lists are produced by the same rules as the app.
tests/test_rank_parity.py checks this port against golden cases shared with the TypeScript unit tests.
"""
from dataclasses import dataclass

import numpy as np

MAX_LAMBDA = 0.8
MULTI_SEED_BONUS = 0.15


@dataclass
class Catalog:
    sg: np.ndarray          # song group per served idx (int64)
    artist: np.ndarray      # first artist id per served idx (int64)
    zvec: np.ndarray        # (N, D) float32 standardized audio vector, NaN = unknown / no audio
    has_audio: np.ndarray   # bool
    tags: list              # list[np.ndarray[int]] genre ids per idx
    sim_tau: float


def pair_sim_matrix(cat: Catalog, idx: np.ndarray) -> np.ndarray:
    """Similarity (0..1) between all pairs in idx, same rules as PairSim.sim in recommend.ts."""
    n = len(idx)
    S = np.zeros((n, n), dtype=np.float64)
    z = cat.zvec[idx].astype(np.float64)
    au = cat.has_audio[idx]
    if au.any():
        D = z.shape[1]
        diff = z[:, None, :] - z[None, :, :]
        valid = ~np.isnan(diff)
        sq = np.where(valid, diff * diff, 0.0).sum(axis=2)
        cnt = valid.sum(axis=2)
        with np.errstate(divide="ignore", invalid="ignore"):
            dist = np.where(cnt > 0, np.sqrt(sq * D / np.maximum(cnt, 1)), np.inf)
        audio_s = np.exp(-dist / cat.sim_tau)
        both = au[:, None] & au[None, :]
        S = np.where(both, audio_s, S)
    else:
        both = np.zeros((n, n), dtype=bool)
    # tag Jaccard where audio is missing on either side
    need = ~both
    if need.any():
        lists = [np.unique(cat.tags[i]) for i in idx]
        vocab = np.unique(np.concatenate(lists)) if any(len(x) for x in lists) else np.zeros(0, np.int64)
        if len(vocab):
            T = np.zeros((n, len(vocab)), dtype=np.float64)
            for r, x in enumerate(lists):
                if len(x):
                    T[r, np.searchsorted(vocab, x)] = 1.0
            inter = T @ T.T
            sz = T.sum(axis=1)
            union = sz[:, None] + sz[None, :] - inter
            with np.errstate(divide="ignore", invalid="ignore"):
                J = np.where((sz[:, None] > 0) & (sz[None, :] > 0) & (union > 0), inter / union, 0.0)
            S = np.where(need, 0.8 * J, S)
    same_artist = cat.artist[idx][:, None] == cat.artist[idx][None, :]
    S = np.where(same_artist, np.maximum(S, 0.9), S)
    same_sg = cat.sg[idx][:, None] == cat.sg[idx][None, :]
    S = np.where(same_sg, 1.0, S)
    return S


def build_pool(seeds, nbrs, cat: Catalog, different_artists=False, hidden=frozenset(), bonus=MULTI_SEED_BONUS):
    """seeds: list[int]; nbrs: list[(idx_array, sim_array)] aligned with seeds.
    Returns (pool_idx, pool_rel, pool_best) sorted by rel desc then idx asc."""
    S = len(seeds)
    all_i, all_s, all_k = [], [], []
    for k, (ii, ss) in enumerate(nbrs):
        if len(ii):
            all_i.append(np.asarray(ii, dtype=np.int64))
            all_s.append(np.asarray(ss, dtype=np.float64))
            all_k.append(np.full(len(ii), k, dtype=np.int64))
    if not all_i:
        return np.zeros(0, np.int64), np.zeros(0), np.zeros(0, np.int64)
    ai = np.concatenate(all_i); as_ = np.concatenate(all_s); ak = np.concatenate(all_k)
    uniq, inv = np.unique(ai, return_inverse=True)
    M = np.full((len(uniq), S), -1.0)
    np.maximum.at(M, (inv, ak), as_)
    seed_idx = set(int(s) for s in seeds)
    seed_sg = set(int(cat.sg[s]) for s in seeds)
    seed_art = set(int(cat.artist[s]) for s in seeds)
    keep = np.array([(int(u) not in seed_idx) and (int(cat.sg[u]) not in seed_sg) and (int(u) not in hidden)
                     and not (different_artists and int(cat.artist[u]) in seed_art) for u in uniq], dtype=bool)
    uniq, M = uniq[keep], M[keep]
    if len(uniq) == 0:
        return np.zeros(0, np.int64), np.zeros(0), np.zeros(0, np.int64)
    order = np.argsort(-M, axis=1, kind="stable")
    best = order[:, 0]
    top = M[np.arange(len(uniq)), best]
    if S > 1:
        sec = M[np.arange(len(uniq)), order[:, 1]]
        sec = np.where(sec > 0, sec, 0.0)
    else:
        sec = np.zeros(len(uniq))
    rel = top + bonus * sec
    o = np.lexsort((uniq, -rel))
    return uniq[o], rel[o], best[o]


def rerank(pool_idx, pool_rel, pool_best, n_seeds, cat: Catalog, n=10, variety=0.0, different_artists=False):
    lam = MAX_LAMBDA * max(0.0, min(1.0, variety))
    quota = int(np.ceil(n / max(1, n_seeds)))
    cap = 1 if different_artists else 2
    m = len(pool_idx)
    if m == 0:
        return []
    S = pair_sim_matrix(cat, pool_idx) if lam > 0 else None
    alive = np.ones(m, dtype=bool)
    red = np.zeros(m)
    used_sg, art_count, seed_count = set(), {}, [0] * n_seeds
    picks = []
    sg = cat.sg[pool_idx]; art = cat.artist[pool_idx]
    while len(picks) < n:
        ok = alive.copy()
        if used_sg:
            ok &= ~np.isin(sg, list(used_sg))
        if art_count:
            capped = [a for a, c in art_count.items() if c >= cap]
            if capped:
                ok &= ~np.isin(art, capped)
        if not ok.any():
            break
        obj = (1 - lam) * pool_rel - lam * red
        over = np.array([seed_count[b] >= quota for b in pool_best])
        obj = obj - 10.0 * over
        obj = np.where(ok, obj, -np.inf)
        j = int(np.argmax(obj))
        picks.append(int(pool_idx[j]))
        alive[j] = False
        used_sg.add(int(sg[j]))
        art_count[int(art[j])] = art_count.get(int(art[j]), 0) + 1
        seed_count[int(pool_best[j])] += 1
        if S is not None:
            red = np.maximum(red, S[:, j])
    return picks


def recommend(seeds, nbrs, cat: Catalog, n=10, variety=0.0, different_artists=False, backfill=None):
    pi, pr, pb = build_pool(seeds, nbrs, cat, different_artists)
    picks = rerank(pi, pr, pb, len(seeds), cat, n, variety, different_artists)
    if backfill is not None and len(picks) < n:
        used_sg = set(int(cat.sg[p]) for p in picks) | set(int(cat.sg[s]) for s in seeds)
        arts = {}
        for p in picks:
            arts[int(cat.artist[p])] = arts.get(int(cat.artist[p]), 0) + 1
        for b in backfill:
            if len(picks) >= n:
                break
            b = int(b)
            if int(cat.sg[b]) in used_sg or arts.get(int(cat.artist[b]), 0) >= 2:
                continue
            picks.append(b)
            used_sg.add(int(cat.sg[b]))
            arts[int(cat.artist[b])] = arts.get(int(cat.artist[b]), 0) + 1
    return picks


FIFTHS = [0, 7, 2, 9, 4, 11, 6, 1, 8, 3, 10, 5]


def zvec_from_feats(feats, features, key_weight, mode_weight):
    """Standardized vector from real-unit features; mirrors zVector() in web/src/lib/recommend.ts."""
    dims = []
    key_code = None
    for f, x in zip(features, feats):
        if f["key"] == "key":
            key_code = x
            continue
        z = f.get("z")
        if not z:
            continue
        if x is None:
            dims.append(np.nan)
            continue
        v = float(x)
        t = z["transform"]
        if t == "log2":
            v = np.log2(max(v, 1e-6))
        elif t == "log1p":
            v = np.log1p(max(v, 0.0))
        elif t == "logit":
            p = min(max(v, 1e-4), 1 - 1e-4)
            v = np.log(p / (1 - p))
        zz = (v - z["center"]) / z["spread"]
        dims.append(max(-4.0, min(4.0, zz)) * z["weight"])
    if key_code is None:
        dims += [np.nan, np.nan, np.nan]
    else:
        pc, minor = int(key_code) // 2, int(key_code) % 2 == 1
        rel = (pc + 3) % 12 if minor else pc
        ang = 2 * np.pi * FIFTHS[rel] / 12
        dims += [np.cos(ang) * key_weight, np.sin(ang) * key_weight, (-1.0 if minor else 1.0) * mode_weight]
    return np.array(dims, dtype=np.float64)
