#!/usr/bin/env bash
# One command from a fresh clone to the app running on http://localhost:4173 (works offline afterwards).
#   bash scripts/quickstart.sh
# Downloads the published static data bundle from the GitHub Release (checks its SHA-256), installs the
# web dependencies from the lock file, builds the production app and serves it locally.
set -euo pipefail
cd "$(dirname "$0")/.."
TAG=${DATA_TAG:-data-v1}
BASE="https://github.com/shirinalapati/Music_Explorer_Lab/releases/download/$TAG"
if [ ! -f data/served/data/v1/manifest.json ]; then
  mkdir -p data/served data/releases
  echo "Downloading the data bundle ($TAG)…"
  curl -fL --retry 3 -o data/releases/music_explorer_site_data_v1.tar.gz "$BASE/music_explorer_site_data_v1.tar.gz"
  curl -fsSL -o data/releases/music_explorer_site_data_v1.tar.gz.sha256 "$BASE/music_explorer_site_data_v1.tar.gz.sha256"
  (cd data/releases && shasum -a 256 -c music_explorer_site_data_v1.tar.gz.sha256)
  tar -xzf data/releases/music_explorer_site_data_v1.tar.gz -C data/served
fi
(cd web && npm ci && npm run build)
echo "Serving the production build at http://localhost:4173/  (Ctrl+C to stop)"
cd web && exec npx vite preview --port 4173 --strictPort
