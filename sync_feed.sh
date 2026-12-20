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
import json, sys, pathlib, re, calendar, time

def epoch(s):
    """ISO 时刻 → epoch。**不比字符串**：字典序等于时间序只在格式永不变化时
    成立，而那是一个偶然性质，不是约定。接受 Z 与 ±HH:MM / ±HHMM 偏移，
    别的形状返回 None（由调用方决定怎么办）。"""
    if not isinstance(s, str): return None
    m = re.fullmatch(r"(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(?:\.\d+)?"
                     r"(Z|[+-]\d{2}:?\d{2})", s.strip())
    if not m: return None
    t = calendar.timegm(time.strptime(m.group(1), "%Y-%m-%dT%H:%M:%S"))
    off = m.group(2)
    if off == "Z": return t
    sign = 1 if off[0] == "+" else -1
    hh, mm = off[1:].replace(":", "")[:2], off[1:].replace(":", "")[2:]
    return t - sign * (int(hh) * 3600 + int(mm) * 60)

new, cur = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
try:
    d = json.loads(new.read_text(encoding="utf-8"))
except Exception as e:
    sys.exit(f"解析不了：{e}")
if not isinstance(d, dict) or "schema_version" not in d or "generated_at" not in d:
    sys.exit("不是这个契约（缺 schema_version 或 generated_at）")
# 契约第①条：主版本号变 = 破坏性改动。**次版本号只加字段，必须放行**——
# 生产方 1.0.1 → 1.1.0 就是这么加的 readings，挡住它等于把一次兼容的升级
# 当成故障。而主版本变了就不装：装进去页面会拿旧读法渲染一半，
# 而「少几个字段」在页面上是沉默的。升级页面之后改这里的 EXPECT_MAJOR。
EXPECT_MAJOR = 1
_m = re.match(r"^(\d+)\.", str(d["schema_version"]))
if not _m:
    sys.exit(f"schema_version 不是语义版本：{d['schema_version']!r}")
if int(_m.group(1)) != EXPECT_MAJOR:
    sys.exit(f"主版本号对不上（文件 {d['schema_version']}，这套页面认得 "
             f"{EXPECT_MAJOR}.x）——先升级页面再放行")
t_new = epoch(d["generated_at"])
if t_new is None:
    sys.exit(f"generated_at 不是认得出的 ISO 时刻：{d['generated_at']!r}")
if cur.exists():
    try:
        old = json.loads(cur.read_text(encoding="utf-8"))
        t_old = epoch(old.get("generated_at"))
        # 现有那份读不出时刻就让新的覆盖它（它本来就是可疑的那一份）
        if t_old is not None and t_new < t_old:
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
