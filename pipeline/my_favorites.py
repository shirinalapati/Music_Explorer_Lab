#!/usr/bin/env python3
"""Resolve your own favorite songs against the served catalog and print a ready-to-open app link.

Write them in favorites.local.txt at the repository root (git-ignored, never published), one per line:

    Song title | Artist
    # lines starting with # are ignored, e.g.
    Midnight City | M83
    Jolene | Dolly Parton

Run:  .venv/bin/python pipeline/my_favorites.py [path]
A song counts as found only when both the title (version text such as "(Remastered)" ignored) and the
artist match. A different song with the same title is never substituted; same-titled songs by other
artists are listed as "not used" so you can decide.
"""
import sys
from pathlib import Path

import numpy as np
import polars as pl

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_catalog import base_title  # noqa: E402
from common import PROCESSED, PUBLIC_URL, ROOT  # noqa: E402
from probes import title_artist_index  # noqa: E402

LOCAL_URL = "http://localhost:4173/"
METHOD = {0: "cannot seed (lookup only)", 1: "audio", 2: "co-listening", 3: "hybrid", 4: "tags"}


def parse(path: Path):
    out = []
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "|" not in line:
            print(f"line {n}: expected 'Song title | Artist', got {line!r}")
            continue
        title, artist = (x.strip() for x in line.split("|", 1))
        out.append((title, artist))
    return out


def main():
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "favorites.local.txt"
    if not path.exists():
        sys.exit(f"{path} not found. Create it with one 'Song title | Artist' per line.")
    wanted = parse(path)
    s = pl.read_parquet(PROCESSED / "served.parquet", columns=["idx", "name", "credit", "first_artist_name", "version",
                                                                "group_first_year", "listeners_all"])
    nb = np.load(PROCESSED / "nbr_final.npz")
    method = np.zeros(s.height, dtype=np.int64)
    method[nb["src"]] = nb["method"]
    by_key = title_artist_index(s)
    by_title: dict = {}
    for (t, _a), rows in by_key.items():
        by_title.setdefault(t, set()).update(rows)
    seeds = []
    from common import norm_text  # noqa: E402
    for title, artist in wanted:
        hits = sorted(set(by_key.get((base_title(title), norm_text(artist, True)), [])))
        if not hits:
            others = sorted(by_title.get(base_title(title), set()), key=lambda i: -s["listeners_all"][i])[:3]
            print(f"NOT FOUND  {title} — {artist}")
            for i in others:
                print(f"           (not used: different artist) {s['name'][i]} — {s['credit'][i]}")
            continue
        hits.sort(key=lambda i: (s["version"][i] != "", method[i] == 0, -s["listeners_all"][i]))
        i = hits[0]
        y = s["group_first_year"][i]
        label = f"{s['name'][i]} — {s['credit'][i]}{f' ({y})' if y else ''}{f' [{s['version'][i]}]' if s['version'][i] else ''}"
        print(f"FOUND      {label}  · basis: {METHOD[int(method[i])]}")
        if method[i] > 0 and len(seeds) < 5:
            seeds.append(int(s["idx"][i]))
    if not seeds:
        sys.exit("No usable favorites found; try other songs or check spelling.")
    q = f"#/discover?s={','.join(map(str, seeds))}&go=1"
    print(f"\nOpen locally:   {LOCAL_URL}{q}")
    print(f"Open deployed:  {PUBLIC_URL}{q}")
    print("(Row numbers are tied to this data build; regenerate the link after a rebuild.)")


if __name__ == "__main__":
    main()
