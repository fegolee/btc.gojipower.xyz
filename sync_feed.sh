#!/usr/bin/env bash
# 把交易系统每小时产出的三个 JSON 同步进 web root 的 feed/。
#
# **在服务器上跑**（cron，每小时一次）。它和 deploy.sh 是两件事：
# 代码部署要人工核验，数据同步不要——所以别把它们合成一步。
#
#   FEED_REPO=owner/repo  FEED_DIR=/var/www/btc.gojipower.xyz/feed ./sync_feed.sh
#
# 配置也可以写在同目录的 feed.env（见 feed.env.example，不进仓库）。
# cron 例：  7 * * * * /opt/btc-site/sync_feed.sh >>/var/log/btc-feed.log 2>&1
#
# ## 整批，不是逐个
#
# 旧版逐个从 `main` 取、逐个替换，有两个毛病，而**两个都不报错**：
#
#   ① 三份可能来自**不同提交** —— 取第一份和取第三份之间上游推了一次，
#      装上去的就是半旧半新的一组。而页面会把它当成一致的一份来读。
#   ② 一份不过闸门时，前面那几份**已经装进去了** —— 于是 feed 目录里
#      留下一个谁都没设计过的半新状态。
#
# 现在：**先钉死一个提交 SHA，三份都从它取、都过完闸门，才整批替换；
# 任何一份不过，一份都不装，上一批原样留着。**
#
# 残留的窗口要说清楚：三次 `mv` 之间有几毫秒，理论上有人能读到混合的一对。
# 要彻底消掉它得用「目录软链整体切换」，而那要动服务器的站点配置。
# 这里不做，**而是把提交 SHA 写进 feed/source.json**，让「这三份是不是同一批」
# 变成一个可以事后核对的事实，而不是一句承诺。
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
[ -f "$HERE/feed.env" ] && . "$HERE/feed.env"
: "${FEED_REPO:?请设置 FEED_REPO（数据仓库，形如 owner/repo）}"
: "${FEED_DIR:?请设置 FEED_DIR（web root 下的 feed 目录）}"
FEED_BRANCH="${FEED_BRANCH:-main}"
# 这两个的默认值就是生产地址。可覆盖，**唯一的用途是在本地把「任一失败整批不装」
# 真的跑一遍** —— 那条验收在真仓库上造不出来（没法让它只坏一份），
# 而一条跑不起来的验收和没有验收在报告里长得一模一样。
FEED_API="${FEED_API:-https://api.github.com}"
FEED_RAW="${FEED_RAW:-https://raw.githubusercontent.com}"
command -v python3 >/dev/null || { echo "需要 python3 来校验 JSON" >&2; exit 2; }

FILES=(market.json strategies.json research.json)
EXPECT_MAJOR="${EXPECT_MAJOR:-1}"
mkdir -p "$FEED_DIR"
ts(){ date -u '+%Y-%m-%dT%H:%M:%SZ'; }

STAGE="$(mktemp -d "${TMPDIR:-/tmp}/feedsync.XXXXXX")"
cleanup(){ rm -rf "$STAGE"; }
trap cleanup EXIT

# ── ⓪ 先钉死一个提交。拿不到就不同步 ──────────────────────────────
# 用 API 而不是 raw：**raw 有 5 分钟 CDN 缓存**，刚推上去的内容它会给旧的。
# 按 SHA 取则不受影响——一个 SHA 的内容永不改变，所以缓存命中也是对的。
SHA="$(curl -fsS --max-time 30 \
        "$FEED_API/repos/$FEED_REPO/commits/$FEED_BRANCH" \
        -H 'Accept: application/vnd.github.sha' 2>/dev/null || true)"
case "$SHA" in
  [0-9a-f]*) [ ${#SHA} -ge 7 ] || SHA="" ;;
  *) SHA="" ;;
esac
if [ -z "$SHA" ]; then
  echo "$(ts) ✗ 取不到 $FEED_REPO@$FEED_BRANCH 的提交 SHA，这一轮不同步（上一批原样保留）" >&2
  exit 1
fi

# ── ① 三份都从同一个 SHA 取 ─────────────────────────────────────
for f in "${FILES[@]}"; do
  if ! curl -fsS --max-time 60 -o "$STAGE/$f" \
       "$FEED_RAW/$FEED_REPO/$SHA/$f" 2>/dev/null; then
    echo "$(ts) ✗ ${SHA:0:7} 取不到 $f，整批不装（上一批原样保留）" >&2
    exit 1
  fi
done

# ── ②③④ 三份一起校验：解析得了吗 / 是不是这个契约 / 有没有比现有的旧 ──
if ! python3 - "$STAGE" "$FEED_DIR" "$EXPECT_MAJOR" "${FILES[@]}" <<'PY'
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

stage, dst, expect_major, *files = sys.argv[1:]
expect_major = int(expect_major)
problems, gens = [], {}

for f in files:
    try:
        d = json.loads((pathlib.Path(stage) / f).read_text(encoding="utf-8"))
    except Exception as e:
        problems.append(f"{f}: 解析不了（{e}）"); continue
    if not isinstance(d, dict) or "schema_version" not in d or "generated_at" not in d:
        problems.append(f"{f}: 不是这个契约（缺 schema_version 或 generated_at）"); continue

    # 契约第①条：主版本号变 = 破坏性改动。**次版本号只加字段，必须放行**——
    # 生产方 1.0.1 → 1.1.0 → 1.3.0 都是这么加的字段，挡住它等于把一次兼容的
    # 升级当成故障。而主版本变了就不装：装进去页面会拿旧读法渲染一半，
    # 而「少几个字段」在页面上是沉默的。升级页面之后改 EXPECT_MAJOR。
    m = re.match(r"^(\d+)\.", str(d["schema_version"]))
    if not m:
        problems.append(f"{f}: schema_version 不是语义版本（{d['schema_version']!r}）"); continue
    if int(m.group(1)) != expect_major:
        problems.append(f"{f}: 主版本号对不上（文件 {d['schema_version']}，"
                        f"这套页面认得 {expect_major}.x）——先升级页面再放行"); continue

    t_new = epoch(d["generated_at"])
    if t_new is None:
        problems.append(f"{f}: generated_at 不是认得出的 ISO 时刻（{d['generated_at']!r}）"); continue
    gens[f] = d["generated_at"]

    cur = pathlib.Path(dst) / f
    if cur.exists():
        try:
            old = json.loads(cur.read_text(encoding="utf-8"))
            t_old = epoch(old.get("generated_at"))
            # 现有那份读不出时刻就让新的覆盖它（它本来就是可疑的那一份）
            if t_old is not None and t_new < t_old:
                problems.append(f"{f}: 比现有的旧（新 {d['generated_at']} < 现 {old['generated_at']}）")
        except Exception:
            pass

if problems:
    for p in problems: print("   · " + p, file=sys.stderr)
    sys.exit(1)

# 三份的 generated_at 不一致不算失败——生产方是一次写三份，所以正常情况下相同；
# 真不同只说明上游那一轮分了两次写，而**按 SHA 取已经保证它们来自同一批**。
if len(set(gens.values())) > 1:
    print("   · 提示：三份的 generated_at 不完全相同 " + repr(gens), file=sys.stderr)
PY
then
  echo "$(ts) ✗ ${SHA:0:7} 有文件没过闸门，**整批不装**（上一批原样保留）" >&2
  exit 1
fi

# ── ⑤ 三份全过了，才整批替换 ────────────────────────────────────
for f in "${FILES[@]}"; do
  chmod 644 "$STAGE/$f"
  mv -f "$STAGE/$f" "$FEED_DIR/$f"      # 原子改名——消费者永远读不到半个文件
done
printf '{"commit":"%s","repo":"%s","branch":"%s","synced_at":"%s"}\n' \
  "$SHA" "$FEED_REPO" "$FEED_BRANCH" "$(ts)" > "$STAGE/source.json"
chmod 644 "$STAGE/source.json"; mv -f "$STAGE/source.json" "$FEED_DIR/source.json"

echo "$(ts) ✓ ${SHA:0:7} 整批装上 $(for f in "${FILES[@]}"; do printf '%s(%s字节) ' "$f" "$(wc -c < "$FEED_DIR/$f" | tr -d ' ')"; done)"
