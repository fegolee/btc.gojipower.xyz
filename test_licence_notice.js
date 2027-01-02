#!/usr/bin/env node
// 页脚那条「数据来源与许可」的判据。跑：node test_licence_notice.js
//
// 为什么它需要一道会拒绝的判据：这条声明是我们**能不能公开展示币安派生读数**
// 的那个条件本身（Binance API Market Data Terms 4.5：再发布的衍生作品要
// "provides appropriate attribution to Binance and remains licensed under the
// identical CC BY-NC-SA 4.0 terms"）。它在下一次改版里被顺手删掉 / 改写，
// 和它从没挂过长得一模一样，而页面照常显示、没有任何东西会红。
//
// 每一格对应条款里的一件具体事，不是「看起来像有那句话」：
//   BY   署名给币安、给出许可与链接、**说明做过改动**
//   SA   衍生内容以**同一个**许可提供（所以许可名必须逐字对上）
//   NC   非商用——页面只陈述**事实**（不售卖/无付费/无广告），不替谁下法律结论
//   范围 其他来源（CoinGlass、公开宏观序列）**不在此许可之内**
//        —— 这一格防的是反方向的错：声明写宽了，就等于把别人的数据标成币安的、
//        还替它宣布了一个我们无权给的许可。

const fs = require('fs');
const path = require('path');

const CC = 'https://creativecommons.org/licenses/by-nc-sa/4.0/';
const TERMS = 'bin.bnbstatic.com/static/cms/cg08ou2ak0tn7mcplvfg/file/';

function check(html) {
  const bad = [];
  // 两个公开页面都要有：index.html 与 trades/index.html。后者的 K 线与那几个
  // 价位都从币安的 1m 棒算出来，而它原来的页脚一个提供方都没写
  // —— 只守一页，另一页就在没有声明的情况下公开展示派生数据。
  // 标签可以是 <p> 也可以是 <div>（两页的页脚结构不同），判的是 id="lic"。
  const m = html.match(/<(p|div) id="lic">([\s\S]*?)<\/\1>/);
  if (!m) return ['页脚里找不到 id="lic" —— 没有这条声明，就不该公开展示币安派生的读数'];
  const raw = m[0], txt = m[2].replace(/<[^>]+>/g, '');

  const want = [
    ['BY 署名给币安',        () => /币安|Binance/.test(txt)],
    ['BY 许可名逐字对上',    () => txt.includes('CC BY-NC-SA 4.0')],
    ['BY 许可链接 + rel=license',
                             () => raw.includes(CC) && /rel="license"/.test(raw)],
    ['BY 指向条款原文',      () => raw.includes(TERMS)],
    ['BY 说明做过改动',      () => /派生|聚合|计算/.test(txt)],
    ['SA 衍生内容同一许可',  () => /同样以\s*CC BY-NC-SA 4\.0\s*提供|沿用同一许可/.test(txt)],
    ['NC 陈述非商用的事实',  () => /不售卖/.test(txt) && /付费/.test(txt) && /广告/.test(txt)],
    ['范围 其他来源不在此许可之内',
                             () => /其他来源不在此许可之内/.test(txt)],
    ['范围 点名另一个提供方', () => /CoinGlass/.test(txt)],
  ];
  for (const [name, fn] of want) if (!fn()) bad.push(name);
  // 反方向：不许出现「全站数据均以 CC BY-NC-SA 提供」这种把范围写宽的说法
  if (/全站.*(均|全部).*CC BY-NC-SA|所有数据.*CC BY-NC-SA/.test(txt))
    bad.push('范围写宽了：不能声称全站数据都在这个许可之内');
  return bad;
}

// trades 那一页额外一条，而它的方向和上面几条相反：上面几条防「声明太窄」，
// 这一条防**「声明太宽」**。2027-01-02 第一版把「逐笔几何」一起写成了币安派生物，
// 于是那句「同样以 CC BY-NC-SA 4.0 提供」把**本站自己那条冻结规则的判断**
// （哪一个小时进场、做多还是做空）也一并许可了出去——而 4.5 要的是
// 「再发布的衍生作品沿用同一许可」，它从来没要求我们交出自己的规则。
// 价位是从币安的价格算出来的（那部分照旧沿用同一许可），判断不是。
function checkTrades(html) {
  const m = html.match(/<(p|div) id="lic">([\s\S]*?)<\/\1>/);
  if (!m) return ['trades 页找不到 id="lic"'];
  const txt = m[2].replace(/<[^>]+>/g, '');
  const bad = [];
  if (!/不是币安数据的派生物|本站自己那条/.test(txt))
    bad.push('没有把「本站自己那条规则的判断」划在许可之外');
  if (!/哪一个小时进场|做多还是做空/.test(txt))
    bad.push('没有点明划出去的到底是哪一部分（只说「我们的东西」等于没说）');
  if (/逐笔几何由/.test(txt))
    bad.push('又把「逐笔几何」整个说成币安派生物了');

  return bad;
}

const PAGES = ['index.html', 'trades/index.html'];

let pass = 0; const fails = [];
const run = (name, html, want) => {
  const got = check(html).length ? 1 : 0;
  if (got === want) pass++; else fails.push(name + '  期望' + want + ' 实得' + got +
    (check(html).length ? '：' + check(html).join('；') : ''));
};

const runT = (name, html, want) => {
  const got = checkTrades(html).length ? 1 : 0;
  if (got === want) pass++; else fails.push(name + '  期望' + want + ' 实得' + got +
    (checkTrades(html).length ? '：' + checkTrades(html).join('；') : ''));
};

const SRCS = {};
for (const f of PAGES) {
  SRCS[f] = fs.readFileSync(path.join(__dirname, f), 'utf8');
  run('真页面 ' + f, SRCS[f], 0);
}
runT('真页面 trades 的规则划出条款', SRCS['trades/index.html'], 0);
const SRC = SRCS['index.html'];

// 反向：每一种坏法都必须当场变红，否则这支测试什么也没测到
const drop = (s, a, b) => s.replace(a, b);
run('trades 页那条被删掉',
    drop(SRCS['trades/index.html'], /<div id="lic">[\s\S]*?<\/div>/, ''), 1);
run('整条声明被删掉',   drop(SRC, /<p id="lic">[\s\S]*?<\/p>/, ''), 1);
run('id 被改掉',        drop(SRC, '<p id="lic">', '<p class="lic">'), 1);
run('许可链接丢了',     drop(SRC, CC, 'https://example.com/'), 1);
run('rel="license" 丢了', drop(SRC, ' rel="license"', ''), 1);
run('条款原文链接丢了', drop(SRC, TERMS, 'example.com/'), 1);
run('许可名被改成 CC BY 4.0',
    drop(SRC, /CC BY-NC-SA 4\.0/g, 'CC BY 4.0'), 1);
run('「其他来源不在此许可之内」被删', drop(SRC, '其他来源不在此许可之内', '各来源'), 1);
run('非商用那句被删',   drop(SRC, /本站是<b>非商用<\/b>的研究展示：不售卖数据、不提供付费信号、无广告、无付费订阅。/, ''), 1);
run('范围被写宽',
    drop(SRC, '其他来源不在此许可之内', '全站数据均以 CC BY-NC-SA 4.0 提供，其他来源不在此许可之内'), 1);
// trades 那一页把规则划出去的那一段被删 / 被写回第一版的形状
const T = SRCS['trades/index.html'];
runT('规则划出那一段被删',
     drop(T, /而<b>「哪一个小时进场[\s\S]*?交出去。/, ''), 1);
runT('划出去的范围说得不具体',
     drop(T, '「哪一个小时进场、做多还是做空」是本站自己那条冻结规则的判断',
            '我们自己的一些东西'), 1);
runT('退回第一版（逐笔几何也说成币安派生物）',
     drop(T, /这一页的 K 线，以及入场、止损、止盈那几个价位，都由/,
            '这一页的 K 线与逐笔几何由'), 1);

const total = pass + fails.length;
if (fails.length) {
  console.log('✗ ' + fails.length + ' 格失败（共 ' + total + ' 格）：');
  for (const f of fails) console.log('   · ' + f);
  process.exit(1);
}
console.log('✓ ' + total + ' 格全过（两个公开页面各 1 格 + trades 的规则划出 1 格 + 十二种坏法各一格，正反两向）');
