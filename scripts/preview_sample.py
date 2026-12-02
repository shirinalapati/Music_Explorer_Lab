"""Draw a fixed, stratified sample of served songs for the preview-availability check.

Writes results/preview_sample.json; web/scripts/preview-coverage.mjs looks each song up with the app's own
matching code (src/lib/preview.ts) and writes results/preview_coverage.json. Only titles and artist credits are
sent to Apple's iTunes Search API; nothing it returns is used by any model.

    .venv/bin/python scripts/preview_sample.py && node web/scripts/preview-coverage.mjs
"""
import json
from pathlib import Path

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
SEED = 133


def main() -> None:
    df = pl.scan_parquet(ROOT / "data/processed/served.parquet").select(
        "idx", "name", "credit", "version", "group_first_year", "listeners_all", "has_audio", "tier"
    ).collect()
    manifest = json.loads((ROOT / "data/served/data/v1/manifest.json").read_text())
    example_ids = sorted({i for e in manifest["examples"] for i in e["seeds"]})
    strata = {
        "demo examples": df.filter(pl.col("idx").is_in(example_ids)),
        "popular (20+ listeners)": df.filter(pl.col("listeners_all") >= 20).sample(40, seed=SEED),
        "recent (2023+, can seed)": df.filter((pl.col("group_first_year") >= 2023) & (pl.col("tier") > 0)).sample(30, seed=SEED),
        "older with measured audio": df.filter(pl.col("has_audio") & (pl.col("group_first_year") <= 2021)).sample(30, seed=SEED),
    }
    rows = []
    for name, part in strata.items():
        for r in part.iter_rows(named=True):
            rows.append({
                "stratum": name, "idx": r["idx"], "title": r["name"], "artist": r["credit"],
                "version": r["version"] or None, "year": r["group_first_year"], "listeners": r["listeners_all"],
                "hasAudio": r["has_audio"],
            })
    out = ROOT / "results/preview_sample.json"
    out.write_text(json.dumps({"seed": SEED, "songs": rows}, indent=1, ensure_ascii=False) + "\n")
    print(f"wrote {out} ({len(rows)} songs)")


if __name__ == "__main__":
    main()
