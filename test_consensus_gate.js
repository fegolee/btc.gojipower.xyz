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
  '\nreturn {isoDay,cFrom,cUntil,cWhy,cExpired,cWeek,cLead,ctag,cKeys,todayBKK,daysBetween,mondayOf};')();

// todayBKK 读 Date.now()，所以「今天」从这里拨。
const REAL_NOW = Date.now;
const setToday = iso => { Date.now = () => Date.parse(iso + 'T00:00:00Z') - 7 * 3600 * 1000; };

let pass = 0; const fails = [];
const ok = (name, cond, got) => { if (cond) pass++; else fails.push(name + (got === undefined ? '' : '  ← 实际 ' + JSON.stringify(got))); };
const eq = (name, a, b) => ok(name, a === b, a);

const day2 = d => ({ day: '周X', date: d, key: true, items: ['一件事'] });
const brief = (from, until, events, as_of) => ({ as_of: as_of === undefined ? from : as_of,
  week: '某周', covers: { from, until }, events: events || [] });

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
  // as_of 显式给 01-01：这一份是「周末写下一周」，而 as_of 不得在未来。
  const c = brief('2027-01-04', '2027-01-10', [
    day2('2027-01-08'),          // 未来，在范围内 → up
    day2('2027-01-02'),          // 今天 → today（注意它在 covers 之外，见下）
    day2('2027-06-01'),          // 未来，但越界 → outside
    { day: '周五 01-08', key: true, items: ['没写 date'] },  // 缺 ISO → bad
  ], '2027-01-01');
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
    // 原来这一格是「as_of 晚于覆盖起始」。规则换成了「as_of 不得在未来」——
    // 旧规则挡不住 as_of 与 covers 一起打成 2099，还会误伤周中改错字那一次。
    ['as_of 在未来',      W('2027-01-04', '2027-01-10', '2027-01-09')],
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
  // 反向的另一半：周中把写错的时刻改掉、as_of 挪到当天，仍然是当周那一份。
  // 旧规则（a>f ⇒ 判不了）会把它误判成「判不了」。
  eq('⑧ as_of 挪到当天（周中改错字）仍然放行',
     api.ctag(W('2027-01-04', '2027-01-10', '2027-01-06')).cls, 'cand');
}
setToday('2027-01-02');

// ── ⑨ 上界：远期那一周不许冒充当期的（2027-01-02 实测出来的缺口） ──────────
// 闸门原来只问「过完了吗」，没问「开始了没」：as_of 与 covers 一起改到
// 2099-01-05~11（周一起、整一周、as_of 合法）时，ctag 给的是「编辑前瞻」，
// 首页 up[] 里躺着 2099-01-09 —— 和当期那一份的输出**逐字相同**。
setToday('2027-01-02');                      // 周六；当周的周一 = 2026-12-28
{
  const W = (f, u, a) => ({ as_of: a === undefined ? '2027-01-01' : a,
                            covers: { from: f, until: u },
                            events: [day2(f)] });
  eq('⑨ mondayOf 算的是当周的周一', api.mondayOf('2027-01-02'), '2026-12-28');
  eq('⑨ 周一那天 mondayOf 是它自己', api.mondayOf('2026-12-28'), '2026-12-28');

  const far = [
    ['远期 2099（周一起、整一周、as_of 合法）', W('2099-01-05', '2099-01-11')],
    ['年份打错成 2072',                        W('2072-01-04', '2072-01-10')],
    ['下下周（只差一周）',                      W('2027-01-11', '2027-01-17')],
    ['as_of 与 covers 一起打成 2099',          W('2099-01-05', '2099-01-11', '2099-01-02')],
  ];
  for (const [n, c] of far) {
    eq('⑨ ' + n + ' → 不给 cand', api.ctag(c).cls, 'wait');
    eq('⑨ ' + n + ' → cWeek 为空', api.cWeek(c), null);
    eq('⑨ ' + n + ' → 关键日一张不给', api.cKeys(c).up.length, 0);
    ok('⑨ ' + n + ' → 说得出原因', /判不了新旧 · ./.test(api.ctag(c).text), api.ctag(c).text);
  }
  // 理由要指对地方：as_of 一起打错时先说 as_of，不说周范围——**一个错的原因
  // 会让人去修一个没坏的东西**。
  ok('⑨ as_of 在未来时理由说的是 as_of',
     /编制日期在未来/.test(api.ctag(W('2099-01-05', '2099-01-11', '2099-01-02')).text),
     api.ctag(W('2099-01-05', '2099-01-11', '2099-01-02')).text);
  ok('⑨ as_of 合法时理由说的是周范围',
     /不是当周、也不是紧邻的下一周/.test(api.ctag(W('2099-01-05', '2099-01-11')).text),
     api.ctag(W('2099-01-05', '2099-01-11')).text);

  // 反向三格：闸门不能只会拒。当周 / 下一周都要放行，而且标签词要分得开。
  eq('⑨ 当周那一份放行',   api.ctag(W('2026-12-28', '2027-01-03')).cls, 'cand');
  eq('⑨ 当周的 cWeek',     api.cWeek(W('2026-12-28', '2027-01-03')), 'cur');
  ok('⑨ 当周标「编辑前瞻」',
     /^编辑前瞻 · /.test(api.ctag(W('2026-12-28', '2027-01-03')).text),
     api.ctag(W('2026-12-28', '2027-01-03')).text);
  eq('⑨ 下一周那一份放行', api.ctag(W('2027-01-04', '2027-01-10')).cls, 'cand');
  eq('⑨ 下一周的 cWeek',   api.cWeek(W('2027-01-04', '2027-01-10')), 'next');
  ok('⑨ 下一周标「下一周前瞻」（周末预告要能看出来）',
     /^下一周前瞻 · /.test(api.ctag(W('2027-01-04', '2027-01-10')).text),
     api.ctag(W('2027-01-04', '2027-01-10')).text);
  // 周末预告的全部用处就是它的关键日还看得见，所以这一格不能省
  ok('⑨ 下一周那一份的关键日仍然给',
     api.cKeys(W('2027-01-04', '2027-01-10')).up.length >= 1,
     api.cKeys(W('2027-01-04', '2027-01-10')).up.length);

  // ⑩ 标题那个词：标签、徽标、顶栏都说「已过期」，而标题说「判不了是不是当期的」
  // —— 2027-01-02 在浏览器里实测到的，这一版自己引入的，正是这整件事要防的
  // 那种「四处不一致」。五档各一格，**过期那一格就是回归哨兵**。
  eq('⑩ 读不到那一份',       api.cLead(null), '待接数据源');
  eq('⑩ covers 坏了',       api.cLead({ as_of: '2027-01-01', covers: 'x' }), '判不了是不是当期的');
  eq('⑩ 过期 → 历史前瞻',    api.cLead(W('2026-12-21', '2026-12-27')), '历史前瞻');
  eq('⑩ 当周 → 周度前瞻',    api.cLead(W('2026-12-28', '2027-01-03')), '周度前瞻');
  eq('⑩ 下一周 → 下一周前瞻', api.cLead(W('2027-01-04', '2027-01-10')), '下一周前瞻');
  eq('⑩ 远期 → 不是当周或下一周', api.cLead(W('2099-01-05', '2099-01-11')), '不是当周或下一周');
  // 「结构坏了」和「远期」必须给不同的词：前者我们不知道它覆盖哪一周，
  // 所以说不出「它不是当周」。
  ok('⑩ 这两档的词不一样',
     api.cLead({ as_of: '2027-01-01', covers: 'x' }) !== api.cLead(W('2099-01-05', '2099-01-11')));
  // 而标题那个词不许和标签打架：过期那一份四处都得是「过期」那个意思。
  eq('⑩ 过期时标签仍是 closed', api.ctag(W('2026-12-21', '2026-12-27')).cls, 'closed');

  // 反向对照：把上界那一条按旧实现的**行为**写在这里（不去取上一版代码——
  // 那个基准会随我自己的提交移动）。旧实现对 2099 那一份给的是「没过期」。
  const laxOK = c => {
    const f = c.covers.from, u = c.covers.until, a = c.as_of;
    return !!(api.isoDay(f) && api.isoDay(u) && api.isoDay(a) && f <= u && a <= f
              && new Date(f + 'T00:00:00Z').getUTCDay() === 1
              && api.daysBetween(u, f) === 6);
  };
  const f2099 = W('2099-01-05', '2099-01-11');
  eq('⑨ 旧实现会放行 2099 那一份', laxOK(f2099), true);
  eq('⑨ 旧实现读出来还「没过期」', f2099.covers.until >= api.todayBKK(), true);
  // **cExpired 对它仍然是 false，而那是对的**：2099 那一周确实还没过完。
  // 拦它的是 cWeek，不是过期判断 —— 这两问**必须分开**，否则上一周那一份
  // （from 既不是当周也不是下一周）会被读成「判不了」，而它是干干净净的「已过期」。
  // 这一格把那个分工钉住：新旧的差别不在 cExpired 上，在 ctag 的裁决上。
  eq('⑨ 新实现的 cExpired 照旧是 false（它确实没过完）', api.cExpired(f2099), false);
  eq('⑨ 而 ctag 不再给 cand',                           api.ctag(f2099).cls, 'wait');
}
setToday('2027-01-02');

// ── ⑪ 真的那份 data/consensus.json，沿着它自己那一周走一遍 ─────────────
// 上面每一格用的都是合成夹具，**没有一格碰过真文件**。而交付物是「这一份简报
// 在这一周里各个时点都读得对」，不是「一个我编出来的对象读得对」。
// 部署方 2027-01-02 手工按固定时钟核过三档（下一周 / 当周 / 历史前瞻），
// 而手工核过的东西下一次改动不会自己再核一遍 —— 周更每周日重写这个文件。
//
// **时点全部从文件自己推出来，一个写死的日期都没有**：写死的话这一格下周就过期，
// 而「一个测试的基准不许是会自己走的东西」。
{
  const real = JSON.parse(fs.readFileSync(path.join(__dirname, 'data/consensus.json'), 'utf8'));
  const from = real.covers.from, until = real.covers.until;
  const shift = (iso, n) => new Date(Date.parse(iso + 'T00:00:00Z') + n * 86400000)
    .toISOString().slice(0, 10);
  const at = (iso, fn) => { setToday(iso); const r = fn(); setToday('2027-01-02'); return r; };

  // 覆盖起始的前一天：必然是「紧邻下一周」（周一起 + 整 7 天 ⇒ 那天的当周周一 = from−7）
  eq('⑪ from−1 天 → 下一周前瞻', at(shift(from, -1), () => api.cLead(real)), '下一周前瞻');
  eq('⑪ from−1 天 → 没过期',     at(shift(from, -1), () => api.cExpired(real)), false);
  // 覆盖起始当天、以及最后一天：都是当周，而最后一天按边界不算过期
  eq('⑪ from 当天 → 周度前瞻',   at(from, () => api.cLead(real)), '周度前瞻');
  eq('⑪ until 当天 → 周度前瞻',  at(until, () => api.cLead(real)), '周度前瞻');
  eq('⑪ until 当天 → 没过期',    at(until, () => api.cExpired(real)), false);
  // 过完那一周的第二天：历史前瞻，而且一张未来卡都不给
  eq('⑪ until+1 天 → 历史前瞻',  at(shift(until, 1), () => api.cLead(real)), '历史前瞻');
  eq('⑪ until+1 天 → 已过期',    at(shift(until, 1), () => api.cExpired(real)), true);
  eq('⑪ until+1 天 → 标签 closed', at(shift(until, 1), () => api.ctag(real).cls), 'closed');
  eq('⑪ until+1 天 → 未来卡为零',
     at(shift(until, 1), () => api.cKeys(real).up.length + api.cKeys(real).today.length), 0);
  // 它自己写的 as_of 那天：必须是当周或下一周之一（否则这份文件本身就不该提交）
  ok('⑪ as_of 那天是当周或下一周',
     ['周度前瞻', '下一周前瞻'].includes(at(real.as_of, () => api.cLead(real))),
     at(real.as_of, () => api.cLead(real)));
  // 周末预告的全部用处是关键日还看得见 —— 这一份里有关键日时才断言
  const nk = at(shift(from, -1), () => api.cKeys(real));
  if (nk.key.length) {
    ok('⑪ from−1 天 关键日看得见', nk.up.length + nk.today.length > 0,
       nk.up.length + nk.today.length);
    eq('⑪ from−1 天 没有越界的关键日', nk.outside.length, 0);
    eq('⑪ from−1 天 没有缺 ISO 的关键日', nk.bad.length, 0);
  }
}

// ── ⑦ 数据源表那一行必须走 ctag，不许走 dtag（源码级判据） ─────────────
// 这一条量的是源码不是行为：那一行长在 edition() 里、要 DOM 才跑得起来。
// 写明它是必要条件、不是充分条件。
ok('⑦ 数据源表那一行传的是 ctag(cs)', /'data\/consensus\.json'[\s\S]{0,200}?ctag\(cs\)/.test(SRC));
{
  // 去掉注释之后，不许再有「把现合成的 {as_of} 喂给 dtag」那个写法
  const code = SRC.replace(/^\s*\/\/.*$/gm, '');
  ok('⑦ 代码里没有 cs&&{as_of 那个写法了', !/cs\s*&&\s*\{\s*as_of/.test(code));
  ok('⑦ dtag 没再收到 cs', !/dtag\(\s*cs/.test(code));
  // 标题、说明行、空态、徽标四处都要真的问一次 cWeek，否则「下一周」那一档
  // 只活在 ctag 里，而页面别处照旧把它当当期的。必要条件，不是充分条件。
  // （原来这里有一格「标题用上了 cWeek」。标题改走 cLead 之后它断言的是一个
  //   被刻意换掉的写法，已由下面那两格取代 —— **一个测试不许替一个已经作废的
  //   实现细节站岗**，否则它只会在下一次正确的改动上变红。）
  ok('⑦ 徽标用上了 cWeek', /nCons'\)\.textContent=[\s\S]{0,120}?cw/.test(code));
  // 标题必须走 cLead，不许自己再拼一套词 —— 自己拼就是「同一个集合写在两处」，
  // 而 2027-01-02 那次不一致就是这么来的。
  ok('⑦ 标题走的是 cLead', /cH'\)\.textContent=cLead\(c\)/.test(code));
  ok('⑦ 标题里没有另一套前缀', !/cH'\)\.textContent=\(cw===/.test(code));
}

Date.now = REAL_NOW;

const total = pass + fails.length;
if (fails.length) {
  console.log('✗ ' + fails.length + ' 格失败（共 ' + total + ' 格）：');
  for (const f of fails) console.log('   · ' + f);
  process.exit(1);
}
console.log('✓ ' + total + ' 格全过（① 日期合法性 ② 六种判不了 ③ 反向对照 ④ 周边界+标签词 ⑤ 过期/判不了抑制未来卡 ⑥ 越界/今天 ⑦ 数据源表 ⑧ 跨度/星期/编制日期 ⑨ 远期上界+下一周标签 ⑩ 标题那个词四处一致 ⑪ 真文件沿它自己那一周走一遍）');
