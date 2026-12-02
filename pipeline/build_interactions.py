#!/usr/bin/env python3
"""Map provenance-filtered ListenBrainz listens onto catalog version groups and aggregate them.

Per (user, version group, period) we keep listen counts only. Users are re-numbered 0..n-1 in a
random order (seeded) so the internal ListenBrainz ids never leave this step. Nothing here is
published: the outputs are git-ignored and only aggregate counts (>= privacy floor) reach the site.

Periods (time split for evaluation, fixed in docs/analysis-plan.md before any model was scored):
  train = listened_at <  SPLIT_TS (2026-11-28 00:00 UTC)
  test  = listened_at >= SPLIT_TS
Outputs: data/processed/interactions.parquet  (user, vgroup, period, n)
         data/processed/item_listeners.parquet (vgroup, listeners_all, listeners_train, listens_all)
         results/audit/lb_match_audit.json
"""
import glob
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import polars as pl

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import INTERIM, PROCESSED, RESULTS, log, write_json  # noqa: E402

SPLIT_TS = int(datetime(2026, 11, 28, tzinfo=timezone.utc).timestamp())


def main():
    hmap = pl.read_parquet(PROCESSED / "lb_hmap.parquet").select(["h", pl.col("vgroup").alias("vg_key"), pl.col("key").alias("key_type")])
    mmap = pl.read_parquet(PROCESSED / "lb_mbidmap.parquet").rename({"vgroup": "vg_mbid"})
    files = sorted(glob.glob(str(INTERIM / "lb" / "day_*.parquet")))
    parts = []
    stats = {"listens": 0, "via_client_mbid": 0, "via_key_artist_credit": 0, "via_key_first_artist": 0, "unmatched": 0,
             "client_mbid_present": 0, "client_mbid_not_in_catalog_fell_back_to_key": 0}
    window = {"min_ts": None, "max_ts": None, "dumps": []}
    for f in files:
        meta = json.loads(Path(f.replace(".parquet", ".json")).read_text())
        window["dumps"].append(meta.get("dump_id", Path(f).stem))
        d = pl.read_parquet(f)
        d = d.join(mmap, on=["mbid_hi", "mbid_lo"], how="left").join(hmap, on="h", how="left")
        has_mbid = d["mbid_hi"] != 0
        d = d.with_columns(
            pl.when(pl.col("vg_mbid").is_not_null()).then(pl.col("vg_mbid")).otherwise(pl.col("vg_key")).alias("vgroup"),
            pl.when(pl.col("vg_mbid").is_not_null()).then(pl.lit("mbid"))
            .when(pl.col("vg_key").is_not_null()).then(pl.col("key_type")).otherwise(pl.lit("none")).alias("how"))
        w = d["n"].cast(pl.Int64)
        stats["listens"] += int(w.sum())
        stats["client_mbid_present"] += int(w.filter(has_mbid).sum())
        stats["client_mbid_not_in_catalog_fell_back_to_key"] += int(w.filter(has_mbid & d["vg_mbid"].is_null() & d["vg_key"].is_not_null()).sum())
        for how, col in [("mbid", "via_client_mbid"), ("artist_credit", "via_key_artist_credit"), ("first_artist", "via_key_first_artist"), ("none", "unmatched")]:
            stats[col] += int(w.filter(d["how"] == how).sum())
        mn, mx = int(d["first_ts"].min()), int(d["last_ts"].max())
        window["min_ts"] = mn if window["min_ts"] is None else min(window["min_ts"], mn)
        window["max_ts"] = mx if window["max_ts"] is None else max(window["max_ts"], mx)
        d = d.filter(pl.col("vgroup").is_not_null()).with_columns(
            pl.when(pl.col("first_ts") >= SPLIT_TS).then(pl.lit(1, pl.Int8)).otherwise(pl.lit(0, pl.Int8)).alias("period"))
        parts.append(d.group_by(["user_id", "vgroup", "period"]).agg(pl.col("n").cast(pl.Int32).sum()))
        log(f"{Path(f).name}: {d.height:,} matched rows")
    inter = pl.concat(parts).group_by(["user_id", "vgroup", "period"]).agg(pl.col("n").sum())
    # pseudonymous dense user ids in random order
    users = inter.select("user_id").unique().sort("user_id")
    rng = np.random.default_rng(133)
    perm = rng.permutation(users.height).astype(np.int32)
    users = users.with_columns(pl.Series("user", perm))
    inter = inter.join(users, on="user_id").drop("user_id").select(["user", "vgroup", "period", "n"])
    inter.write_parquet(PROCESSED / "interactions.parquet")
    items = inter.group_by("vgroup").agg([
        pl.col("user").n_unique().alias("listeners_all"),
        pl.col("user").filter(pl.col("period") == 0).n_unique().alias("listeners_train"),
        pl.col("n").sum().alias("listens_all"),
    ])
    items.write_parquet(PROCESSED / "item_listeners.parquet")
    m = stats["listens"]
    audit = {
        "split_utc": datetime.fromtimestamp(SPLIT_TS, timezone.utc).isoformat(),
        "window_first_listen_utc": datetime.fromtimestamp(window["min_ts"], timezone.utc).isoformat(),
        "window_last_listen_utc": datetime.fromtimestamp(window["max_ts"], timezone.utc).isoformat(),
        "dumps": window["dumps"],
        "kept_listens": m,
        "match": {k: v for k, v in stats.items() if k != "listens"},
        "match_rate": round((m - stats["unmatched"]) / m, 4) if m else None,
        "users_with_matched_listens": users.height,
        "version_groups_listened": items.height,
        "version_groups_with_5plus_listeners": items.filter(pl.col("listeners_all") >= 5).height,
        "rows_train": inter.filter(pl.col("period") == 0).height,
        "rows_test": inter.filter(pl.col("period") == 1).height,
    }
    write_json(RESULTS / "audit" / "lb_match_audit.json", audit)
    log(json.dumps(audit, indent=1))


if __name__ == "__main__":
    main()
