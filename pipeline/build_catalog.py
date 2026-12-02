#!/usr/bin/env python3
"""Build the cleaned catalog of distinct recordings from MusicBrainz + AcousticBrainz + ListenBrainz.

Identity rules (docs/cleaning.md):
  * canonical id = current MusicBrainz recording MBID. MBIDs that MusicBrainz has merged are followed
    through recording_gid_redirect; MBIDs that no longer exist are dropped and counted.
  * song group    = same first credited artist + same credit (feat. removed) + same base title (version
    text such as "(Live)", "- 2011 Remaster", "(feat. X)" removed). ISRCs shared by recordings of the same
    first artist with lengths within 2 s merge song groups (corroborated ISRC rule).
  * version group = song group + version tag (live / remix / acoustic / demo / instrumental / extended /
    edit). Re-releases and remasters of one take are redundant editions and collapse into one entry;
    meaningful versions stay separate, labeled entries.
  * one representative recording per version group: measured audio first, then most AcousticBrainz
    submissions, then on an official studio album, then earliest release, then lowest id.
  * ListenBrainz listens map by client-supplied recording MBID, else by an exact normalized
    (artist, title) key that must resolve to exactly one version group (or, within one song group,
    to its single unmarked version). Anything else is rejected as ambiguous; nothing is fuzzy-matched.

Outputs (git-ignored): data/processed/catalog_full.parquet, data/processed/lb_hmap.parquet,
data/processed/lb_mbidmap.parquet; audit: results/audit/catalog_audit.json
"""
import gc
import json
import re
import sys
import time
from pathlib import Path

import numpy as np
import polars as pl
import pyarrow.parquet as pq
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import INTERIM, PROCESSED, RESULTS, key_hash, log, norm_text, write_json  # noqa: E402

VERSION_RULES = [
    ("live", re.compile(r"\blive\b|\bin concert\b|\bunplugged\b|\bconcert\b", re.I)),
    ("remix", re.compile(r"\bremix(ed)?\b|\brmx\b|\brework\b|\bdub\b|\bbootleg\b|\bvip\b", re.I)),
    ("acoustic", re.compile(r"\bacoustic\b", re.I)),
    ("demo", re.compile(r"\bdemo\b", re.I)),
    ("instrumental", re.compile(r"\binstrumental\b|\bkaraoke\b|\bbacking track\b", re.I)),
    ("extended", re.compile(r"\bextended\b|\b12\s?\"|\b12 inch\b|\bclub mix\b", re.I)),
    ("edit", re.compile(r"\bradio edit\b|\bsingle edit\b|\bedit\b|\bshort version\b|\bsingle version\b|\bradio version\b", re.I)),
]
VERSION_WORDS = re.compile(
    r"\b(live|remix(ed)?|rmx|mix|edit|version|remaster(ed)?|acoustic|demo|instrumental|mono|stereo|extended|original|"
    r"radio|single|album|explicit|clean|bonus|reprise|karaoke|take|session|vip|dub|rework|feat\.?|ft\.?|featuring|with|"
    r"unplugged|concert|deluxe|anniversary|\d{4})\b", re.I)
PAREN_SEG = re.compile(r"\s*[\(\[]([^\)\]]*)[\)\]]")
DASH_SEG = re.compile(r"\s+[-–—]\s+(.*)$")
LIVE_FLAG = 2


def base_title(title: str) -> str:
    t = PAREN_SEG.sub(lambda m: "" if VERSION_WORDS.search(m.group(1)) else m.group(0), title or "")
    for _ in range(3):
        m = DASH_SEG.search(t)
        if m and VERSION_WORDS.search(m.group(1)):
            t = t[: m.start()]
        else:
            break
    return norm_text(t, drop_feat=True) or norm_text(title, drop_feat=True)


def version_tag(title: str, comment: str | None, flags_all: int) -> str:
    segs = " ".join(PAREN_SEG.findall(title or ""))
    dm = DASH_SEG.search(title or "")
    if dm:
        segs += " " + dm.group(1)
    text = f"{segs} {comment or ''}"
    for tag, rx in VERSION_RULES:
        if rx.search(text):
            return tag
    if flags_all & LIVE_FLAG:
        return "live"
    return ""


TEST = "--test" in sys.argv  # smoke test: 3 row groups, outputs to the scratch directory given by --out
SCAN_ONLY = "--scan-only" in sys.argv  # step 1 of 2: write data/interim/universe.parquet and stop
FREE_DISK = "--free-disk" in sys.argv  # with --scan-only: delete mb_recording.parquet once scanned


def scan_universe(ac, acn0, H, wanted_gids, redirect_targets, audit, t0):
    """One pass over all MusicBrainz recordings. Keeps a recording if its MBID is an AcousticBrainz or
    ListenBrainz MBID, if it is the target of a merged MBID that one of them uses, or if its exact
    normalized (artist, title) key occurs in the ListenBrainz window."""
    # artist-credit normalized names, kept as Arrow strings (Python object arrays would cost ~1 GB)
    cn_df = ac.select([pl.col("id").alias("artist_credit"),
                       pl.Series("cnorm", [norm_text(x or "", True) for x in ac["name"].to_list()], dtype=pl.Utf8)])
    fn_df = acn0.select(["artist_credit", pl.Series("fnorm", [norm_text(x or "", True) for x in acn0["name"].to_list()], dtype=pl.Utf8)])
    cn_df = cn_df.join(fn_df, on="artist_credit", how="left").with_columns(pl.col("fnorm").fill_null(""))
    del fn_df
    log(f"normalized {ac.height:,} artist credits ({time.time()-t0:.0f}s)")

    # ---------------------------------------------------------------- single pass over all MB recordings
    pf = pq.ParquetFile(INTERIM / "mb_recording.parquet")
    audit["mb_recordings_total"] = pf.metadata.num_rows
    keep_parts = []
    n_keymatch = 0
    tcache: dict = {}
    for g in range(3 if TEST else pf.metadata.num_row_groups):
        t = pl.from_arrow(pf.read_row_group(g, columns=["id", "gid_hi", "gid_lo", "name", "artist_credit", "length_ms", "comment"]))
        t = t.join(cn_df, on="artist_credit", how="left", maintain_order="left").with_columns(
            pl.col("cnorm").fill_null(""), pl.col("fnorm").fill_null(""))
        names = t["name"].to_list()
        tn = []
        for x in names:
            v = tcache.get(x)
            if v is None:
                v = norm_text(x or "", True)
                if len(tcache) < 600_000:
                    tcache[x] = v
            tn.append(v)
        cn = t["cnorm"].to_list()
        fn = t["fnorm"].to_list()
        ka = np.fromiter((key_hash(c, x) if (c and x) else 0 for c, x in zip(cn, tn)), dtype=np.uint64, count=len(tn))
        kb = np.fromiter((key_hash(c, x) if (c and x) else 0 for c, x in zip(fn, tn)), dtype=np.uint64, count=len(tn))
        hit_a = np.isin(ka, H)
        hit_b = np.isin(kb, H)
        t = t.with_columns([pl.Series("ka", np.where(hit_a, ka, 0).astype(np.uint64)),
                            pl.Series("kb", np.where(hit_b, kb, 0).astype(np.uint64)),
                            pl.Series("keyhit", hit_a | hit_b)])
        n_keymatch += int((hit_a | hit_b).sum())
        t = t.join(wanted_gids, left_on=["gid_hi", "gid_lo"], right_on=["mbid_hi", "mbid_lo"], how="left", maintain_order="left")
        is_red = t["id"].is_in(redirect_targets["new_id"].implode())
        keep = t.filter(pl.col("w").fill_null(False) | is_red | pl.col("keyhit")).drop(["w", "keyhit", "fnorm"])
        del cn, fn, tn, names
        keep_parts.append(keep)
        if g % 10 == 0:
            log(f"  scan group {g+1}/{pf.metadata.num_row_groups}: kept {sum(p.height for p in keep_parts):,} ({time.time()-t0:.0f}s)")
    del tcache, cn_df
    U = pl.concat(keep_parts)
    del keep_parts
    audit["mb_recordings_key_matching_lb"] = n_keymatch
    log(f"universe: {U.height:,} recordings ({time.time()-t0:.0f}s)")
    return U


def main():
    global PROCESSED, RESULTS
    t0 = time.time()
    audit: dict = {}
    if TEST:
        out = Path(sys.argv[sys.argv.index("--out") + 1])
        out.mkdir(parents=True, exist_ok=True)
        PROCESSED = out
        RESULTS = out

    # ---------------------------------------------------------------- inputs we need to find in the scan
    lb = pl.scan_parquet(str(INTERIM / "lb" / "day_*.parquet"))
    H = np.sort(lb.select(pl.col("h").unique()).collect()["h"].to_numpy())
    lb_mbids = lb.filter(pl.col("mbid_hi") != 0).select(["mbid_hi", "mbid_lo"]).unique().collect()
    audit["lb_distinct_keys"] = int(H.size)
    audit["lb_distinct_client_mbids"] = lb_mbids.height
    log(f"LB: {H.size:,} distinct (artist,title) keys, {lb_mbids.height:,} distinct client MBIDs")

    ab = pl.read_parquet(INTERIM / "ab_features.parquet", columns=["mbid_hi", "mbid_lo", "n_sub"])  # features joined later
    audit["ab_distinct_mbids"] = ab.height
    redir = pl.read_parquet(INTERIM / "mb_recording_redirect.parquet")
    ab_keys = ab.select(["mbid_hi", "mbid_lo"])
    ab_redir = ab_keys.join(redir, left_on=["mbid_hi", "mbid_lo"], right_on=["gid_hi", "gid_lo"], how="inner")
    cl_redir = lb_mbids.join(redir, left_on=["mbid_hi", "mbid_lo"], right_on=["gid_hi", "gid_lo"], how="inner")
    redirect_targets = pl.concat([ab_redir.select("new_id"), cl_redir.select("new_id")]).unique()
    wanted_gids = pl.concat([ab_keys, lb_mbids]).unique().with_columns(pl.lit(True).alias("w"))
    del redir

    ac = pl.read_parquet(INTERIM / "mb_artist_credit.parquet")
    acn0 = pl.read_parquet(INTERIM / "mb_artist_credit_name.parquet").filter(pl.col("position") == 0)
    upath, uaudit = INTERIM / "universe.parquet", INTERIM / "universe_audit.json"
    if not SCAN_ONLY and upath.exists() and uaudit.exists():
        # Step 1 (--scan-only) already found the universe; the release-info ingest is filtered to it.
        U = pl.read_parquet(upath, n_rows=400_000 if TEST else None)
        audit.update(json.loads(uaudit.read_text()))
        log(f"universe: {U.height:,} recordings from {upath.name} ({time.time()-t0:.0f}s)")
    else:
        U = scan_universe(ac, acn0, H, wanted_gids, redirect_targets, audit, t0)
        if not TEST:
            if FREE_DISK:
                # Low-disk machines: the universe now holds everything later steps need from this table.
                (INTERIM / "mb_recording.parquet").unlink()
                audit["mb_recording_table_deleted_after_scan"] = True
                log("deleted data/interim/mb_recording.parquet (--free-disk); pipeline/run_mb_core.sh regenerates it")
            U.write_parquet(upath, compression="zstd")
            np.save(INTERIM / "universe_ids.npy", np.sort(U["id"].to_numpy().astype(np.int32)))
            write_json(uaudit, {k: audit[k] for k in ("lb_distinct_keys", "lb_distinct_client_mbids", "ab_distinct_mbids",
                                                       "mb_recordings_total", "mb_recordings_key_matching_lb") if k in audit})
            log(f"wrote {upath.name} and universe_ids.npy")
    if SCAN_ONLY:
        return
    del H

    # ---------------------------------------------------------------- AcousticBrainz -> current recordings
    gid2id = U.select(["gid_hi", "gid_lo", "id"])
    ab_direct = ab.select(["mbid_hi", "mbid_lo", "n_sub"]).join(gid2id, left_on=["mbid_hi", "mbid_lo"], right_on=["gid_hi", "gid_lo"], how="inner")
    ab_red = ab.select(["mbid_hi", "mbid_lo", "n_sub"]).join(ab_direct.select(["mbid_hi", "mbid_lo"]), on=["mbid_hi", "mbid_lo"], how="anti") \
        .join(ab_redir, on=["mbid_hi", "mbid_lo"], how="inner").rename({"new_id": "id"})
    audit["ab_match_direct"] = ab_direct.height
    audit["ab_match_via_merge_redirect"] = ab_red.height
    audit["ab_unmatched_deleted"] = ab.height - ab_direct.height - ab_red.height
    abm = pl.concat([ab_direct.with_columns(pl.lit(False).alias("via_redirect")), ab_red.with_columns(pl.lit(True).alias("via_redirect"))])
    abm = abm.sort(["id", "n_sub", "via_redirect"], descending=[False, True, False]).unique("id", keep="first")
    audit["ab_recordings_after_merge_dedup"] = abm.height
    del ab, ab_direct, ab_red
    abm = abm.select(["mbid_hi", "mbid_lo", "id"])
    fkeys = pl.read_parquet(INTERIM / "ab_features.parquet", columns=["mbid_hi", "mbid_lo", "n_sub", "bpm"]) \
        .join(abm, on=["mbid_hi", "mbid_lo"], how="inner").select(["id", "n_sub", pl.col("bpm").is_not_null().alias("has_audio")])
    log(f"AB -> MB: {audit['ab_match_direct']:,} direct, {audit['ab_match_via_merge_redirect']:,} via merges, {abm.height:,} recordings")

    # ---------------------------------------------------------------- metadata needed for grouping
    # Only what grouping and the representative choice need is joined to every recording; display
    # metadata and the full audio features are joined to the one representative per version group.
    acn0s = acn0.select(["artist_credit", pl.col("artist").alias("first_artist"), pl.col("name").alias("first_artist_credited")])
    rpath = INTERIM / "mb_recording_release_info.parquet"
    rcore = ["id", "first_year", "appearances", "flags_all", "on_clean_album"]
    if TEST and not rpath.exists():
        rinfo = pl.DataFrame(schema={"id": pl.Int32, "first_year": pl.Int16, "appearances": pl.Int32, "flags_all": pl.Int32,
                                     "on_clean_album": pl.Boolean})
    else:
        rinfo = pl.scan_parquet(rpath).rename({"recording": "id"}).select(rcore) \
            .join(U.select("id").lazy(), on="id", how="semi").collect(engine="streaming")
    audit["universe_with_release_info"] = rinfo.height
    known_ac = ac.select(pl.col("id").alias("artist_credit"))
    audit["missing_artist_credit"] = U.join(known_ac, on="artist_credit", how="anti").height
    U = U.join(acn0s.select(["artist_credit", "first_artist"]), on="artist_credit", how="left") \
         .join(fkeys, on="id", how="left").join(rinfo, on="id", how="left") \
         .with_columns(pl.col("artist_credit").is_in(known_ac["artist_credit"].implode()).alias("has_credit"))
    del rinfo, fkeys, known_ac
    U = U.with_columns([
        pl.col("has_audio").fill_null(False),
        pl.col("n_sub").fill_null(0),
        pl.col("on_clean_album").fill_null(False),
        pl.col("first_year").fill_null(0),
        pl.col("appearances").fill_null(0),
        pl.col("flags_all").fill_null(0),
    ])

    # ---------------------------------------------------------------- base titles, versions, groups
    bcache: dict = {}
    base_parts, ver_parts = [], []
    STEP = 1_000_000
    for a in range(0, U.height, STEP):
        sl = U.slice(a, STEP)
        bases, vtags = [], []
        for t_, c_, f_ in zip(sl["name"].to_list(), sl["comment"].to_list(), sl["flags_all"].to_list()):
            b = bcache.get(t_)
            if b is None:
                b = base_title(t_)
                if len(bcache) < 600_000:
                    bcache[t_] = b
            bases.append(b)
            vtags.append(version_tag(t_, c_, f_))
        base_parts.append(pl.Series("base_title", bases, dtype=pl.Utf8))
        ver_parts.append(pl.Series("version", vtags, dtype=pl.Utf8))
        del bases, vtags, sl
    del bcache
    U = U.with_columns([pl.concat(base_parts), pl.concat(ver_parts)]).rename({"cnorm": "credit_key"}).drop("comment")
    del base_parts, ver_parts
    gc.collect()
    before = U.height
    U = U.filter((pl.col("base_title") != "") & pl.col("has_credit") & pl.col("first_artist").is_not_null()).drop("has_credit")
    audit["dropped_empty_title_or_credit"] = before - U.height
    # song-group ids from sorted keys, so a rebuild from the same dumps reproduces the same ids
    sgk = ["first_artist", "credit_key", "base_title"]
    sg = U.select(sgk).unique().sort(sgk).with_row_index("sg0")
    U = U.join(sg, on=sgk, how="left").drop(["credit_key", "base_title"])
    n_sg = sg.height
    audit["song_groups_before_isrc"] = n_sg
    del sg
    gc.collect()

    # corroborated ISRC merges of song groups: same ISRC, same first artist, lengths within 2 s. In one dimension
    # the connected pieces of "within 2 s" are runs of consecutive sorted lengths, so consecutive pairs suffice.
    isrc = pl.read_parquet(INTERIM / "mb_isrc.parquet").rename({"recording": "id"})
    ir = isrc.join(U.select(["id", "sg0", "first_artist", "length_ms"]), on="id", how="inner").filter(pl.col("length_ms").is_not_null()) \
        .sort(["isrc", "first_artist", "length_ms", "sg0"])
    linked = (pl.col("isrc") == pl.col("isrc").shift(1)) & (pl.col("first_artist") == pl.col("first_artist").shift(1)) \
        & ((pl.col("length_ms") - pl.col("length_ms").shift(1)) <= 2000)
    pairs = ir.with_columns(pl.col("sg0").shift(1).alias("sg0_b"), linked.fill_null(False).alias("linked")) \
        .filter(pl.col("linked") & (pl.col("sg0") != pl.col("sg0_b"))).select(["sg0", "sg0_b"]).unique()
    audit["isrc_rows_in_universe"] = ir.height
    if pairs.height:
        a = pairs["sg0"].to_numpy().astype(np.int64)
        b = pairs["sg0_b"].to_numpy().astype(np.int64)
        gm = coo_matrix((np.ones(len(a), dtype=np.int8), (a, b)), shape=(n_sg, n_sg))
        _, lab = connected_components(gm, directed=False)
    else:
        lab = np.arange(n_sg)
    U = U.with_columns(pl.Series("song_group", lab[U["sg0"].to_numpy()].astype(np.int64))).drop("length_ms")
    audit["isrc_corroborated_pairs"] = pairs.height
    audit["song_groups"] = int(U["song_group"].n_unique())
    audit["song_groups_merged_by_isrc"] = n_sg - audit["song_groups"]
    del isrc, ir, pairs, lab
    vg = U.select(["song_group", "version"]).unique().sort(["song_group", "version"]).with_row_index("vgroup")
    U = U.join(vg, on=["song_group", "version"], how="left")
    audit["version_groups"] = vg.height
    audit["version_tag_counts_recordings"] = {k if k else "default": v for k, v in
                                              U.group_by("version").len().sort("len", descending=True).iter_rows()}
    del vg
    log(f"groups: {audit['song_groups']:,} songs, {audit['version_groups']:,} versions ({time.time()-t0:.0f}s)")

    # ---------------------------------------------------------------- ListenBrainz key / MBID maps
    def resolve(keycol: str) -> pl.DataFrame:
        c = U.filter(pl.col(keycol) != 0).select([pl.col(keycol).alias("h"), "vgroup", "song_group", "version"]).unique()
        s = c.group_by("h").agg([
            pl.col("vgroup").n_unique().alias("nv"),
            pl.col("song_group").n_unique().alias("ns"),
            pl.col("vgroup").filter(pl.col("version") == "").unique().alias("defaults"),
            pl.col("vgroup").min().alias("v0"),
        ])
        uniq = pl.col("nv") == 1
        unmarked = (pl.col("ns") == 1) & (pl.col("defaults").list.len() == 1)
        s = s.with_columns(
            pl.when(uniq).then(pl.col("v0")).when(unmarked).then(pl.col("defaults").list.first()).otherwise(None).alias("vgroup"),
            pl.when(uniq).then(pl.lit("unique")).when(unmarked).then(pl.lit("unmarked_version")).otherwise(pl.lit("ambiguous")).alias("rule"))
        return s.select(["h", "vgroup", "rule"])

    ra = resolve("ka").with_columns(pl.lit("artist_credit").alias("key"))
    rb = resolve("kb").with_columns(pl.lit("first_artist").alias("key"))
    rb = rb.join(ra.select("h"), on="h", how="anti")  # the full-credit key wins whenever it exists
    hmap = pl.concat([ra, rb])
    audit["lb_key_resolution"] = {f"{k}/{r}": n for k, r, n in hmap.group_by(["key", "rule"]).len().sort(["key", "rule"]).iter_rows()}
    hmap.filter(pl.col("vgroup").is_not_null()).select(["h", pl.col("vgroup").cast(pl.UInt32), "key", "rule"]).sort("h") \
        .write_parquet(PROCESSED / "lb_hmap.parquet")
    U = U.drop(["ka", "kb"])
    g2v = U.select(["gid_hi", "gid_lo", "id", "vgroup"])
    mm_direct = lb_mbids.join(g2v, left_on=["mbid_hi", "mbid_lo"], right_on=["gid_hi", "gid_lo"], how="inner").select(["mbid_hi", "mbid_lo", "vgroup"])
    mm_red = cl_redir.join(mm_direct.select(["mbid_hi", "mbid_lo"]), on=["mbid_hi", "mbid_lo"], how="anti") \
        .join(g2v.select(["id", "vgroup"]), left_on="new_id", right_on="id", how="inner").select(["mbid_hi", "mbid_lo", "vgroup"])
    mmap = pl.concat([mm_direct, mm_red]).sort(["mbid_hi", "mbid_lo", "vgroup"]).unique(["mbid_hi", "mbid_lo"], keep="first", maintain_order=True) \
        .with_columns(pl.col("vgroup").cast(pl.UInt32))
    mmap.write_parquet(PROCESSED / "lb_mbidmap.parquet")
    audit["lb_client_mbids_resolved_direct"] = mm_direct.height
    audit["lb_client_mbids_resolved_via_redirect"] = mm_red.height
    audit["lb_client_mbids_unresolved"] = lb_mbids.height - mmap.height
    del hmap, ra, rb, g2v, mm_direct, mm_red, mmap, lb_mbids, cl_redir
    gc.collect()

    # ---------------------------------------------------------------- representatives and group stats
    U = U.with_columns(pl.when(pl.col("first_year") > 0).then(pl.col("first_year")).otherwise(9999).alias("_yr"))
    order = ["vgroup", "has_audio", "n_sub", "on_clean_album", "_yr", "id"]
    rep_ids = U.select(order).sort(order, descending=[False, True, True, True, False, False]) \
        .unique("vgroup", keep="first", maintain_order=True).select("id")
    gstats = U.group_by("vgroup").agg([
        pl.len().alias("n_member_recordings"),
        pl.col("appearances").sum().alias("group_appearances"),
        pl.col("first_year").filter(pl.col("first_year") > 0).min().alias("group_first_year"),
        pl.col("has_audio").any().alias("group_has_audio"),
    ])
    members = U.select(["vgroup", "id"])
    cat = U.join(rep_ids, on="id", how="semi").drop(["_yr", "sg0", "first_year", "appearances", "flags_all", "on_clean_album"]) \
        .join(gstats, on="vgroup", how="left").sort("vgroup")
    audit["recordings_in_universe"] = U.height
    audit["redundant_editions_collapsed"] = U.height - cat.height
    del U, rep_ids, gstats
    gc.collect()

    # display metadata and audio features, for the representatives only
    artist = pl.scan_parquet(INTERIM / "mb_artist.parquet").select(["id", "gid", "name"]) \
        .join(cat.select(pl.col("first_artist").alias("id")).unique().lazy(), on="id", how="semi").collect(engine="streaming") \
        .rename({"id": "first_artist", "gid": "first_artist_mbid", "name": "first_artist_name"})
    if TEST and not rpath.exists():
        rdisp = pl.DataFrame(schema={"id": pl.Int32, "rep_release_group": pl.Int32, "rep_release_name": pl.Utf8})
    else:
        rdisp = pl.scan_parquet(rpath).rename({"recording": "id"}).select(["id", "rep_release_group", "rep_release_name"]) \
            .join(cat.select("id").lazy(), on="id", how="semi").collect(engine="streaming")
    feat = pl.scan_parquet(INTERIM / "ab_features.parquet") \
        .drop(["n_sub", "min_offset", "bpm_histogram_first_peak_bpm_median", "bpm_histogram_second_peak_bpm_median", "tuning_equal_tempered_deviation"]) \
        .join(abm.lazy(), on=["mbid_hi", "mbid_lo"], how="inner").drop(["mbid_hi", "mbid_lo"]) \
        .join(cat.select("id").lazy(), on="id", how="semi").collect(engine="streaming")
    cat = cat.join(ac.rename({"id": "artist_credit", "name": "credit"}), on="artist_credit", how="left").drop("artist_credit") \
             .join(artist, on="first_artist", how="left").join(rdisp, on="id", how="left").join(feat, on="id", how="left")
    del ac, acn0, acn0s, artist, rdisp, feat, abm
    gc.collect()

    # ---------------------------------------------------------------- genre tags (CC BY-NC-SA 3.0), as integer genre ids
    tags = pl.read_parquet(INTERIM / "mb_tag.parquet")
    genre = pl.read_parquet(INTERIM / "mb_genre.parquet")
    galias = pl.read_parquet(INTERIM / "mb_genre_alias.parquet").join(genre.select([pl.col("id").alias("genre"), pl.col("name").alias("canon")]), on="genre")
    canon = {n.lower(): n.lower() for n in genre["name"].to_list()}
    canon.update({a.lower(): c.lower() for a, c in zip(galias["name"].to_list(), galias["canon"].to_list())})
    gnames = sorted(set(canon.values()))
    gpos = {n: i for i, n in enumerate(gnames)}
    gt = pl.DataFrame({"tag": tags["id"].to_list(), "gid": [gpos.get(canon.get(str(x or "").lower(), ""), None) for x in tags["name"].to_list()]},
                      schema={"tag": pl.Int32, "gid": pl.Int16}).drop_nulls()
    del tags, genre, galias

    def weigh(df, level):
        return df.group_by(["vgroup", "gid"]).agg(pl.col("count").sum().alias("w")).with_columns(pl.lit(level, pl.Int8).alias("level"))

    rtag = pl.read_parquet(INTERIM / "mb_recording_tag.parquet").filter(pl.col("count") > 0).join(gt, on="tag").drop("tag")
    rt = weigh(members.join(rtag.rename({"recording": "id"}), on="id"), 3)
    rgtag = pl.read_parquet(INTERIM / "mb_release_group_tag.parquet").filter(pl.col("count") > 0).join(gt, on="tag").drop("tag")
    rgt = weigh(cat.select(["vgroup", pl.col("rep_release_group").alias("release_group")]).join(rgtag, on="release_group"), 2)
    atag = pl.read_parquet(INTERIM / "mb_artist_tag.parquet").filter(pl.col("count") > 0).join(gt, on="tag").drop("tag") \
        .sort(["artist", "count", "gid"], descending=[False, True, False]).group_by("artist", maintain_order=True).head(6)
    at = weigh(cat.select(["vgroup", pl.col("first_artist").alias("artist")]).join(atag, on="artist"), 1)
    del rtag, rgtag, atag
    alltags = pl.concat([rt, rgt, at]).with_columns((pl.col("w").cast(pl.Float32).log1p() * pl.col("level")).alias("score"))
    del rt, rgt, at
    lvl = alltags.group_by("vgroup").agg(pl.col("level").max().alias("tag_level"))
    top = alltags.group_by(["vgroup", "gid"]).agg([pl.col("score").sum(), pl.col("level").max()]) \
        .sort(["vgroup", "score", "gid"], descending=[False, True, False]).group_by("vgroup", maintain_order=True).head(6)
    del alltags
    top = top.join(pl.DataFrame({"gid": list(range(len(gnames))), "genre": gnames}, schema={"gid": pl.Int16, "genre": pl.Utf8}), on="gid") \
        .sort(["vgroup", "score", "gid"], descending=[False, True, False]) \
        .group_by("vgroup", maintain_order=True).agg([pl.col("genre").alias("genres"), pl.col("level").alias("genre_levels")])
    cat = cat.join(top, on="vgroup", how="left").join(lvl, on="vgroup", how="left").drop("rep_release_group")
    del top, lvl
    gc.collect()
    audit["tags_license"] = "MusicBrainz supplementary data (tags), CC BY-NC-SA 3.0"
    audit["groups_with_recording_genre"] = cat.filter(pl.col("tag_level") == 3).height
    audit["groups_with_release_group_genre"] = cat.filter(pl.col("tag_level") == 2).height
    audit["groups_with_artist_genre_only"] = cat.filter(pl.col("tag_level") == 1).height
    audit["groups_without_genre"] = cat.filter(pl.col("tag_level").is_null()).height

    # ---------------------------------------------------------------- direct listening links listed on MusicBrainz
    # Any member recording's link counts (same artist, song and version label); the representative's own link wins.
    upath = INTERIM / "mb_recording_url.parquet"
    if upath.exists():
        pref = {"free streaming": 0, "streaming": 1, "download for free": 2}
        urls = pl.read_parquet(upath).filter(pl.col("link_type").is_in(list(pref.keys()))) \
            .with_columns(pl.col("link_type").replace_strict(pref, default=9).alias("p")).rename({"recording": "id"})
        best = members.join(urls, on="id").join(cat.select(["id", pl.lit(0, pl.Int8).alias("not_rep")]), on="id", how="left") \
            .with_columns(pl.col("not_rep").fill_null(1)).sort(["vgroup", "not_rep", "p", "url"]) \
            .unique("vgroup", keep="first", maintain_order=True) \
            .select(["vgroup", pl.col("url").alias("direct_url"), pl.col("link_type").alias("direct_url_type")])
        cat = cat.join(best, on="vgroup", how="left")
        audit["groups_with_direct_listening_link"] = cat.filter(pl.col("direct_url").is_not_null()).height
        del urls, best
    else:
        cat = cat.with_columns([pl.lit(None, pl.Utf8).alias("direct_url"), pl.lit(None, pl.Utf8).alias("direct_url_type")])
    del members
    gc.collect()

    cat = cat.with_columns(pl.col("genres").fill_null([]), pl.col("genre_levels").fill_null([]))
    tmp = PROCESSED / "catalog_full.parquet.tmp"
    cat.write_parquet(tmp, compression="zstd")
    tmp.replace(PROCESSED / "catalog_full.parquet")
    audit["catalog_full_rows"] = cat.height
    audit["catalog_full_with_audio"] = cat.filter(pl.col("has_audio")).height
    audit["seconds"] = round(time.time() - t0)
    write_json(RESULTS / "audit" / "catalog_audit.json", audit)
    log(f"wrote catalog_full.parquet: {cat.height:,} version groups ({audit['catalog_full_with_audio']:,} with audio) in {time.time()-t0:.0f}s")


if __name__ == "__main__":
    main()
