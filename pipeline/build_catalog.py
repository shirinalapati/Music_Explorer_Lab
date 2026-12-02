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


def empty_obj(size: int) -> np.ndarray:
    out = np.empty(size, dtype=object)
    out[:] = ""
    return out


def main():
    t0 = time.time()
    audit: dict = {}

    # ---------------------------------------------------------------- inputs we need to find in the scan
    lb = pl.scan_parquet(str(INTERIM / "lb" / "day_*.parquet"))
    H = np.sort(lb.select(pl.col("h").unique()).collect()["h"].to_numpy())
    lb_mbids = lb.filter(pl.col("mbid_hi") != 0).select(["mbid_hi", "mbid_lo"]).unique().collect()
    audit["lb_distinct_keys"] = int(H.size)
    audit["lb_distinct_client_mbids"] = lb_mbids.height
    log(f"LB: {H.size:,} distinct (artist,title) keys, {lb_mbids.height:,} distinct client MBIDs")

    ab = pl.read_parquet(INTERIM / "ab_features.parquet")
    audit["ab_distinct_mbids"] = ab.height
    redir = pl.read_parquet(INTERIM / "mb_recording_redirect.parquet")
    ab_keys = ab.select(["mbid_hi", "mbid_lo"])
    ab_redir = ab_keys.join(redir, left_on=["mbid_hi", "mbid_lo"], right_on=["gid_hi", "gid_lo"], how="inner")
    cl_redir = lb_mbids.join(redir, left_on=["mbid_hi", "mbid_lo"], right_on=["gid_hi", "gid_lo"], how="inner")
    redirect_targets = pl.concat([ab_redir.select("new_id"), cl_redir.select("new_id")]).unique()
    wanted_gids = pl.concat([ab_keys, lb_mbids]).unique().with_columns(pl.lit(True).alias("w"))
    del redir

    # artist-credit normalized names (index = artist_credit id)
    ac = pl.read_parquet(INTERIM / "mb_artist_credit.parquet")
    max_ac = int(ac["id"].max()) + 1
    credit_norm = empty_obj(max_ac)
    credit_norm[ac["id"].to_numpy()] = np.array([norm_text(x or "", True) for x in ac["name"].to_list()], dtype=object)
    acn0 = pl.read_parquet(INTERIM / "mb_artist_credit_name.parquet").filter(pl.col("position") == 0)
    first_norm = empty_obj(max_ac)
    first_norm[acn0["artist_credit"].to_numpy()] = np.array([norm_text(x or "", True) for x in acn0["name"].to_list()], dtype=object)
    log(f"normalized {ac.height:,} artist credits ({time.time()-t0:.0f}s)")

    # ---------------------------------------------------------------- single pass over all MB recordings
    pf = pq.ParquetFile(INTERIM / "mb_recording.parquet")
    audit["mb_recordings_total"] = pf.metadata.num_rows
    keep_parts = []
    n_keymatch = 0
    tcache: dict = {}
    for g in range(pf.metadata.num_row_groups):
        t = pl.from_arrow(pf.read_row_group(g, columns=["id", "gid_hi", "gid_lo", "name", "artist_credit", "length_ms", "comment"]))
        names = t["name"].to_list()
        acs = t["artist_credit"].to_numpy()
        tn = []
        for x in names:
            v = tcache.get(x)
            if v is None:
                v = norm_text(x or "", True)
                if len(tcache) < 1_500_000:
                    tcache[x] = v
            tn.append(v)
        cn = credit_norm[acs]
        fn = first_norm[acs]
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
        keep = t.filter(pl.col("w").fill_null(False) | is_red | pl.col("keyhit")).drop("w")
        keep_parts.append(keep)
        if g % 10 == 0:
            log(f"  scan group {g+1}/{pf.metadata.num_row_groups}: kept {sum(p.height for p in keep_parts):,} ({time.time()-t0:.0f}s)")
    del tcache
    U = pl.concat(keep_parts)
    del keep_parts
    audit["mb_recordings_key_matching_lb"] = n_keymatch
    log(f"universe: {U.height:,} recordings ({time.time()-t0:.0f}s)")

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
    feat = ab.join(abm.select(["mbid_hi", "mbid_lo", "id"]), on=["mbid_hi", "mbid_lo"], how="inner").drop(["mbid_hi", "mbid_lo"])
    del ab, ab_direct, ab_red
    log(f"AB -> MB: {audit['ab_match_direct']:,} direct, {audit['ab_match_via_merge_redirect']:,} via merges, {abm.height:,} recordings")

    # ---------------------------------------------------------------- metadata
    acn0s = acn0.select(["artist_credit", pl.col("artist").alias("first_artist"), pl.col("name").alias("first_artist_credited")])
    artist = pl.read_parquet(INTERIM / "mb_artist.parquet", columns=["id", "gid", "name"]).rename(
        {"id": "first_artist", "gid": "first_artist_mbid", "name": "first_artist_name"})
    rinfo = pl.read_parquet(INTERIM / "mb_recording_release_info.parquet").rename({"recording": "id"})
    U = U.join(ac.rename({"id": "artist_credit", "name": "credit"}), on="artist_credit", how="left") \
         .join(acn0s, on="artist_credit", how="left").join(artist, on="first_artist", how="left") \
         .join(rinfo, on="id", how="left").join(feat, on="id", how="left")
    del ac, acn0, artist, rinfo, feat
    U = U.with_columns([
        pl.col("bpm").is_not_null().alias("has_audio"),
        pl.col("n_sub").fill_null(0),
        pl.col("on_clean_album").fill_null(False),
        pl.col("first_year").fill_null(0),
        pl.col("appearances").fill_null(0),
        pl.col("flags_all").fill_null(0),
    ])
    audit["missing_artist_credit"] = U.filter(pl.col("credit").is_null()).height

    # ---------------------------------------------------------------- base titles, versions, groups
    names = U["name"].to_list()
    comments = U["comment"].to_list()
    flags = U["flags_all"].to_list()
    bcache: dict = {}
    bases, vtags = [], []
    for t_, c_, f_ in zip(names, comments, flags):
        b = bcache.get(t_)
        if b is None:
            b = base_title(t_)
            if len(bcache) < 2_000_000:
                bcache[t_] = b
        bases.append(b)
        vtags.append(version_tag(t_, c_, f_))
    del bcache, names, comments, flags
    cdrop = credit_norm[U["artist_credit"].to_numpy()]
    U = U.with_columns([pl.Series("base_title", bases), pl.Series("version", vtags), pl.Series("credit_key", cdrop.tolist(), dtype=pl.Utf8)])
    del bases, vtags, cdrop, credit_norm, first_norm
    before = U.height
    U = U.filter((pl.col("base_title") != "") & pl.col("credit").is_not_null() & pl.col("first_artist").is_not_null())
    audit["dropped_empty_title_or_credit"] = before - U.height
    sg = U.select(["first_artist", "credit_key", "base_title"]).unique().with_row_index("sg0")
    U = U.join(sg, on=["first_artist", "credit_key", "base_title"], how="left")
    audit["song_groups_before_isrc"] = sg.height

    # corroborated ISRC merges of song groups (same first artist, lengths within 2 s)
    isrc = pl.read_parquet(INTERIM / "mb_isrc.parquet").rename({"recording": "id"})
    ir = isrc.join(U.select(["id", "sg0", "first_artist", "length_ms"]), on="id", how="inner").filter(pl.col("length_ms").is_not_null())
    pairs = ir.join(ir, on="isrc", suffix="_b").filter(
        (pl.col("sg0") < pl.col("sg0_b")) & (pl.col("first_artist") == pl.col("first_artist_b")) &
        ((pl.col("length_ms") - pl.col("length_ms_b")).abs() <= 2000)).select(["sg0", "sg0_b"]).unique()
    n_sg = sg.height
    if pairs.height:
        a = pairs["sg0"].to_numpy().astype(np.int64)
        b = pairs["sg0_b"].to_numpy().astype(np.int64)
        gm = coo_matrix((np.ones(len(a), dtype=np.int8), (a, b)), shape=(n_sg, n_sg))
        _, lab = connected_components(gm, directed=False)
    else:
        lab = np.arange(n_sg)
    U = U.with_columns(pl.Series("song_group", lab[U["sg0"].to_numpy()].astype(np.int64)))
    audit["isrc_corroborated_pairs"] = pairs.height
    audit["song_groups"] = int(U["song_group"].n_unique())
    del isrc, ir, pairs, sg
    vg = U.select(["song_group", "version"]).unique().sort(["song_group", "version"]).with_row_index("vgroup")
    U = U.join(vg, on=["song_group", "version"], how="left")
    audit["version_groups"] = vg.height
    audit["version_tag_counts_recordings"] = {k if k else "default": v for k, v in
                                              U.group_by("version").len().sort("len", descending=True).iter_rows()}
    log(f"groups: {audit['song_groups']:,} songs, {vg.height:,} versions ({time.time()-t0:.0f}s)")

    # ---------------------------------------------------------------- ListenBrainz key / MBID maps
    def resolve(keycol: str) -> pl.DataFrame:
        c = U.filter(pl.col(keycol) != 0).select([pl.col(keycol).alias("h"), "vgroup", "song_group", "version"]).unique()
        s = c.group_by("h").agg([
            pl.col("vgroup").n_unique().alias("nv"),
            pl.col("song_group").n_unique().alias("ns"),
            pl.col("vgroup").filter(pl.col("version") == "").unique().alias("defaults"),
            pl.col("vgroup").first().alias("v0"),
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
    hmap.filter(pl.col("vgroup").is_not_null()).select(["h", pl.col("vgroup").cast(pl.UInt32), "key", "rule"]).write_parquet(PROCESSED / "lb_hmap.parquet")
    g2v = U.select(["gid_hi", "gid_lo", "id", "vgroup"])
    mm_direct = lb_mbids.join(g2v, left_on=["mbid_hi", "mbid_lo"], right_on=["gid_hi", "gid_lo"], how="inner").select(["mbid_hi", "mbid_lo", "vgroup"])
    mm_red = cl_redir.join(mm_direct.select(["mbid_hi", "mbid_lo"]), on=["mbid_hi", "mbid_lo"], how="anti") \
        .join(g2v.select(["id", "vgroup"]), left_on="new_id", right_on="id", how="inner").select(["mbid_hi", "mbid_lo", "vgroup"])
    mmap = pl.concat([mm_direct, mm_red]).unique(["mbid_hi", "mbid_lo"]).with_columns(pl.col("vgroup").cast(pl.UInt32))
    mmap.write_parquet(PROCESSED / "lb_mbidmap.parquet")
    audit["lb_client_mbids_resolved_direct"] = mm_direct.height
    audit["lb_client_mbids_resolved_via_redirect"] = mm_red.height
    audit["lb_client_mbids_unresolved"] = lb_mbids.height - mmap.height
    del hmap, ra, rb, g2v, mm_direct, mm_red, mmap

    # ---------------------------------------------------------------- representatives and group stats
    U = U.with_columns(pl.when(pl.col("first_year") > 0).then(pl.col("first_year")).otherwise(9999).alias("_yr"))
    reps = U.sort(["vgroup", "has_audio", "n_sub", "on_clean_album", "_yr", "id"],
                  descending=[False, True, True, True, False, False]).unique("vgroup", keep="first")
    gstats = U.group_by("vgroup").agg([
        pl.len().alias("n_member_recordings"),
        pl.col("appearances").sum().alias("group_appearances"),
        pl.col("first_year").filter(pl.col("first_year") > 0).min().alias("group_first_year"),
        pl.col("has_audio").any().alias("group_has_audio"),
    ])
    members = U.select(["vgroup", "id"])
    cat = reps.join(gstats, on="vgroup", how="left").drop(["_yr", "ka", "kb", "keyhit", "sg0"])
    audit["recordings_in_universe"] = U.height
    audit["redundant_editions_collapsed"] = U.height - cat.height
    del U, reps, gstats

    # ---------------------------------------------------------------- genre tags (CC BY-NC-SA 3.0)
    tags = pl.read_parquet(INTERIM / "mb_tag.parquet")
    genre = pl.read_parquet(INTERIM / "mb_genre.parquet")
    galias = pl.read_parquet(INTERIM / "mb_genre_alias.parquet").join(genre.select([pl.col("id").alias("genre"), pl.col("name").alias("canon")]), on="genre")
    canon = {n.lower(): n.lower() for n in genre["name"].to_list()}
    canon.update({a.lower(): c.lower() for a, c in zip(galias["name"].to_list(), galias["canon"].to_list())})
    gt = pl.DataFrame({"tag": tags["id"].to_list(), "tname": [str(x or "").lower() for x in tags["name"].to_list()]})
    gt = gt.with_columns(pl.col("tname").replace_strict(canon, default=None, return_dtype=pl.Utf8).alias("genre")).filter(pl.col("genre").is_not_null()).select(["tag", "genre"])
    rt = pl.read_parquet(INTERIM / "mb_recording_tag.parquet").filter(pl.col("count") > 0).join(gt, on="tag")
    rt = members.join(rt.rename({"recording": "id"}), on="id").group_by(["vgroup", "genre"]).agg(pl.col("count").sum().alias("w")).with_columns(pl.lit(3).alias("level"))
    rgt = pl.read_parquet(INTERIM / "mb_release_group_tag.parquet").filter(pl.col("count") > 0).join(gt, on="tag")
    rgt = cat.select(["vgroup", pl.col("rep_release_group").alias("release_group")]).join(rgt, on="release_group") \
        .group_by(["vgroup", "genre"]).agg(pl.col("count").sum().alias("w")).with_columns(pl.lit(2).alias("level"))
    at = pl.read_parquet(INTERIM / "mb_artist_tag.parquet").filter(pl.col("count") > 0).join(gt, on="tag")
    at = cat.select(["vgroup", pl.col("first_artist").alias("artist")]).join(at, on="artist") \
        .group_by(["vgroup", "genre"]).agg(pl.col("count").sum().alias("w")).with_columns(pl.lit(1).alias("level"))
    alltags = pl.concat([rt, rgt, at]).with_columns((pl.col("w").cast(pl.Float64).log1p() * pl.col("level")).alias("score"))
    lvl = alltags.group_by("vgroup").agg(pl.col("level").max().alias("tag_level"))
    top = alltags.group_by(["vgroup", "genre"]).agg([pl.col("score").sum(), pl.col("level").max()]) \
        .sort(["vgroup", "score", "genre"], descending=[False, True, False]).group_by("vgroup", maintain_order=True) \
        .agg([pl.col("genre").head(6).alias("genres"), pl.col("level").head(6).alias("genre_levels")])
    cat = cat.join(top, on="vgroup", how="left").join(lvl, on="vgroup", how="left")
    del rt, rgt, at, alltags, members
    audit["tags_license"] = "MusicBrainz supplementary data (tags), CC BY-NC-SA 3.0"
    audit["groups_with_recording_genre"] = cat.filter(pl.col("tag_level") == 3).height
    audit["groups_with_release_group_genre"] = cat.filter(pl.col("tag_level") == 2).height
    audit["groups_with_artist_genre_only"] = cat.filter(pl.col("tag_level") == 1).height
    audit["groups_without_genre"] = cat.filter(pl.col("tag_level").is_null()).height

    # ---------------------------------------------------------------- direct listening links listed on MusicBrainz
    try:
        urls = pl.read_parquet(INTERIM / "mb_recording_url.parquet")
        pref = {"free streaming": 0, "streaming": 1, "download for free": 2}
        urls = urls.filter(pl.col("link_type").is_in(list(pref.keys()))).with_columns(
            pl.col("link_type").replace_strict(pref, default=9).alias("p")).sort(["recording", "p", "url"]).unique("recording", keep="first")
        cat = cat.join(urls.select([pl.col("recording").alias("id"), pl.col("url").alias("direct_url"), pl.col("link_type").alias("direct_url_type")]), on="id", how="left")
        audit["groups_with_direct_listening_link"] = cat.filter(pl.col("direct_url").is_not_null()).height
    except FileNotFoundError:
        cat = cat.with_columns([pl.lit(None, pl.Utf8).alias("direct_url"), pl.lit(None, pl.Utf8).alias("direct_url_type")])

    cat = cat.with_columns(pl.col("genres").fill_null([]), pl.col("genre_levels").fill_null([]))
    cat.write_parquet(PROCESSED / "catalog_full.parquet", compression="zstd")
    audit["catalog_full_rows"] = cat.height
    audit["catalog_full_with_audio"] = cat.filter(pl.col("has_audio")).height
    audit["seconds"] = round(time.time() - t0)
    write_json(RESULTS / "audit" / "catalog_audit.json", audit)
    log(f"wrote catalog_full.parquet: {cat.height:,} version groups ({audit['catalog_full_with_audio']:,} with audio) in {time.time()-t0:.0f}s")


if __name__ == "__main__":
    main()
