"""Pipeline unit tests (run: .venv/bin/python -m pytest tests)."""
import json
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))
from build_catalog import base_title, version_tag  # noqa: E402
from common import key_hash, norm_text  # noqa: E402
from rank import Catalog, recommend, zvec_from_feats  # noqa: E402

FIX = ROOT / "web" / "tests" / "fixtures"


@pytest.mark.parametrize("c", json.loads((FIX / "normalize_cases.json").read_text()))
def test_norm_text_fixture(c):
    assert norm_text(c["input"], c["dropFeat"]) == c["expected"]


@pytest.mark.parametrize("title,base,version", [
    ("Alone", "alone", ""),
    ("Alone (Original Mix)", "alone", ""),
    ("One More Time (Radio Edit)", "one more time", "edit"),
    ("One More Time - Live", "one more time", "live"),
    ("Hey Jude - Remastered 2015", "hey jude", ""),
    ("Time (2011 - Remaster)", "time", ""),
    ("Levels (Skrillex Remix)", "levels", "remix"),
    ("Jolene (Acoustic)", "jolene", "acoustic"),
    ("Dancing With Myself", "dancing with myself", ""),
    ("Sunflower (Spider-Man: Into the Spider-Verse)", "sunflower spider man into the spider verse", ""),
])
def test_base_title_and_version(title, base, version):
    assert base_title(title) == base
    assert version_tag(title, None, 0) == version


def test_version_from_comment_and_live_releases():
    assert version_tag("Smells Like Teen Spirit", "live, 1991-10-31", 0) == "live"
    assert version_tag("Take Five", None, 2) == "live"  # only appears on Live release groups


def test_key_hash_is_stable():
    # same value on the ListenBrainz and MusicBrainz sides, across runs and machines
    assert key_hash("daft punk", "one more time") == key_hash("daft punk", "one more time")
    assert key_hash("daft punk", "one more time") != key_hash("daft punk", "one more tim")
    assert key_hash("a", "bc") != key_hash("ab", "c")  # the separator prevents boundary collisions


def test_rank_port_matches_fixture():
    fx = json.loads((FIX / "rank_cases.json").read_text())
    recs = fx["records"]
    feats = fx["manifest"]["features"]
    Z = np.array([zvec_from_feats(r["feats"], feats, 0.7, 0.35) for r in recs])
    for r, z in zip(recs, Z):
        if not (r["tier"] & 1):
            z[:] = np.nan
    cat = Catalog(sg=np.array([r["sg"] for r in recs]), artist=np.array([r["artistKey"] for r in recs]), zvec=Z,
                  has_audio=np.array([bool(r["tier"] & 1) for r in recs]), tags=[np.array(r["tags"], dtype=np.int64) for r in recs],
                  sim_tau=fx["manifest"]["simTau"])
    for c in fx["cases"]:
        nbrs = [(np.array(x["idx"]), np.array(x["sim"])) for x in c["nbrs"]]
        assert recommend(c["seeds"], nbrs, cat, n=10, variety=c["variety"], different_artists=c["differentArtists"]) == c["expected"]


def test_recall_and_ndcg_definitions():
    from evaluate import score_lists
    cat = Catalog(sg=np.arange(20), artist=np.arange(20), zvec=np.zeros((20, 9), np.float32), has_audio=np.zeros(20, bool),
                  tags=[np.zeros(0, np.int64)] * 20, sim_tau=1.0)
    picks = [list(range(10))]
    rel = [[0, 15]]  # one hit at rank 1, one relevant item not recommended
    r, nd, dv = score_lists(picks, rel, cat)
    assert r[0] == pytest.approx(0.5)  # 1 hit / min(10, 2)
    assert nd[0] == pytest.approx(1 / (1 + 1 / np.log2(3)))
    assert dv[0] == 10


def _tar_bytes(tables: dict) -> bytes:
    """A tiny mbdump-like tar (PostgreSQL COPY text), members in alphabetical order like the real dump."""
    import io
    import tarfile
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tf:
        for name in sorted(tables):
            data = ("\n".join("\t".join(r) for r in tables[name]) + "\n").encode()
            ti = tarfile.TarInfo(f"mbdump/{name}")
            ti.size = len(data)
            tf.addfile(ti, io.BytesIO(data))
    return buf.getvalue()


def test_release_info_ingest_streams_and_filters(tmp_path, monkeypatch):
    """Release info is aggregated per universe recording; non-universe rows and unwanted link types are dropped."""
    import io
    import pyarrow.parquet as pq
    import ingest_mb_core as ing
    N = "\\N"
    tables = {
        "l_recording_url": [["1", "100", "10", "1000", "0", "t", "0", "", ""], ["2", "101", "20", "1001", "0", "t", "0", "", ""],
                            ["3", "100", "99", "1002", "0", "t", "0", "", ""]],
        "link": [["100", "268", N, N, N, N, N, N, "0", "t", "f"], ["101", "254", N, N, N, N, N, N, "0", "t", "f"]],
        "link_type": [["268", N, "0", "g", "recording", "url", "free streaming", "d", "p", "r", "l", "0", "t", "f", "f", "f"],
                      ["254", N, "0", "g", "recording", "url", "purchase for download", "d", "p", "r", "l", "0", "t", "f", "f", "f"]],
        "medium": [["500", "7000", "1", "1", "", "0", "t", "3"], ["501", "7001", "1", "1", "", "0", "t", "3"],
                   ["502", "7002", "1", "1", "", "0", "t", "1"]],
        "release": [["7000", "g", "Album A", "1", "8000", "1", N, N, N, N, "", "0", "-1", "t"],
                    ["7001", "g", "Comp B", "1", "8001", "1", N, N, N, N, "", "0", "-1", "t"],
                    ["7002", "g", "Single C", "1", "8002", "1", N, N, N, N, "", "0", "-1", "t"]],
        "release_country": [["7000", "1", "1999", "1", "1"], ["7001", "1", "1995", N, N], ["7002", "1", N, N, N]],
        "release_group": [["8000", "g", "A", "1", "1", "", "0", "t"], ["8001", "g", "B", "1", "1", "", "0", "t"],
                          ["8002", "g", "C", "1", "2", "", "0", "t"]],
        "release_group_primary_type": [["1", "Album", N, "0", N, "g"], ["2", "Single", N, "0", N, "g"], ["3", "EP", N, "0", N, "g"]],
        "release_group_secondary_type": [["1", "Compilation", N, "0", N, "g"], ["6", "Live", N, "0", N, "g"]],
        "release_group_secondary_type_join": [["8001", "1", "t"]],
        "release_status": [["1", "Official", N, "0", N, "g"], ["3", "Bootleg", N, "0", N, "g"]],
        "release_unknown_country": [["7002", "2001", N, N]],
        "track": [["1", "g", "10", "500", "1", "1", "x", "1", N, "0", "t", "f"], ["2", "g", "10", "501", "1", "1", "x", "1", N, "0", "t", "f"],
                  ["3", "g", "20", "502", "1", "1", "x", "1", N, "0", "t", "f"], ["4", "g", "99", "500", "2", "2", "x", "1", N, "0", "t", "f"]],
        "url": [["1000", "g", "https://a.example/x", "0", "t"], ["1001", "g", "https://b.example/y", "0", "t"],
                ["1002", "g", "https://c.example/z", "0", "t"]],
    }
    np.save(tmp_path / "universe_ids.npy", np.array([10, 20, 30], np.int32))
    (tmp_path / "audit").mkdir()
    monkeypatch.setattr(ing, "INTERIM", tmp_path)
    monkeypatch.setattr(ing, "RESULTS", tmp_path)
    monkeypatch.setattr(ing, "ONLY", set(tables))
    monkeypatch.setattr(ing, "MEM", {})
    monkeypatch.setattr(sys, "stdin", type("S", (), {"buffer": io.BytesIO(_tar_bytes(tables))})())
    ing.main()
    ri = pq.read_table(tmp_path / "mb_recording_release_info.parquet").to_pylist()
    by = {r["recording"]: r for r in ri}
    assert set(by) == {10, 20}  # 30 has no tracks, 99 is outside the universe
    assert by[10]["appearances"] == 2 and by[10]["first_year"] == 1995
    assert by[10]["rep_release_name"] == "Album A" and by[10]["rep_priority"] == 0  # clean official album beats the compilation
    assert by[10]["flags_any"] == 1 and by[10]["flags_all"] == 0 and by[10]["on_clean_album"]
    assert by[20]["first_year"] == 2001 and by[20]["rep_release_name"] == "Single C" and not by[20]["on_clean_album"]
    assert by[20]["rep_release_group"] == 8002
    urls = pq.read_table(tmp_path / "mb_recording_url.parquet").to_pylist()
    assert urls == [{"recording": 10, "link_type": "free streaming", "url": "https://a.example/x"}]
