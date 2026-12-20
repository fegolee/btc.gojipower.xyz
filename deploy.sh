#!/usr/bin/env bash
# 把网站文件推到 btc.gojipower.xyz 的 web root。
#
# 服务器地址、目录和密钥都不写进仓库。用环境变量给，或者放在同目录的
# deploy.env（已在 .gitignore 里，不会提交），格式见 deploy.env.example。
#
#   DEPLOY_TARGET=user@host DEPLOY_ROOT=/var/www/btc.gojipower.xyz DEPLOY_KEY=~/.ssh/xxx ./deploy.sh
#
# 每个文件先传到临时名再原子改名——消费者永远读不到半个文件。
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
[ -f "$HERE/deploy.env" ] && . "$HERE/deploy.env"

: "${DEPLOY_TARGET:?请设置 DEPLOY_TARGET（user@host），可写在 deploy.env}"
: "${DEPLOY_ROOT:?请设置 DEPLOY_ROOT（web root 目录），可写在 deploy.env}"
: "${DEPLOY_KEY:?请设置 DEPLOY_KEY（ssh 私钥路径），可写在 deploy.env}"

# 代码树。**feed/ 下那三个是快照**，首次部署让页面有东西可读；此后由
# sync_feed.sh 每小时覆盖——数据同步和代码部署分开，因为代码要人工核验、数据不要。
FILES=(index.html
       trades/index.html
       data/consensus.json data/monitor.json
       feed/market.json feed/strategies.json feed/research.json
       fonts/LICENSE.md
       fonts/chakra-petch-600.woff2 fonts/chakra-petch-700.woff2
       fonts/ibm-plex-mono-400.woff2 fonts/ibm-plex-mono-500.woff2
       fonts/ibm-plex-sans-var.woff2)
for f in "${FILES[@]}"; do
  [ -f "$HERE/$f" ] || { echo "缺少 $f" >&2; exit 1; }
done

SSH=(ssh -i "$DEPLOY_KEY" -o StrictHostKeyChecking=accept-new)
"${SSH[@]}" "$DEPLOY_TARGET" "mkdir -p '$DEPLOY_ROOT/trades' '$DEPLOY_ROOT/data' '$DEPLOY_ROOT/feed' '$DEPLOY_ROOT/fonts'"
for f in "${FILES[@]}"; do
  d="$(dirname "$f")"; b="$(basename "$f")"
  echo "→ $f ($(wc -c < "$HERE/$f") 字节)"
  scp -i "$DEPLOY_KEY" -o StrictHostKeyChecking=accept-new "$HERE/$f" "$DEPLOY_TARGET:$DEPLOY_ROOT/$d/.$b.new"
  "${SSH[@]}" "$DEPLOY_TARGET" "mv '$DEPLOY_ROOT/$d/.$b.new' '$DEPLOY_ROOT/$d/$b'"
done
echo "✓ 已部署"
