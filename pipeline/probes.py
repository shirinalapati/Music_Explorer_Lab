#!/usr/bin/env python3
"""Smoke-test probes and verified demo sets.

For each probe (title, artist) we look for the served entry whose normalized title and first credited
artist both match. A different song with the same title is never substituted. We record found / seed-usable
/ evidence tier / how many served entries share that title and artist (versions or duplicates), and
run the app's ranking (Python port) to confirm a full list of 10.
Outputs: results/probes.json, data/processed/examples.json (demo sets used by "Try an example")
"""
import json
import sys
from pathlib import Path

import numpy as np
import polars as pl

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_catalog import base_title  # noqa: E402
from common import PROCESSED, RESULTS, log, norm_text, write_json  # noqa: E402
from evaluate import load  # noqa: E402
from rank import build_pool, recommend, rerank  # noqa: E402

REQUIRED = [("Alone", "Marshmello"), ("One More Time", "Daft Punk"), ("BIRDS OF A FEATHER", "Billie Eilish")]
ELECTRONIC_POP = [("One More Time", "Daft Punk"), ("Alone", "Marshmello"), ("Levels", "Avicii"), ("Titanium", "David Guetta"),
                  ("Blinding Lights", "The Weeknd"), ("Midnight City", "M83"), ("Get Lucky", "Daft Punk")]
ROCK_COUNTRY_JAZZ = [("Take Five", "The Dave Brubeck Quartet"), ("Jolene", "Dolly Parton"), ("Smells Like Teen Spirit", "Nirvana"),
                     ("So What", "Miles Davis"), ("Ring of Fire", "Johnny Cash"), ("Bohemian Rhapsody", "Queen")]
# Coverage probes beyond the demo sets: a cover that shares its title with the original (must not be
# swapped for the Nine Inch Nails recording), a post-2022 release, niche electronic and indie folk.
EXTRA = [("Hurt", "Johnny Cash"), ("Espresso", "Sabrina Carpenter"), ("Avril 14th", "Aphex Twin"), ("Holocene", "Bon Iver")]
TIER_NAMES = {1: "audio", 2: "listeners", 4: "tags"}


def tier_label(t):
    parts = [n for b, n in TIER_NAMES.items() if t & b]
    return " + ".join(parts) if parts else "lookup only"


def title_artist_index(s: pl.DataFrame) -> dict:
    """(base title, normalized artist) -> served rows. Both the first credited artist and the full credit
    are keys, so "Titanium — David Guetta" and "Titanium — David Guetta feat. Sia" both resolve."""
    tn = [base_title(t or "") for t in s["name"].to_list()]
    an = [norm_text(a or "", True) for a in s["first_artist_name"].to_list()]
    cn = [norm_text(a or "", True) for a in s["credit"].to_list()]
    by_key: dict = {}
    for i, (t, a, c) in enumerate(zip(tn, an, cn)):
        by_key.setdefault((t, a), []).append(i)
        if c != a:
            by_key.setdefault((t, c), []).append(i)
    return by_key


def main():
    served, cat, v2i, fm = load()
    s = pl.read_parquet(PROCESSED / "served.parquet", columns=["idx", "name", "credit", "first_artist_name", "version", "group_first_year", "tier", "listeners_all"])
    nb = np.load(PROCESSED / "nbr_final.npz")
    row_of = {int(x): r for r, x in enumerate(nb["src"])}
    method = np.zeros(s.height, dtype=np.int64)
    method[nb["src"]] = nb["method"]
    by_key = title_artist_index(s)

    def nbrs(i):
        r = row_of.get(int(i))
        if r is None:
            return np.zeros(0, np.int64), np.zeros(0)
        m = nb["idx"][r] >= 0
        return nb["idx"][r][m].astype(np.int64), nb["sim"][r][m].astype(np.float64)

    def describe(i):
        y = s["group_first_year"][i]
        v = s["version"][i]
        return f"{s['name'][i]} — {s['credit'][i]}{f' ({y})' if y else ''}{f' [{v}]' if v else ''}"

    def probe(title, artist):
        key = (base_title(title), norm_text(artist, True))
        hits = sorted(set(by_key.get(key, [])))
        if not hits:
            return None, {"query": f"{title} — {artist}", "found": "not in the served catalog", "usable": False, "tier": "—", "duplicates": 0,
                          "note": "No entry with this title by this artist; a different song with the same title is never substituted."}
        # prefer the unmarked (studio) version, then a seedable one, then the most listened
        hits.sort(key=lambda i: (s["version"][i] != "", method[i] == 0, -s["listeners_all"][i]))
        i = hits[0]
        versions = sorted(set((s["version"][j] or "default") for j in hits))
        dup_same_version = len(hits) - len(versions)
        recs = recommend([i], [nbrs(i)], cat, n=10) if method[i] else []
        note = f"{len(hits)} served entr{'y' if len(hits) == 1 else 'ies'} ({', '.join(versions)})"
        if dup_same_version > 0:
            note += f"; {dup_same_version} extra entr{'y' if dup_same_version == 1 else 'ies'} with the same version label (see report)"
        if method[i]:
            note += f"; {len(recs)} recommendations from {['', 'audio', 'co-listening', 'hybrid', 'tags'][int(method[i])]} neighbors"
        return i, {"query": f"{title} — {artist}", "found": describe(i), "usable": bool(method[i] > 0), "tier": tier_label(int(s['tier'][i])),
                   "duplicates": len(hits) - 1, "note": note, "idx": int(i), "top3": [describe(r) for r in recs[:3]]}

    rows = []
    for t, a in REQUIRED:
        rows.append(probe(t, a)[1])
    sets = {}
    for name, cands in [("electronic-pop", ELECTRONIC_POP), ("rock-country-jazz", ROCK_COUNTRY_JAZZ)]:
        chosen = []
        for t, a in cands:
            i, r = probe(t, a)
            if (t, a) not in REQUIRED:
                rows.append(r)
            if i is not None and r["usable"] and len(chosen) < 3:
                chosen.append(i)
        sets[name] = chosen
    for t, a in EXTRA:
        rows.append(probe(t, a)[1])
    examples = []
    labels = {"electronic-pop": ("Electronic & pop", "Demo tracks chosen from the catalog (not anyone's personal favorites)."),
              "rock-country-jazz": ("Rock, country & jazz", "A contrasting set of demo tracks from different genres.")}
    for name, seeds in sets.items():
        if len(seeds) < 3:
            log(f"WARNING: demo set {name} has only {len(seeds)} usable seeds")
            continue
        picks = recommend(seeds, [nbrs(x) for x in seeds], cat, n=10)
        lab, note = labels[name]
        examples.append({"id": name, "label": lab, "note": note + " " + " · ".join(describe(x).split(" (")[0] for x in seeds), "seeds": [int(x) for x in seeds],
                         "verified": {"n_results": len(picks), "first3": [describe(p) for p in picks[:3]], "all": [describe(p) for p in picks],
                                      "artists": len({int(cat.artist[p]) for p in picks}), "song_groups": [int(cat.sg[p]) for p in picks]}})
    if len(examples) == 2:
        a_, b_ = (set(e["verified"]["song_groups"]) for e in examples)
        for e in examples:
            e["verified"]["overlap_with_other_set"] = len(a_ & b_)
    # Cached snapshot of the rehearsal set (first example), for the deck's offline backup slide. The live app
    # always recomputes; this only records what the same ranking returned at build time.
    meth_name = {1: "measured sound", 2: "co-listening", 3: "sound + co-listening", 4: "genre tags (weakest)"}

    def snapshot(seeds, variety):
        pi, pr, pb = build_pool(seeds, [nbrs(x) for x in seeds], cat)
        pos = {int(p): k for k, p in enumerate(pi)}
        picks = rerank(pi, pr, pb, len(seeds), cat, 10, variety)
        out = []
        for p in picks:
            k = pos[p]
            sd = seeds[int(pb[k])]
            out.append({"title": s["name"][p], "artist": s["credit"][p], "year": s["group_first_year"][p], "version": s["version"][p] or "",
                        "matched": f"{s['name'][sd]} — {s['credit'][sd]}", "closeness": round(float(pr[k]), 3),
                        "evidence": meth_name.get(int(method[sd]), "")})
        return out

    snap = None
    if examples:
        e0 = examples[0]
        sd = e0["seeds"]
        closest, varied = snapshot(sd, 0.0), snapshot(sd, 0.6)
        snap = {"set": e0["label"], "seeds": [{"title": s["name"][x], "artist": s["credit"][x], "year": s["group_first_year"][x],
                                               "tier": tier_label(int(s["tier"][x]))} for x in sd],
                "closest": closest, "variety": 0.6, "varied": varied,
                "entered": len({r["title"] + r["artist"] for r in varied} - {r["title"] + r["artist"] for r in closest}),
                "artistsClosest": len({r["artist"] for r in closest}), "artistsVaried": len({r["artist"] for r in varied})}
    write_json(RESULTS / "demo_snapshot.json", snap or {})
    write_json(RESULTS / "probes.json", {"rows": [{k: v for k, v in r.items() if k not in ("idx",)} for r in rows]})
    (PROCESSED / "examples.json").write_text(json.dumps([{k: v for k, v in e.items() if k != "verified"} for e in examples], ensure_ascii=False))
    write_json(RESULTS / "examples_verified.json", examples)
    for r in rows:
        log(f"{r['query']:45} found={r['found'][:60]!r} usable={r['usable']} tier={r['tier']} dups={r['duplicates']}")
    for e in examples:
        log(f"example {e['id']}: seeds {e['seeds']} -> {e['verified']['n_results']} results")


if __name__ == "__main__":
    main()
