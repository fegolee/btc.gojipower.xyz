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

# ── 严格校验：类型 / 范围 / 枚举取值 ───────────────────────────────
#
# **刻意不做「拒绝未知键」**：契约第②条规定次版本号就是用来加字段的
# （生产方 1.0.1 → 1.1.0 → 1.3.0 → 1.4.0 全是这么加的），拒绝未知键
# 等于把每一次兼容升级都判成故障 —— 那是一道会天天误报的闸门，
# 而天天误报的闸门没人看。所以查的是：**枚举字段的允许取值**、
# 数值的类型与范围、必需字段在不在。
#
# 范围取「物理上不可能」那一档，不取「看着不对」那一档：
# 一个手挑的「合理区间」迟早会在某天正常行情上报一次，然后就没人看了；
# 而 0 ≤ 百分比 ≤ 100、盈亏比 > 0、笔数是非负整数这些是恒真的。
NUM = (int, float)
def is_num(v):  return isinstance(v, NUM) and not isinstance(v, bool)
def is_int(v):  return isinstance(v, int) and not isinstance(v, bool)

NOW = time.time()
def chk_fresh(where, f):
    """每个 freshness 块：as_of_epoch 必须是像样的 epoch，tolerance_hours 必须 > 0。
    页面按 as_of_epoch + tolerance_hours 自己算过期（不读冻住的 is_stale），
    所以这两个字段坏掉 = 过期判断静默失效。"""
    if not isinstance(f, dict): return [f"{where}.freshness 不是对象"]
    out = []
    ae = f.get("as_of_epoch")
    if not is_int(ae):
        out.append(f"{where}.freshness.as_of_epoch 不是整数（{ae!r}）")
    elif not (1_600_000_000 < ae < NOW + 86400):
        # 下界 2020-09，上界「明天」——未来的时刻会让它永远「新鲜」
        out.append(f"{where}.freshness.as_of_epoch 不像个时刻（{ae}）")
    th = f.get("tolerance_hours")
    if not is_num(th) or th <= 0 or th > 24 * 90:
        out.append(f"{where}.freshness.tolerance_hours 不是正的小时数（{th!r}）")
    if "as_of" in f and epoch(f["as_of"]) is None:
        out.append(f"{where}.freshness.as_of 不是认得出的 ISO 时刻（{f['as_of']!r}）")
    return out

def walk_fresh(o, path=""):
    """和页面同构的递归：层级和数组都要走进去。
    **数量也要印出来** —— 只查违例的话，一个退化成只走 7 个块的遍历
    会和「16 个全过」印出同一句话（覆盖数只在失败时才露面，等于它从不作证）。"""
    out, cnt = [], 0
    if isinstance(o, list):
        for i, v in enumerate(o):
            a, b = walk_fresh(v, f"{path}[{i}]"); out += a; cnt += b
        return out, cnt
    if isinstance(o, dict):
        if isinstance(o.get("freshness"), dict) or "freshness" in o:
            nm = o.get("name") or o.get("key") or path or "(顶层)"
            out += chk_fresh(nm, o.get("freshness")); cnt += 1
        for k, v in o.items():
            if k == "freshness": continue
            a, b = walk_fresh(v, f"{path}.{k}" if path else k); out += a; cnt += b
        return out, cnt
    return out, 0

OUTCOMES = {"tp", "stop", "timeout", "open", "tp1", "tp2", None}
SIDES = {"long", "short"}

def chk_strategies(d):
    out = []
    p_ = d.get("primary")
    if not isinstance(p_, dict): return ["primary 不是对象"]
    for k, lo, hi in [("n", 0, 10**6), ("not_loss_rate_pct", 0, 100),
                      ("breakeven_win_rate_pct", 0, 100), ("rr_actual", 0, 10**4),
                      ("rr_design", 0, 10**4), ("hold_median_h", 0, 10**5)]:
        v = p_.get(k)
        if v is None: continue
        if not is_num(v): out.append(f"primary.{k} 不是数（{v!r}）"); continue
        if not (lo <= v <= hi): out.append(f"primary.{k} 出界（{v}，要 {lo}~{hi}）")
    if p_.get("n") is not None and not is_int(p_["n"]):
        out.append(f"primary.n 不是整数（{p_['n']!r}）")
    for k in ("r_per_trade", "r_total"):
        if p_.get(k) is not None and not is_num(p_[k]):
            out.append(f"primary.{k} 不是数（{p_[k]!r}）")
    for i, t in enumerate(p_.get("trades") or []):
        if not isinstance(t, dict): out.append(f"trades[{i}] 不是对象"); continue
        if not is_int(t.get("ts_epoch")):
            out.append(f"trades[{i}].ts_epoch 不是整数（{t.get('ts_epoch')!r}）")
        if t.get("side") not in SIDES:
            out.append(f"trades[{i}].side 不在许可取值里（{t.get('side')!r}）")
        if t.get("outcome") not in OUTCOMES:
            out.append(f"trades[{i}].outcome 不在许可取值里（{t.get('outcome')!r}）")
        for k in ("entry", "stop", "target", "net_r"):
            if t.get(k) is not None and not is_num(t[k]):
                out.append(f"trades[{i}].{k} 不是数（{t[k]!r}）")
    ex = p_.get("exits")
    if ex is not None:
        if not isinstance(ex, list): out.append("primary.exits 不是数组")
        else:
            tot = 0
            for i, x in enumerate(ex):
                if not isinstance(x, dict): out.append(f"exits[{i}] 不是对象"); continue
                if x.get("outcome") not in OUTCOMES:
                    out.append(f"exits[{i}].outcome 不在许可取值里（{x.get('outcome')!r}）")
                if x.get("n") is not None:
                    if not is_int(x["n"]): out.append(f"exits[{i}].n 不是整数（{x['n']!r}）")
                    else: tot += x["n"]
            # 分臂笔数合计 ≤ n（未结的那些不在任何一臂里），**不是 == n**。
            # 真数据实测 85 笔里分臂合计 85，而「正好相等」是个会变的性质：
            # 只要有一笔还开着，== 就会把一份好数据拦下来。
            if is_int(p_.get("n")) and tot and tot > p_["n"]:
                out.append(f"exits 的笔数合计 {tot} 大于 primary.n {p_['n']}")
    return out

def chk_market(d):
    out = []
    o = d.get("orderflow")
    if o is None: return out
    if not isinstance(o, dict): return ["orderflow 不是对象"]
    fu = o.get("funding") or {}
    for k, lim in [("annualized_pct", 10**4), ("change_24h_pp", 10**4),
                   ("rate_pct_8h", 100)]:
        v = fu.get(k)
        if v is not None and (not is_num(v) or abs(v) > lim):
            out.append(f"orderflow.funding.{k} 不是像样的数（{v!r}）")
    oi = o.get("open_interest") or {}
    for k in ("btc", "usd_notional"):
        v = oi.get(k)
        if v is not None and (not is_num(v) or v < 0):
            out.append(f"orderflow.open_interest.{k} 不是非负数（{v!r}）")
    # btc × 价 ≈ usd_notional 这条恒等式由生产方那边查（它有价）；
    # 这里只拦「单位写错一个数量级」那种：BTC 持仓量不可能大于总供给。
    if is_num(oi.get("btc")) and oi["btc"] > 21_000_000:
        out.append(f"orderflow.open_interest.btc 大于 BTC 总供给（{oi['btc']}）")
    dp = o.get("depth") or {}
    for k in ("bid_usd", "ask_usd"):
        v = dp.get(k)
        if v is not None and (not is_num(v) or v < 0):
            out.append(f"orderflow.depth.{k} 不是非负数（{v!r}）")
    return out

def chk_research(d):
    out = []
    ls = d.get("data_layers")
    if ls is None: return out
    if not isinstance(ls, list): return ["data_layers 不是数组"]
    for i, l in enumerate(ls):
        if not isinstance(l, dict): out.append(f"data_layers[{i}] 不是对象"); continue
        # 字段名是 key（我第一版照记忆写了 name，于是新校验把真数据全拦了——
        # **照记忆写校验，它测的是我的记忆，不是契约**）。
        idk = l.get("key") if l.get("key") is not None else l.get("name")
        if not isinstance(idk, str) or not idk.strip():
            out.append(f"data_layers[{i}] 没有可读的 key（{l.get('key')!r}）")
        if l.get("rows") is not None and not is_int(l["rows"]):
            out.append(f"data_layers[{i}].rows 不是整数（{l['rows']!r}）")
    return out

CHECKERS = {"market.json": chk_market, "strategies.json": chk_strategies,
            "research.json": chk_research}

strict, nfresh = [], 0
for f in files:
    d = json.loads((pathlib.Path(stage) / f).read_text(encoding="utf-8"))
    a, b = walk_fresh(d); strict += [f"{f}: {x}" for x in a]; nfresh += b
    fn = CHECKERS.get(f)
    if fn: strict += [f"{f}: {x}" for x in fn(d)]

if strict:
    print("   严格校验没过：", file=sys.stderr)
    for x in strict: print("   · " + x, file=sys.stderr)
    sys.exit(1)

# ── 混批：三份的 generated_at 必须相同 ───────────────────────────────
#
# 原来这里只打一句「提示」然后放行，理由写的是「按 SHA 取已经保证来自同一批」。
# **那句话是对的，而它答的不是这个问题**：同一个提交里的三份文件，生产方
# 仍然可能是分两次写进去的。页面要跨文件一起读（比如拿 strategies 的 n
# 配 market 的时刻），所以「同一个提交」保证不了「同一代数据」。
# → 不同就整批不装，保留上一批。
if len(set(gens.values())) > 1:
    print("   · 这三份不是同一批数据（generated_at 不同）：", file=sys.stderr)
    for f, g in gens.items(): print(f"       {f}  {g}", file=sys.stderr)
    print("   · 整批不装，保留上一批，等下一个提交。", file=sys.stderr)
    sys.exit(1)

print(f"   校验：freshness {nfresh} 块、三份同批（{list(gens.values())[0]}）", file=sys.stderr)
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
