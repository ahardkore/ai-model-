#!/usr/bin/env bash
# Publishes wiki/*.md to this repository's GitHub Wiki.
#
# Prerequisite: Wikis enabled under the repo's Settings -> Features.
# The pages here are the reviewed source; this script mirrors them into
# the separate <repo>.wiki.git repository, adjusting link forms:
#   (Page.md)          -> (Page)           in-repo vs wiki link style
#   (Page.md#anchor)   -> (Page#anchor)
#   (../docs/X.md)     -> (https://github.com/ahardkore/ai-model-/blob/main/docs/X.md)
set -euo pipefail
cd "$(dirname "$0")/.."
remote="https://github.com/ahardkore/ai-model-.wiki.git"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
git clone "$remote" "$tmp/wiki"
cp wiki/*.md "$tmp/wiki/"
find "$tmp/wiki" -name '*.md' -exec sed -i -E \
  -e 's|\(\.\./docs\)|(https://github.com/ahardkore/ai-model-/blob/main/docs)|g' \
  -e 's|\(\.\./docs/|\(https://github.com/ahardkore/ai-model-/blob/main/docs/|g' \
  -e 's/\(([A-Za-z0-9_-]+)\.md([)#])/(\1\2/g' {} +
cd "$tmp/wiki"
git add -A
if git diff --cached --quiet; then
  echo "Wiki already up to date."
  exit 0
fi
git commit -q -m "Sync wiki from wiki/ in the main repository"
git push origin HEAD
echo "Published to the GitHub Wiki."
