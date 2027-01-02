#!/usr/bin/env node
// 两个公开页面**不许挂许可声明**的判据。跑：node test_licence_notice.js
//
// 方向是反的，所以先说清为什么：
// 2027-01-02 这件事走了一整天。先是所有者说「挂上」，于是两页各挂了一段署名与
// CC BY-NC-SA 4.0 声明，这支脚本当时守的是「它必须在、而且每一句都对着条款里
// 的一件事」。当晚所有者改了主意（原话「算了不挂」），而在那之前部署方已按
// 「仅上线前瞻修复、不新增许可声明」把线上上线了。
//
// 于是要守的东西换了个方向：**挂不挂是所有者的决定**，而一段 HTML 很容易被
// 下一个人顺手加回来——加回来不会有任何东西报错，页面照常显示，而它等于替
// 所有者做了一个他已经做过相反决定的决定。所以这里守「没有」。
//
// 它判的是**许可主张**，不是署名本身：页面别处照旧会写「币安」「单一交易所的
// BTCUSDT 永续」这类来源与口径，那些必须留着。禁的是「本站把这些内容按某某
// 许可提供」这一类断言。
//
// 要重新挂上时，**连同这支脚本一起改**——那一次提交里同时出现「页面加了声明」
// 与「判据换了方向」，就是所有者拍过板的那条记录。别只改页面。
//
// 顺带守住 2027-01-02 那个栽了两次的东西：`data/consensus.json` 的 `source`
// 不许断言页脚上挂没挂声明。那一句先写「还没挂」（挂上之后成了假话），
// 改成「挂着」（线上没挂，又成了假话）——同一句、两个方向、一天之内各错一次。
// 页面和这份 JSON 是分开发布的，**改页面的人可能不是写这份 JSON 的人**。

const fs = require('fs');
const path = require('path');

const PAGES = ['index.html', 'trades/index.html'];
// 「许可主张」的形状。`id="lic"` 是那个块本身；另外三个是就算换个 id、
// 换个措辞也绕不开的东西（许可名、许可链接、rel="license"）。
const CLAIM = [
  ['那个声明块（id="lic"）', /id="lic"/],
  ['许可名 CC BY-NC-SA',    /CC\s*BY-NC-SA/i],
  ['CC 许可链接',           /creativecommons\.org\/licenses/i],
  ['rel="license"',         /rel="license"/i],
];

function check(html) {
  const bad = [];
  for (const [name, re] of CLAIM) if (re.test(html)) bad.push('页面上出现了' + name);
  return bad;
}

// `source` 不许断言页脚的状态。判的是「挂/没挂 + 声明」这种搭配，
// 而**「授权范围待核实」这类只讲理由的话要放行** —— 线上那一版就是这么写的。
const FOOTER_CLAIM = /(页脚|页面|本站)[^。]{0,40}(挂着|挂出|挂上|已挂|没有挂|还没挂|未挂)/;
function checkSource(src) {
  const bad = [];
  if (typeof src !== 'string') return ['source 不是字符串'];
  if (FOOTER_CLAIM.test(src)) bad.push('source 断言了页脚上挂没挂声明（它无从作证：页面和这份 JSON 是分开发布的）');
  return bad;
}

let pass = 0; const fails = [];
const run = (name, fn, want) => {
  const got = fn().length ? 1 : 0;
  if (got === want) pass++; else fails.push(name + '  期望' + want + ' 实得' + got +
    (fn().length ? '：' + fn().join('；') : ''));
};

const SRCS = {};
for (const f of PAGES) {
  SRCS[f] = fs.readFileSync(path.join(__dirname, f), 'utf8');
  run('真页面 ' + f + ' 没有许可主张', () => check(SRCS[f]), 0);
}
const CONS = JSON.parse(fs.readFileSync(path.join(__dirname, 'data/consensus.json'), 'utf8'));
run('真文件 consensus.json 的 source 不断言页脚', () => checkSource(CONS.source), 0);

// 反向：每一种「被加回来」的形状都必须当场变红，否则这支脚本什么也没测到。
const SRC = SRCS['index.html'];
const add = extra => SRC.replace('</footer>', extra + '</footer>');
run('声明块被加回来',
    () => check(add('<p id="lic">数据来源与许可：…</p>')), 1);
run('换了 id、但许可名还在',
    () => check(add('<p class="note">本站内容以 CC BY-NC-SA 4.0 提供。</p>')), 1);
run('只留一个许可链接',
    () => check(add('<a href="https://creativecommons.org/licenses/by-nc-sa/4.0/">许可</a>')), 1);
run('只留一个 rel="license"',
    () => check(add('<a rel="license" href="https://example.com/">许可</a>')), 1);
run('大小写换一下也要抓',
    () => check(add('<p>cc by-nc-sa 4.0</p>')), 1);
// 而这几样**必须放行**：禁的是许可主张，不是署名与口径。页面别处一直在写它们，
// （它们是在真 index.html 上追加文本来验的，所以真页面万一真的挂了声明，
//  这三格会跟着一起红 —— 那不是它们坏了，是上面第一格说的那件事。）
// 把它们一起禁掉会让这支脚本在正常页面上报警，而天天误报的告警没人看。
run('提「币安」要放行',        () => check(add('<p>数据来自币安（Binance）公开接口。</p>')), 0);
run('提「单一交易所口径」要放行', () => check(add('<p>单一交易所的 BTCUSDT 永续，不是全市场合计。</p>')), 0);
run('提「派生/聚合」要放行',    () => check(add('<p>我们对原始数据做了聚合与派生计算。</p>')), 0);

// source 那一侧的正反两向
run('source 写「页脚现在各挂着一份声明」要拦',
    () => checkSource('……4.5 要求署名并沿用同一许可。本站两个公开页面的页脚现在各挂着一份声明，而那是必要条件。'), 1);
run('source 写「本站还没有挂出许可声明」要拦',
    () => checkSource('……而本站目前还没有挂出相应的署名与许可声明，所以先不公开这些数字。'), 1);
run('source 只说「授权范围待核实」要放行',
    () => checkSource('……这些数字不公开的理由是「授权范围待核实」：4.3/4.4 另有不得再授权与商业化的条款。'), 0);

const total = pass + fails.length;
if (fails.length) {
  console.log('✗ ' + fails.length + ' 格失败（共 ' + total + ' 格）：');
  for (const f of fails) console.log('   · ' + f);
  process.exit(1);
}
console.log('✓ ' + total + ' 格全过（两页 + source 各一格 + 五种加回来的形状 + 三种必须放行 + source 正反三格）');
