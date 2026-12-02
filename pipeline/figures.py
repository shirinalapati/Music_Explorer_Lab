#!/usr/bin/env python3
"""Static figures (PNG + PDF) and results/findings.json (numbers, chart specs and text for the site,
the slides and the report). Every number here is computed from pipeline outputs.

Figures, in order:
  1 funnel      coverage funnel (distinct recordings at each cleaning step)
  2 tempo       distribution of a measured feature (tempo)
  3 dance_tempo two-feature relationship with density (tempo x danceability)
  4 genre       genre comparison with n and 95% bootstrap CIs (pre-registered exploratory test)
  5 models      baseline vs models on the held-out test (Recall@10, 95% CIs)
  6 tradeoff    what variety costs (Recall@10 and similarity among picks, by variety setting; small multiples)
  7 era         tempo (pre-registered exploratory) and loudness consistency by release decade (n, 95% CIs)
Colors: Okabe-Ito blue #0072b2 (series), vermillion #d55e00 (emphasis), gray #8a93a3 (context);
validated with the dataviz palette checker (CVD and contrast).
"""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import polars as pl  # noqa: E402
from scipy.stats import kruskal  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import PROCESSED, RESULTS, log, write_json  # noqa: E402

BLUE, VERM, GRAY, INK, MUTED, GRID = "#0072b2", "#d55e00", "#8a93a3", "#1b2333", "#545e70", "#e2e5eb"
FIG = RESULTS / "figures"
RNG = np.random.default_rng(133)
QUESTION = ("When I name several songs I like, which other songs are good candidates, what makes them similar, "
            "and what do I trade for more variety?")

plt.rcParams.update({
    "font.family": ["Helvetica Neue", "Helvetica", "Arial", "DejaVu Sans"], "font.size": 11, "axes.edgecolor": MUTED,
    "axes.labelcolor": INK, "xtick.color": MUTED, "ytick.color": MUTED, "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.8, "axes.axisbelow": True, "axes.titleweight": "bold",
    "axes.titlesize": 13, "axes.titlelocation": "left", "figure.dpi": 100, "savefig.dpi": 200, "savefig.bbox": "tight",
})


def fmt(n):
    return f"{int(n):,}"


def save(fig, name):
    FIG.mkdir(parents=True, exist_ok=True)
    fig.savefig(FIG / f"{name}.png")
    fig.savefig(FIG / f"{name}.pdf")
    plt.close(fig)
    return f"results/figures/{name}.png"


def boot_median(x, B=1000):
    x = np.asarray(x)
    if len(x) == 0:
        return np.nan, np.nan, np.nan
    meds = np.array([np.median(x[RNG.integers(0, len(x), len(x))]) for _ in range(B)])
    return float(np.median(x)), float(np.percentile(meds, 2.5)), float(np.percentile(meds, 97.5))


def axis_style(title=None, x=None, y=None, **extra):
    d = {"xaxis": {"title": {"text": x}, "gridcolor": GRID, "zeroline": False}, "yaxis": {"title": {"text": y}, "gridcolor": GRID, "zeroline": False},
         "showlegend": False, "hovermode": "closest"}
    for k, v in extra.items():
        if isinstance(v, dict) and k in d:
            d[k].update(v)
        else:
            d[k] = v
    return d



def test_conclusion(pt) -> str:
    """Plain-language reading of the pre-registered test; the Wilcoxon p-value decides, the rest explains."""
    lo, hi = pt["mean_difference_ci95"]
    tie_share = pt["ties"] / pt["n_users"] if pt["n_users"] else 0
    if pt["p_value"] < 0.05:
        head = ("The default model recovers significantly more held-out songs than the popularity baseline."
                if pt["mean_difference"] > 0 else "The popularity baseline recovers significantly more held-out songs than the default model.")
    else:
        head = f"Not statistically significant: the pre-registered Wilcoxon test gives p = {pt['p_value']:.3f}, above α = 0.05."
    detail = (f" {tie_share:.0%} of listeners get the same score from both methods (usually zero hits). Among the rest, "
              f"{pt['wins']:,} do better with the default and {pt['losses']:,} do better with the baseline.")
    if pt["p_value"] >= 0.05 and lo > 0:
        detail += (f" The bootstrap interval for the mean difference ({lo*100:+.2f} to {hi*100:+.2f} points) is above zero, "
                   "so the default's wins are larger on average. Still, because wins and losses are close to even, this is at most a small, inconsistent advantage.")
    return head + detail


def main():
    j = lambda p: json.loads((RESULTS / "audit" / p).read_text())  # noqa: E731
    ab, ca, fa, lb = j("ab_features_audit.json"), j("catalog_audit.json"), j("features_audit.json"), j("lb_match_audit.json")
    ev = json.loads((RESULTS / "eval" / "evaluation.json").read_text())
    na = j("neighbors_audit.json")
    s = pl.read_parquet(PROCESSED / "served.parquet")
    fm = json.loads((PROCESSED / "feature_meta.json").read_text())
    nb = np.load(PROCESSED / "nbr_final.npz")
    N = s.height
    seedable = int(len(nb["src"]))
    tiers = s["tier"].to_numpy()
    audio = s.filter(pl.col("has_audio"))
    figs = []

    # ------------------------------------------------------------------ 1 funnel
    subs = ab["rows"]["rhythm"]
    steps = [
        ("AcousticBrainz submissions (raw rows, not songs)", subs),
        ("Distinct recording IDs measured", ab.get("distinct_mbids", ca["ab_distinct_mbids"])),
        ("Still in MusicBrainz after following merges", ca["ab_recordings_after_merge_dedup"]),
        ("Distinct versions with audio (re-releases collapsed)", ca["catalog_full_with_audio"]),
        ("Served with measured audio (popularity budget)", int((tiers & 1 > 0).sum())),
    ]
    labels = [a for a, _ in steps][::-1]
    vals = [b for _, b in steps][::-1]
    fig, ax = plt.subplots(figsize=(8.6, 3.8))
    ax.barh(labels, vals, color=[BLUE] * (len(vals) - 1) + [GRAY], height=0.62)
    ax.set_xscale("log")
    ax.set_xlim(1e5, 1e8)
    for i, v in enumerate(vals):
        ax.text(v * 1.08, i, fmt(v), va="center", color=INK, fontsize=10)
    ax.set_title("From raw measurements to distinct recordings")
    ax.set_xlabel("Count (log scale)")
    ax.grid(axis="y", visible=False)
    f1 = save(fig, "fig1_funnel")
    drop_dead = ca["ab_unmatched_deleted"]
    figs.append(dict(
        id="funnel", n=1, title="From raw measurements to distinct recordings", file=f1,
        question="How much of the raw data survives cleaning, and what does the catalog actually count?",
        insight=(f"{fmt(subs)} AcousticBrainz submissions describe only {fmt(steps[1][1])} distinct recordings; "
                 f"{fmt(drop_dead)} of those IDs no longer exist in MusicBrainz, and collapsing re-releases leaves "
                 f"{fmt(steps[3][1])} distinct versions with audio. The site serves {fmt(N)} entries, {fmt(steps[4][1])} of them with audio."),
        why=f"A horizontal funnel reads top to bottom like the cleaning steps; a log axis keeps the {subs/1e6:.0f}-million first step and the final catalog on one chart.",
        alt=("Horizontal bar chart on a log scale. " + "; ".join(f"{a}: {fmt(b)}" for a, b in steps) + "."),
        misleading=f"The log scale makes the drop from submissions to recordings look smaller than it is: {1 - steps[1][1] / subs:.0%} of the rows are repeat measurements of recordings already counted.",
        data=[{"type": "bar", "orientation": "h", "y": labels, "x": vals, "marker": {"color": [BLUE] * (len(vals) - 1) + [GRAY]},
               "text": [fmt(v) for v in vals], "textposition": "outside", "hovertemplate": "%{y}: %{x:,}<extra></extra>", "cliponaxis": False}],
        layout=axis_style(x="Count (log scale)", xaxis={"type": "log", "range": [5, 8.3], "dtick": 1}, margin={"l": 20, "r": 90, "t": 10, "b": 50}),
        table={"columns": ["Step", "Count"], "rows": [[a, int(b)] for a, b in steps]},
    ))

    # ------------------------------------------------------------------ 2 tempo distribution
    bpm = audio["bpm"].cast(pl.Float64).to_numpy() / 100
    bpm = bpm[~np.isnan(bpm)]
    edges = np.arange(40, 222, 3)
    cnt, _ = np.histogram(bpm, bins=edges)
    med = float(np.median(bpm))
    peak = float(edges[np.argmax(cnt)] + 1.5)
    fig, ax = plt.subplots(figsize=(8.6, 3.6))
    ax.bar(edges[:-1], cnt, width=2.6, align="edge", color=BLUE)
    ax.axvline(med, color=VERM, lw=2)
    ax.text(med + 2, cnt.max() * 0.95, f"median {med:.0f} BPM", color=INK)
    ax.set_title("Tempo of served recordings with measured audio")
    ax.set_xlabel("Estimated tempo (BPM, 3-BPM bins)")
    ax.set_ylabel("Recordings")
    f2 = save(fig, "fig2_tempo")
    lo_share = float((bpm < 90).mean())
    figs.append(dict(
        id="tempo", n=2, title="Tempo of served recordings with measured audio", file=f2,
        question="What does a measured feature look like across the catalog?",
        insight=(f"Tempo estimates for {fmt(len(bpm))} recordings peak around {peak:.0f} BPM (median {med:.0f}); {lo_share:.0%} are below 90 BPM. "
                 f"Repeat measurements of the same recording disagreed by more than 4% for {fmt(ab['tempo_disagree_mbids'])} of "
                 f"{fmt(ab['distinct_mbids'])} recordings ({ab['tempo_disagree_mbids'] / ab['distinct_mbids']:.0%}), so tempo is compared on a log scale, "
                 "where a song at 70 BPM and one at 140 BPM are a fixed step apart rather than 70 BPM apart."),
        why="A histogram shows the shape (peaks, skew and tails) that a single average would hide.",
        alt=f"Histogram of tempo from 40 to 220 BPM for {fmt(len(bpm))} recordings, peaking near {peak:.0f} BPM with median {med:.0f} BPM.",
        misleading="These are algorithmic estimates, not ground truth: a peak at a tempo could reflect the estimator's preferences, not music being made at that tempo.",
        data=[{"type": "bar", "x": (edges[:-1] + 1.5).tolist(), "y": cnt.tolist(), "width": 2.6, "marker": {"color": BLUE},
               "hovertemplate": "%{x} BPM: %{y:,} recordings<extra></extra>"}],
        layout=axis_style(x="Estimated tempo (BPM)", y="Recordings", shapes=[{"type": "line", "x0": med, "x1": med, "yref": "paper", "y0": 0, "y1": 1,
                                                                                "line": {"color": VERM, "width": 2}}],
                          annotations=[{"x": med, "yref": "paper", "y": 1, "text": f"median {med:.0f}", "showarrow": False, "xanchor": "left", "yanchor": "top"}]),
        table={"columns": ["Tempo bin (BPM)", "Recordings"], "rows": [[f"{int(a)}–{int(a)+3}", int(c)] for a, c in zip(edges[:-1], cnt)]},
    ))

    # ------------------------------------------------------------------ 3 tempo x danceability density
    d = audio.select([(pl.col("bpm").cast(pl.Float64) / 100).alias("bpm"), (pl.col("danceability").cast(pl.Float64) / 10000).alias("dance")]).drop_nulls()
    x, y = d["bpm"].to_numpy(), d["dance"].to_numpy()
    xe = np.arange(50, 211, 4)
    ye = np.round(np.arange(0.4, 2.01, 0.04), 2)
    H, _, _ = np.histogram2d(x, y, bins=[xe, ye])
    fig, ax = plt.subplots(figsize=(8.6, 4.2))
    m = ax.pcolormesh(xe, ye, np.log10(H.T + 1), cmap="Blues", shading="flat")
    cb = fig.colorbar(m, ax=ax, pad=0.02)
    cb.set_label("Recordings per cell (log10 of count + 1)")
    bins_mid = (xe[:-1] + xe[1:]) / 2
    medd = [np.median(y[(x >= a) & (x < b)]) if ((x >= a) & (x < b)).sum() >= 200 else np.nan for a, b in zip(xe[:-1], xe[1:])]
    ax.plot(bins_mid, medd, color=VERM, lw=2, label="Median danceability")
    ax.legend(loc="upper right", frameon=False)
    ax.grid(False)
    ax.set_title("Tempo vs danceability score (density)")
    ax.set_xlabel("Estimated tempo (BPM)")
    ax.set_ylabel("Danceability score (Essentia)")
    f3 = save(fig, "fig3_dance_tempo")
    medd_a = np.array(medd)
    k = int(np.nanargmax(medd_a))
    hx, hy = np.unravel_index(int(np.argmax(H)), H.shape)
    rho = float(pl.DataFrame({"x": x, "y": y}).select(pl.corr("x", "y", method="spearman")).item())
    figs.append(dict(
        id="dance_tempo", n=3, title="Tempo vs danceability score (density)", file=f3,
        question="Do two measured features move together?",
        insight=(f"Across {fmt(len(x))} recordings the danceability score is highest around {bins_mid[k]:.0f} BPM (median {medd_a[k]:.2f}) "
                 f"and lower for slow and very fast tempos: the relationship is curved, not a straight line (Spearman ρ = {rho:.2f}). "
                 "That's one reason the model uses several features instead of tempo alone."),
        why="With hundreds of thousands of points a scatter plot would be a solid blob; a density grid with a median line shows where most songs sit and the trend.",
        alt=(f"Heat map of tempo (50 to 210 BPM) against danceability score (0.4 to 2.0); the densest cell is around {xe[hx]:.0f} to {xe[hx + 1]:.0f} BPM "
             f"and a score of {ye[hy]:.2f} to {ye[hy + 1]:.2f}; the median line peaks at about {bins_mid[k]:.0f} BPM."),
        misleading="The danceability score is an algorithm's measure of rhythmic regularity, not people's opinion of how danceable a song is.",
        data=[{"type": "heatmap", "x": bins_mid.tolist(), "y": ((ye[:-1] + ye[1:]) / 2).round(3).tolist(), "z": np.log10(H.T + 1).round(3).tolist(),
               "colorscale": "Blues", "colorbar": {"title": {"text": "log10(n+1)"}}, "hovertemplate": "%{x} BPM, %{y}: log10(n+1)=%{z}<extra></extra>"},
              {"type": "scatter", "mode": "lines", "x": bins_mid.tolist(), "y": [None if np.isnan(v) else round(float(v), 3) for v in medd],
               "line": {"color": VERM, "width": 2}, "name": "Median", "hovertemplate": "%{x} BPM: median %{y}<extra></extra>"}],
        layout=axis_style(x="Estimated tempo (BPM)", y="Danceability score"),
        table={"columns": ["Tempo bin (BPM)", "Recordings", "Median danceability"],
               "rows": [[f"{int(a)}–{int(b)}", int(((x >= a) & (x < b)).sum()), None if np.isnan(v) else round(float(v), 3)] for a, b, v in zip(xe[:-1], xe[1:], medd)]},
    ))

    # ------------------------------------------------------------------ 4 genre comparison (pre-registered exploratory)
    g = audio.select([(pl.col("bpm").cast(pl.Float64) / 100).alias("bpm"), pl.col("genres").list.first().alias("genre"),
                      pl.col("genre_levels").list.first().alias("lvl"), "first_artist"]).drop_nulls()
    g = g.filter(pl.col("lvl") >= 2)  # recording- or release-group-level genre, not just the artist's
    topg = g.group_by("genre").len().sort("len", descending=True).head(10)["genre"].to_list()
    rows = []
    for gn in topg:
        v = g.filter(pl.col("genre") == gn)["bpm"].to_numpy()
        m_, lo, hi = boot_median(v)
        rows.append((gn, len(v), m_, lo, hi))
    rows.sort(key=lambda r: r[2])
    H_, p_ = kruskal(*[g.filter(pl.col("genre") == r[0])["bpm"].to_numpy() for r in rows])
    n_tot = sum(r[1] for r in rows)
    eps2 = float((H_ - len(rows) + 1) / (n_tot - len(rows)))
    # robustness for repeated artists: one value per (genre, artist) = the median of that artist's songs
    ga = g.filter(pl.col("genre").is_in([r[0] for r in rows])).group_by(["genre", "first_artist"]).agg(pl.col("bpm").median())
    Ha, pa = kruskal(*[ga.filter(pl.col("genre") == r[0])["bpm"].to_numpy() for r in rows])
    na = ga.height
    eps2a = float((Ha - len(rows) + 1) / (na - len(rows)))
    fig, ax = plt.subplots(figsize=(8.6, 4.4))
    yy = np.arange(len(rows))
    ax.errorbar([r[2] for r in rows], yy, xerr=[[r[2] - r[3] for r in rows], [r[4] - r[2] for r in rows]], fmt="o", color=BLUE, ms=7, capsize=3, lw=1.5)
    ax.set_yticks(yy, [f"{r[0]}  (n={fmt(r[1])})" for r in rows])
    ax.set_xlabel("Median estimated tempo (BPM) with 95% bootstrap CI")
    ax.set_title("Median tempo by genre tag")
    ax.grid(axis="y", visible=False)
    f4 = save(fig, "fig4_genre")
    fast, slow = rows[-1], rows[0]
    ptxt = "p < 0.001" if p_ < 0.001 else f"p = {p_:.3f}"
    esize = "negligible" if eps2 < 0.01 else "small" if eps2 < 0.08 else "medium" if eps2 < 0.26 else "large"
    etext = ("genre accounts for little of the variation in tempo, so a song's genre says little about its tempo." if eps2 < 0.08 else
             "genre accounts for a noticeable share of the variation in tempo.")
    esize_a = "negligible" if eps2a < 0.01 else "small" if eps2a < 0.08 else "medium" if eps2a < 0.26 else "large"
    atext = (f" Counting each artist once per genre ({fmt(na)} artist–genre medians) gives ε² = {eps2a:.3f} ({esize_a}), "
             + ("the same size of effect, so prolific artists do not drive it." if esize_a == esize else
                f"a {esize_a} instead of {esize} effect, so artists with many songs shape the song-level result."))
    figs.append(dict(
        id="genre", n=4, title="Median tempo by genre tag", file=f4,
        question="Do genres differ in a measured feature, and how sure are we?",
        insight=(f"Among the {len(rows)} most common genre tags, median tempo ranges from {slow[2]:.0f} BPM ({slow[0]}) to {fast[2]:.0f} BPM ({fast[0]}). "
                 f"Kruskal–Wallis H = {H_:,.0f}, {ptxt}, ε² = {eps2:.3f} ({esize} effect): {etext}{atext}"),
        why="Dots with interval bars compare one number per group with its uncertainty; sorting by the median and printing n beside each label stops small groups from looking as solid as big ones.",
        alt="Dot plot of median tempo with 95% confidence intervals for 10 genre tags, sorted from slowest to fastest: " +
            "; ".join(f"{r[0]} {r[2]:.0f} BPM (n={fmt(r[1])})" for r in rows) + ".",
        misleading="Narrow intervals come from large samples, not large differences; and genre tags come from volunteers, so some genres are tagged mostly on a few popular artists.",
        data=[{"type": "scatter", "mode": "markers", "x": [round(r[2], 2) for r in rows], "y": [f"{r[0]} (n={fmt(r[1])})" for r in rows],
               "error_x": {"type": "data", "symmetric": False, "array": [round(r[4] - r[2], 2) for r in rows], "arrayminus": [round(r[2] - r[3], 2) for r in rows],
                           "color": BLUE}, "marker": {"color": BLUE, "size": 9}, "hovertemplate": "%{y}: median %{x} BPM<extra></extra>"}],
        layout=axis_style(x="Median tempo (BPM), 95% CI", margin={"l": 20, "r": 20, "t": 10, "b": 50}),
        table={"columns": ["Genre", "n", "Median BPM", "95% CI low", "95% CI high"], "rows": [[r[0], r[1], round(r[2], 1), round(r[3], 1), round(r[4], 1)] for r in rows]},
    ))
    genre_test = {"H": float(H_), "p": float(p_), "epsilon2": eps2, "groups": len(rows), "n": n_tot, "unit": "recording (version group) with audio",
                  "artist_level": {"H": float(Ha), "p": float(pa), "epsilon2": eps2a, "n": na, "unit": "artist x genre median"}}

    # ------------------------------------------------------------------ 5 model comparison
    models = ev["test"]["models"]
    default = ev["test"]["default_model"]
    labels = [mm["label"] for mm in models]
    rec = [mm["recall"] * 100 for mm in models]
    lo = [mm["recallLo"] * 100 for mm in models]
    hi = [mm["recallHi"] * 100 for mm in models]
    cols = [VERM if mm["model"] == default else (GRAY if mm["model"] == "M0" else BLUE) for mm in models]
    fig, ax = plt.subplots(figsize=(8.6, 3.6))
    yy = np.arange(len(models))[::-1]
    for yv, r_, l_, h_, c_ in zip(yy, rec, lo, hi, cols):
        ax.errorbar([r_], [yv], xerr=[[r_ - l_], [h_ - r_]], fmt="o", color=c_, ms=8, capsize=3, lw=1.6)
        ax.text(h_ + 0.03 * max(hi), yv, f"{r_:.2f}%", va="center", color=INK, fontsize=10)
    ax.set_yticks(yy, [f"{l}{' (default)' if mm['model'] == default else ''}" for l, mm in zip(labels, models)])
    ax.set_xlabel(f"Recall@10 on held-out listening, % (95% bootstrap CI, {fmt(ev['test']['users'])} test users)")
    ax.set_title("Which ranking recovers more of what people played next?")
    ax.grid(axis="y", visible=False)
    ax.set_xlim(0, max(hi) * 1.25)
    f5 = save(fig, "fig5_models")
    base = next(mm for mm in models if mm["model"] == "M0")
    dm = next(mm for mm in models if mm["model"] == default)
    au = next(mm for mm in models if mm["model"] == "M2")
    pt = ev["primary_test"]
    figs.append(dict(
        id="models", n=5, title="Baseline vs models on held-out listening", file=f5,
        question="Does the recommender beat a simple popularity baseline?",
        insight=(f"On {fmt(ev['test']['users'])} test listeners, the default ({dm['label']}) recovers {dm['recall']*100:.1f}% of their next new songs in its top 10, "
                 f"versus {base['recall']*100:.1f}% for the popularity baseline; audio similarity alone recovers {au['recall']*100:.1f}%. "
                 f"Paired difference {pt['mean_difference']*100:+.1f} points (95% CI {pt['mean_difference_ci95'][0]*100:+.1f} to {pt['mean_difference_ci95'][1]*100:+.1f})."),
        why="Dots with confidence intervals compare a few model scores honestly; the baseline is gray and the chosen default is highlighted so the comparison that matters stands out.",
        alt="Dot plot of Recall@10 with 95% intervals: " + "; ".join(f"{mm['label']} {mm['recall']*100:.1f}%" for mm in models) + ".",
        misleading="Recall measures recovering songs these listeners actually played next, a narrow proxy; low recall does not mean the suggestions are bad, and ListenBrainz users are not typical listeners.",
        data=[{"type": "scatter", "mode": "markers+text", "x": [round(v, 2) for v in rec], "y": labels, "text": [f"{v:.2f}%" for v in rec], "textposition": "top center",
               "error_x": {"type": "data", "symmetric": False, "array": [round(h - r, 3) for h, r in zip(hi, rec)], "arrayminus": [round(r - l, 3) for r, l in zip(rec, lo)]},
               "marker": {"color": cols, "size": 11}, "hovertemplate": "%{y}: %{x:.2f}%<extra></extra>"}],
        layout=axis_style(x="Recall@10 (%)", xaxis={"range": [-0.08, round(max(hi) * 1.15, 2)]}, yaxis={"autorange": "reversed"},
                          margin={"l": 20, "r": 30, "t": 10, "b": 50}),
        table={"columns": ["Model", "Recall@10 %", "95% CI", "NDCG@10", "Distinct artists", "Coverage %"],
               "rows": [[mm["label"], round(mm["recall"] * 100, 2), f"{mm['recallLo']*100:.2f}–{mm['recallHi']*100:.2f}", round(mm["ndcg"], 4),
                         round(mm["artistDiversity"], 2), round(mm["coverage"] * 100, 2)] for mm in models]},
    ))

    # ------------------------------------------------------------------ 6 trade-off (small multiples over the setting)
    tp = ev["tradeoff"]["points"]
    vv = [p["variety"] for p in tp]
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(9.6, 3.5))
    ax1.fill_between(vv, [p["lo"] * 100 for p in tp], [p["hi"] * 100 for p in tp], color=BLUE, alpha=0.15, lw=0)
    ax1.plot(vv, [p["recall"] * 100 for p in tp], color=BLUE, lw=2, marker="o", ms=7)
    ax1.set_ylim(bottom=0)
    ax1.set_title("Recall@10 (%), 95% CI band")
    ax2.plot(vv, [p["intraSim"] for p in tp], color=BLUE, lw=2, marker="o", ms=7)
    ax2.set_ylim(bottom=0)
    ax2.set_title("Similarity among the 10 picks")
    for ax in (ax1, ax2):
        ax.set_xticks(vv)
        ax.set_xlabel("Variety setting (0 = closest matches)")
    fig.tight_layout()
    f6 = save(fig, "fig6_tradeoff")
    a0, a1 = tp[0], tp[-1]
    span = a1["artists"] - a0["artists"]
    pv = next((p for p in tp if span <= 0 or p["artists"] - a0["artists"] >= 0.9 * span), a1)
    sat = ""
    if pv is not a1 and abs(a1["artists"] - pv["artists"]) < 0.1 and a1["recall"] < pv["recall"]:
        sat = (f" Distinct artists already reach {pv['artists']:.1f} at variety {pv['variety']:.2f}; beyond that, more variety lowers Recall@10 "
               f"({pv['recall']*100:.2f}% → {a1['recall']*100:.2f}%) without adding artists.")
    figs.append(dict(
        id="tradeoff", n=6, title="What more variety costs", file=f6,
        question="What do I trade for more variety?",
        insight=(f"Moving the control from closest matches (0) to most variety (1) lowers similarity among the picks from {a0['intraSim']:.2f} to {a1['intraSim']:.2f} "
                 f"and raises distinct artists from {a0['artists']:.1f} to {a1['artists']:.1f}, while Recall@10 falls from {a0['recall']*100:.2f}% to {a1['recall']*100:.2f}% "
                 f"({fmt(ev['tradeoff']['users'])} test listeners).{sat}"),
        why="Two small panels share the same x-axis, the variety setting, so the gain (less similar picks) and the cost (fewer held-out songs found) can be read side by side without a second y-axis.",
        alt="Two line charts against the variety setting 0, 0.25, 0.5, 0.75 and 1. " +
            "; ".join(f"variety {p['variety']:.2f}: Recall@10 {p['recall']*100:.2f}%, similarity {p['intraSim']:.3f}, {p['artists']:.1f} artists" for p in tp) + ".",
        misleading="Points are averages over listeners; for one person's favorites the change can be much larger or smaller than the curve suggests, and lower recall here does not mean the varied songs are disliked.",
        data=[{"type": "scatter", "mode": "lines+markers", "x": vv, "y": [round(p["recall"] * 100, 3) for p in tp], "xaxis": "x", "yaxis": "y",
               "error_y": {"type": "data", "symmetric": False, "array": [round((p["hi"] - p["recall"]) * 100, 3) for p in tp],
                           "arrayminus": [round((p["recall"] - p["lo"]) * 100, 3) for p in tp], "color": BLUE},
               "line": {"color": BLUE, "width": 2}, "marker": {"size": 9, "color": BLUE}, "hovertemplate": "variety %{x}: Recall@10 %{y:.2f}%<extra></extra>"},
              {"type": "scatter", "mode": "lines+markers", "x": vv, "y": [round(p["intraSim"], 4) for p in tp], "xaxis": "x2", "yaxis": "y2",
               "line": {"color": BLUE, "width": 2}, "marker": {"size": 9, "color": BLUE}, "hovertemplate": "variety %{x}: similarity %{y:.3f}<extra></extra>"}],
        layout={"showlegend": False, "hovermode": "closest",
                "xaxis": {"domain": [0, 0.42], "title": {"text": "Variety setting"}, "gridcolor": GRID, "zeroline": False, "dtick": 0.25},
                "yaxis": {"title": {"text": "Recall@10 (%)"}, "gridcolor": GRID, "zeroline": False, "rangemode": "tozero"},
                "xaxis2": {"domain": [0.58, 1], "anchor": "y2", "title": {"text": "Variety setting"}, "gridcolor": GRID, "zeroline": False, "dtick": 0.25},
                "yaxis2": {"anchor": "x2", "title": {"text": "Similarity among picks"}, "gridcolor": GRID, "zeroline": False, "rangemode": "tozero"}},
        table={"columns": ["Variety", "Recall@10 %", "95% CI", "Distinct artists", "Similarity among picks"],
               "rows": [[p["variety"], round(p["recall"] * 100, 2), f"{p['lo']*100:.2f}–{p['hi']*100:.2f}", round(p["artists"], 2), round(p["intraSim"], 3)] for p in tp]},
    ))

    # ------------------------------------------------------------------ 7 era: tempo (pre-registered, exploratory) and loudness consistency by decade
    e = audio.select([pl.col("group_first_year").alias("y"), (pl.col("average_loudness").cast(pl.Float64) / 10000).alias("v"),
                      (pl.col("bpm").cast(pl.Float64) / 100).alias("bpm")])
    e = e.filter(pl.col("y").is_not_null() & (pl.col("y") >= 1950) & (pl.col("y") <= 2022)).with_columns(((pl.col("y") // 10) * 10).alias("dec"))
    rows, trows, tgroups = [], [], []
    for dec in range(1950, 2030, 10):
        lab = f"{dec}s" if dec < 2020 else "2020–22"
        v = e.filter((pl.col("dec") == dec) & pl.col("v").is_not_null())["v"].to_numpy()
        bb = e.filter((pl.col("dec") == dec) & pl.col("bpm").is_not_null())["bpm"].to_numpy()
        if len(v) >= 100:
            m_, lo_, hi_ = boot_median(v)
            rows.append((lab, len(v), m_, lo_, hi_))
        if len(bb) >= 100:
            m_, lo_, hi_ = boot_median(bb)
            trows.append((lab, len(bb), m_, lo_, hi_))
            tgroups.append(bb)
    Ht, p_dec = kruskal(*tgroups)
    nt = sum(len(x) for x in tgroups)
    eps2t = float((Ht - len(tgroups) + 1) / (nt - len(tgroups)))
    genre_test["decade"] = {"H": float(Ht), "p": float(p_dec), "epsilon2": eps2t, "groups": len(tgroups), "n": nt, "feature": "tempo (BPM)",
                            "unit": "recording (version group) with audio"}
    first, last, top = rows[0], rows[-1], max(rows, key=lambda r: r[2])
    if last[3] > first[4]:
        era_text = (f"Median loudness consistency rises from {first[2]:.2f} in the {first[0]} to {last[2]:.2f} in {last[0]} (peak {top[2]:.2f}, {top[0]}), "
                    "and the intervals do not overlap: newer recordings in this catalog tend to have less dynamic range, in line with the widely reported \"loudness war\".")
    elif last[4] < first[3]:
        era_text = f"Median loudness consistency falls from {first[2]:.2f} in the {first[0]} to {last[2]:.2f} in {last[0]}, and the intervals do not overlap."
    else:
        era_text = f"Median loudness consistency is {first[2]:.2f} in the {first[0]} and {last[2]:.2f} in {last[0]}; the intervals overlap, so there is no clear change."
    tmin, tmax = min(trows, key=lambda r: r[2]), max(trows, key=lambda r: r[2])
    ptxt_t = "p < 0.001" if p_dec < 0.001 else f"p = {p_dec:.3f}"
    esize_t = "negligible" if eps2t < 0.01 else "small" if eps2t < 0.08 else "medium" if eps2t < 0.26 else "large"
    tempo_text = (f"Median tempo by decade stays between {tmin[2]:.0f} BPM ({tmin[0]}) and {tmax[2]:.0f} BPM ({tmax[0]}); Kruskal–Wallis H = {Ht:,.0f}, {ptxt_t}, "
                  f"ε² = {eps2t:.3f} ({esize_t}): release era explains {'almost none' if eps2t < 0.01 else 'little' if eps2t < 0.08 else 'a noticeable share'} of the variation in tempo.")
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.4, 3.8))
    for ax, rr, ttl, yl in ((ax1, trows, "Median tempo (BPM)", "BPM"), (ax2, rows, "Median loudness consistency (0–1)", "Loudness consistency")):
        xx = np.arange(len(rr))
        ax.errorbar(xx, [r[2] for r in rr], yerr=[[r[2] - r[3] for r in rr], [r[4] - r[2] for r in rr]], fmt="o-", color=BLUE, ms=6, capsize=3, lw=1.6)
        ax.set_xticks(xx, [f"{r[0]}\nn={fmt(r[1])}" for r in rr], fontsize=8)
        ax.set_title(ttl)
    fig.tight_layout()
    f7 = save(fig, "fig7_era")
    figs.append(dict(
        id="era", n=7, title="Tempo and loudness consistency by release decade", file=f7,
        question="Do measured features change with release era?",
        insight=tempo_text + " " + era_text,
        why="Decades are ordered, so connected dots with intervals show any trend; two small panels with their own y-axes keep tempo and loudness apart instead of forcing them onto a dual axis, and n under each decade shows how thin the early decades are.",
        alt=("Two connected dot plots by decade with 95% intervals. Tempo: " + "; ".join(f"{r[0]} {r[2]:.0f} BPM (n={fmt(r[1])})" for r in trows)
             + ". Loudness consistency: " + "; ".join(f"{r[0]} {r[2]:.2f}" for r in rows) + "."),
        misleading=(f"The tempo axis spans only about {tmax[2] - tmin[2] + 1:.0f} BPM, so differences of one or two BPM look large; the effect size above is the honest measure. "
                    "Year is the earliest release found for that version, and remasters of old songs can carry modern loudness."),
        data=[{"type": "scatter", "mode": "lines+markers", "x": [r[0] for r in trows], "y": [round(r[2], 2) for r in trows], "xaxis": "x", "yaxis": "y",
               "error_y": {"type": "data", "symmetric": False, "array": [round(r[4] - r[2], 2) for r in trows], "arrayminus": [round(r[2] - r[3], 2) for r in trows], "color": BLUE},
               "line": {"color": BLUE, "width": 2}, "marker": {"size": 8, "color": BLUE}, "hovertemplate": "%{x}: median %{y} BPM<extra></extra>"},
              {"type": "scatter", "mode": "lines+markers", "x": [r[0] for r in rows], "y": [round(r[2], 4) for r in rows], "xaxis": "x2", "yaxis": "y2",
               "error_y": {"type": "data", "symmetric": False, "array": [round(r[4] - r[2], 4) for r in rows], "arrayminus": [round(r[2] - r[3], 4) for r in rows], "color": BLUE},
               "line": {"color": BLUE, "width": 2}, "marker": {"size": 8, "color": BLUE}, "hovertemplate": "%{x}: median %{y}<extra></extra>"}],
        layout={"showlegend": False, "hovermode": "closest",
                "xaxis": {"domain": [0, 0.44], "gridcolor": GRID, "zeroline": False, "tickangle": -45},
                "yaxis": {"title": {"text": "Median tempo (BPM)"}, "gridcolor": GRID, "zeroline": False},
                "xaxis2": {"domain": [0.56, 1], "anchor": "y2", "gridcolor": GRID, "zeroline": False, "tickangle": -45},
                "yaxis2": {"anchor": "x2", "title": {"text": "Loudness consistency"}, "gridcolor": GRID, "zeroline": False}},
        table={"columns": ["Decade", "n (tempo)", "Median BPM", "BPM 95% CI", "n (loudness)", "Median loudness consistency", "Loudness 95% CI"],
               "rows": [[t[0], t[1], round(t[2], 1), f"{t[3]:.1f}–{t[4]:.1f}"] + next(([r[1], round(r[2], 3), f"{r[3]:.3f}–{r[4]:.3f}"] for r in rows if r[0] == t[0]), [None, None, None])
                        for t in trows]},
    ))

    # ------------------------------------------------------------------ accessibility notes (what each figure does so color is never the only cue)
    access = {
        "funnel": "One Okabe–Ito blue for the cleaning steps and gray for the served subset; every bar carries its exact count as text, so nothing depends on color. The log axis is labeled as such.",
        "tempo": "Blue bars; the median is a vermillion line that is also labeled in text. Blue and vermillion stay distinguishable for common color-vision deficiencies.",
        "dance_tempo": "Density uses a single-hue light-to-dark blue ramp with a labeled color bar (log counts), so darker always means more songs; the vermillion median line is named in a legend.",
        "genre": "One blue series; each group is named on the axis with its n, so no legend or color lookup is needed.",
        "models": "Default model in vermillion, baseline in gray, others in blue; each row is also named on the axis (with “default”) and its value is printed beside it, so color is never the only cue.",
        "tradeoff": "One blue series per panel; the settings are printed on the shared x-axis and the 95% interval is a light band, with exact values in the table.",
        "era": "One blue series per panel; decade and n are printed under each point, and intervals are drawn as bars so they survive grayscale printing.",
    }
    for f_ in figs:
        f_["access"] = access.get(f_["id"], "") + " Every chart has a text alternative and a data table."

    # ------------------------------------------------------------------ KPIs, cleaning, limits
    yr = s["group_first_year"].fill_null(0).to_numpy()
    method = np.zeros(N, dtype=np.int64)
    method[nb["src"]] = nb["method"]
    recent_seed = int(((yr >= 2023) & (method > 0)).sum())
    kpis = [
        dict(id="catalog", label="distinct recordings in the catalog", value=fmt(N), note="versions counted once; re-releases collapsed"),
        dict(id="seedable", label="can seed recommendations", value=fmt(seedable), note=f"{seedable / N:.0%} of the catalog"),
        dict(id="audio", label="with measured audio", value=fmt(int((tiers & 1 > 0).sum())), note="AcousticBrainz, measured before 2022"),
        dict(id="colisten", label="with independent co-listening", value=fmt(int((tiers & 2 > 0).sum())), note=f"≥ {fm['coFloor']} ListenBrainz listeners"),
        dict(id="recent", label="released 2023 or later and usable", value=fmt(recent_seed), note="mostly via co-listening; no measured audio exists after 2022"),
        dict(id="match", label="of kept listens matched to the catalog", value=f"{lb['match_rate']:.0%}", note=f"{fmt(lb['kept_listens'])} listens, {lb['window_first_listen_utc'][:10]} to {lb['window_last_listen_utc'][:10]}"),
    ]
    lb_total = sum(json.loads(p.read_text()).get("stats", {}).get("total", 0) for p in sorted((PROCESSED.parent / "interim" / "lb").glob("day_*.json")))
    cleaning = [
        dict(step="AcousticBrainz: combine repeat measurements of a recording (median; most common key)", before=subs, after=steps[1][1],
             note=f"{fmt(subs - steps[1][1])} repeat submissions merged; impossible values set to unknown"),
        dict(step="Keep recordings that still exist in MusicBrainz, following merges", before=steps[1][1], after=ca["ab_recordings_after_merge_dedup"],
             note=f"{fmt(ca['ab_match_via_merge_redirect'])} followed a merge; {fmt(drop_dead)} deleted or unknown IDs dropped"),
        dict(step="Collapse re-releases into versions (live, remix, edit… stay separate)", before=ca["recordings_in_universe"], after=ca["catalog_full_rows"],
             note=f"{fmt(ca['redundant_editions_collapsed'])} redundant editions; {fmt(ca['isrc_corroborated_pairs'])} ISRC-corroborated song merges"),
        dict(step="ListenBrainz: remove imported or out-of-window listens", before=lb_total or None, after=lb["kept_listens"],
             note="Spotify-sourced, Last.fm-imported and archive-imported listens removed before counting"),
        dict(step="Match kept listens to catalog versions (MBID or exact unique key)", before=lb["kept_listens"], after=lb["kept_listens"] - lb["match"]["unmatched"],
             note="ambiguous keys rejected; no fuzzy matching"),
        dict(step="Remove placeholder entries ([unknown] or [no artist] credits, [untitled] or [silence] titles)", before=ca["catalog_full_rows"],
             after=ca["catalog_full_rows"] - fa.get("excluded_placeholder_entries", 0),
             note="special-purpose artists and titles gather unrelated recordings under one name, so they are not songs"),
        dict(step="Select the served catalog (all co-listened songs + audio by popularity)", before=ca["catalog_full_rows"] - fa.get("excluded_placeholder_entries", 0), after=N,
             note=f"budget keeps the site under GitHub Pages limits; {fmt(fa['audio_candidates_not_selected'])} audio versions not served"),
    ]
    limits = [
        f"AcousticBrainz stopped collecting in 2022, so newer songs have no measured audio; {recent_seed:,} songs from 2023 on can still seed via co-listening or tags.",
        f"Co-listening comes from {fmt(lb['users_with_matched_listens'])} ListenBrainz users over two weeks. They chose to log their listening publicly, so they are a self-selected group, not a sample of all listeners.",
        f"{fmt(N - seedable)} catalog entries ({(N - seedable) / N:.0%}) cannot seed recommendations; the app says so and offers usable songs by the same artist.",
        "Genre tags are volunteer-entered and uneven; many describe the artist rather than the recording.",
        "“Similar” means close in these measurements or listening patterns. It is not a prediction that you will enjoy a song.",
        "Popularity shapes what is served: lesser-known recordings with audio were left out to fit static hosting.",
    ]
    findings = dict(
        builtUtc=datetime.now(timezone.utc).isoformat(timespec="seconds"), question=QUESTION, kpis=kpis, cleaning=cleaning, figures=figs,
        models=models, defaultModel=default,
        evaluation=dict(
            split=(f"Held-out test: favorites are each listener's 3 most-played songs before Nov 28, 2026; answers are new songs they played from Nov 28 on "
                   f"({fmt(ev['test']['users'])} listeners). Higher is better; random guessing would be near 0%."),
            users=ev["test"]["users"], seedsPerUser=3, k=10, bootstrap=2000,
            notes=[f"Default chosen on a separate validation period: {ev['validation']['chosen']['default_model']} (SVD rank {ev['validation']['chosen']['svd_k']}, α = {ev['validation']['chosen']['alpha']}).",
                   "Every model gets the same favorites, exclusions and popularity backfill, as pre-registered in docs/analysis-plan.md.",
                   f"Coverage = share of the {fmt(N)} served entries recommended to at least one test listener."],
            bySupport=[dict(level=b["level"], users=b["users"], recall=b["recall"], lo=b["lo"], hi=b["hi"], baseline=b.get("baseline")) for b in ev["by_support"]]),
        test=dict(
            name="Pre-registered Wilcoxon signed-rank test", hypothesis=f"Per-listener Recall@10 differs between the default model ({default}) and the popularity baseline.",
            statistic=f"W = {pt['wilcoxon_W']:,.0f}", effect=f"mean difference {pt['mean_difference']*100:+.2f} percentage points; rank-biserial r = {pt['rank_biserial']:.2f}",
            ci=f"{pt['mean_difference_ci95'][0]*100:+.2f} to {pt['mean_difference_ci95'][1]*100:+.2f} points",
            p=("p < 0.001" if pt["p_value"] < 0.001 else f"p = {pt['p_value']:.3f}"),
            n=f"{fmt(pt['n_users'])} listeners ({fmt(pt['wins'])} better, {fmt(pt['losses'])} worse, {fmt(pt['ties'])} tied)",
            conclusion=test_conclusion(pt)),
        probes=json.loads((RESULTS / "probes.json").read_text())["rows"] if (RESULTS / "probes.json").exists() else [],
        limits=limits,
        genreTest=genre_test,
        demoSnapshot=(json.loads((RESULTS / "demo_snapshot.json").read_text()) or None) if (RESULTS / "demo_snapshot.json").exists() else None,
    )
    write_json(RESULTS / "findings.json", findings)
    log(f"wrote {len(figs)} figures and results/findings.json")


if __name__ == "__main__":
    main()
