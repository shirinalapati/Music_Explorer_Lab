#!/usr/bin/env python3
"""Select the served catalog, assign evidence tiers, scale audio features, and compute the
content (audio) and genre-tag neighbor lists.

Served catalog (budget documented in docs/cleaning.md):
  1. every version group with >= 5 distinct ListenBrainz listeners in the window (co-listening tier);
  2. version groups with measured audio, ranked by a popularity proxy, up to the audio budget;
  3. version groups with genre tags or 1-4 listeners (descriptive / lookup-only entries), up to budget.
Outputs: data/processed/served.parquet (one row per served entry, idx = row number),
         data/processed/zvec.npy, nbr_audio.npz, tagvec.npy, nbr_tags.npz, feature_meta.json
"""
import json
import math
import sys
import time
from pathlib import Path

import faiss
import numpy as np
import polars as pl

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import PROCESSED, RESULTS, log, write_json  # noqa: E402

COLISTEN_FLOOR = 5
AUDIO_BUDGET = 520_000
EXTRA_BUDGET = 120_000
K = 40
KEY_WEIGHT = 0.7
MODE_WEIGHT = 0.35
FIFTHS = [0, 7, 2, 9, 4, 11, 6, 1, 8, 3, 10, 5]

# key, label, unit, scale (stored fixed-point), decimals, description, model transform, weight
FEATURES = [
    ("bpm", "Tempo", "BPM", 100, 1, "Estimated beats per minute. Half- or double-time estimates are common.", "log2", 1.0),
    ("key", "Key", "", 1, 0, "Estimated key and mode, compared on the circle of fifths.", None, None),
    ("danceability", "Danceability score", "", 10000, 2,
     "Essentia's rhythmic-regularity score (about 0 to 3; higher = steadier beat). An algorithm's estimate, not a human rating.", "none", 1.0),
    ("onset_rate", "Note onsets", "per s", 1000, 2, "Detected note or drum onsets per second, a rough measure of how busy the track is.", "none", 0.8),
    ("average_loudness", "Loudness consistency", "", 10000, 2,
     "0 = wide dynamic range (quiet and loud passages), 1 = little dynamic range (consistently loud).", "logit", 0.6),
    ("dynamic_complexity", "Loudness variation", "dB", 1000, 1, "Average deviation from the track's overall loudness, in decibels.", "log1p", 0.8),
    ("mfcc_zero_mean", "Spectral energy (MFCC 0)", "", 10, 0, "Mean of the first MFCC coefficient, which tracks overall spectral energy (relative units).", "none", 0.6),
    ("tuning_frequency", "Tuning reference", "Hz", 100, 1, "Estimated concert-pitch reference (440 Hz is standard). Shown for context only.", None, None),
]



# MusicBrainz special-purpose artists (https://musicbrainz.org/doc/Style/Unknown_and_untitled/Special_purpose_artist)
SPECIAL_PURPOSE_ARTISTS = [
    "125ec42a-7229-4250-afc5-e057484327fe",  # [unknown]
    "eec63d3c-3b81-4ad4-b1e4-7c147d4d2b61",  # [no artist]
    "314e1c25-dde7-4e4d-b2f4-0a7b9f7c56dc",  # [dialogue]
    "a0ef7e1d-44ff-4039-9435-7d5fefdeecc9",  # [theatre]
    "9be7f096-97ec-4615-8957-8d40b5dcbc41",  # [traditional]
    "f731ccc4-e22a-43af-a747-64213329e088",  # [anonymous]
    "33cf029c-63b0-41a0-9855-be2a3665fb3b",  # [data]
    "89ad4ac3-39f7-470e-963a-56509c546377",  # Various Artists
    "66ea0139-149f-4a0c-8fbf-5ea9ec4a6e49",  # [Disney]
]
# special-purpose track titles (MusicBrainz style: bracketed, lower case)
SPECIAL_PURPOSE_TITLES = ["[untitled]", "[unknown]", "[silence]", "[data track]", "[no title]", "[blank]", "[empty]"]

def transform(x: np.ndarray, kind: str) -> np.ndarray:
    if kind == "log2":
        return np.log2(np.maximum(x, 1e-6))
    if kind == "log1p":
        return np.log1p(np.maximum(x, 0))
    if kind == "logit":
        p = np.clip(x, 1e-4, 1 - 1e-4)
        return np.log(p / (1 - p))
    return x


def knn_filtered(index, queries: np.ndarray, qidx: np.ndarray, sg: np.ndarray, artist: np.ndarray, k=K, kq=120, same_artist_cap=6, ip=False):
    """Top-k neighbors excluding the item itself and its song group; at most same_artist_cap from one artist."""
    out_i = np.full((len(qidx), k), -1, dtype=np.int64)
    out_d = np.zeros((len(qidx), k), dtype=np.float32)
    B = 4096
    for s in range(0, len(qidx), B):
        D, I = index.search(queries[s:s + B], kq)
        for r in range(I.shape[0]):
            q = qidx[s + r]
            cnt = {}
            c = 0
            for d, j in zip(D[r], I[r]):
                if j < 0 or j == q or sg[j] == sg[q]:
                    continue
                a = artist[j]
                if cnt.get(a, 0) >= same_artist_cap:
                    continue
                cnt[a] = cnt.get(a, 0) + 1
                out_i[s + r, c] = j
                out_d[s + r, c] = d
                c += 1
                if c == k:
                    break
    return out_i, out_d


def main():
    t0 = time.time()
    # Selection runs on a few narrow columns; full rows are read only for the chosen version groups.
    cpath = PROCESSED / "catalog_full.parquet"
    cat = pl.read_parquet(cpath, columns=["vgroup", "song_group", "has_audio", "group_appearances", "n_sub", "tag_level", "version", "name", "first_artist_mbid"])
    # every version group's song group (served or not): the evaluation needs it to know which songs a user already heard
    cat.select(["vgroup", "song_group"]).write_parquet(PROCESSED / "vgroup_sg.parquet")
    # Placeholders are not songs: MusicBrainz special-purpose artists ([unknown], [no artist], [traditional] ...) and
    # special-purpose track titles ([untitled], [silence] ...) gather unrelated recordings under one title, so they are never served.
    placeholder = (pl.col("first_artist_mbid").is_in(SPECIAL_PURPOSE_ARTISTS)
                   | pl.col("name").str.strip_chars().str.to_lowercase().is_in(SPECIAL_PURPOSE_TITLES))
    n_placeholder = cat.filter(placeholder).height
    cat = cat.filter(~placeholder).drop(["song_group", "name", "first_artist_mbid"])
    items = pl.read_parquet(PROCESSED / "item_listeners.parquet")
    cat = cat.join(items, on="vgroup", how="left").with_columns([
        pl.col("listeners_all").fill_null(0), pl.col("listeners_train").fill_null(0), pl.col("listens_all").fill_null(0)])
    audit = {"catalog_version_groups": cat.height + n_placeholder, "excluded_placeholder_entries": n_placeholder,
             "catalog_with_audio": cat.filter(pl.col("has_audio")).height}

    tag_ok = pl.col("tag_level").fill_null(0) >= 1
    pop = (2 * pl.col("listeners_all").cast(pl.Float64).log1p() + pl.col("group_appearances").cast(pl.Float64).log1p()
           + 0.5 * pl.col("n_sub").cast(pl.Float64).log1p() + 0.5 * (pl.col("tag_level").fill_null(0) >= 2).cast(pl.Float64)
           + 0.25 * (pl.col("version") == "").cast(pl.Float64))
    cat = cat.with_columns(pop.alias("pop"))
    c1 = cat.filter(pl.col("listeners_all") >= COLISTEN_FLOOR)
    rest = cat.filter(pl.col("listeners_all") < COLISTEN_FLOOR)
    c2 = rest.filter(pl.col("has_audio")).sort(["pop", "vgroup"], descending=[True, False]).head(AUDIO_BUDGET)
    rest2 = rest.filter(~pl.col("has_audio"))
    c3 = rest2.filter(tag_ok | (pl.col("listeners_all") >= 1)).sort(["pop", "vgroup"], descending=[True, False]).head(EXTRA_BUDGET)
    chosen = pl.concat([c1, c2, c3]).unique("vgroup", keep="first").select(["vgroup", "listeners_all", "listeners_train", "listens_all", "pop"])
    audit["selected_colisten_5plus"] = c1.height
    audit["selected_audio_by_popularity"] = c2.height
    audit["selected_tags_or_lookup"] = c3.height
    audit["audio_candidates_not_selected"] = rest.filter(pl.col("has_audio")).height - c2.height
    audit["pop_cutoff_audio"] = float(c2["pop"].min()) if c2.height else None
    del cat, rest, rest2, c1, c2, c3, items
    served = pl.scan_parquet(cpath).join(chosen.lazy(), on="vgroup", how="inner").collect(engine="streaming")
    del chosen

    # tiers
    served = served.with_columns([
        (pl.col("has_audio").cast(pl.Int32) * 1 + (pl.col("listeners_all") >= COLISTEN_FLOOR).cast(pl.Int32) * 2 + tag_ok.cast(pl.Int32) * 4).alias("tier"),
    ])
    # cluster-friendly order: by first artist then song group so that one artist's songs share blocks
    served = served.sort(["first_artist", "song_group", "version"]).with_row_index("idx")
    N = served.height
    audit["served_entries"] = N

    # ------------------------------------------------------------------ audio features (real units)
    feats = {}
    for key, label, unit, scale, dec, desc, tr, w in FEATURES:
        if key == "key":
            feats[key] = served["key_code"].cast(pl.Float64).to_numpy()
        else:
            feats[key] = served[key].cast(pl.Float64).to_numpy() / scale
    has_audio = served["has_audio"].to_numpy()
    meta = []
    zdims = []
    for key, label, unit, scale, dec, desc, tr, w in FEATURES:
        x = feats[key]
        xa = x[has_audio & ~np.isnan(x)]
        if key == "key":
            meta.append(dict(key=key, label=label, unit=unit, scale=1, decimals=0, description=desc, p10=0, median=0, p90=0, z=None))
            continue
        p10, med, p90 = (float(np.percentile(xa, q)) for q in (10, 50, 90))
        zp = None
        if tr is not None:
            tx = transform(xa, tr)
            center = float(np.median(tx))
            q25, q75 = np.percentile(tx, [25, 75])
            spread = float((q75 - q25) / 1.349) or 1.0
            zp = dict(transform=tr, center=round(center, 6), spread=round(spread, 6), weight=w)
            z = (transform(x, tr) - center) / spread
            zdims.append(np.clip(z, -4, 4) * w)
        meta.append(dict(key=key, label=label, unit=unit, scale=scale, decimals=dec, description=desc,
                         p10=round(p10, 4), median=round(med, 4), p90=round(p90, 4), z=zp))
    kc = feats["key"]
    pc = np.floor(kc / 2)
    minor = (kc % 2) == 1
    rel = np.where(minor, (pc + 3) % 12, pc)
    pos = np.array([FIFTHS[int(r)] if not np.isnan(r) else 0 for r in rel])
    ang = 2 * np.pi * pos / 12
    kx = np.where(np.isnan(kc), np.nan, np.cos(ang) * KEY_WEIGHT)
    ky = np.where(np.isnan(kc), np.nan, np.sin(ang) * KEY_WEIGHT)
    km = np.where(np.isnan(kc), np.nan, np.where(minor, -1.0, 1.0) * MODE_WEIGHT)
    Z = np.column_stack(zdims + [kx, ky, km]).astype(np.float32)
    Z[~has_audio] = np.nan
    np.save(PROCESSED / "zvec.npy", Z)

    sg = served["song_group"].to_numpy()
    artist = served["first_artist"].to_numpy()
    aidx = np.where(has_audio)[0]
    Za = np.nan_to_num(Z[aidx], nan=0.0).astype(np.float32)
    index = faiss.IndexFlatL2(Za.shape[1])
    index.add(Za)
    log(f"audio kNN over {len(aidx):,} entries x {Za.shape[1]} dims ({time.time()-t0:.0f}s)")
    I, D = knn_filtered(index, Za, np.arange(len(aidx)), sg[aidx], artist[aidx])
    dist = np.sqrt(np.maximum(D, 0))
    d_last = dist[:, K - 1][I[:, K - 1] >= 0]
    sim_tau = float(np.median(d_last) / math.log(2))
    simv = np.where(I >= 0, np.exp(-dist / sim_tau), 0).astype(np.float32)
    gI = np.where(I >= 0, aidx[np.maximum(I, 0)], -1)
    np.savez_compressed(PROCESSED / "nbr_audio.npz", src=aidx, idx=gI.astype(np.int32), sim=simv)
    audit["audio_knn_seconds"] = round(time.time() - t0)
    audit["sim_tau"] = sim_tau
    audit["median_distance_nn1"] = float(np.median(dist[:, 0]))
    audit["median_distance_nn40"] = float(np.median(d_last))
    log(f"audio kNN done; tau={sim_tau:.3f} ({time.time()-t0:.0f}s)")
    del index, Za, I, D

    # ------------------------------------------------------------------ genre-tag embedding (TF-IDF -> SVD 64)
    from scipy.sparse import csr_matrix
    from sklearn.decomposition import TruncatedSVD
    genres = served["genres"].to_list()
    levels = served["genre_levels"].to_list()
    vocab_counts = {}
    for gl in genres:
        for g in gl or []:
            vocab_counts[g] = vocab_counts.get(g, 0) + 1
    vocab = sorted([g for g, c in vocab_counts.items() if c >= 20], key=lambda g: (-vocab_counts[g], g))
    vid = {g: i for i, g in enumerate(vocab)}
    lw = {3: 1.0, 2: 0.7, 1: 0.4}
    rows, cols, vals = [], [], []
    ntag = len(vocab)
    df = np.zeros(ntag)
    tag_lists = []
    for r, (gl, ll) in enumerate(zip(genres, levels)):
        ids = []
        for g, l in zip(gl or [], ll or []):
            j = vid.get(g)
            if j is None:
                continue
            rows.append(r); cols.append(j); vals.append(lw.get(int(l), 0.4))
            df[j] += 1
            ids.append(j)
        tag_lists.append(ids)
    X = csr_matrix((np.array(vals, np.float32), (rows, cols)), shape=(N, ntag))
    idf = np.log((N + 1) / (df + 1)) + 1
    X = X.multiply(idf.astype(np.float32)).tocsr()
    has_tags = np.asarray(X.getnnz(axis=1) > 0)
    svd = TruncatedSVD(n_components=64, random_state=133)
    T = svd.fit_transform(X[has_tags]).astype(np.float32)
    T /= np.maximum(np.linalg.norm(T, axis=1, keepdims=True), 1e-9)
    tidx = np.where(has_tags)[0]
    np.save(PROCESSED / "tagvec.npy", T)
    np.save(PROCESSED / "tagvec_idx.npy", tidx)
    tindex = faiss.IndexFlatIP(T.shape[1])
    tindex.add(T)
    # tag neighbors are computed for every tagged entry (used by the tag baseline and the tags-only fallback)
    I, D = knn_filtered(tindex, T, np.arange(len(tidx)), sg[tidx], artist[tidx], ip=True)
    gI = np.where(I >= 0, tidx[np.maximum(I, 0)], -1)
    simt = np.where(I >= 0, np.clip(D, 0, 1), 0).astype(np.float32)
    np.savez_compressed(PROCESSED / "nbr_tags.npz", src=tidx, idx=gI.astype(np.int32), sim=simt)
    audit["tag_vocab"] = ntag
    audit["entries_with_tags_in_vocab"] = int(has_tags.sum())
    log(f"tag kNN done ({time.time()-t0:.0f}s)")

    served = served.with_columns(pl.Series("tag_ids", tag_lists, dtype=pl.List(pl.Int32)))
    served.drop(["pop"]).write_parquet(PROCESSED / "served.parquet", compression="zstd")
    write_json(PROCESSED / "feature_meta.json", {"features": meta, "keyWeight": KEY_WEIGHT, "modeWeight": MODE_WEIGHT,
                                                 "simTau": sim_tau, "tags": vocab, "K": K, "coFloor": COLISTEN_FLOOR})
    tiers = served["tier"].to_numpy()
    audit["tier_counts"] = {
        "audio": int(((tiers & 1) > 0).sum()), "colisten": int(((tiers & 2) > 0).sum()), "tags": int(((tiers & 4) > 0).sum()),
        "lookup_only": int((tiers == 0).sum()),
        "seedable": int((((tiers & 1) > 0) | ((tiers & 2) > 0) | (((tiers & 4) > 0) & has_tags)).sum()),
    }
    yr = served["group_first_year"].fill_null(0).to_numpy()
    audit["recent_2023plus_seedable"] = int((((tiers & 2) > 0) | (((tiers & 4) > 0) & has_tags) | ((tiers & 1) > 0))[yr >= 2023].sum())
    audit["recent_2023plus_total"] = int((yr >= 2023).sum())
    audit["seconds"] = round(time.time() - t0)
    write_json(RESULTS / "audit" / "features_audit.json", audit)
    log(json.dumps(audit, indent=1))


if __name__ == "__main__":
    main()
