#!/usr/bin/env python3
"""Cleaned dataset for download: data/releases/music_explorer_catalog_v1.csv.gz (+ SHA-256),
the column dictionary (docs/data-dictionary.md, generated from COLUMNS below so the two never drift),
and the source manifest (docs/data-sources.md + data/releases/SOURCES.json).

Licensing: the CSV mixes CC0 fields (MusicBrainz core, AcousticBrainz, ListenBrainz aggregates) with
MusicBrainz genre tags (CC BY-NC-SA 3.0); the file as a whole is therefore distributed under
CC BY-NC-SA 3.0. Listener counts below the privacy floor are blank; no user-level data is included.
"""
import gzip
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import polars as pl

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import DATA, PROCESSED, RESULTS, ROOT, log, u64_pairs_to_uuid_strings, write_json  # noqa: E402

KEYS = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]
# name, type, unit, source, meaning
COLUMNS = [
    ("idx", "int", "", "derived", "Row number in the served catalog (the id the web app uses)."),
    ("recording_mbid", "uuid", "", "MusicBrainz", "Representative MusicBrainz recording ID for this version (current, after merges)."),
    ("title", "text", "", "MusicBrainz", "Recording title as credited (original spelling, accents and punctuation kept)."),
    ("artist_credit", "text", "", "MusicBrainz", "Full artist credit as displayed, including featured artists."),
    ("first_artist_mbid", "uuid", "", "MusicBrainz", "MusicBrainz ID of the first credited artist (used for 'different artists only')."),
    ("first_artist_name", "text", "", "MusicBrainz", "Name of the first credited artist."),
    ("version", "text", "", "derived", "Version label: blank (studio/unmarked), live, remix, acoustic, demo, instrumental, extended or edit."),
    ("first_release_year", "int", "year", "MusicBrainz", "Earliest known release year of any recording in this version group; blank = unknown."),
    ("release_name", "text", "", "MusicBrainz", "Representative release (official studio album preferred)."),
    ("n_member_recordings", "int", "", "derived", "MusicBrainz recordings collapsed into this entry (redundant editions of one version)."),
    ("evidence", "text", "", "derived", "Evidence tiers present: audio, listeners, tags (separated by '+'); 'lookup only' if none."),
    ("seed_method", "text", "", "derived", "How neighbors are found when this song is a favorite: hybrid, co-listening, audio, tags, or none."),
    ("listeners_window", "int", "listeners", "ListenBrainz", "Distinct ListenBrainz listeners in the window (provenance-filtered); blank if fewer than 5."),
    ("genres", "text", "", "MusicBrainz tags", "Up to 6 genre tags, strongest first, separated by ';' (CC BY-NC-SA 3.0)."),
    ("bpm", "float", "BPM", "AcousticBrainz", "Estimated tempo (median over submissions). Blank = no measured audio."),
    ("key", "text", "", "AcousticBrainz", "Estimated key (most common over submissions)."),
    ("mode", "text", "", "AcousticBrainz", "major or minor."),
    ("key_agreement", "float", "share", "AcousticBrainz", "Share of submissions agreeing with the chosen key and mode."),
    ("danceability", "float", "score", "AcousticBrainz", "Essentia rhythmic-regularity score (about 0 to 3)."),
    ("onset_rate", "float", "per second", "AcousticBrainz", "Detected onsets per second."),
    ("loudness_consistency", "float", "0-1", "AcousticBrainz", "Essentia average_loudness: 0 = wide dynamic range, 1 = little dynamic range."),
    ("dynamic_complexity", "float", "dB", "AcousticBrainz", "Average deviation from the overall loudness level."),
    ("mfcc0_mean", "float", "relative", "AcousticBrainz", "Mean of the first MFCC coefficient (overall spectral energy)."),
    ("tuning_frequency", "float", "Hz", "AcousticBrainz", "Estimated concert-pitch reference."),
    ("ab_submissions", "int", "", "AcousticBrainz", "Number of AcousticBrainz submissions combined for this recording."),
    ("tempo_disagree", "bool", "", "derived", "True if submissions disagreed on tempo by more than 4% (median kept)."),
    ("direct_listening_url", "url", "", "MusicBrainz", "Streaming or free-download page linked from the MusicBrainz recording, if any."),
]


def main():
    s = pl.read_parquet(PROCESSED / "served.parquet")
    nb = np.load(PROCESSED / "nbr_final.npz")
    method = np.zeros(s.height, dtype=np.int64)
    method[nb["src"]] = nb["method"]
    mnames = {0: "none", 1: "audio", 2: "co-listening", 3: "hybrid", 4: "tags"}
    tiers = s["tier"].to_numpy()
    ev = ["+".join(n for b, n in [(1, "audio"), (2, "listeners"), (4, "tags")] if t & b) or "lookup only" for t in tiers]
    kc = s["key_code"].to_list()
    kv, kn = s["key_votes"].to_list(), s["key_n"].to_list()
    has_audio = s["has_audio"].to_list()

    def f(col, scale, dec):
        return [None if (v is None or not a) else round(v / scale, dec) for v, a in zip(s[col].to_list(), has_audio)]

    out = pl.DataFrame({
        "idx": s["idx"],
        "recording_mbid": u64_pairs_to_uuid_strings(s["gid_hi"].to_numpy(), s["gid_lo"].to_numpy()),
        "title": s["name"], "artist_credit": s["credit"],
        "first_artist_mbid": s["first_artist_mbid"].cast(pl.Utf8) if "first_artist_mbid" in s.columns else None,
        "first_artist_name": s["first_artist_name"],
        "version": s["version"],
        "first_release_year": s["group_first_year"],
        "release_name": s["rep_release_name"],
        "n_member_recordings": s["n_member_recordings"],
        "evidence": ev,
        "seed_method": [mnames[int(m)] for m in method],
        "listeners_window": [int(x) if x >= 5 else None for x in s["listeners_all"].to_list()],
        "genres": [";".join(g or []) for g in s["genres"].to_list()],
        "bpm": f("bpm", 100, 2),
        "key": [KEYS[k // 2] if (k is not None and a) else None for k, a in zip(kc, has_audio)],
        "mode": [("minor" if k % 2 else "major") if (k is not None and a) else None for k, a in zip(kc, has_audio)],
        "key_agreement": [round(v / n, 3) if (a and n) else None for v, n, a in zip(kv, kn, has_audio)],
        "danceability": f("danceability", 10000, 4),
        "onset_rate": f("onset_rate", 1000, 3),
        "loudness_consistency": f("average_loudness", 10000, 4),
        "dynamic_complexity": f("dynamic_complexity", 1000, 3),
        "mfcc0_mean": f("mfcc_zero_mean", 10, 1),
        "tuning_frequency": f("tuning_frequency", 100, 2),
        "ab_submissions": [int(x) if a else None for x, a in zip(s["n_sub"].to_list(), has_audio)],
        "tempo_disagree": [bool(x) if a else None for x, a in zip(s["tempo_disagree"].to_list(), has_audio)],
        "direct_listening_url": s["direct_url"],
    })
    assert [c[0] for c in COLUMNS] == out.columns, "COLUMNS spec out of sync with the CSV"
    rel = DATA / "releases"
    rel.mkdir(parents=True, exist_ok=True)
    path = rel / "music_explorer_catalog_v1.csv.gz"
    with gzip.open(path, "wb", compresslevel=9) as fh:
        out.write_csv(fh)
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    (rel / "music_explorer_catalog_v1.csv.gz.sha256").write_text(f"{sha}  {path.name}\n")
    miss = {c: int(out[c].null_count()) for c in out.columns}

    # ---------------- data dictionary (generated)
    lines = ["# Data dictionary: `music_explorer_catalog_v1.csv.gz`", "",
             f"One row per **distinct recording version** in the served catalog ({out.height:,} rows). "
             "Blank cells mean **unknown**, never zero. Generated by `pipeline/export_csv.py`.", "",
             "License: CC BY-NC-SA 3.0 for the file as a whole, because it includes MusicBrainz genre tags; "
             "all other fields come from CC0 sources (MusicBrainz core, AcousticBrainz, ListenBrainz aggregates).", "",
             "| Column | Type | Unit | Source | Meaning | Blank cells |", "|---|---|---|---|---|---|"]
    for name, typ, unit, src, meaning in COLUMNS:
        lines.append(f"| `{name}` | {typ} | {unit or '—'} | {src} | {meaning} | {miss[name]:,} |")
    lines += ["", f"SHA-256 of the compressed file: `{sha}`", ""]
    (ROOT / "docs" / "data-dictionary.md").write_text("\n".join(lines))

    # ---------------- source manifest
    ck = DATA / "raw" / "checksums"
    srcs = []
    for p in sorted(ck.glob("*.json")):
        j = json.loads(p.read_text())
        srcs.append({"file": j["url"].split("/")[-1], "url": j["url"], "bytes": j["bytes"], "sha256_computed": j.get("sha256"),
                     "complete": j.get("complete"), "fetched_utc": j.get("finished_utc")})
    published = {}
    for name in ("ab_features_sha256sums.txt", "mb_fullexport_SHA256SUMS.txt"):
        q = ck / name
        if q.exists():
            for line in q.read_text().splitlines():
                parts = line.replace("*", " ").split()
                if len(parts) >= 2:
                    published[parts[-1]] = parts[0]
    for x in srcs:
        pub = published.get(x["file"])
        x["sha256_published"] = pub
        x["verified"] = (pub == x["sha256_computed"]) if pub else None
    lic = {"acousticbrainz": "CC0 1.0", "fullexport/": "CC0 1.0 (core tables)", "mbdump-derived": "CC BY-NC-SA 3.0 (tags)", "listenbrainz": "CC0 1.0"}
    for x in srcs:
        x["license"] = next((v for k, v in lic.items() if k in x["url"]), "see source")
    write_json(rel / "SOURCES.json", {"built_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "sources": srcs,
                                      "catalog_csv": {"file": path.name, "sha256": sha, "rows": out.height, "license": "CC BY-NC-SA 3.0"}})
    md = ["# Data sources and source manifest", "",
          "Every input was streamed from the publisher (never stored whole) and its SHA-256 computed on the fly. "
          "Where the publisher provides checksums, they were compared. Rebuild with `bash pipeline/run_all.sh`.", "",
          "| File | License | Bytes | SHA-256 (computed) | Published checksum matches? | Fetched (UTC) |", "|---|---|---|---|---|---|"]
    for x in srcs:
        v = "yes" if x["verified"] else ("no checksum published" if x["verified"] is None else "**NO**")
        md.append(f"| [{x['file']}]({x['url']}) | {x['license']} | {x['bytes']:,} | `{(x['sha256_computed'] or '')[:16]}…` | {v} | {x['fetched_utc']} |")
    md += ["", "## Licenses and attribution", "",
           "- **MusicBrainz** core data: CC0 1.0. Supplementary data (tags, ratings): CC BY-NC-SA 3.0. © MetaBrainz Foundation and contributors.",
           "- **AcousticBrainz** data dumps: CC0 1.0. The project stopped accepting submissions in 2022; the final dump (2022-06-23) is used.",
           "- **ListenBrainz** listen dumps: CC0 1.0. Only aggregate counts at or above 5 listeners are published; no usernames or histories.",
           "- **Spotify**: not a data source (see [spotify.md](spotify.md)).", "",
           "## What is published and where", "",
           "| Layer | Location | In Git? |", "|---|---|---|",
           "| Raw dumps | streamed from the URLs above, never stored | no |",
           "| Interim tables | `data/interim/` (Parquet) | no (git-ignored) |",
           "| Cleaned catalog and interactions | `data/processed/` (Parquet) | no (git-ignored; interactions are never published) |",
           "| Served site data | `data/served/data/v1/` → GitHub Pages | deployed to the `gh-pages` branch |",
           f"| Cleaned CSV | GitHub Release asset `{path.name}` (SHA-256 `{sha[:16]}…`) | no (Release asset) |", ""]
    (ROOT / "docs" / "data-sources.md").write_text("\n".join(md))
    log(f"wrote {path} ({path.stat().st_size/1e6:.1f} MB, {out.height:,} rows), sha256 {sha}")


if __name__ == "__main__":
    main()
