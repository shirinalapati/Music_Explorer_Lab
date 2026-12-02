#!/usr/bin/env python3
"""Generate cross-language golden fixtures: the TypeScript unit tests must reproduce what the
Python pipeline computes (text normalization and the ranking port in pipeline/rank.py)."""
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))
from common import norm_text  # noqa: E402
from rank import Catalog, recommend, zvec_from_feats  # noqa: E402

FIX = ROOT / "web" / "tests" / "fixtures"

NORM_INPUTS = [
    "Alone", "BIRDS OF A FEATHER", "One More Time", "Marshmello feat. Khalid", "Silence (feat. Khalid)",
    "Sunflower [with Swae Lee]", "Dancing With Myself", "Beyoncé", "Sigur Rós", "Mötley Crüe", "Simon & Garfunkel",
    "Earth, Wind & Fire", "Don’t Stop Me Now", "Rock 'n' Roll", "AC/DC", "P!nk", "Panic! at the Disco", "ﬁve ﬁngers",
    "Ｆｕｌｌｗｉｄｔｈ", "Daft Punk ft. Romanthony", "  extra   spaces  ", "Café del Mar (Energy 52 remix)", "Ünïcödé", "ジャズ",
    "Tiësto featuring Nelly Furtado", "Song - Live", "x", "", "Beyonce & JAY-Z", "Sophie Ellis-Bextor",
]


def main():
    FIX.mkdir(parents=True, exist_ok=True)
    cases = [{"input": s, "dropFeat": d, "expected": norm_text(s, d)} for s in NORM_INPUTS for d in (False, True)]
    (FIX / "normalize_cases.json").write_text(json.dumps(cases, ensure_ascii=False, indent=1))

    rng = np.random.default_rng(7)
    features = [
        {"key": "bpm", "label": "Tempo", "unit": "BPM", "scale": 100, "decimals": 1, "description": "", "p10": 80, "median": 120, "p90": 160,
         "z": {"transform": "log2", "center": float(np.log2(120)), "spread": 0.3, "weight": 1.0}},
        {"key": "key", "label": "Key", "unit": "", "scale": 1, "decimals": 0, "description": "", "p10": 0, "median": 0, "p90": 0, "z": None},
        {"key": "danceability", "label": "Danceability", "unit": "", "scale": 10000, "decimals": 2, "description": "", "p10": 0.9, "median": 1.2,
         "p90": 1.5, "z": {"transform": "none", "center": 1.2, "spread": 0.25, "weight": 1.0}},
        {"key": "average_loudness", "label": "Loudness consistency", "unit": "", "scale": 10000, "decimals": 2, "description": "", "p10": 0.5,
         "median": 0.8, "p90": 0.95, "z": {"transform": "logit", "center": 1.4, "spread": 1.0, "weight": 0.6}},
    ]
    manifest = {"keyWeight": 0.7, "modeWeight": 0.35, "simTau": 1.1, "features": features,
                "model": {"name": "test", "K": 15, "multiSeedBonus": 0.15, "coFloor": 5}}
    n = 60
    records = []
    for i in range(n):
        audio = rng.random() > 0.2
        feats = [round(float(rng.uniform(70, 180)), 1), int(rng.integers(0, 24)), round(float(rng.uniform(0.6, 1.8)), 2),
                 round(float(rng.uniform(0.3, 0.99)), 2)] if audio else [None, None, None, None]
        if audio and rng.random() < 0.1:
            feats[1] = None
        records.append({"idx": i, "mbid": f"00000000-0000-0000-0000-{i:012d}", "title": f"Song {i}", "artist": f"Artist {i % 17}",
                        "artistKey": int(i % 17), "year": 2000 + i % 20, "version": None, "release": None,
                        "tier": (1 if audio else 0) | (4 if rng.random() > 0.4 else 0), "listeners": 0, "sg": int(i // 2) if i % 9 == 0 else 1000 + i,
                        "method": 1, "feats": feats, "tags": sorted(set(int(t) for t in rng.integers(0, 8, size=int(rng.integers(0, 4))))), "url": None})
    Z = np.array([zvec_from_feats(r["feats"], features, 0.7, 0.35) for r in records])
    for r, z in zip(records, Z):
        if not (r["tier"] & 1):
            z[:] = np.nan
    cat = Catalog(sg=np.array([r["sg"] for r in records]), artist=np.array([r["artistKey"] for r in records]), zvec=Z,
                  has_audio=np.array([bool(r["tier"] & 1) for r in records]), tags=[np.array(r["tags"], dtype=np.int64) for r in records],
                  sim_tau=1.1)
    cases = []
    for c in range(12):
        ns = [1, 2, 3, 5][c % 4]
        seeds = [int(x) for x in rng.choice(n, size=ns, replace=False)]
        nbrs = []
        for s in seeds:
            ids = [int(x) for x in rng.choice(n, size=15, replace=False)]
            sims = [round(float(x), 4) for x in sorted(rng.uniform(0.2, 0.99, size=15), reverse=True)]
            nbrs.append({"idx": ids, "sim": sims})
        for variety in (0.0, 0.5, 1.0):
            for da in (False, True):
                picks = recommend(seeds, [(np.array(x["idx"]), np.array(x["sim"])) for x in nbrs], cat, n=10, variety=variety, different_artists=da)
                cases.append({"seeds": seeds, "nbrs": nbrs, "variety": variety, "differentArtists": da, "expected": picks})
    zcases = [{"idx": r["idx"], "z": [None if np.isnan(v) else float(v) for v in Z[r["idx"]]]} for r in records if r["tier"] & 1]
    (FIX / "rank_cases.json").write_text(json.dumps({"manifest": manifest, "records": records, "cases": cases, "zvecs": zcases}, indent=0))
    print(f"wrote {len(cases)} ranking cases and {len(NORM_INPUTS) * 2} normalization cases")


if __name__ == "__main__":
    main()
