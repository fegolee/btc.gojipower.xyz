/* @ds-bundle: {"format":4,"namespace":"GojiBTC","components":[{"name":"Figure"},{"name":"ReadingCard"},{"name":"GateRow"},{"name":"StrategyTable"},{"name":"ConsensusScale"},{"name":"StageTrack"},{"name":"TabBar"},{"name":"SectionNav"},{"name":"TradeChart"},{"name":"TradeTape"},{"name":"ResearchBadge"}]} */
(function (root) {
  "use strict";

  // 渲染层不做数值格式化：传进来的 value 必须已经是字符串。
  // 「这个数是算的还是记的」由数据层回答，不由这里掩盖。

  function h(tag, cls, text) {
    var el = document.createElement(tag);
    if (cls) el.className = cls;
    if (text !== undefined && text !== null && text !== "") el.textContent = String(text);
    return el;
  }
  function add(parent) {
    for (var i = 1; i < arguments.length; i++) {
      if (arguments[i]) parent.appendChild(arguments[i]);
    }
    return parent;
  }

  var QUALITY_LABEL = { estimate: "暂估", stale: "陈旧", missing: "取不到" };
  var DIR_MARK = { up: "\u25B2", down: "\u25BC", flat: "\u00B7" };
  var DIR_CLASS = { up: "gb-up", down: "gb-down", flat: "gb-dim" };
  var GATE_MARK = { pass: "\u2713", fail: "\u00D7", unknown: "\u2014" };

  // 口径 → 观测时刻 → 来源，顺序固定。缺一项就不渲染这一行，让缺失看得见。
  function metaLine(o) {
    var parts = [];
    if (o.basis) parts.push(o.basis);
    if (o.asof) parts.push(o.asof);
    if (o.source) parts.push(o.source);
    return parts.join(" \u00B7 ");
  }

  function Figure(o) {
    o = o || {};
    var q = o.quality || "ok";
    var size = o.size || "lg";
    var wrap = h("div", "gb-fig" + (q === "missing" ? " gb-fig--missing" : ""));

    var head = h("div", "gb-fig__head");
    add(head, h("span", "gb-label", o.label));
    if (QUALITY_LABEL[q]) add(head, h("span", "gb-badge gb-badge--" + q, QUALITY_LABEL[q]));
    add(wrap, head);

    var val = h("div", "gb-fig__value");
    var dirCls = o.dir ? " " + DIR_CLASS[o.dir] : "";
    add(val, h("span", "gb-figure-" + size + dirCls, q === "missing" ? "\u2014" : o.value));
    if (o.unit && q !== "missing") add(val, h("span", "gb-figure-sm gb-fig__unit", o.unit));
    if (o.secondary) add(val, h("span", "gb-figure-sm gb-fig__secondary", o.secondary));
    add(wrap, val);

    if (o.delta && o.delta.value) {
      var d = h("div", "gb-figure-sm " + (DIR_CLASS[o.delta.dir] || "gb-dim"));
      d.textContent = o.delta.value + (o.delta.unit ? " " + o.delta.unit : "") +
        (o.delta.since ? "\uFF08\u8F83 " + o.delta.since + "\uFF09" : "");
      add(wrap, d);
    }

    var meta = h("div", "gb-fig__meta");
    var line = metaLine(o);
    if (line) add(meta, h("div", "gb-caption", line));
    if (q === "missing" && o.missingReason) add(meta, h("div", "gb-caption gb-warn", o.missingReason));
    if (meta.childNodes.length) add(wrap, meta);
    return wrap;
  }

  function ReadingCard(o) {
    o = o || {};
    var card = h("div", "gb-card gb-read");

    var top = h("div", "gb-read__top");
    add(top, h("div", "gb-card-title", o.title));
    if (o.live) {
      var live = h("div", "gb-live");
      add(live, h("span", "gb-live__dot"), h("span", "gb-caption", o.asof));
      add(top, live);
    } else if (o.asof) {
      add(top, h("div", "gb-caption", o.asof));
    }
    add(card, top);

    (o.segments || []).forEach(function (s) {
      var seg = h("div", "gb-read__seg");
      var tag = h("div", "gb-read__tag");
      add(tag, h("span", "gb-read__pill", s.tag), h("span", "gb-caption", s.question));
      add(seg, tag);

      var head = h("div", "gb-read__head");
      add(head, h("span", "gb-read__mark " + (DIR_CLASS[s.dir] || "gb-dim"), DIR_MARK[s.dir] || ""),
        h("span", null, s.headline));
      add(seg, head);

      if (s.figures && s.figures.length) {
        var grid = h("div", "gb-grid");
        s.figures.forEach(function (f) {
          f.size = f.size || "lg";
          add(grid, Figure(f));
        });
        add(seg, grid);
      }
      add(card, seg);
    });

    if (o.footnote) add(card, h("div", "gb-read__foot", o.footnote));
    return card;
  }

  // 三态，不是两态。把 unknown 渲染成 fail 是本站最严重的一类错。
  function GateRow(o) {
    o = o || {};
    var state = o.state === "pass" || o.state === "fail" ? o.state : "unknown";
    var row = h("div", "gb-gate gb-gate--" + state);
    add(row, h("div", "gb-gate__mark", GATE_MARK[state]));
    var body = h("div", "gb-gate__body");
    add(body, h("div", "gb-gate__text", o.text));
    if (o.reading) add(body, h("div", "gb-gate__read", o.reading));
    if (o.note) add(body, h("div", "gb-caption", o.note));
    add(row, body);
    return row;
  }

  function GateList(rows) {
    var box = h("div", "gb-gates");
    (rows || []).forEach(function (r) { add(box, GateRow(r)); });
    return box;
  }

  // < 600px 渲染成每行一张卡，≥ 600px 渲染成表。两套 DOM 都生成，由 CSS 选。
  function StrategyTable(o) {
    o = o || {};
    var cols = o.columns || [];
    var rows = o.rows || [];
    var wrap = h("div", "gb-st");

    var scroll = h("div", "gb-st__scroll");
    var table = h("table", "gb-st__table");
    var thead = h("thead");
    var htr = h("tr");
    add(htr, h("th", null, o.nameHeader || "\u7B56\u7565"));
    cols.forEach(function (c) { add(htr, h("th", null, c.label)); });
    add(thead, htr);
    add(table, thead);
    var tbody = h("tbody");
    rows.forEach(function (r) {
      var tr = h("tr");
      if (r.stopped) tr.className = "gb-st--stopped";
      var nameCell = h("td");
      add(nameCell, h("div", null, r.name));
      if (r.tag) add(nameCell, h("div", "gb-st__tag", r.tag));
      add(tr, nameCell);
      cols.forEach(function (c) {
        var v = r.values ? r.values[c.key] : undefined;
        add(tr, h("td", c.tone && r.tones && r.tones[c.key] ? DIR_CLASS[r.tones[c.key]] : null,
          v === undefined || v === null ? "\u2014" : v));
      });
      add(tbody, tr);
    });
    add(table, tbody);
    add(scroll, table);
    add(wrap, scroll);

    var cards = h("div", "gb-st__cards");
    rows.forEach(function (r) {
      var card = h("div", "gb-st__card" + (r.stopped ? " gb-st--stopped" : ""));
      var top = h("div", "gb-st__card-top");
      var left = h("div");
      add(left, h("div", "gb-card-title", r.name));
      if (r.tag) add(left, h("div", "gb-st__tag", r.tag));
      add(top, left);
      if (r.headline) {
        add(top, h("div", "gb-figure-lg " + (DIR_CLASS[r.headlineDir] || ""), r.headline));
      }
      add(card, top);
      var kv = h("div", "gb-st__kv");
      cols.forEach(function (c) {
        if (c.hideOnCard) return;
        var v = r.values ? r.values[c.key] : undefined;
        var cell = h("div");
        add(cell, h("div", "gb-st__k", c.label));
        add(cell, h("div", "gb-st__v " + (c.tone && r.tones && r.tones[c.key] ? DIR_CLASS[r.tones[c.key]] : ""),
          v === undefined || v === null ? "\u2014" : v));
        add(kv, cell);
      });
      add(card, kv);
      add(cards, card);
    });
    add(wrap, cards);

    if (o.note) add(wrap, h("div", "gb-caption", o.note));
    return wrap;
  }

  // 相对刻度与绝对刻度是两个口径，两个都要印。
  function ConsensusScale(o) {
    o = o || {};
    var box = h("div", "gb-cs");
    var top = h("div", "gb-cs__top");
    add(top, h("span", "gb-label", o.label));
    add(top, h("span", "gb-figure-sm " + (DIR_CLASS[o.dir] || "gb-dim"), o.sigma));
    add(box, top);

    var shortPct = Math.max(0, Math.min(100, Number(o.shortPct) || 0));
    var bar = h("div", "gb-cs__bar");
    bar.setAttribute("role", "img");
    bar.setAttribute("aria-label", "\u7A7A " + shortPct + "%\uFF0C\u591A " + (100 - shortPct) + "%");
    var sd = h("div", "gb-cs__seg-down");
    sd.style.width = shortPct + "%";
    var su = h("div", "gb-cs__seg-up");
    su.style.width = (100 - shortPct) + "%";
    add(bar, sd, su);
    add(box, bar);

    var ends = h("div", "gb-cs__ends");
    add(ends, h("span", "gb-figure-sm gb-down", "\u7A7A " + shortPct + "%"));
    add(ends, h("span", "gb-figure-sm gb-up", "\u591A " + (100 - shortPct) + "%"));
    add(box, ends);

    if (o.absolute) add(box, h("div", "gb-caption", "\u7EDD\u5BF9\u523B\u5EA6 \u00B7 " + o.absolute));
    var line = metaLine(o);
    if (line) add(box, h("div", "gb-caption", line));
    return box;
  }

  function StageTrack(o) {
    o = o || {};
    var box = h("div", "gb-stage");
    (o.stages || []).forEach(function (s) {
      var state = s.state === "done" || s.state === "active" ? s.state : "pending";
      var item = h("div", "gb-stage__item gb-stage--" + state);
      var rail = h("div", "gb-stage__rail");
      add(rail, h("div", "gb-stage__dot"), h("div", "gb-stage__line"));
      add(item, rail);
      var body = h("div", "gb-stage__body");
      var head = h("div", "gb-read__head");
      add(head, h("span", null, s.name));
      add(body, head);
      if (s.status) add(body, h("div", "gb-figure-sm " + (state === "pending" ? "gb-warn" : "gb-dim"), s.status));
      if (s.note) add(body, h("div", "gb-caption", s.note));
      add(item, body);
      add(box, item);
    });
    return box;
  }

  function TabBar(o) {
    o = o || {};
    var bar = h("header", "gb-bar");

    var top = h("div", "gb-bar__top");
    var brand = h("div", "gb-bar__brand");
    add(brand, h("div", "gb-bar__name", o.name || "btc.gojipower.xyz"));
    add(brand, h("div", "gb-caption", o.owner || "GojiPower"));
    add(top, brand);

    var right = h("div", "gb-bar__right");
    if (o.updated) {
      var upd = h("button", "gb-chip");
      upd.type = "button";
      upd.title = o.updatedAbsolute || "";
      add(upd, h("span", "gb-live__dot"), h("span", null, o.updated));
      add(right, upd);
    }
    var lang = h("div", "gb-lang");
    lang.setAttribute("role", "group");
    lang.setAttribute("aria-label", "\u9875\u9762\u8BED\u8A00");
    var zh = h("button", null, "\u4E2D");
    zh.type = "button";
    zh.setAttribute("aria-pressed", "true");
    var en = h("button", null, "EN");
    en.type = "button";
    en.setAttribute("aria-pressed", "false");
    if (o.englishReady !== true) { en.disabled = true; en.title = "\u82F1\u6587\u7248\u672A\u4E0A\u7EBF"; }
    add(lang, zh, en);
    add(right, lang);
    add(top, right);
    add(bar, top);

    var tabs = h("nav", "gb-tabs");
    tabs.setAttribute("role", "tablist");
    tabs.setAttribute("aria-label", "\u9875\u9762");
    (o.tabs || []).forEach(function (t) {
      var b = h("button", "gb-tab");
      b.type = "button";
      b.setAttribute("role", "tab");
      b.setAttribute("aria-selected", t.id === o.active ? "true" : "false");
      add(b, h("span", null, t.label));
      if (t.badge) add(b, h("span", "gb-badge gb-badge--" + (t.badgeTone || "info"), t.badge));
      add(tabs, b);
    });
    add(bar, tabs);
    return bar;
  }

  function SectionNav(o) {
    o = o || {};
    var nav = h("nav", "gb-nav");
    nav.setAttribute("aria-label", o.label || "\u9875\u5185\u5206\u5757");
    (o.items || []).forEach(function (it) {
      var a = h("a", "gb-chip");
      a.href = it.href || "#";
      if (it.id === o.active) a.setAttribute("aria-current", "true");
      add(a, h("span", null, it.label));
      if (it.state) add(a, h("span", "gb-chip__state", it.state));
      add(nav, a);
    });
    return nav;
  }


  // ── 研究中标记 ────────────────────────────────────────────────────
  // 这条线**没有**通过任何前向门槛，所以每一处展示它的地方都要带这个标记。
  // 它不是装饰：没有它，一张标着入场和止盈的图会被读成「可以照着做」。
  function ResearchBadge(o) {
    o = o || {};
    var el = h("span", "gb-badge gb-badge--research");
    add(el, h("span", "gb-badge__dot"));
    add(el, h("span", null, o.label || "\u6b63\u5728\u7814\u7a76\u6d4b\u8bd5"));
    el.setAttribute("title", o.title ||
      "\u524d\u5411\u6837\u672c\u7d2f\u79ef\u4e2d\uff0c\u5c1a\u672a\u901a\u8fc7\u4efb\u4f55\u88c1\u51b3\u95e8\u69db\uff1b\u4e0d\u662f\u4ea4\u6613\u5efa\u8bae\u3002");
    return el;
  }

  // ── 单笔成交的 K 线 ───────────────────────────────────────────────
  // bars: [{t,o,h,l,c}]（t = epoch 秒，已收盘的小时棒）
  // trade: {ts, entry, stop, target, outcome, netR, resolvedAt, side}
  // 三条水平线用**线型 + 文字**区分，不只靠颜色。
  var TC_W = 360, TC_H = 190, TC_L = 3, TC_R = 56, TC_T = 8, TC_B = 18;
  var OUTCOME_LABEL = { tp: "\u5230\u76ee\u6807", stop: "\u6b62\u635f", timeout: "\u5230\u671f\u5e73\u4ed3" };

  function TradeChart(o) {
    o = o || {};
    var bars = (o.bars || []).filter(function (b) {
      return b && b.o != null && b.h != null && b.l != null && b.c != null;
    });
    var tr = o.trade || {};
    var wrap = h("figure", "gb-tc");

    if (!bars.length) {
      add(wrap, h("div", "gb-tc__empty gb-warn",
        o.emptyNote || "\u6ca1\u6709 K \u7ebf\uff0c\u4e0d\u753b"));
      if (o.caption) add(wrap, h("figcaption", "gb-tc__cap", o.caption));
      return wrap;
    }

    var lvls = [tr.stop, tr.entry, tr.target].filter(function (v) { return v != null; });
    var lo = Math.min.apply(null, bars.map(function (b) { return b.l; }).concat(lvls));
    var hi = Math.max.apply(null, bars.map(function (b) { return b.h; }).concat(lvls));
    var pad = (hi - lo) * 0.06 || 1;
    lo -= pad; hi += pad;
    var iw = TC_W - TC_L - TC_R, ih = TC_H - TC_T - TC_B;
    function y(v) { return TC_T + ih * (hi - v) / (hi - lo); }
    var step = iw / bars.length;
    var bw = Math.max(1.5, Math.min(9, step * 0.62));
    function cx(i) { return TC_L + step * (i + 0.5); }

    var svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 " + TC_W + " " + TC_H);
    svg.setAttribute("class", "gb-tc__svg");
    svg.setAttribute("role", "img");
    svg.setAttribute("preserveAspectRatio", "none");
    function mk(tag, attrs, cls) {
      var e = document.createElementNS("http://www.w3.org/2000/svg", tag);
      for (var k in attrs) if (attrs.hasOwnProperty(k)) e.setAttribute(k, attrs[k]);
      if (cls) e.setAttribute("class", cls);
      svg.appendChild(e);
      return e;
    }

    // 持仓窗口底色：先画，别盖住蜡烛
    var iIn = -1, iOut = -1;
    bars.forEach(function (b, i) {
      if (tr.ts != null && iIn < 0 && b.t + 3600 > tr.ts) iIn = i;
      if (tr.resolvedAt != null && b.t <= tr.resolvedAt) iOut = i;
    });
    if (iIn >= 0 && iOut >= iIn) {
      mk("rect", { x: cx(iIn) - step / 2, y: TC_T,
                   width: step * (iOut - iIn + 1), height: ih }, "gb-tc__hold");
    }

    // 三条水平线 + 右侧标签
    [["stop", tr.stop, "\u6b62\u635f"], ["entry", tr.entry, "\u5165\u573a"],
     ["target", tr.target, "\u76ee\u6807"]].forEach(function (L) {
      if (L[1] == null) return;
      var yy = y(L[1]);
      mk("line", { x1: TC_L, x2: TC_W - TC_R, y1: yy, y2: yy },
         "gb-tc__lvl gb-tc__lvl--" + L[0]);
      var t1 = mk("text", { x: TC_W - TC_R + 4, y: yy - 1 }, "gb-tc__lvltxt");
      t1.textContent = L[2];
      var t2 = mk("text", { x: TC_W - TC_R + 4, y: yy + 9 }, "gb-tc__lvlnum");
      t2.textContent = L[1].toFixed(1);
    });

    // 蜡烛
    bars.forEach(function (b, i) {
      var up = b.c >= b.o;
      var cls = up ? "gb-tc__c gb-tc__c--up" : "gb-tc__c gb-tc__c--dn";
      mk("line", { x1: cx(i), x2: cx(i), y1: y(b.h), y2: y(b.l) }, cls + " gb-tc__wick");
      var yo = y(b.o), yc = y(b.c);
      mk("rect", { x: cx(i) - bw / 2, y: Math.min(yo, yc),
                   width: bw, height: Math.max(1, Math.abs(yc - yo)) }, cls);
    });

    // 入场 / 出场标记
    if (iIn >= 0) {
      var m = mk("path", { d: "M" + (cx(iIn) - 4) + "," + (TC_H - TC_B + 6) +
                               " L" + (cx(iIn) + 4) + "," + (TC_H - TC_B + 6) +
                               " L" + cx(iIn) + "," + (TC_H - TC_B) + " Z" },
                 "gb-tc__mark gb-tc__mark--in");
      m.setAttribute("aria-hidden", "true");
    }
    if (iOut >= 0 && tr.outcome) {
      mk("circle", { cx: cx(iOut), cy: y(tr.outcome === "tp" ? tr.target :
                                        tr.outcome === "stop" ? tr.stop : bars[iOut].c),
                     r: 3.2 }, "gb-tc__mark gb-tc__mark--out gb-tc__mark--" + tr.outcome);
    }

    var hrs = (tr.resolvedAt != null && tr.ts != null)
      ? ((tr.resolvedAt - tr.ts) / 3600).toFixed(2) : null;
    svg.setAttribute("aria-label",
      (o.alt || "") || ("\u5355\u7b14\u6210\u4ea4\u7684\u5c0f\u65f6 K \u7ebf\u3002"
        + (tr.side === "long" ? "\u505a\u591a" : "\u505a\u7a7a") + "\uff0c"
        + "\u5165\u573a " + (tr.entry != null ? tr.entry.toFixed(1) : "\u2014")
        + "\uff0c\u6b62\u635f " + (tr.stop != null ? tr.stop.toFixed(1) : "\u2014")
        + "\uff0c\u76ee\u6807 " + (tr.target != null ? tr.target.toFixed(1) : "\u2014")
        + "\u3002\u7ed3\u5c40" + (OUTCOME_LABEL[tr.outcome] || "\u672a\u88c1")
        + (tr.netR != null ? "\uff0c\u51c0 " + (tr.netR > 0 ? "+" : "") + tr.netR.toFixed(2) + "R" : "")
        + (hrs ? "\uff0c\u6301\u4ed3 " + hrs + " \u5c0f\u65f6" : "") + "\u3002"));
    add(wrap, svg);

    // 图下三个读数：结局 / 净 R / 持仓——用户点名要的三样
    var row = h("div", "gb-tc__stats");
    [["\u7ed3\u5c40", OUTCOME_LABEL[tr.outcome] || "\u672a\u88c1",
      tr.outcome === "stop" ? "gb-down" : tr.outcome === "tp" ? "gb-up" : "gb-dim"],
     ["\u51c0\u76c8\u4e8f", tr.netR != null
        ? (tr.netR > 0 ? "+" : "") + tr.netR.toFixed(2) + " R" : "\u2014",
      tr.netR == null ? "gb-dim" : tr.netR > 0 ? "gb-up" : "gb-down"],
     ["\u6301\u4ed3", hrs ? hrs + " h" : "\u2014", "gb-dim"]
    ].forEach(function (c) {
      var cell = h("div", "gb-tc__stat");
      add(cell, h("div", "gb-label", c[0]));
      add(cell, h("div", "gb-figure " + c[2], c[1]));
      add(row, cell);
    });
    add(wrap, row);
    if (o.caption) add(wrap, h("figcaption", "gb-tc__cap", o.caption));
    if (o.basis || o.asof || o.source) {
      var ml = metaLine(o);
      if (ml) add(wrap, h("div", "gb-caption", ml));
    }
    return wrap;
  }

  // ── 成交记录 ──────────────────────────────────────────────────────
  // 窄屏：一行一卡。≥600px 容器宽：表格。断点用**容器查询**，
  // 因为这个组件会被放进窄栏，而视口宽度回答不了「我这一栏有多宽」。
  function TradeTape(o) {
    o = o || {};
    var rows = o.rows || [];
    var wrap = h("div", "gb-tt");

    var cards = h("div", "gb-tt__cards");
    rows.forEach(function (r) {
      var c = h("article", "gb-tt__card");
      var top = h("div", "gb-tt__top");
      add(top, h("span", "gb-figure-sm gb-dim", r.when));
      var oc = h("span", "gb-tt__oc gb-tt__oc--" + (r.outcome || "open"));
      oc.textContent = OUTCOME_LABEL[r.outcome] || "\u8fdb\u884c\u4e2d";
      add(top, oc);
      add(c, top);
      var g = h("div", "gb-tt__grid");
      [["\u5165\u573a", r.entry, ""], ["\u6b62\u635f", r.stop, "gb-down"],
       ["\u76ee\u6807", r.target, "gb-up"],
       ["\u51c0\u76c8\u4e8f", r.netR,
        !r.netR ? "gb-dim" : r.netR.indexOf("-") === 0 ? "gb-down" : "gb-up"],
       ["\u6301\u4ed3", r.hold, "gb-dim"]].forEach(function (f) {
        var cell = h("div", null);
        add(cell, h("div", "gb-label", f[0]));
        add(cell, h("div", "gb-figure-sm " + f[2], f[1] || "\u2014"));
        add(g, cell);
      });
      add(c, g);
      add(cards, c);
    });
    add(wrap, cards);

    var sc = h("div", "gb-tt__scroll");
    var tb = h("table", "gb-tt__table");
    var hd = h("tr");
    ["\u65f6\u95f4", "\u7ed3\u5c40", "\u5165\u573a", "\u6b62\u635f", "\u76ee\u6807",
     "\u51c0\u76c8\u4e8f", "\u6301\u4ed3"].forEach(function (t) {
      add(hd, h("th", null, t));
    });
    add(add(tb, h("thead", null)).lastChild, hd);
    var bd = h("tbody");
    rows.forEach(function (r) {
      var tr2 = h("tr");
      add(tr2, h("td", "gb-figure-sm gb-dim", r.when));
      var td = h("td", null);
      var oc2 = h("span", "gb-tt__oc gb-tt__oc--" + (r.outcome || "open"));
      oc2.textContent = OUTCOME_LABEL[r.outcome] || "\u8fdb\u884c\u4e2d";
      add(td, oc2); add(tr2, td);
      add(tr2, h("td", "gb-figure-sm", r.entry || "\u2014"));
      add(tr2, h("td", "gb-figure-sm gb-down", r.stop || "\u2014"));
      add(tr2, h("td", "gb-figure-sm gb-up", r.target || "\u2014"));
      add(tr2, h("td", "gb-figure-sm " +
        (!r.netR ? "gb-dim" : r.netR.indexOf("-") === 0 ? "gb-down" : "gb-up"),
        r.netR || "\u2014"));
      add(tr2, h("td", "gb-figure-sm gb-dim", r.hold || "\u2014"));
      add(bd, tr2);
    });
    add(tb, bd);
    add(sc, tb);
    add(wrap, sc);
    if (o.basis || o.asof || o.source) {
      var ml2 = metaLine(o);
      if (ml2) add(wrap, h("div", "gb-caption", ml2));
    }
    return wrap;
  }

  function mount(el, target) {
    var t = typeof target === "string" ? document.querySelector(target) : target;
    if (t) t.appendChild(el);
    return el;
  }

  root.GojiBTC = {
    Figure: Figure,
    ReadingCard: ReadingCard,
    GateRow: GateRow,
    GateList: GateList,
    StrategyTable: StrategyTable,
    ConsensusScale: ConsensusScale,
    StageTrack: StageTrack,
    TabBar: TabBar,
    SectionNav: SectionNav,
    TradeChart: TradeChart,
    TradeTape: TradeTape,
    ResearchBadge: ResearchBadge,
    mount: mount
  };
})(window);
