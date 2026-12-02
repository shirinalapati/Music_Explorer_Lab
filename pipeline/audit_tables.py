#!/usr/bin/env python3
"""Table-level audit for the data-audit report: rows, columns, types, missing values, key duplicates and
real examples of the cleaning rules, for each input extract and the final analytical tables.
Everything is computed with lazy scans so it runs in little memory.
Output: results/audit/tables_audit.json
"""
import glob
import sys
import time
from pathlib import Path

import polars as pl

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import INTERIM, PROCESSED, RESULTS, log, write_json  # noqa: E402

TABLES = [
    # (name, path or glob, key columns, what one row is)
    ("AcousticBrainz features (per recording)", INTERIM / "ab_features.parquet", ["mbid_hi", "mbid_lo"],
     "one AcousticBrainz-measured recording MBID; repeat submissions combined"),
    ("MusicBrainz recording universe", INTERIM / "universe.parquet", ["id"],
     "one MusicBrainz recording that has measured audio or appears in the ListenBrainz window"),
    ("MusicBrainz release context", INTERIM / "mb_recording_release_info.parquet", ["recording"],
     "release facts for one universe recording (earliest year, appearances, representative release)"),
    ("ListenBrainz daily extracts", str(INTERIM / "lb" / "day_*.parquet"), ["user_id", "h", "mbid_hi", "mbid_lo"],
     "one (pseudonymous user, track key) pair per dump day, with a play count"),
    ("Catalog (all version groups)", PROCESSED / "catalog_full.parquet", ["vgroup"],
     "one version group: a distinct recording of a song by an artist with one version label"),
    ("Served catalog", PROCESSED / "served.parquet", ["idx"],
     "one version group published to the web app"),
    ("Interactions (user x version, by period)", PROCESSED / "interactions.parquet", ["user", "vgroup", "period"],
     "plays of one version group by one pseudonymous user in the train (0) or test (1) period"),
]


def table_stats(name, path, key, unit):
    files = sorted(glob.glob(path)) if isinstance(path, str) else [path]
    multi = len(files) > 1
    lf = pl.scan_parquet(files, include_file_paths="_file") if multi else pl.scan_parquet(files)
    schema = {c: t for c, t in lf.collect_schema().items() if c != "_file"}
    nulls = lf.select([pl.col(c).null_count() for c in schema]).collect(engine="streaming").row(0, named=True)
    rows = lf.select(pl.len()).collect(engine="streaming").item()
    kcols = key + (["_file"] if multi else [])  # one file per dump day: the day is part of the key
    distinct_keys = lf.select(pl.struct(kcols).n_unique()).collect(engine="streaming").item()
    cols = []
    for c, t in schema.items():
        cols.append({"name": c, "type": str(t), "nulls": int(nulls[c]), "null_pct": round(100 * nulls[c] / rows, 2) if rows else 0.0})
    return {"name": name, "files": [str(Path(f).relative_to(Path(__file__).resolve().parents[1])) for f in files][:3] + (["..."] if len(files) > 3 else []),
            "n_files": len(files), "unit": unit, "rows": rows, "columns": len(schema), "key": key + (["dump day (file)"] if multi else []),
            "duplicate_key_rows": rows - distinct_keys, "schema": cols}


def examples():
    s = pl.scan_parquet(PROCESSED / "served.parquet")
    out = {}
    c = pl.scan_parquet(PROCESSED / "catalog_full.parquet") if (PROCESSED / "catalog_full.parquet").exists() else None
    # 0. placeholders that the served catalog excludes (special-purpose artists / titles gather unrelated recordings)
    out["placeholders_excluded"] = [] if c is None else (c.filter(pl.col("first_artist_name").is_in(["[unknown]", "[no artist]", "[traditional]", "[dialogue]", "[theatre]"])
                                             | pl.col("name").str.to_lowercase().is_in(["[untitled]", "[unknown]", "[silence]"]))
                                    .sort("n_member_recordings", descending=True).head(5)
                                    .select(["name", "credit", "version", "n_member_recordings"]).collect().to_dicts())
    # 1. the most re-released single take, collapsed into one entry
    out["most_collapsed"] = (s.sort("n_member_recordings", descending=True).head(5)
                             .select(["name", "credit", "group_first_year", "version", "n_member_recordings"]).collect().to_dicts())
    # 2. one song, several served versions (studio + live/remix ... stay separate)
    top_sg = (s.group_by("song_group").agg([pl.len().alias("versions"), pl.col("listeners_all").sum().alias("listeners")])
              .filter(pl.col("versions") >= 3).sort("listeners", descending=True).head(1).collect())
    if top_sg.height:
        sg = int(top_sg["song_group"][0])
        out["versions_of_one_song"] = (s.filter(pl.col("song_group") == sg).sort(["version", "group_first_year"])
                                       .select(["name", "credit", "version", "group_first_year", "n_member_recordings", "listeners_all"]).collect().to_dicts())
    # 3. tempo readings that disagree across submissions (often half/double time)
    out["tempo_disagree"] = (s.filter(pl.col("tempo_disagree") & (pl.col("listeners_all") >= 5)).sort("listeners_all", descending=True).head(5)
                             .select(["name", "credit", (pl.col("bpm") / 100).alias("bpm_median"), "n_sub"]).collect().to_dicts())
    # 4. searchable but cannot seed (no audio, < 5 listeners, no usable tags)
    out["lookup_only"] = (s.filter(pl.col("tier") == 0).sort(["listeners_all", "group_appearances"], descending=True).head(5)
                          .select(["name", "credit", "group_first_year", "listeners_all"]).collect().to_dicts())
    # 5. newer songs (no AcousticBrainz audio possible) that seed through co-listening
    out["recent_colistening"] = (s.filter((pl.col("group_first_year") >= 2023) & ((pl.col("tier") & 2) > 0)).sort("listeners_all", descending=True).head(5)
                                 .select(["name", "credit", "group_first_year", "listeners_all", "has_audio"]).collect().to_dicts())
    # 6. missing values stay unknown: share of served entries with audio but an unknown value per feature
    feats = ["bpm", "key_code", "danceability", "onset_rate", "average_loudness", "dynamic_complexity", "mfcc_zero_mean", "tuning_frequency"]
    a = s.filter(pl.col("has_audio"))
    n = a.select(pl.len()).collect().item()
    nn = a.select([pl.col(c).null_count() for c in feats]).collect().row(0, named=True)
    out["unknown_feature_values_among_audio"] = {c: {"unknown": int(nn[c]), "pct": round(100 * nn[c] / n, 3)} for c in feats}
    # 6b. values stored at the 16-bit ceiling (65535): the true value is only known to be at least that large
    if (INTERIM / "ab_features.parquet").exists():
        abf = pl.scan_parquet(INTERIM / "ab_features.parquet")
        u16 = [c for c, t in abf.collect_schema().items() if str(t) == "UInt16" and c not in ("n_sub", "key_votes", "key_n")]
        sat = abf.select([(pl.col(c) == 65535).sum().alias(c) for c in u16]).collect().row(0, named=True)
        out["saturated_at_storage_limit"] = {c: int(v) for c, v in sat.items() if v}
    else:  # extract deleted to save disk: keep the last measured counts
        import json
        prev = RESULTS / "audit" / "tables_audit.json"
        out["saturated_at_storage_limit"] = json.loads(prev.read_text())["examples"].get("saturated_at_storage_limit", {}) if prev.exists() else {}
    sv = s.select([(pl.col(c) == 65535).sum().alias(c) for c in ("danceability", "dynamic_complexity", "onset_rate", "bpm")]).collect().row(0, named=True)
    out["saturated_in_served"] = {c: int(v) for c, v in sv.items()}
    # 6c. release years after the data snapshot (MusicBrainz lists announced releases with future dates)
    out["future_year_entries"] = s.filter(pl.col("group_first_year") > 2026).select(pl.len()).collect().item()
    # 7. version labels in the served catalog
    out["served_version_labels"] = {(r["version"] or "default"): r["len"] for r in
                                    s.group_by("version").len().sort("len", descending=True).collect().to_dicts()}
    return out


def descriptive():
    """n, center, spread and range for the usable numeric fields (real units), plus per-listener activity."""
    import json
    fm = json.loads((PROCESSED / "feature_meta.json").read_text())
    s = pl.scan_parquet(PROCESSED / "served.parquet")
    a = s.filter(pl.col("has_audio"))
    out = {"features": []}
    for f in fm["features"]:
        if f["key"] == "key":
            continue
        x = (pl.col(f["key"]).cast(pl.Float64) / f["scale"])
        r = a.select([x.count().alias("n"), x.mean().alias("mean"), x.std().alias("sd"), x.min().alias("min"), x.quantile(0.25).alias("q1"),
                      x.median().alias("median"), x.quantile(0.75).alias("q3"), x.max().alias("max")]).collect().row(0, named=True)
        out["features"].append({"key": f["key"], "label": f["label"], "unit": f["unit"], "decimals": f["decimals"], **{k: (float(v) if v is not None else None) for k, v in r.items()}})
    km = a.filter(pl.col("key_code").is_not_null()).select([pl.len().alias("n"), ((pl.col("key_code") % 2) == 1).sum().alias("minor")]).collect().row(0, named=True)
    out["key_mode"] = {"n": km["n"], "minor": km["minor"], "major": km["n"] - km["minor"]}
    y = s.select(pl.col("group_first_year").cast(pl.Float64)).collect()["group_first_year"].drop_nulls()
    out["year"] = {"n": y.len(), "min": float(y.min()), "q1": float(y.quantile(0.25)), "median": float(y.median()), "q3": float(y.quantile(0.75)), "max": float(y.max())}
    li = s.select(pl.col("listeners_all").cast(pl.Float64)).collect()["listeners_all"]
    out["listeners"] = {"n": li.len(), "with_any": int((li > 0).sum()), "median": float(li.median()), "q3": float(li.quantile(0.75)),
                        "p99": float(li.quantile(0.99)), "max": float(li.max())}
    u = (pl.scan_parquet(PROCESSED / "interactions.parquet").group_by("user")
         .agg([pl.col("n").sum().alias("listens"), pl.col("vgroup").n_unique().alias("versions")]).collect())
    out["users"] = {"n": u.height, **{f"{c}_{k}": float(v) for c in ("listens", "versions")
                                      for k, v in (("median", u[c].median()), ("q1", u[c].quantile(0.25)), ("q3", u[c].quantile(0.75)), ("max", u[c].max()))}}
    return out


def main():
    t0 = time.time()
    import json
    prev_path = RESULTS / "audit" / "tables_audit.json"
    prev = {t["name"]: t for t in json.loads(prev_path.read_text())["tables"]} if prev_path.exists() else {}
    tabs = []
    for name, path, key, unit in TABLES:
        present = glob.glob(path) if isinstance(path, str) else Path(path).exists()
        if not present and name in prev:  # intermediate deleted to save disk: keep the last measured stats
            tabs.append({**prev[name], "note": "measured in an earlier run; the intermediate file was later deleted to save disk"})
            continue
        tabs.append(table_stats(name, path, key, unit))
        log(f"{name}: {tabs[-1]['rows']:,} rows, {tabs[-1]['columns']} columns, {tabs[-1]['duplicate_key_rows']:,} duplicate keys ({time.time()-t0:.0f}s)")
    write_json(RESULTS / "audit" / "tables_audit.json", {"tables": tabs, "examples": examples(), "descriptive": descriptive(), "seconds": round(time.time() - t0)})
    log(f"wrote results/audit/tables_audit.json ({time.time()-t0:.0f}s)")


if __name__ == "__main__":
    main()
