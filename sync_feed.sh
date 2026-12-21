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

# ── 行业监测简报：单独取、单独装，**不进 bundle** ──────────────────────
# 为什么不并进上面那一行：bundle_pack 的 pack() 会按参考件做 projection，
# 参考件里没有的键被**静默剥掉**（published、rc=0）——2026-12-21 `aggregate`
# 与 `cadence` 就是这么从线上消失的，而版本号写着 1.6.0。这一份不该受那个支配。
# 整段**非致命**，而这是承重的：脚本开头是 `set -euo pipefail`，而监测这条线
# 要读两个仓库里的两张表，失效面比那三份加起来都多——它取不到，不该连带
# 掐掉 bundle 的更新。所以它排在 bundle **之后**，失败只保留上一份并说一句。
# 装入走 bundle_pack 的 publish()：锁（和 bundle.json 同一把）、generated_at
# 单调、**0644**、原子替换 + fsync。**0644 那一条别手搓**：上面 umask 077，
# 在 bash 里 `mv` 出来的是 0600，web server 读不到。
if fetch "https://raw.githubusercontent.com/$repo/$sha/monitor.json" > "$work/monitor.json"; then
  python3 -B "$here/bundle_pack.py" --monitor "$work/monitor.json" "$dst/monitor.json" \
    || echo 'monitor: 装不上，保留原来那份' >&2
else
  echo 'monitor: 取不到，保留原来那份' >&2
fi
