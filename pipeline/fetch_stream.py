#!/usr/bin/env python3
"""Resumable HTTP streamer: writes a remote file to stdout without storing it.

Bulk dumps (several GB) do not fit on the build machine, so every ingest
script reads them as a stream:  fetch_stream.py URL | zstd -dc | parser.py

If the connection drops, the fetcher reconnects with an HTTP Range request
from the last byte received, so downstream decompressors never notice.
The SHA-256 of the full byte stream is computed on the fly and written to
--sha-out so it can be compared with the publisher's checksum file.
"""
import argparse
import hashlib
import json
import sys
import time

import requests

CHUNK = 1 << 20


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("url")
    ap.add_argument("--sha-out", required=True, help="JSON file receiving size + sha256")
    ap.add_argument("--retries", type=int, default=60)
    ap.add_argument("--max-bytes", type=int, default=0, help="stop after N bytes (pilot runs)")
    args = ap.parse_args()

    out = sys.stdout.buffer
    sha = hashlib.sha256()
    offset = 0
    total = None
    failures = 0
    started = time.time()
    session = requests.Session()
    session.headers["User-Agent"] = "music-explorer-student-build/1.0 (bulk dump download)"

    while True:
        headers = {"Range": f"bytes={offset}-"} if offset else {}
        try:
            with session.get(args.url, headers=headers, stream=True, timeout=(30, 120)) as r:
                if offset and r.status_code != 206:
                    raise RuntimeError(f"server ignored Range (status {r.status_code})")
                r.raise_for_status()
                if total is None:
                    if r.status_code == 200:
                        total = int(r.headers.get("Content-Length", 0)) or None
                    else:  # 206 on first request should not happen, but handle it
                        cr = r.headers.get("Content-Range", "")
                        total = int(cr.split("/")[-1]) if "/" in cr else None
                for chunk in r.iter_content(CHUNK):
                    if not chunk:
                        continue
                    if args.max_bytes and offset + len(chunk) > args.max_bytes:
                        chunk = chunk[: args.max_bytes - offset]
                    out.write(chunk)
                    sha.update(chunk)
                    offset += len(chunk)
                    if offset // (256 << 20) != (offset - len(chunk)) // (256 << 20):
                        el = time.time() - started
                        pct = f"{100*offset/total:.1f}%" if total else "?"
                        sys.stderr.write(f"[fetch] {offset/1e9:.2f} GB ({pct}) {offset/1e6/max(el,1):.2f} MB/s\n")
                        sys.stderr.flush()
                    if args.max_bytes and offset >= args.max_bytes:
                        break
            if args.max_bytes and offset >= args.max_bytes:
                break
            if total is None or offset >= total:
                break
            raise RuntimeError(f"stream ended early at {offset}/{total}")
        except (requests.RequestException, RuntimeError, ConnectionError) as exc:
            failures += 1
            sys.stderr.write(f"[fetch] {args.url} error at byte {offset}: {exc!r} (retry {failures})\n")
            if failures > args.retries:
                raise
            time.sleep(min(60, 5 * failures))
            continue
        except BrokenPipeError:
            return 1

    out.flush()
    info = {
        "url": args.url,
        "bytes": offset,
        "content_length": total,
        "sha256": sha.hexdigest() if not args.max_bytes else None,
        "complete": (total is None or offset == total) and not args.max_bytes,
        "reconnects": failures,
        "seconds": round(time.time() - started, 1),
        "finished_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    with open(args.sha_out, "w") as fh:
        json.dump(info, fh, indent=2)
    sys.stderr.write(f"[fetch] done {json.dumps(info)}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
