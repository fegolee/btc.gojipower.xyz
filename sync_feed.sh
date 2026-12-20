#!/bin/bash
# Only the deployer installs and runs this public-data-only job.
set -euo pipefail
umask 077
unset http_proxy https_proxy all_proxy HTTP_PROXY HTTPS_PROXY ALL_PROXY
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
[[ $# == 1 && -d "$1" ]] || { echo 'usage: sync_feed.sh EXISTING_DATA_DIRECTORY' >&2; exit 64; }
dst="$(cd "$1" && pwd)"
work="$(mktemp -d)"
trap 'rm -rf -- "$work"' EXIT
repo="fegolee/fegolee-btc-site-data"
fetch() {
  curl -q --silent --show-error --fail --proto '=https' --max-redirs 0 \
    --max-time 30 --max-filesize 524288 -- "$1"
}
curl -q --silent --show-error --fail --proto '=https' --max-redirs 0 \
  --max-time 30 --max-filesize 1024 -H 'Accept: application/vnd.github.sha' \
  -- "https://api.github.com/repos/$repo/commits/main" > "$work/revision"
sha="$(cat "$work/revision")"
[[ "$sha" =~ ^[0-9a-f]{40}$ ]] || { echo 'invalid revision; retained prior bundle' >&2; exit 1; }
for f in market strategies research; do
  fetch "https://raw.githubusercontent.com/$repo/$sha/$f.json" > "$work/$f.json"
done
python3 -B "$here/bundle_pack.py" "$work" "$here/feed" "$sha" "$dst/bundle.json"
