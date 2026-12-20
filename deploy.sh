#!/usr/bin/env bash
# 把 index.html 推到 btc.gojipower.xyz 的 web root。
#
# 用法：  ./deploy.sh [user@host] [web-root]
# 默认：  root@104.207.132.86  /var/www/btc.gojipower.xyz
#
# 只传一个文件，而且**先传到临时名再原子改名**——消费者永远读不到半个文件。
# 这和 upbit 中继那条线用的是同一个协议。
set -euo pipefail

TARGET="${1:-root@104.207.132.86}"
ROOT="${2:-/var/www/btc.gojipower.xyz}"
KEY="${DEPLOY_KEY:-$HOME/.ssh/id_ed25519_vultr}"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

[ -f "$HERE/index.html" ] || { echo "没有 index.html，先跑 build.py" >&2; exit 1; }

echo "→ ${TARGET}:${ROOT}/index.html  ($(wc -c < "$HERE/index.html") 字节)"
scp -i "$KEY" -o StrictHostKeyChecking=accept-new \
    "$HERE/index.html" "${TARGET}:${ROOT}/.index.html.new"
ssh -i "$KEY" "$TARGET" "mkdir -p '$ROOT' && mv '$ROOT/.index.html.new' '$ROOT/index.html' && ls -l '$ROOT/index.html'"
echo "✓ 已部署"
