#!/usr/bin/env node
// 共识那一块过期闸门的判据。跑：node test_consensus_gate.js
//
// 为什么用 node 而不是手工在浏览器里点：2027-01-02 部署方复核时指出
// `cUntil` 只判 typeof==='string'，于是 'zz' 这种非法日期走字符串比较
// （'zz' < '2027-01-02' 为 false）被读成「没过期 · 真实数据」。那一类我此前
// 是**在浏览器里手工看四态**验的，而手工验过的东西下一次改动不会自己再验一遍
// ——「描述过的检查不等于建过的检查」。
//
// 取的是 index.html 里 <<gate:bkk>> 与 <<gate:consensus>> 两对标记之间的真代码，
// 不在这里重抄一份（抄一份就是「同一个集合写在两处」，而它会漂）。
// **标记找不到时这支测试当场失败**，不是静默跳过：「不知道」和「通过」要分得开。

const fs = require('fs');
const path = require('path');

const SRC = fs.readFileSync(path.join(__dirname, 'index.html'), 'utf8');

function region(name) {
  // 开标记那一行**行尾还可以写说明**，所以要先吃掉它到换行为止——
  // 不吃的话那段中文说明会被当成代码 eval，报一个和真实原因毫无关系的语法错。
  const m = SRC.match(new RegExp('// <<' + name + '>>[^\\n]*\\n([\\s\\S]*?)// <<\\/' + name + '>>'));
  if (!m) {
    console.error('✗ index.html 里找不到标记 <<' + name + '>> … <</' + name + '>>');
    console.error('  这支测试按标记切出真代码来跑，标记没了它就什么都没测到。');
    process.exit(2);
  }
  return m[1];
}

// tag / esc / day 是页面别处的东西，这里给替身；ctag 返回对象，好断言它的类名。
const STUBS = `
const tag=(cls,text)=>({cls:cls,text:text});
const esc=x=>String(x);
const day=x=>String(x);
`;
const api = new Function(STUBS + region('gate:bkk') + region('gate:consensus') +
  '\nreturn {isoDay,cFrom,cUntil,cWhy,cExpired,ctag,cKeys,todayBKK,daysBetween};')();

// todayBKK 读 Date.now()，所以「今天」从这里拨。
const REAL_NOW = Date.now;
const setToday = iso => { Date.now = () => Date.parse(iso + 'T00:00:00Z') - 7 * 3600 * 1000; };

let pass = 0; const fails = [];
const ok = (name, cond, got) => { if (cond) pass++; else fails.push(name + (got === undefined ? '' : '  ← 实际 ' + JSON.stringify(got))); };
const eq = (name, a, b) => ok(name, a === b, a);

const day2 = d => ({ day: '周X', date: d, key: true, items: ['一件事'] });
const brief = (from, until, events) => ({ as_of: from, week: '某周', covers: { from, until }, events: events || [] });

// ── ① isoDay：形状 + **日历上真的存在** ───────────────────────────────
setToday('2027-01-02');
eq('① 合法日期通过',            api.isoDay('2027-01-08'), '2027-01-08');
eq('① zz 不是日期',             api.isoDay('zz'), null);
eq('① 2027-02-31 日历上不存在', api.isoDay('2027-02-31'), null);
eq('① 2027-1-8 形状不对',       api.isoDay('2027-1-8'), null);
eq('① 空值',                    api.isoDay(undefined), null);
eq('① 数字不是字符串',          api.isoDay(20270108), null);

// ── ② 非法 / 缺失 / 起止反了，一律判不了，**绝不标成真实数据** ───────
const badCases = [
  ['covers 整个缺',  { as_of: '2027-01-02' }],
  ['until 是 zz',    brief('2027-01-04', 'zz')],
  ['until 不存在',   brief('2027-01-04', '2027-02-31')],
  ['from 缺',        { as_of: '2027-01-02', covers: { until: '2027-01-10' } }],
  ['起止反了',       brief('2027-01-10', '2027-01-04')],
  ['covers 不是对象', { as_of: '2027-01-02', covers: 'next week' }],
];
for (const [n, c] of badCases) {
  eq('② ' + n + ' → cExpired 判不了', api.cExpired(c), null);
  eq('② ' + n + ' → 标签不是 real', api.ctag(c).cls, 'wait');
  ok('② ' + n + ' → 标签说得出原因', /判不了新旧 · ./.test(api.ctag(c).text), api.ctag(c).text);
}

// ── ③ 反向对照：证明这支测试测得到被修掉的那个 bug ───────────────────
// 旧实现：只判 typeof==='string'。不是去取上一版代码比（那会随我自己的提交移动），
// 是把那一行的**行为**原样写在这里当对照。
const laxUntil = c => (c && c.covers && typeof c.covers.until === 'string') ? c.covers.until : null;
const laxExpired = c => { const u = laxUntil(c); return u ? (u < api.todayBKK()) : null; };
eq('③ 旧实现会把 zz 读成「没过期」', laxExpired(brief('2027-01-04', 'zz')), false);
eq('③ 新实现把它读成判不了',        api.cExpired(brief('2027-01-04', 'zz')), null);

// ── ④ 周边界：until == 今天算没过期，前一天算过期 ─────────────────────
setToday('2027-01-10');
eq('④ until 正好是今天 → 没过期', api.cExpired(brief('2027-01-04', '2027-01-10')), false);
// 标签不再是绿色的 'real'：这一块是编辑写的前瞻，不是实时事实。
eq('④ 标签是编辑前瞻（不是 real）', api.ctag(brief('2027-01-04', '2027-01-10')).cls, 'cand');
ok('④ 标签写明编于哪天',
   /^编辑前瞻 · 编于 2027-01-04$/.test(api.ctag(brief('2027-01-04', '2027-01-10')).text),
   api.ctag(brief('2027-01-04', '2027-01-10')).text);
setToday('2027-01-11');
eq('④ 过了一天 → 过期',           api.cExpired(brief('2027-01-04', '2027-01-10')), true);
eq('④ 标签是已过期',              api.ctag(brief('2027-01-04', '2027-01-10')).cls, 'closed');
setToday('2027-01-04');
eq('④ from 当天 → 没过期',        api.cExpired(brief('2027-01-04', '2027-01-10')), false);

// ── ⑤ 过期的那一份，一张「待到」都不给 ───────────────────────────────
// 这正是部署方点的「过期但异常未来 key」：2026-12-21 那一份里塞一个 2027-06-01。
setToday('2027-01-02');
{
  const c = brief('2026-12-21', '2026-12-27', [day2('2026-12-23'), day2('2027-06-01')]);
  eq('⑤ 它确实是过期的', api.cExpired(c), true);
  const K = api.cKeys(c);
  eq('⑤ 过期 ⇒ up 为空',    K.up.length, 0);
  eq('⑤ 过期 ⇒ today 为空', K.today.length, 0);
  eq('⑤ 过期 ⇒ 越界也不点名（整份都不显示）', K.outside.length, 0);
  eq('⑤ 但关键日本身数得到', K.key.length, 2);
}
{
  // 判不了的那一份同样一张不给：判不了它是不是当期的 ≠ 它是当期的。
  const c = { as_of: '2027-01-02', covers: { from: '2027-01-04', until: 'zz' },
              events: [day2('2027-06-01')] };
  eq('⑤ 它是判不了的', api.cExpired(c), null);
  const K = api.cKeys(c);
  eq('⑤ 判不了 ⇒ up 为空', K.up.length, 0);
  eq('⑤ 判不了 ⇒ today 为空', K.today.length, 0);
  eq('⑤ 关键日本身仍数得到', K.key.length, 1);
}

// ── ⑥ 没过期时：越界的不显示、但点名；今天单列；缺 ISO 单列 ───────────
{
  const c = brief('2027-01-04', '2027-01-10', [
    day2('2027-01-08'),          // 未来，在范围内 → up
    day2('2027-01-02'),          // 今天 → today（注意它在 covers 之外，见下）
    day2('2027-06-01'),          // 未来，但越界 → outside
    { day: '周五 01-08', key: true, items: ['没写 date'] },  // 缺 ISO → bad
  ]);
  const K = api.cKeys(c);
  eq('⑥ 范围内的未来关键日进 up', K.up.length, 1);
  eq('⑥ 越界的进 outside',        K.outside.length, 2);   // 01-02 与 06-01 都在范围外
  eq('⑥ 缺 ISO 的进 bad',         K.bad.length, 1);
  eq('⑥ 越界的不在 up 里',        K.up.filter(e => e.date === '2027-06-01').length, 0);
}
{
  // 「今天」那一档要单独验一次，而且它必须落在 covers 之内才算
  const c = brief('2026-12-28', '2027-01-03', [day2('2027-01-02')]);
  const K = api.cKeys(c);
  eq('⑥ 今天的关键日进 today', K.today.length, 1);
  eq('⑥ 今天的不算「待到」',   K.up.length, 0);
}

// ── ⑧ 「能不能确定这是当前这一周的那一份」：跨度、星期、编制日期 ────────────
// 第二轮复核点出来的：起止都合法而跨度 300 天、或不是周一起，原来照样标绿；
// as_of 缺失时页面直接印「真实数据 · undefined」—— ctag 印它却从没校验过它。
setToday('2027-01-06');
{
  const W = (f, u, a) => ({ as_of: a === undefined ? f : a, covers: { from: f, until: u } });
  const badWeeks = [
    ['不是周一起',        W('2027-01-05', '2027-01-11')],
    ['跨度 300 天',       W('2027-01-04', '2027-10-31')],
    ['跨度只有 3 天',     W('2027-01-04', '2027-01-06')],
    ['as_of 缺失',        { covers: { from: '2027-01-04', until: '2027-01-10' } }],
    ['as_of 非法',        W('2027-01-04', '2027-01-10', 'zz')],
    ['as_of 晚于覆盖起始', W('2027-01-04', '2027-01-10', '2027-01-06')],
  ];
  for (const [n, c] of badWeeks) {
    eq('⑧ ' + n + ' → 判不了', api.cExpired(c), null);
    eq('⑧ ' + n + ' → 不是 cand', api.ctag(c).cls, 'wait');
    ok('⑧ ' + n + ' → 说得出原因', /判不了新旧 · ./.test(api.ctag(c).text), api.ctag(c).text);
    eq('⑧ ' + n + ' → 关键日一张不给', api.cKeys(
      Object.assign({ events: [day2('2027-06-01')] }, c)).up.length, 0);
  }
  // 反向：合法的那一份要放行，否则这一节就只是把闸门焊死了
  eq('⑧ 合法的一周要放行', api.ctag(W('2027-01-04', '2027-01-10')).cls, 'cand');
  eq('⑧ as_of 早于覆盖起始是允许的（周日写下一周）',
     api.ctag(W('2027-01-04', '2027-01-10', '2027-01-03')).cls, 'cand');
}
setToday('2027-01-02');

// ── ⑦ 数据源表那一行必须走 ctag，不许走 dtag（源码级判据） ─────────────
// 这一条量的是源码不是行为：那一行长在 edition() 里、要 DOM 才跑得起来。
// 写明它是必要条件、不是充分条件。
ok('⑦ 数据源表那一行传的是 ctag(cs)', /'data\/consensus\.json'[\s\S]{0,200}?ctag\(cs\)/.test(SRC));
{
  // 去掉注释之后，不许再有「把现合成的 {as_of} 喂给 dtag」那个写法
  const code = SRC.replace(/^\s*\/\/.*$/gm, '');
  ok('⑦ 代码里没有 cs&&{as_of 那个写法了', !/cs\s*&&\s*\{\s*as_of/.test(code));
  ok('⑦ dtag 没再收到 cs', !/dtag\(\s*cs/.test(code));
}

Date.now = REAL_NOW;

const total = pass + fails.length;
if (fails.length) {
  console.log('✗ ' + fails.length + ' 格失败（共 ' + total + ' 格）：');
  for (const f of fails) console.log('   · ' + f);
  process.exit(1);
}
console.log('✓ ' + total + ' 格全过（① 日期合法性 ② 六种判不了 ③ 反向对照 ④ 周边界+标签词 ⑤ 过期/判不了抑制未来卡 ⑥ 越界/今天 ⑦ 数据源表 ⑧ 跨度/星期/编制日期）');
