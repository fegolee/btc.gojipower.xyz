#!/usr/bin/env bash
# 把交易系统每小时产出的三个 JSON 同步进 web root 的 feed/。
#
# **在服务器上跑**（cron，每小时一次）。它和 deploy.sh 是两件事：
# 代码部署要人工核验，数据同步不要——所以别把它们合成一步。
#
#   FEED_SRC=https://raw.githubusercontent.com/<owner>/<repo>/main \
#   FEED_DIR=/var/www/btc.gojipower.xyz/feed ./sync_feed.sh
#
# 配置也可以写在同目录的 feed.env（见 feed.env.example，不进仓库）。
# cron 例：  7 * * * * /opt/btc-site/sync_feed.sh >>/var/log/btc-feed.log 2>&1
#
# 四道闸门，任何一道不过就**不装那个文件**——页面会按它自己的 freshness
# 如实显示「已超容忍」，而那比装一个坏文件好得多。
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
[ -f "$HERE/feed.env" ] && . "$HERE/feed.env"
: "${FEED_SRC:?请设置 FEED_SRC（数据仓库的 raw 基址，不带结尾斜杠）}"
: "${FEED_DIR:?请设置 FEED_DIR（web root 下的 feed 目录）}"
command -v python3 >/dev/null || { echo "需要 python3 来校验 JSON" >&2; exit 2; }

FILES=(market.json strategies.json research.json)
mkdir -p "$FEED_DIR"
ts(){ date -u '+%Y-%m-%dT%H:%M:%SZ'; }
fail=0

for f in "${FILES[@]}"; do
  tmp="$FEED_DIR/.$f.new.$$"
  trap 'rm -f "$tmp"' EXIT
  # ① 取得到吗（只认 200；错误页也是 200 的情况由 ②③ 兜住）
  if ! curl -fsS --max-time 60 -o "$tmp" "$FEED_SRC/$f"; then
    echo "$(ts) ✗ $f 取不到，保留原文件"; fail=1; rm -f "$tmp"; continue
  fi
  # ②③④ 解析得了吗 / 是不是这个契约 / 有没有比现有的旧
  if ! python3 - "$tmp" "$FEED_DIR/$f" <<'PY'
import json, sys, pathlib
new, cur = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
try:
    d = json.loads(new.read_text(encoding="utf-8"))
except Exception as e:
    sys.exit(f"解析不了：{e}")
if not isinstance(d, dict) or "schema_version" not in d or "generated_at" not in d:
    sys.exit("不是这个契约（缺 schema_version 或 generated_at）")
if cur.exists():
    try:
        old = json.loads(cur.read_text(encoding="utf-8"))
        if old.get("generated_at") and d["generated_at"] < old["generated_at"]:
            sys.exit(f"比现有的旧（新 {d['generated_at']} < 现 {old['generated_at']}），不覆盖")
    except SystemExit: raise
    except Exception: pass          # 现有那份坏了就让新的覆盖它
PY
  then
    echo "$(ts) ✗ $f 没过闸门，保留原文件"; fail=1; rm -f "$tmp"; continue
  fi
  # 原子改名——消费者永远读不到半个文件
  chmod 644 "$tmp"; mv -f "$tmp" "$FEED_DIR/$f"
  echo "$(ts) ✓ $f  $(wc -c < "$FEED_DIR/$f") 字节"
  trap - EXIT
done

exit $fail
