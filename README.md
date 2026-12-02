# Music Explorer — Personalized Music Discovery

Name a few songs you love and get ten other recordings to try, each with the evidence behind the match:
measured sound, independent co-listening or shared genre tags. A **variety** control shows what you
trade for less similar picks, and a linked map lets you explore the neighborhood. No account is needed,
and Spotify is not used.

**CS 133 final project · Shirin Alapati · San José State University**

| | Link |
|---|---|
| Live app | **https://shirinalapati.github.io/Music_Explorer_Lab/** |
| Presentation (audience) | https://shirinalapati.github.io/Music_Explorer_Lab/#/presentation |
| Presenter view (private notes, timer) | https://shirinalapati.github.io/Music_Explorer_Lab/#/presenter |
| Print view (one slide per page) | https://shirinalapati.github.io/Music_Explorer_Lab/#/print |
| Findings (charts, model comparison, probes) | https://shirinalapati.github.io/Music_Explorer_Lab/#/findings |
| Final report (PDF) | [docs/report/Music_Explorer_Report.pdf](docs/report/Music_Explorer_Report.pdf) · source [docs/report/report.md](docs/report/report.md) |
| Slides (PDF backup) | [docs/presentation/Music_Explorer_Slides.pdf](docs/presentation/Music_Explorer_Slides.pdf) |
| Cleaned data (CSV) and site data bundle | [GitHub release `data-v1`](https://github.com/shirinalapati/Music_Explorer_Lab/releases/tag/data-v1) |

## Results at a glance

<!-- numbers:start -->
- **792,179** distinct recordings served; **778,375** (98%) can seed recommendations.
- Evidence: 618,080 with measured audio, 152,179 with independent co-listening (≥ 5 listeners), 84,244 released 2023 or later and usable.
- ListenBrainz: 8,698,114 kept listens from 30,528 pseudonymous users; 76.9% matched to the catalog.
- Held-out test (20,309 listeners): default **Co-listening SVD (k=128)** Recall@10 0.82% (0.76%–0.88%) vs popularity baseline 0.74% (0.69%–0.78%); pre-registered Wilcoxon p = 0.217 (not significant at α = 0.05).
<!-- numbers:end -->

Full numbers: [docs/results.md](docs/results.md). Figures and their write-ups: [docs/figures.md](docs/figures.md).

## Try it in 60 seconds

1. Open the [live app](https://shirinalapati.github.io/Music_Explorer_Lab/) (no sign-in).
2. Type a song or artist in the search box and pick up to five favorites, or press **Try an example**.
3. Press **Find similar songs**. You get ten other recordings, never another version of a favorite.
4. Click a result and open **Why this song?**. It shows which favorite it matched, tempo and key in real units, shared tags and
   the evidence tier.
5. Move **Variety** toward "More variety" and read **What changed**. Tick **Different artists only** to exclude your favorites' artists.
6. Press **Explore on the map →** and click a point to compare it with your favorites.

### Use your own favorites

Type them into the search box, or list them in a file that is never committed:

```text
# favorites.local.txt  (repository root; one "Song title | Artist" per line; lines starting with # are ignored)
One More Time | Daft Punk
Jolene | Dolly Parton
Holocene | Bon Iver
```

Then run `.venv/bin/python pipeline/my_favorites.py`. It matches each line exactly (title and artist), reports anything it can't
find without substituting a different song, and prints a local link and a live link that open the app with those favorites
already selected.

## Quick start (one command)

Requirements: Node 22.12+ (or 20.19+) with npm, curl, and about 2 GB of free disk space. Tested with Node 24 on macOS.

```bash
git clone https://github.com/shirinalapati/Music_Explorer_Lab.git
cd Music_Explorer_Lab
bash scripts/quickstart.sh          # downloads the checked data bundle, builds, serves http://localhost:4173/
```

After that first run, everything works offline. `cd web && npm run demo` serves the same build and opens the presentation.
The rehearsal guide covers using this as the classroom Wi-Fi fallback: [docs/rehearsal.md](docs/rehearsal.md).

## Rebuild the data and the evaluation

The full pipeline streams the public dumps and never stores them. Plan for 8 GB of RAM (the largest step peaked at about 5 GB) and
5 GB of free disk. Most of the time is spent downloading.

```bash
python3.13 -m venv .venv && .venv/bin/pip install -r requirements.lock
bash pipeline/run_all.sh             # ingest → catalog → features → evaluation → neighbors → probes → figures → exports
.venv/bin/python pipeline/make_docs.py
.venv/bin/python -m pytest tests     # pipeline tests
cd web && npm ci && npx vitest run   # app unit tests (includes Python ↔ TypeScript ranking parity)
npm run build && npx playwright test # end-to-end tests on the production build
```

Exact Python packages are pinned in [requirements.lock](requirements.lock) and web packages in [web/package-lock.json](web/package-lock.json).

## Data

| Source | What it provides | License |
|---|---|---|
| [MusicBrainz](https://musicbrainz.org/doc/MusicBrainz_Database) full export | recording identity, credits, versions, release years, links | CC0 (core data) |
| MusicBrainz supplementary data | genre tags | CC BY-NC-SA 3.0 |
| [AcousticBrainz](https://acousticbrainz.org/download) final dump (2022) | measured tempo, key, danceability, loudness… | CC0 |
| [ListenBrainz](https://listenbrainz.org/data/) incremental dumps (14 days) | who played what, when (pseudonymized here) | CC0 |

- **What counts as a song:** one catalog entry is one *version group*: re-releases of a take collapse, while live versions and remixes stay separate.
  See [docs/cleaning.md](docs/cleaning.md).
- **Audit:** rows, types, missing values, duplicates, identifier conflicts, impossible values, join losses and real examples are in
  [docs/data-audit.md](docs/data-audit.md).
- **Source manifest with checksums:** [docs/data-sources.md](docs/data-sources.md). **Column dictionary:** [docs/data-dictionary.md](docs/data-dictionary.md).
- **Cleaned CSV:** `music_explorer_catalog_v1.csv.gz` with its SHA-256 in the [data-v1 release](https://github.com/shirinalapati/Music_Explorer_Lab/releases/tag/data-v1).
  It includes the tags, so the whole file is shared under CC BY-NC-SA 3.0.
- **Privacy:** no usernames or raw listening histories are published. Listener counts below 5 are shown as 0.
- **Spotify:** not used for data, features, training or recommendations. Why: [docs/spotify.md](docs/spotify.md).
- **Previews:** each result has a **Preview** button that streams Apple's 30-second clip of that song from the iTunes Search API, credited to
  iTunes with a "Listen on Apple Music" link as Apple's terms require. It plays only a clip whose artist and title match. Previews are
  not data: nothing from Apple is stored or used for ranking. Terms, matching rules and measured availability: [docs/previews.md](docs/previews.md).

## How it works

Each favorite has 40 precomputed neighbors, chosen from evidence on a time-split evaluation. The browser combines your favorites (best match
plus a small bonus for matching a second favorite), applies exclusions and re-ranks for variety. It then explains each pick from the
two songs' actual values. The site is static (GitHub Pages): it downloads only the few small files a search or recommendation
needs, never the whole catalog. Details: [docs/methods.md](docs/methods.md). Pre-registered evaluation plan:
[docs/analysis-plan.md](docs/analysis-plan.md).

## Limitations

- AcousticBrainz stopped in 2022, so newer songs have no measured audio. They can still seed through co-listening or tags, and the app labels which.
- ListenBrainz users chose to log their listening publicly. They are a self-selected group, not all listeners.
- Static hosting limits the catalog, and the selection favors well-known songs.
- "Similar" means close in these measurements or listening patterns. It is not a prediction that you'll enjoy a song.

## Rubric to evidence

| Requirement | Evidence | Status |
|---|---|---|
| Dataset chosen and documented | [data-sources.md](docs/data-sources.md), [data-dictionary.md](docs/data-dictionary.md) | Done |
| Data cleaned, decisions documented | [cleaning.md](docs/cleaning.md), [data-audit.md](docs/data-audit.md), cleaned CSV in the release | Done |
| Descriptive statistics | [results.md § Descriptive statistics](docs/results.md#descriptive-statistics) | Done |
| At least one statistical test | Pre-registered Wilcoxon signed-rank, effect size and CI: [results.md](docs/results.md#pre-registered-test-confirmatory) | Done (result reported as found) |
| At least 5 static visualizations | 7 figures (PNG + PDF): [figures.md](docs/figures.md), [results/figures/](results/figures/) | Done |
| Chart design justified, bias critique | Each figure's "why", accessibility and "could be misread as" notes; report § Bias | Done |
| Interactive dashboard | Live app: Discover, Explore (linked map), Findings, Methods | Done |
| Peer feedback incorporated | Kit ready: [docs/usability/](docs/usability/) | **Pending: real sessions needed** |
| Final report (5–10 pages) | [Music_Explorer_Report.pdf](docs/report/Music_Explorer_Report.pdf) + editable source | Done (submitting it is Shirin's step) |
| Final presentation | Deck, presenter view, print view, [rehearsal guide](docs/rehearsal.md) | Ready (presenting is Shirin's step) |
| Bonus: machine learning | Co-listening SVD, audio and tag kNN, hybrid; time-split evaluation | Done |
| Bonus: advanced visualizations | Linked similarity map, density plot, small multiples, live deck charts | Done |
| Bonus: web deployment | GitHub Pages (static, sharded data) | See live links above |
| Bonus: additional data sources | MusicBrainz + AcousticBrainz + ListenBrainz joined on MBIDs | Done |
| Reproducibility | One-command quick start, pipeline script, dependency locks, tests | Done |

## Repository layout

```text
pipeline/      Python pipeline: ingest → catalog → features → evaluation → neighbors → figures → exports
web/           React + TypeScript + Plotly app (Discover, Explore, Findings, Methods, Presentation Mode)
results/       versioned small results: audits, evaluation, findings, figures (PNG/PDF)
docs/          methods, cleaning, data audit, results, figures, report, presentation, usability kit
scripts/       quickstart.sh, deploy_pages.sh
tests/         pipeline tests
```

The original project proposal is kept unchanged in [docs/original-proposal.md](docs/original-proposal.md). Its first commit is `02c9906`.

## Authors

- Shirin Alapati, sole author. Solo project for CS 133 (Introduction to Data Visualization) at San José State University.

## License

The MIT License in [LICENSE](LICENSE) covers the original code and documentation in this repository. Third-party data keeps its own
license: MusicBrainz core data, AcousticBrainz and ListenBrainz are CC0, and MusicBrainz genre tags are CC BY-NC-SA 3.0. The cleaned CSV
includes the tags, so it is shared under CC BY-NC-SA 3.0. Attribution and checksums are in [docs/data-sources.md](docs/data-sources.md).
