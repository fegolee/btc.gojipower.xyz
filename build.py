#!/usr/bin/env python3
"""生成 btc.gojipower.xyz 的「实盘轨迹」页：联合状态的真实成交。

    python3 build.py            # 写 index.html
    python3 build.py --check    # 只核数据，不写文件

底料库用 `BTC_FEATURES_DB` 指定；它**不在这个仓库里**。

产出是**一个自包含的 HTML 文件**（CSS / JS / 数据全部内联），所以：

* 不加端口、不加容器 —— 这台 Mac mini 是只读副本，起容器就是造第二个写者；
* 哪里都能部署（丢进任何静态托管即可），也能直接 `open` 本地文件看；
* 只用标准库，宿主机的 python3 3.9 跑得动。

## 这一页的位置（2026-12-20 更新）

最初（2026-12-20 上午）的决定是只放这一页、不提供策略分析。同日晚些时候
FegoLee 改为**放完整版**：网站根目录 `index.html` 是研究台（今日市场、本周共识、
策略状态、准入标准、研究日志、数据源），读 `feed/*.json` 与 `data/*.json` 渲染；这一页退到
`trades/index.html`，作为「实盘轨迹」子页。

这一页本身的口径不变：没有任何「建议 / 信号 / 跟单」字样，标题那一行**必须**挂
「正在研究测试」。策略分析放在根目录的研究台，不放在这一页。

## 三个数必须并排印

不亏比例单独印会被读成接近保本。**实际**盈亏比把到期那一臂算进来之后只有
约 1.3（设计是 2.0），所以保本线不是设计盈亏比对应的 33.3%。三个数一起印，
而且保本线**由实际盈亏比算出来**，不写死。

## 「数据截至」从哪来

副本上读 `logs/sync_from_cloud.json` 的 `at`（**不是 `ts`**，那个键不存在，
我第一版猜错过一次，印出 1970）；权威机上没有那份清单，就退回用源表的
`MAX(ts)`。两种来源在页面上**说明是哪一种** —— 「不知道」和「旧了」要分得开。
"""

import argparse
import html
import json
import os
import re
import sqlite3
import statistics
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DS = ROOT / "ds"                    # 组件源码，跟仓库一起走
OUT = ROOT / "trades" / "index.html"  # 实盘轨迹子页；根目录 index.html 是研究台

# 底料库不在这个仓库里（334MB，而且是交易系统的内部库）。
# 用 BTC_FEATURES_DB 指它，默认按「网站仓库和交易仓库同级」猜一个。
DB = Path(os.getenv("BTC_FEATURES_DB")
          or ROOT.parent / "ai-btc-trader" / "data" / "btc_features.sqlite3")

LEAD_H, TAIL_H = 12, 3          # K 线窗口：入场前 / 出场后各留几小时
RECENT = 12                      # 主列表默认展示多少笔
STOP_PCT, TARGET_PCT, HOLD_H, FEE_RT = 1.0, 2.0, 24, 0.06


def ro(path: Path) -> sqlite3.Connection:
    """只读连接。测试脚本绝不许以读写方式打开 data/ 下的真库。"""
    c = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    c.row_factory = sqlite3.Row
    return c


def asof(conn) -> tuple[str, str]:
    """返回 (人读的时刻, 它是怎么来的)。"""
    mark = ROOT / "logs" / "sync_from_cloud.json"
    if mark.exists():
        try:
            at = int(json.load(open(mark, encoding="utf-8"))["at"])
            return (time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(at)),
                    "副本快照时刻")
        except Exception:
            pass                           # 读不出来就退回源表，别猜
    m = conn.execute("SELECT MAX(ts) FROM joint_state_obs").fetchone()[0]
    return (time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(int(m))),
            "源表 MAX(ts)（本机是权威机，没有快照清单）")


def trades(conn) -> list[dict]:
    return [dict(r) for r in conn.execute(
        "SELECT ts, price, cell, side, entry, stop, target, outcome, net_R, "
        "       resolved_at FROM joint_state_obs "
        "WHERE is_trade=1 AND outcome IS NOT NULL ORDER BY ts")]


def bars(conn, t: dict) -> list[dict]:
    """入场前 LEAD_H 到出场后 TAIL_H 的小时棒，由 flow_1m 聚出来。

    `t` 是**开盘**时刻，所以决策时刻落在 [t, t+3600) 的那一根是入场棒。
    `flow_1m` 每天有约 6 小时「行在、值空」（现货日归档比永续早约 6 小时），
    所以必须 `AND perp_high IS NOT NULL` —— 判数据齐没齐要数可用行，不是数行。
    """
    lo, hi = t["ts"] - LEAD_H * 3600, t["resolved_at"] + TAIL_H * 3600
    rows = conn.execute(
        "SELECT ts/3600*3600 AS h, MAX(perp_high) AS hi, MIN(perp_low) AS lo, "
        "       MIN(ts) AS t0, MAX(ts) AS t1 FROM flow_1m "
        "WHERE ts>=? AND ts<? AND perp_high IS NOT NULL "
        "GROUP BY h ORDER BY h", (lo, hi)).fetchall()
    if not rows:
        return []
    edge = {}
    for r in conn.execute(
            "SELECT ts, perp_close FROM flow_1m WHERE ts>=? AND ts<? "
            "AND perp_high IS NOT NULL", (lo, hi)):
        b = r["ts"] // 3600 * 3600
        e = edge.setdefault(b, {})
        if "o_ts" not in e or r["ts"] < e["o_ts"]:
            e["o_ts"], e["o"] = r["ts"], r["perp_close"]
        if "c_ts" not in e or r["ts"] > e["c_ts"]:
            e["c_ts"], e["c"] = r["ts"], r["perp_close"]
    out = []
    for r in rows:
        e = edge.get(r["h"])
        if not e:
            continue
        out.append({"t": int(r["h"]), "o": e["o"], "h": r["hi"],
                    "l": r["lo"], "c": e["c"]})
    return out


def summarise(tr: list[dict]) -> dict:
    by = {}
    for t in tr:
        by.setdefault(t["outcome"], []).append(t)
    hold = sorted((t["resolved_at"] - t["ts"]) / 3600 for t in tr)
    wins = [t for t in tr if t["net_R"] > 0]
    loss = [t for t in tr if t["net_R"] <= 0]
    mw = sum(t["net_R"] for t in wins) / len(wins) if wins else 0.0
    ml = abs(sum(t["net_R"] for t in loss) / len(loss)) if loss else 0.0
    rr = (mw / ml) if ml else float("nan")
    arms = []
    for o in ("tp", "stop", "timeout"):
        g = by.get(o, [])
        if not g:
            continue
        h = sorted((x["resolved_at"] - x["ts"]) / 3600 for x in g)
        arms.append({"outcome": o, "n": len(g), "pct": 100.0 * len(g) / len(tr),
                     "mean": sum(x["net_R"] for x in g) / len(g),
                     "sum": sum(x["net_R"] for x in g),
                     "hold": statistics.median(h)})
    return {"n": len(tr), "wins": len(wins),
            "win_pct": 100.0 * len(wins) / len(tr),
            "sum_r": sum(t["net_R"] for t in tr),
            "mean_r": sum(t["net_R"] for t in tr) / len(tr),
            "hold_med": statistics.median(hold),
            "rr": rr,
            # 保本线由**实际**盈亏比算，不写死；设计 rr=2.0 对应的 33.3%
            # 不是这条线的保本线，到期那一臂把它吃掉了。
            "breakeven": 100.0 / (1.0 + rr) if rr == rr and rr > 0 else float("nan"),
            "arms": arms,
            "long_n": sum(1 for t in tr if t["side"] == "long")}


def jnum(v, nd=1):
    return "null" if v is None else f"{v:.{nd}f}"


def js_bars(bs):
    return "[" + ",".join(
        "{t:%d,o:%s,h:%s,l:%s,c:%s}" % (b["t"], jnum(b["o"]), jnum(b["h"]),
                                        jnum(b["l"]), jnum(b["c"]))
        for b in bs) + "]"


def js_trade(t):
    return ('{ts:%d,entry:%s,stop:%s,target:%s,outcome:"%s",netR:%.4f,'
            'resolvedAt:%d,side:"%s"}'
            % (t["ts"], jnum(t["entry"]), jnum(t["stop"]), jnum(t["target"]),
               t["outcome"], t["net_R"], t["resolved_at"], t["side"]))


def when(ts):
    return time.strftime("%m-%d %H:%M", time.gmtime(ts))


OUTCOME_CN = {"tp": "到目标", "stop": "止损", "timeout": "到期平仓"}


def build(conn) -> str:
    tr = trades(conn)
    if not tr:
        raise SystemExit("没有已裁成交，不生成页面（空页面比没有页面更糟）")
    s = summarise(tr)
    stamp, src = asof(conn)

    picks = [("latest", tr[-1], "最近一笔")]
    for o in ("tp", "stop", "timeout"):
        g = [t for t in tr if t["outcome"] == o]
        if g and g[-1]["ts"] != tr[-1]["ts"]:
            picks.append((o, g[-1], OUTCOME_CN[o]))

    charts, missing = [], []
    for key, t, label in picks:
        bs = bars(conn, t)
        if not bs:
            missing.append(label)
        charts.append((key, t, label, bs))

    rows = [{"when": when(t["ts"]), "outcome": t["outcome"],
             "entry": f"{t['entry']:.1f}", "stop": f"{t['stop']:.1f}",
             "target": f"{t['target']:.1f}",
             "netR": f"{t['net_R']:+.2f} R",
             "hold": f"{(t['resolved_at'] - t['ts']) / 3600:.2f} h"}
            for t in reversed(tr)]

    css = (DS / "tokens.css").read_text("utf-8") + "\n" + \
          (DS / "bundle.css").read_text("utf-8")
    js = (DS / "bundle.js").read_text("utf-8")
    basis = (f"联合状态 做多・止损{STOP_PCT:g}%・目标{TARGET_PCT:g}%"
             f"・时限{HOLD_H}h・费来回{FEE_RT:g}%")

    chart_js = []
    for key, t, label, bs in charts:
        chart_js.append(
            "  GojiBTC.mount(GojiBTC.TradeChart({bars:%s,trade:%s,"
            "caption:%s,basis:%s,asof:%s,source:%s}), "
            "document.getElementById(%s));"
            % (js_bars(bs), js_trade(t),
               json.dumps(f"{label}。灰底是持仓窗口，三条水平线靠线型区分"
                          f"（点=入场、短虚=止损、长虚=目标）。", ensure_ascii=False),
               json.dumps(basis, ensure_ascii=False),
               json.dumps(f"数据截至 {stamp}", ensure_ascii=False),
               json.dumps("joint_state_obs + flow_1m", ensure_ascii=False),
               json.dumps("c-" + key)))

    arms_html = "".join(
        f'<div class="gb-tc__stat"><div class="gb-label">{OUTCOME_CN[a["outcome"]]}'
        f'</div><div class="gb-figure">{a["n"]} 笔 · {a["pct"]:.1f}%</div>'
        f'<div class="gb-caption">均值 {a["mean"]:+.4f} R · 合计 {a["sum"]:+.2f} R'
        f' · 中位持仓 {a["hold"]:.2f} h</div></div>'
        for a in s["arms"])

    gap = s["win_pct"] - s["breakeven"]
    be_line = (f'不亏 <b>{s["win_pct"]:.1f}%</b>（{s["wins"]}/{s["n"]}）'
               f' · <b>实际</b>盈亏比 <b>{s["rr"]:.2f}</b>'
               f' · 按它算保本要 <b>{s["breakeven"]:.1f}%</b>'
               f' ⇒ 差 <b>{gap:+.1f}pp</b>')

    miss_html = ("" if not missing else
                 f'<p class="gb-caption gb-warn">有 {len(missing)} 张图取不到 K 线'
                 f'（{"、".join(missing)}），那几张不画。</p>')

    return f"""<!doctype html>
<html lang="zh" data-theme="dark">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>实盘轨迹 · 联合状态 — btc.gojipower.xyz</title>
<meta name="description" content="联合状态这条线的真实成交：入场、止损、止盈钉在 K 线上，结局、净盈亏、持仓时间逐笔列出。正在研究测试，不是交易建议。">
<meta name="robots" content="noindex">
<script>
  /* 跟随系统深浅。放 <head> 里、在 body 渲染之前跑，否则会闪一下。
     **刻意不改 tokens.css**：那一份是设计系统和这个页面共用的，
     在它里面加 prefers-color-scheme 就要把 21 个色值再写一遍
     ——同一个集合写在两处。这里只是选一个已经存在的主题名。 */
  try {{
    document.documentElement.setAttribute("data-theme",
      window.matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark");
  }} catch (e) {{ /* 读不到就用 HTML 上写死的 dark */ }}
</script>
<style>
{css}
html,body{{margin:0;background:var(--bg);}}
body{{font-family:var(--font-sans);color:var(--ink);
  padding:var(--space-5) var(--space-4) var(--space-8);
  padding-left:max(var(--space-4),env(safe-area-inset-left));
  padding-right:max(var(--space-4),env(safe-area-inset-right));}}
.wrap{{max-width:var(--content-max);margin:0 auto;display:grid;gap:var(--space-6);}}
.head{{display:grid;gap:var(--space-3);}}
.head__top{{display:flex;align-items:center;gap:var(--space-3);flex-wrap:wrap;}}
.sec{{display:grid;gap:var(--space-4);}}
.sec>h2{{margin:0;font-family:var(--font-sans);font-size:17px;line-height:24px;
  font-weight:600;color:var(--ink);}}
.four{{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));
  gap:var(--space-4);}}
.rule{{border:0;border-top:1px solid var(--line);margin:0;}}
details>summary{{cursor:pointer;min-height:var(--tap-min);display:flex;
  align-items:center;font-size:14px;color:var(--ink-dim);}}
footer{{color:var(--ink-faint);font-size:12px;line-height:18px;
  display:grid;gap:var(--space-2);}}
</style>
</head>
<body class="gb-root">
<div class="wrap">

  <header class="head">
    <div class="head__top">
      <div class="gb-page-title">实盘轨迹 · 联合状态</div>
      <span id="badge"></span>
    </div>
    <p class="gb-caption">三个 24 小时滞后窗的变量（现货 CVD、资金费变化、持仓量变化）
      决定一张 8 格查找表，落在 <code class="gb-code">long</code> 的格子就做多。
      下面是这条线<b>真实下过的每一笔</b>。数据截至 {html.escape(stamp)}（{html.escape(src)}）。</p>
    <p class="gb-caption gb-warn">这条线前向 {s["n"]} 笔、合计 {s["sum_r"]:+.2f} R，
      <b>没有通过任何裁决门槛</b>。这一页只陈列事实，不给结论，更不是交易建议。</p>
  </header>

  <section class="sec">
    <h2>这条线到目前为止</h2>
    <div class="four">
      <div class="gb-tc__stat"><div class="gb-label">已裁笔数</div>
        <div class="gb-figure-lg">{s["n"]}</div>
        <div class="gb-caption">全部做多（{s["long_n"]}/{s["n"]}）</div></div>
      <div class="gb-tc__stat"><div class="gb-label">不亏比例</div>
        <div class="gb-figure-lg">{s["win_pct"]:.1f}%</div>
        <div class="gb-caption">{s["wins"]} / {s["n"]}</div></div>
      <div class="gb-tc__stat"><div class="gb-label">合计净盈亏</div>
        <div class="gb-figure-lg {"gb-up" if s["sum_r"] > 0 else "gb-down"}">{s["sum_r"]:+.2f} R</div>
        <div class="gb-caption">每笔 {s["mean_r"]:+.4f} R</div></div>
      <div class="gb-tc__stat"><div class="gb-label">中位持仓</div>
        <div class="gb-figure-lg">{s["hold_med"]:.2f} h</div>
        <div class="gb-caption">时限 {HOLD_H} h</div></div>
    </div>
    <p class="gb-caption">{be_line}。<br>
      <b>这三个数要一起读</b>：单看不亏比例会以为接近保本，而设计盈亏比 2.0 对应的
      33.3% 不是这条线的保本线——到期平仓那一臂几乎不付钱，把实际盈亏比拉到了
      {s["rr"]:.2f}。</p>
  </section>

  <hr class="rule">

  <section class="sec">
    <h2>逐笔看</h2>
    {miss_html}
    {"".join(f'<div id="c-{k}"></div>' for k, _, _, _ in charts)}
  </section>

  <hr class="rule">

  <section class="sec">
    <h2>结局分布</h2>
    <div class="four">{arms_html}</div>
    <p class="gb-caption"><b>到期那一臂要单独看</b>：它几乎不付钱，均值和另外两臂
      不是一回事，而它正是把实际盈亏比从设计的 2.0 拉到 {s["rr"]:.2f} 的那一臂。</p>
  </section>

  <hr class="rule">

  <section class="sec">
    <h2>成交记录</h2>
    <div id="tape"></div>
    <details><summary>展开其余 {max(0, len(rows) - RECENT)} 笔（全部 {len(rows)} 笔）</summary>
      <div id="tape-all" style="margin-top:var(--space-4)"></div></details>
  </section>

  <hr class="rule">

  <section class="sec">
    <h2>口径</h2>
    <ul class="gb-caption" style="margin:0;padding-left:1.2em;display:grid;gap:4px">
      <li>1R = 止损距 {STOP_PCT:g}% 的价格移动；净盈亏已扣来回费 {FEE_RT:g}%。</li>
      <li>入场价取决策那一刻的永续收盘；止损 −{STOP_PCT:g}%、目标 +{TARGET_PCT:g}%、时限 {HOLD_H} 小时。</li>
      <li>棒内同时触及止损与目标时，按<b>对自己不利</b>判。</li>
      <li>到期平仓取<b>到期那一根</b>棒的收盘（闭区间）。</li>
      <li>K 线由 <code class="gb-code">flow_1m</code> 聚成小时桶，只取永续有值的分钟。</li>
      <li>这条线全部做多，没有做空。</li>
    </ul>
  </section>

  <footer>
    <div>btc.gojipower.xyz · 实盘轨迹 · 页面生成于 {time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())}</div>
    <div>数据截至 {html.escape(stamp)}（{html.escape(src)}） · 来源 joint_state_obs + flow_1m</div>
    <div>这一页不提供投资建议。这条线正在研究测试，没有通过任何裁决门槛。</div>
  </footer>

</div>
<script>
{js}
</script>
<script>
  GojiBTC.mount(GojiBTC.ResearchBadge({{}}), document.getElementById("badge"));
{chr(10).join(chart_js)}
  var ROWS = {json.dumps(rows, ensure_ascii=False)};
  GojiBTC.mount(GojiBTC.TradeTape({{
    rows: ROWS.slice(0, {RECENT}),
    basis: {json.dumps("净盈亏按 R（1R = 止损距 " + f"{STOP_PCT:g}" + "%），已扣来回费 " + f"{FEE_RT:g}" + "%", ensure_ascii=False)},
    asof: {json.dumps("数据截至 " + stamp, ensure_ascii=False)},
    source: "joint_state_obs"
  }}), document.getElementById("tape"));
  GojiBTC.mount(GojiBTC.TradeTape({{ rows: ROWS.slice({RECENT}) }}),
                document.getElementById("tape-all"));
</script>
</body>
</html>
"""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="只核数据，不写文件")
    ap.add_argument("--out", default=str(OUT))
    a = ap.parse_args()

    if not DB.exists():
        raise SystemExit(f"找不到底料库 {DB}\n"
                 f"用 BTC_FEATURES_DB=/path/to/btc_features.sqlite3 指它")
    for f in ("tokens.css", "bundle.css", "bundle.js"):
        if not (DS / f).exists():
            raise SystemExit(f"找不到 {DS / f}——组件源码应当在 ds/ 里")

    conn = ro(DB)
    tr = trades(conn)
    s = summarise(tr)
    stamp, src = asof(conn)
    print(f"已裁成交 {s['n']} 笔｜不亏 {s['win_pct']:.1f}%"
          f"｜合计 {s['sum_r']:+.2f} R｜中位持仓 {s['hold_med']:.2f} h")
    print(f"实际盈亏比 {s['rr']:.2f} ⇒ 保本 {s['breakeven']:.1f}%"
          f"｜差 {s['win_pct'] - s['breakeven']:+.1f}pp")
    for arm in s["arms"]:
        print(f"  {OUTCOME_CN[arm['outcome']]:<6}{arm['n']:>4} 笔"
              f"｜{arm['pct']:>5.1f}%｜均值 {arm['mean']:+.4f} R"
              f"｜中位持仓 {arm['hold']:>6.2f} h")
    print(f"数据截至 {stamp}（{src}）")

    if a.check:
        conn.close()
        return 0

    doc = build(conn)
    conn.close()

    body = doc.split("</style>", 1)[1].split("<script>", 1)[0]
    leaks = re.findall(r"\*\*[^*\n]{1,60}\*\*|(?<![\w`])`[^`\n]{1,40}`(?![\w`])",
                       body)
    if leaks:
        print("✗ HTML 正文里残留了 Markdown 记号，不写文件：")
        for x in leaks[:8]:
            print("   " + x)
        print("  （这支脚本的 docstring 是 Markdown、模板是 HTML，写串了不报错，"
              "只会把记号原样印在页面上）")
        return 1
    print("闸门 HTML 正文无 Markdown 残留 ✓")
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(doc, encoding="utf-8")
    print(f"\n→ {out}  {len(doc.encode('utf-8')):,} 字节（自包含，无外部依赖）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
