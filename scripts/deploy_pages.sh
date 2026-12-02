#!/usr/bin/env bash
# Publish web/dist (+ the static data bundle) to the gh-pages branch without a checkout and without
# force-pushing: each deploy is a new commit on top of the previous gh-pages commit.
#   bash scripts/deploy_pages.sh            # build from the current HEAD, commit to gh-pages, push
# Requires: a clean, pushed main (the footer and build.json link to that commit), data/served/data/v1.
set -euo pipefail
cd "$(dirname "$0")/.."
REPO=$(pwd)
SHA=$(git rev-parse HEAD)
if [ -n "$(git status --porcelain --untracked-files=no)" ]; then
  echo "Commit your changes first (tracked files are modified)." >&2; exit 1
fi
test -f data/served/data/v1/manifest.json || { echo "No data bundle; run the pipeline first." >&2; exit 1; }
(cd web && GIT_SHA=$SHA npm run build)
touch web/dist/.nojekyll
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
# every file under dist, following the data symlink; .gitignore does not apply to plumbing
(cd web/dist && find -L . -type f | sed 's|^\./||' | LC_ALL=C sort > "$TMP/files")
(cd web/dist && GIT_DIR="$REPO/.git" git hash-object -w --stdin-paths < "$TMP/files" > "$TMP/hashes")
paste -d '\t' <(sed 's/^/100644 /' "$TMP/hashes") "$TMP/files" > "$TMP/index-info"
GIT_INDEX_FILE="$TMP/index" git update-index --index-info < "$TMP/index-info"
TREE=$(GIT_INDEX_FILE="$TMP/index" git write-tree)
git fetch -q origin gh-pages 2>/dev/null || true
PARENT=$(git rev-parse -q --verify origin/gh-pages || git rev-parse -q --verify gh-pages || true)
if [ -n "$PARENT" ] && [ "$(git rev-parse "$PARENT^{tree}")" = "$TREE" ]; then
  echo "gh-pages already has this exact tree ($PARENT)"; exit 0
fi
MSG="Deploy site for main@${SHA:0:7} ($(wc -l < "$TMP/files" | tr -d ' ') files)"
COMMIT=$(git commit-tree "$TREE" ${PARENT:+-p "$PARENT"} -m "$MSG")
git update-ref refs/heads/gh-pages "$COMMIT"
git push origin gh-pages
echo "pushed gh-pages $COMMIT for main $SHA"
