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

# 行业监测简报。**刻意排在 bundle 之后，而且是非致命的**：取不到或装不上只在 stderr
# 说一句、保留上一份，**退出码仍是 0** —— 这条线读两个仓库里的两张表，失效面比
# 另外三份加起来都多，不该让它把 BTC 主数据这一轮的更新一起掐掉。
# 所以「这一轮 monitor 装上没有」要看下面这一行日志，**不看 rc**。
# 装的不是上游那一份原文：`--monitor` 按白名单做公开投影，只留标题、发帖日期与
# 原文链接（见 bundle_pack.py 那一段注释）。写的仍然只有 feed/ 这一个目录。
if fetch "https://raw.githubusercontent.com/$repo/$sha/monitor.json" > "$work/monitor.json"; then
  python3 -B "$here/bundle_pack.py" --monitor "$work/monitor.json" "$dst/monitor.json" \
    || echo 'monitor: 装不上，保留原来那份' >&2
else
  echo 'monitor: 取不到，保留原来那份' >&2
fi
