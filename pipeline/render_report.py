#!/usr/bin/env python3
"""Render the final report from its editable source.

docs/report/report_template.md  (editable source; numbers are {{tokens}})
  -> docs/report/report.md       (numbers filled in from results/*.json)
  -> docs/report/report.html     (print stylesheet)
Then print the PDF with headless Chrome:
  cd web && node scripts/print-pdf.mjs file://$PWD/../docs/report/report.html ../docs/report/Music_Explorer_Report.pdf letter
"""
import json
import re
import sys
from pathlib import Path

import markdown

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import PUBLIC_URL, RESULTS, ROOT, log  # noqa: E402

REPORT = ROOT / "docs" / "report"


def j(rel, default=None):
    p = RESULTS / rel
    return json.loads(p.read_text()) if p.exists() else default


def n(x):
    return f"{int(round(x)):,}"


def p2(x):
    return f"{x * 100:.2f}%"


def tokens() -> dict:
    ab, ca, lb = j("audit/ab_features_audit.json"), j("audit/catalog_audit.json"), j("audit/lb_match_audit.json")
    fa, na, ta = j("audit/features_audit.json"), j("audit/neighbors_audit.json"), j("audit/tables_audit.json")
    ev, fi, pr, snap = j("eval/evaluation.json"), j("findings.json"), j("probes.json"), j("demo_snapshot.json", {})
    ev1 = j("eval/evaluation_run1_with_placeholders.json")
    exv = j("examples_verified.json", [])
    T = {"url": PUBLIC_URL, "repo": "https://github.com/shirinalapati/Music_Explorer_Lab"}
    tc = fa["tier_counts"]
    N = fa["served_entries"]
    T.update(catalog_n=n(N), seedable_n=n(tc["seedable"]), seedable_pct=f"{tc['seedable'] / N:.0%}", audio_n=n(tc["audio"]), colisten_n=n(tc["colisten"]),
             tags_n=n(tc["tags"]), lookup_n=n(tc["lookup_only"]), noseed_n=n(N - tc["seedable"]), recent_n=n(fa["recent_2023plus_seedable"]), recent_total=n(fa["recent_2023plus_total"]),
             not_served_audio=n(fa["audio_candidates_not_selected"]), placeholders_n=n(fa.get("excluded_placeholder_entries", 0)),
             vgroups_full=n(fa["catalog_version_groups"]),
             vgroups_clean=n(fa["catalog_version_groups"] - fa.get("excluded_placeholder_entries", 0)))
    T.update(mb_total=n(ca["mb_recordings_total"]), universe_n=n(ca["recordings_in_universe"]), vgroups_n=n(ca["version_groups"]),
             collapsed_n=n(ca["redundant_editions_collapsed"]), isrc_merges=n(ca["song_groups_merged_by_isrc"]), song_groups=n(ca["song_groups"]),
             ab_subs=n(ab["rows"]["lowlevel"]), ab_mbids=n(ab["distinct_mbids"]), ab_after_merge=n(ca["ab_recordings_after_merge_dedup"]),
             ab_via_merge=n(ca["ab_match_via_merge_redirect"]), ab_deleted=n(ca["ab_unmatched_deleted"]), ab_multi=n(ab["mbids_multi_submission"]),
             tempo_disagree=n(ab["tempo_disagree_mbids"]), links_n=n(ca["groups_with_direct_listening_link"]))
    m = lb["match"]
    T.update(lb_kept=n(lb["kept_listens"]), lb_users=n(lb["users_with_matched_listens"]), lb_match=f"{lb['match_rate']:.1%}", lb_dumps=str(len(lb["dumps"])),
             lb_start=lb["window_first_listen_utc"][:10], lb_end=lb["window_last_listen_utc"][:10], lb_unmatched=n(m["unmatched"]),
             lb_via_mbid=n(m["via_client_mbid"]), lb_via_key=n(m["via_key_artist_credit"] + m["via_key_first_artist"]),
             lb_versions=n(lb["version_groups_listened"]), lb_5plus=n(lb["version_groups_with_5plus_listeners"]),
             amb_keys=n(ca["lb_key_resolution"].get("artist_credit/ambiguous", 0) + ca["lb_key_resolution"].get("first_artist/ambiguous", 0)))
    lm = na["lists_by_method"]
    T.update(nb_audio=n(lm.get("1", 0)), nb_colisten=n(lm.get("2", 0)), nb_hybrid=n(lm.get("3", 0)), nb_tags=n(lm.get("4", 0)), nb_none=n(lm.get("0", 0)))
    models = {mm["model"]: mm for mm in ev["test"]["models"]}
    dm = ev["test"]["default_model"]
    for k, mm in models.items():
        T[f"{k}_recall"] = p2(mm["recall"]); T[f"{k}_lo"] = p2(mm["recallLo"]); T[f"{k}_hi"] = p2(mm["recallHi"])
        T[f"{k}_ndcg"] = f"{mm['ndcg']:.4f}"; T[f"{k}_div"] = f"{mm['artistDiversity']:.2f}"; T[f"{k}_cov"] = f"{mm['coverage'] * 100:.1f}%"
        T[f"{k}_label"] = mm["label"]
    T.update(default_model=dm, default_label=models[dm]["label"], default_recall=p2(models[dm]["recall"]), default_lo=p2(models[dm]["recallLo"]),
             default_hi=p2(models[dm]["recallHi"]), default_cov=f"{models[dm]['coverage'] * 100:.1f}%", default_div=f"{models[dm]['artistDiversity']:.2f}",
             test_users=n(ev["test"]["users"]), relevant_median=f"{ev['test']['relevant_per_user_median']:.0f}")
    pt = ev["primary_test"]
    T.update(p_value=f"{pt['p_value']:.3f}", W=f"{pt['wilcoxon_W']:,.0f}", mean_diff=f"{pt['mean_difference'] * 100:+.2f}",
             mean_diff_lo=f"{pt['mean_difference_ci95'][0] * 100:+.2f}", mean_diff_hi=f"{pt['mean_difference_ci95'][1] * 100:+.2f}",
             rbc=f"{pt['rank_biserial']:.3f}", wins=n(pt["wins"]), losses=n(pt["losses"]), ties=n(pt["ties"]), nonzero=n(pt["n_nonzero_pairs"]),
             tie_share=f"{pt['ties'] / pt['n_users']:.0%}", significant=("significant" if pt["p_value"] < 0.05 else "not significant"),
             test_conclusion=fi["test"]["conclusion"] if fi.get("test") else "")
    val = ev["validation"]
    T.update(val_users=n(val["users"]), svd_k=str(val["chosen"]["svd_k"]), val_best_ndcg=f"{max(v['ndcg'] for v in val['svd'].values()):.4f}",
             val_hybrid_best=f"{max(v['ndcg'] for v in val['hybrid'].values()):.4f}", val_audio_ndcg=f"{val['audio']['ndcg']:.4f}")
    bs = {b["level"]: b for b in ev["by_support"]}
    lv = list(bs.values())
    T.update(sup_all_users=n(lv[0]["users"]), sup_all_recall=p2(lv[0]["recall"]), sup_all_base=p2(lv[0]["baseline"]),
             sup_some_users=n(lv[1]["users"]), sup_some_recall=p2(lv[1]["recall"]), sup_some_base=p2(lv[1]["baseline"]),
             sup_none_users=n(lv[2]["users"]), sup_none_recall=p2(lv[2]["recall"]), sup_none_base=p2(lv[2]["baseline"]))
    tp = ev["tradeoff"]["points"]
    T.update(tr_users=n(ev["tradeoff"]["users"]), tr0_recall=p2(tp[0]["recall"]), tr1_recall=p2(tp[-1]["recall"]), tr0_art=f"{tp[0]['artists']:.1f}",
             tr1_art=f"{tp[-1]['artists']:.1f}", tr0_sim=f"{tp[0]['intraSim']:.2f}", tr1_sim=f"{tp[-1]['intraSim']:.2f}",
             trmid_recall=p2(tp[2]["recall"]), trmid_art=f"{tp[2]['artists']:.1f}", trmid_sim=f"{tp[2]['intraSim']:.2f}")
    gt = fi.get("genreTest") or {}
    T.update(genre_H=f"{gt.get('H', 0):,.0f}", genre_eps=f"{gt.get('epsilon2', 0):.3f}", genre_n=n(gt.get("n", 0)), genre_groups=str(gt.get("groups", "")),
             genre_eps_artist=f"{gt.get('artist_level', {}).get('epsilon2', 0):.3f}", genre_n_artist=n(gt.get("artist_level", {}).get("n", 0)),
             decade_eps=f"{gt.get('decade', {}).get('epsilon2', 0):.3f}", decade_H=f"{gt.get('decade', {}).get('H', 0):,.0f}")
    figs = {f["id"]: f for f in fi["figures"]}
    for k, f in figs.items():
        T[f"fig_{k}_insight"] = f["insight"]
    d = ta.get("descriptive", {})
    fd = {f["key"]: f for f in d.get("features", [])}
    if "bpm" in fd:
        T.update(bpm_median=f"{fd['bpm']['median']:.0f}", bpm_q1=f"{fd['bpm']['q1']:.0f}", bpm_q3=f"{fd['bpm']['q3']:.0f}", bpm_min=f"{fd['bpm']['min']:.0f}",
                 bpm_max=f"{fd['bpm']['max']:.0f}", feat_n=n(fd["bpm"]["n"]))
    if d:
        T.update(minor_pct=f"{d['key_mode']['minor'] / d['key_mode']['n']:.0%}", year_median=f"{d['year']['median']:.0f}",
                 year_q1=f"{d['year']['q1']:.0f}", year_q3=f"{d['year']['q3']:.0f}", listens_median=f"{d['users']['listens_median']:.0f}",
                 listens_q3=f"{d['users']['listens_q3']:.0f}", listens_max=n(d["users"]["listens_max"]), listeners_p99=f"{d['listeners']['p99']:.0f}",
                 listeners_max=n(d["listeners"]["max"]))
    rows = pr["rows"]
    T.update(probes_n=str(len(rows)), probes_found=str(sum(1 for r in rows if not r["found"].startswith("not in"))),
             probes_usable=str(sum(1 for r in rows if r["usable"])))
    pb = {r["query"].split(" — ")[0]: r for r in rows}
    for key, name in (("Take Five", "takefive"), ("BIRDS OF A FEATHER", "birds"), ("Hurt", "hurt"), ("Smells Like Teen Spirit", "teen")):
        r = pb.get(key)
        T[f"probe_{name}_top3"] = "; ".join(r.get("top3") or []) if r else "—"
        T[f"probe_{name}_tier"] = r["tier"] if r else "—"
    if snap:
        T.update(snap_seeds=" · ".join(f"“{x['title']}” — {x['artist']}" for x in snap["seeds"]), snap_entered=str(snap["entered"]),
                 snap_art0=str(snap["artistsClosest"]), snap_art1=str(snap["artistsVaried"]), snap_variety=str(snap["variety"]))
        c0 = snap["closest"][0]
        T.update(snap_first=f"“{c0['title']}” — {c0['artist']}", snap_first_matched=c0["matched"], snap_first_close=f"{c0['closeness']:.2f}",
                 snap_first_evidence=c0["evidence"])
        def snap_row(i, r):
            year = f" ({r['year']})" if r.get("year") else ""
            return f"{i + 1}. “{r['title']}” — {r['artist']}{year} · closest to “{r['matched'].split(' — ')[0]}” ({r['closeness']:.2f}, {r['evidence']})"
        T["snap_list"] = "\n".join(snap_row(i, r) for i, r in enumerate(snap["closest"]))
    if len(exv) == 2:
        ov = exv[0]["verified"].get("overlap_with_other_set")
        # the note reads "<description>. <Title — Artist · Title — Artist · ...>": keep the seed list
        seeds_text = next((part for part in reversed(exv[1]["note"].split(". ")) if " — " in part), exv[1]["note"])
        T.update(ex_overlap="no songs" if ov == 0 else f"{n(ov)} song{'s' if ov != 1 else ''}", ex2_label=exv[1]["label"],
                 ex2_seeds=seeds_text, ex2_first3="; ".join(exv[1]["verified"]["first3"]))
    lo = ta["examples"].get("lookup_only") or []
    T["lookup_example"] = f"“{lo[0]['name']}” — {lo[0]['credit']}" if lo else "—"
    ph = ta["examples"].get("placeholders_excluded") or []
    T["placeholder_example"] = (f"“{ph[0]['name']}” credited to {ph[0]['credit']} ({n(ph[0]['n_member_recordings'])} unrelated recordings)") if ph else "—"
    perf = fi.get("performance") or {}
    b = perf.get("bundle")
    T["bundle_text"] = (f"{n(b['records'])} entries as {n(b['files'])} static files ({b['bytes'] / 1e6:,.0f} MB)") if b else "see the Findings page"
    runs = perf.get("runs") or []
    live = next((r for r in runs if "Pages" in r["label"]), runs[-1] if runs else None)
    T["latency_text"] = (f"Measured in Chrome against the {live['label'] if live['label'].startswith('GitHub') else live['label'][0].lower() + live['label'][1:]} ({live['queries']} searches, {live['sets']} favorite sets, {live['measuredUtc'][:10]}): "
                         f"search median {n(live['searchMedianMs'])} ms (including the 120 ms pause after typing); recommendations median {n(live['recColdMedianMs'])} ms the first time and "
                         f"{n(live['recWarmMedianMs'])} ms when repeated.") if live else "Latency is reported on the Findings page."
    if ev1:
        m1 = {mm["model"]: mm for mm in ev1["test"]["models"]}
        T.update(run1_default=p2(m1[ev1["test"]["default_model"]]["recall"]), run1_base=p2(m1["M0"]["recall"]), run1_p=f"{ev1['primary_test']['p_value']:.3f}")
    T["built"] = fi["builtUtc"][:10]
    return T


CSS = """
@page { size: Letter; }
body { font-family: Georgia, 'Times New Roman', serif; font-size: 10.6pt; line-height: 1.42; color: #1b1f27; max-width: 7.0in; margin: 0 auto; }
h1 { font-family: Inter, Helvetica, Arial, sans-serif; font-size: 21pt; margin: 0 0 4pt; color: #14213d; }
h2 { font-family: Inter, Helvetica, Arial, sans-serif; font-size: 13.5pt; margin: 16pt 0 5pt; color: #14213d; border-bottom: 1px solid #d6dae2; padding-bottom: 2pt; break-after: avoid; }
h3 { font-family: Inter, Helvetica, Arial, sans-serif; font-size: 11pt; margin: 11pt 0 3pt; color: #14213d; break-after: avoid; }
p { margin: 0 0 6pt; } ul, ol { margin: 0 0 6pt; padding-left: 18pt; } li { margin: 1pt 0; }
.byline { font-family: Inter, Helvetica, Arial, sans-serif; color: #4b5565; font-size: 10pt; margin-bottom: 10pt; }
table { border-collapse: collapse; width: 100%; font-size: 9pt; margin: 4pt 0 8pt; break-inside: avoid; font-family: Inter, Helvetica, Arial, sans-serif; }
th, td { border-bottom: 1px solid #dfe3ea; padding: 2.5pt 5pt; text-align: left; vertical-align: top; }
th { background: #f1f3f7; font-weight: 650; }
img { max-width: 100%; display: block; margin: 4pt auto 2pt; }
p:has(> img) { break-inside: avoid; margin-bottom: 2pt; }
em.cap, .cap { display: block; font-size: 8.8pt; color: #4b5565; font-style: normal; margin: 0 0 9pt; text-align: left; }
code { font-size: 8.8pt; background: #f4f5f8; padding: 0 2pt; border-radius: 2pt; }
a { color: #0b5394; text-decoration: none; }
blockquote { margin: 4pt 0 8pt; padding: 4pt 10pt; border-left: 3px solid #e8743b; background: #fbf4ef; }
.pb { break-before: page; }
h1, h2, h3, p:has(+ ul), p:has(+ ol), p:has(+ table) { break-after: avoid; }
li, tr, img { break-inside: avoid; }
"""


def blank_line_before_lists(md: str) -> str:
    """Python-Markdown only starts a list after a blank line; the template writes lists right under their lead-in."""
    out, in_list, prev_blank = [], False, True
    for line in md.split("\n"):
        is_item = re.match(r"^\s*([-*]|\d+\.)\s", line) is not None
        if not line.strip():
            in_list = False
        elif is_item:
            if not in_list and not prev_blank and not out[-1].lstrip().startswith(("|", "<")):
                out.append("")
            in_list = True
        out.append(line)
        prev_blank = not line.strip()
    return "\n".join(out)


def main():
    T = tokens()
    src = (REPORT / "report_template.md").read_text()
    missing = sorted(set(re.findall(r"\{\{(\w+)\}\}", src)) - set(T))
    if missing:
        raise SystemExit(f"report_template.md uses unknown tokens: {missing}")
    md = re.sub(r"\{\{(\w+)\}\}", lambda m: str(T[m.group(1)]), src)
    (REPORT / "report.md").write_text("<!-- Generated from report_template.md by pipeline/render_report.py; edit the template. -->\n\n" + md)
    body = markdown.markdown(blank_line_before_lists(md), extensions=["tables", "attr_list", "md_in_html", "sane_lists"])
    html = (f"<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'><title>Music Explorer — Final Report</title><style>{CSS}</style></head>"
            f"<body>{body}</body></html>")
    (REPORT / "report.html").write_text(html)
    words = len(re.sub(r"<[^>]+>", " ", body).split())
    log(f"wrote docs/report/report.md and report.html ({words:,} words)")


if __name__ == "__main__":
    main()
