#!/usr/bin/env python3
"""Download and reduce a bounded, dated window of ListenBrainz incremental listens dumps.

Each daily dump (~0.7 GB zstd JSON) is streamed through ingest_lb_day.py; nothing bulky is stored.
Usage: run_lb_window.py [--max-days 14] [--workers 3]
"""
import argparse
import json
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
BASE = "https://data.metabrainz.org/pub/musicbrainz/listenbrainz/incremental/"
OUT = ROOT / "data/interim/lb"
PY = sys.executable


def list_dumps():
    html = requests.get(BASE, timeout=60).text
    dirs = sorted(set(re.findall(r'href="(listenbrainz-dump-(\d+)-(\d{8})-(\d{6})-incremental)/"', html)), key=lambda x: int(x[1]))
    out = []
    for d, num, day, hms in dirs:
        listing = requests.get(BASE + d + "/", timeout=60).text
        m = re.search(r'href="(listenbrainz-listens-dump-[^"]+\.tar\.zst)">[^<]*</a>\s+\S+ \S+\s+(\S+)', listing)
        if not m:
            continue
        size = m.group(2)
        mb = float(size[:-1]) * {"K": 1e-3, "M": 1, "G": 1e3}.get(size[-1], 1e-6) if size[-1] in "KMG" else float(size) / 1e6
        out.append({"dir": d, "id": num, "date": day, "file": m.group(1), "size_mb": mb,
                    "url": BASE + d + "/" + m.group(1)})
    return out


def run(d):
    path = OUT / f"day_{d['id']}.parquet"
    if path.exists() and (OUT / f"day_{d['id']}.json").exists():
        return d["id"], "cached"
    log = open(ROOT / f"logs/lb_{d['id']}.log", "w")
    cmd = (f"set -o pipefail; {PY} pipeline/fetch_stream.py --sha-out data/raw/checksums/lb_{d['id']}.json '{d['url']}' "
           f"| zstd -dc | {PY} pipeline/ingest_lb_day.py --dump-id {d['id']}")
    rc = subprocess.call(["bash", "-c", cmd], cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
    return d["id"], "ok" if rc == 0 else f"failed rc={rc}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-days", type=int, default=14)
    ap.add_argument("--workers", type=int, default=3)
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    dumps = [d for d in list_dumps() if d["size_mb"] > 50]
    dumps = dumps[-args.max_days:]
    (ROOT / "data/raw/checksums").mkdir(parents=True, exist_ok=True)
    json.dump(dumps, open(OUT / "window_dumps.json", "w"), indent=2)
    print(f"{len(dumps)} daily dumps selected: {dumps[0]['date']} .. {dumps[-1]['date']}", flush=True)
    t0 = time.time()
    with ThreadPoolExecutor(args.workers) as ex:
        for did, status in ex.map(run, dumps):
            print(f"[{time.strftime('%H:%M:%S')}] dump {did}: {status} ({time.time()-t0:.0f}s)", flush=True)


if __name__ == "__main__":
    main()
