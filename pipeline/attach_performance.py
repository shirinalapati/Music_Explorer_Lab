#!/usr/bin/env python3
"""Attach measured bundle size and browser latency to findings.json (results/ and the served copy).

Inputs (any that exist):
  results/audit/bundle_audit.json   written by export_site.py (files, bytes, records)
  results/latency_local.json        web/scripts/measure-latency.mjs against the local production build
  results/latency_live.json         the same script against the GitHub Pages deployment
Run after measuring; it only rewrites the "performance" field, so no other result changes.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import RESULTS, SERVED, log  # noqa: E402

RUNS = [("latency_local.json", "Local production build (vite preview)"), ("latency_live.json", "GitHub Pages deployment")]


def summarize(path: Path, label: str) -> dict:
    r = json.loads(path.read_text())
    env = r["environment"]
    return {
        "label": label, "measuredUtc": r["measuredUtc"],
        "environment": f"{env['browser']} on {env['os']}, {env.get('cpu') or 'CPU'} ({env['cores']} cores)",
        "server": env["server"], "queries": r["search"]["queries"],
        "searchMedianMs": round(r["search"]["medianMs"]), "searchMaxMs": round(r["search"]["maxMs"]),
        "sets": r["recommend"]["sets"], "recColdMedianMs": round(r["recommend"]["coldMedianMs"]),
        "recColdMaxMs": round(r["recommend"]["coldMaxMs"]), "recWarmMedianMs": round(r["recommend"]["warmMedianMs"]),
    }


def main():
    b = RESULTS / "audit" / "bundle_audit.json"
    bundle = None
    if b.exists():
        a = json.loads(b.read_text())
        bundle = {"bytes": a["bytes"], "files": a["files"], "records": a["records"]}
    runs = [summarize(RESULTS / f, label) for f, label in RUNS if (RESULTS / f).exists()]
    perf = {"bundle": bundle, "runs": runs}
    for p in (RESULTS / "findings.json", SERVED / "data" / "v1" / "findings.json"):
        if not p.exists():
            continue
        f = json.loads(p.read_text())
        f["performance"] = perf
        txt = json.dumps(f, ensure_ascii=False, separators=(",", ":"), allow_nan=False) if "served" in p.parts else json.dumps(f, ensure_ascii=False, indent=1, allow_nan=False)
        p.write_text(txt)
        log(f"performance attached to {p}")
    log(json.dumps(perf, indent=1))


if __name__ == "__main__":
    main()
