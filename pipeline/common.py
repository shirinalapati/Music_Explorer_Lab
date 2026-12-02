"""Shared paths and helpers for the Music Explorer data pipeline."""
from __future__ import annotations

import json
import os
import re
import time
import unicodedata
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
RAW = DATA / "raw"            # small raw files (checksums, listings); bulk dumps are streamed, never stored
INTERIM = DATA / "interim"    # per-source extracts (parquet), reproducible from the dumps
PROCESSED = DATA / "processed"  # cleaned analytical tables
SERVED = DATA / "served"      # sharded static assets served by the web app
LOGS = ROOT / "logs"
RESULTS = ROOT / "results"    # versioned small results (json/csv) used by figures, report and deck
PUBLIC_URL = "https://shirinalapati.github.io/Music_Explorer_Lab/"
for p in (RAW, INTERIM, PROCESSED, SERVED, LOGS, RESULTS):
    p.mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------- UUIDs
_HEX = np.full(256, 255, dtype=np.uint8)
for i, c in enumerate(b"0123456789abcdef"):
    _HEX[c] = i
for i, c in enumerate(b"ABCDEF"):
    _HEX[c] = 10 + i
_HEX_COLS = np.r_[0:8, 9:13, 14:18, 19:23, 24:36]


def uuid_bytes_to_u64(raw: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """raw: (n, 36) uint8 array of canonical UUID text -> (hi, lo, valid)."""
    hexpart = raw[:, _HEX_COLS]
    nib = _HEX[hexpart]
    valid = (nib != 255).all(axis=1) & (raw[:, 8] == 45) & (raw[:, 13] == 45) & (raw[:, 18] == 45) & (raw[:, 23] == 45)
    nib = np.where(nib == 255, 0, nib).astype(np.uint8)
    by = (nib[:, 0::2] << 4) | nib[:, 1::2]
    by = np.ascontiguousarray(by)
    hi = by[:, :8].copy().view(">u8").ravel().astype(np.uint64)
    lo = by[:, 8:].copy().view(">u8").ravel().astype(np.uint64)
    return hi, lo, valid


def arrow_uuid_to_u64(arr) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """pyarrow string/binary array of UUID strings -> (hi, lo, valid). Nulls/bad lengths are invalid."""
    import pyarrow as pa
    import pyarrow.compute as pc

    arr = arr.combine_chunks() if isinstance(arr, pa.ChunkedArray) else arr
    n = len(arr)
    lens = pc.binary_length(arr).to_numpy(zero_copy_only=False)
    lens = np.nan_to_num(lens.astype(float), nan=0).astype(np.int64)
    ok = lens == 36
    hi = np.zeros(n, dtype=np.uint64)
    lo = np.zeros(n, dtype=np.uint64)
    valid = np.zeros(n, dtype=bool)
    if ok.any():
        sub = pc.filter(arr, pa.array(ok)) if not ok.all() else arr
        sub = sub.cast(pa.binary())
        offsets = np.frombuffer(sub.buffers()[1], dtype=np.int32)[sub.offset: sub.offset + len(sub) + 1]
        data = np.frombuffer(sub.buffers()[2], dtype=np.uint8)
        raw = data[offsets[0]: offsets[0] + 36 * len(sub)].reshape(-1, 36)
        h, l, v = uuid_bytes_to_u64(raw)
        hi[ok], lo[ok], valid[ok] = h, l, v
    return hi, lo, valid


def u64_to_uuid(hi: int, lo: int) -> str:
    h = f"{int(hi):016x}{int(lo):016x}"
    return f"{h[0:8]}-{h[8:12]}-{h[12:16]}-{h[16:20]}-{h[20:32]}"


def u64_pairs_to_uuid_strings(hi: np.ndarray, lo: np.ndarray) -> list[str]:
    return [u64_to_uuid(a, b) for a, b in zip(hi.tolist(), lo.tolist())]


def uuid_str_to_u64(s: str) -> tuple[int, int]:
    h = s.replace("-", "")
    return int(h[:16], 16), int(h[16:], 16)


# ---------------------------------------------------------------- text normalization
_FEAT_PAREN = re.compile(r"\s*[\(\[]\s*(feat\.?|ft\.?|featuring|with)\s[^\)\]]*[\)\]]", re.I)
_FEAT_TAIL = re.compile(r"\s+(feat\.?|ft\.?|featuring)\s.*$", re.I)
_PUNCT_RE = re.compile(r"[^\w\s]+", re.U)
_WS_RE = re.compile(r"\s+")


def strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def norm_text(s: str, drop_feat: bool = False) -> str:
    """Search/match normalization: accent + case folding, '&'->'and', apostrophes dropped,
    other punctuation -> space, optional removal of featured-artist credits
    ("(feat. X)", "(with X)", trailing "feat. X"). '&', ',' and 'x' are NOT treated as
    separators, so names such as "Simon & Garfunkel" or "Earth, Wind & Fire" stay intact."""
    if not s:
        return ""
    if drop_feat:
        s = _FEAT_PAREN.sub(" ", s)
        s = _FEAT_TAIL.sub("", s)
    s = strip_accents(s).lower()
    s = s.replace("&", " and ").replace("\u2019", "").replace("'", "").replace("`", "")
    s = _PUNCT_RE.sub(" ", s)
    return _WS_RE.sub(" ", s).strip()


def key_hash(artist_norm: str, title_norm: str) -> int:
    """Stable 64-bit hash of a normalized (artist, title) pair; used on both the
    ListenBrainz and MusicBrainz sides of the exact-match join."""
    import hashlib
    h = hashlib.blake2b((artist_norm + "\x1f" + title_norm).encode("utf-8"), digest_size=8).digest()
    return int.from_bytes(h, "big")


# ---------------------------------------------------------------- misc
def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w") as fh:
        json.dump(obj, fh, indent=2, default=_json_default)
    os.replace(tmp, path)


def _json_default(o):
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return None if np.isnan(o) else float(o)
    if isinstance(o, np.ndarray):
        return o.tolist()
    if isinstance(o, Path):
        return str(o)
    raise TypeError(type(o))


class Timer:
    def __init__(self, label: str):
        self.label = label

    def __enter__(self):
        self.t = time.time()
        print(f"[{time.strftime('%H:%M:%S')}] {self.label} ...", flush=True)
        return self

    def __exit__(self, *a):
        print(f"[{time.strftime('%H:%M:%S')}] {self.label} done in {time.time() - self.t:.1f}s", flush=True)


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)
