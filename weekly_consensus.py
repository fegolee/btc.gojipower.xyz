#!/usr/bin/env python3
"""data/consensus.json 的判据 + 过期读数。周度前瞻每周日重写之后先跑这一支。

为什么要有它：这一份是**手写**的，而页面对它的过期判断全靠 `covers.until`、
对「接下来看什么」的筛选全靠每条 `events[].date`。这两个字段漏一个，
页面退回「判不了」——那比过期更难看，而手写时漏一个字段不会有任何东西报错。

判据（任何一条不过就退出 1，**不要「警告一下照样提交」**）：
  ① covers 是一个**周一到周日**的闭区间
  ② 每条 events 都有 ISO date，且 `周X` 与那个日期的真实星期对得上
     —— 年份写错会在这里当场暴露（2027-01-02 写 '12-23' 很容易落成 2027 年的）
  ③ 每条 events 的日期落在 covers 里面
  ④ as_of 不晚于 covers.from（前瞻是事前写的；事后补写的不叫前瞻）
  ⑤ views / checks 是数组（可以为空——拿不到就空着，**不许搬上一周的**）
  ⑥ lean 只认 bull / bear / squeeze（页面按它上色，写错会渲染成一个裸字符串）

用法：
    python3 weekly_consensus.py --check          # 判据 + 印出覆盖到哪天
    python3 weekly_consensus.py --selftest       # 判据自己的正反两向
"""
import argparse, datetime as dt, json, re, sys

WD = '一二三四五六日'
# ⑦ 这一份是**公开**文件，所以不许带 Deribit 的衍生数字。
# 依据是去读过的原文：Terms of Service – DRB Panama Inc.（版本 2026-02-02）32.3
#   "The use of market data and/or derived data is for personal use only. You are
#    not allowed to aggregate, resell, publish, forward … without prior written
#    approval from us."
# 未平仓总量、名义、最大痛点是**聚合后的衍生数据**；自己算得出来不等于有再分发许可。
# 判据建进这里而不是只写进流程文档，理由是「描述过的检查不等于建过的检查」
# ——下一个写周报的人不会去读文档，但他一定会跑 --check。
# **这是必要条件，不是充分条件**：把到期日和规模拆进两个字符串的写法它抓不到。
PAIN = re.compile(r'最大痛点|max\s*pain', re.I)      # 这个词本身只可能来自期权链
SIZE = re.compile(r'\d[\d,.\s]*\s*(?:BTC|亿|万)'   # 12,289 BTC / 6.00 亿 / 21.0 万
                  r'|未平仓|名义|open\s*interest|put\s*/\s*call', re.I)
LEAN = {'bull', 'bear', 'squeeze'}
BKK_OFF = dt.timedelta(hours=7)


def today_bkk():
    """页面按曼谷算「今天」（泰国全年无夏令时），这里必须用同一把尺子。"""
    return (dt.datetime.utcnow() + BKK_OFF).date()


def check(d):
    """-> list[str]，空表示全过。"""
    bad = []
    cov = d.get('covers')
    if not isinstance(cov, dict) or not isinstance(cov.get('from'), str) \
            or not isinstance(cov.get('until'), str):
        return ['covers 缺失或形状不对（要 {"from": "YYYY-MM-DD", "until": "YYYY-MM-DD"}）'
                '——页面会退回「判不了新旧」']
    try:
        f = dt.date.fromisoformat(cov['from'])
        u = dt.date.fromisoformat(cov['until'])
    except ValueError as e:
        return ['covers 的日期不是 ISO 格式：%s' % e]
    if f.weekday() != 0 or (u - f).days != 6:                       # ①
        bad.append('covers 必须是周一到周日：拿到的是 %s(周%s) → %s(周%s)，相差 %d 天'
                   % (f, WD[f.weekday()], u, WD[u.weekday()], (u - f).days))
    try:                                                            # ④
        a = dt.date.fromisoformat(d.get('as_of', ''))
        if a > f:
            bad.append('as_of %s 晚于 covers.from %s —— 事后补写的不叫前瞻' % (a, f))
    except ValueError:
        bad.append('as_of 不是 ISO 日期：%r' % d.get('as_of'))

    ev = d.get('events')
    if not isinstance(ev, list) or not ev:
        bad.append('events 缺失或为空')
        ev = []
    for i, e in enumerate(ev):
        day = e.get('day', '')
        iso = e.get('date')
        if not isinstance(iso, str):                                # ②
            bad.append('events[%d] %r 没有 ISO date —— 这一条不会出现在「接下来看什么」里'
                       % (i, day))
            continue
        try:
            x = dt.date.fromisoformat(iso)
        except ValueError:
            bad.append('events[%d] 的 date 不是 ISO 格式：%r' % (i, iso))
            continue
        if len(day) < 2 or day[1] not in WD:
            bad.append('events[%d] 的 day %r 不是「周X MM-DD」的形状' % (i, day))
        elif WD[x.weekday()] != day[1]:                             # ② 星期对不上
            bad.append('events[%d] %r 的真实星期是周%s（%s）—— 多半是年份写错了'
                       % (i, day, WD[x.weekday()], iso))
        if not (f <= x <= u):                                       # ③
            bad.append('events[%d] %s 落在 covers [%s, %s] 之外' % (i, iso, f, u))
        if not isinstance(e.get('items'), list) or not e['items']:
            bad.append('events[%d] %r 没有 items' % (i, day))

    for k in ('views', 'checks'):                                   # ⑤
        if not isinstance(d.get(k), list):
            bad.append('%s 不是数组（拿不到就写 []，不许搬上一周的）' % k)
    for i, v in enumerate(d.get('views') or []):                    # ⑥
        if v.get('lean') not in LEAN:
            bad.append('views[%d].lean = %r，只认 %s'
                       % (i, v.get('lean'), ' / '.join(sorted(LEAN))))
        for k in ('who', 'date', 'text'):
            if not isinstance(v.get(k), str) or not v[k].strip():
                bad.append('views[%d] 缺 %s —— 转述必须带署名和日期' % (i, k))
    for i, c in enumerate(d.get('checks') or []):
        for k in ('what', 'how'):
            if not isinstance(c.get(k), str) or not c[k].strip():
                bad.append('checks[%d] 缺 %s' % (i, k))

    for path, txt in walk_strings(d):                               # ⑦
        if PAIN.search(txt):
            bad.append('%s 里有「最大痛点」这类期权链衍生量 —— 不许进公开文件：%r'
                       % (path, txt[:70]))
        elif 'deribit' in txt.lower() and SIZE.search(txt):
            bad.append('%s 把 Deribit 的规模写进了公开文件 —— 条款 32.3 只许个人使用，'
                       '聚合或发布衍生数据要书面许可。到期日与官方链接可以留，数字不行：%r'
                       % (path, txt[:70]))
    return bad


def walk_strings(o, path='$'):
    """把 JSON 里每一个字符串连同它的路径吐出来。"""
    if isinstance(o, str):
        yield path, o
    elif isinstance(o, dict):
        for k, v in o.items():
            for r in walk_strings(v, '%s.%s' % (path, k)):
                yield r
    elif isinstance(o, list):
        for i, v in enumerate(o):
            for r in walk_strings(v, '%s[%d]' % (path, i)):
                yield r


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--path', default='data/consensus.json')
    ap.add_argument('--check', action='store_true')
    ap.add_argument('--selftest', action='store_true')
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    d = json.load(open(a.path, encoding='utf-8'))
    bad = check(d)
    for b in bad:
        print('✗ ' + b)
    if bad:
        print('\n%d 条不过，**不要提交**。' % len(bad))
        return 1
    u = dt.date.fromisoformat(d['covers']['until'])
    td = today_bkk()
    key = [e for e in d['events'] if e.get('key')]
    print('✓ 判据全过（%s 条日程，%s 个关键日，%s 条转述，%s 条对照）'
          % (len(d['events']), len(key), len(d.get('views') or []),
             len(d.get('checks') or [])))
    print('  覆盖 %s → %s｜曼谷今天 %s｜%s'
          % (d['covers']['from'], u, td,
             ('已过期 %d 天，页面会标「已过期」' % (td - u).days) if u < td
             else '还有 %d 天到期' % (u - td).days))
    for e in key:
        print('  关键日 %s（%s）%s' % (e['day'], e['date'],
                                  '· 已过' if dt.date.fromisoformat(e['date']) < td else ''))
    return 0


def selftest():
    """正反两向：只验「好的过」会让这整支脚本看起来很好。"""
    import copy
    good = {
        'as_of': '2027-01-02',
        'week': '1 月 4 日这周',
        'covers': {'from': '2027-01-04', 'until': '2027-01-10'},
        'one_line': 'x',
        'events': [{'day': '周五 01-08', 'date': '2027-01-08', 'key': True,
                    'items': ['非农']}],
        'views': [{'who': 'A', 'date': '12-31', 'lean': 'bull', 'text': 't'}],
        'checks': [{'what': 'w', 'how': 'h'}],
    }
    cases = [('好的那一份', good, 0)]

    def mut(fn):
        g = copy.deepcopy(good)
        fn(g)
        return g
    cases += [
        ('covers 整个缺', mut(lambda g: g.pop('covers')), 1),
        ('covers 不是周一起', mut(lambda g: g['covers'].update(
            {'from': '2027-01-05', 'until': '2027-01-11'})), 1),
        ('covers 不是 7 天', mut(lambda g: g['covers'].__setitem__('until', '2027-01-09')), 1),
        ('as_of 晚于 covers.from', mut(lambda g: g.__setitem__('as_of', '2027-01-06')), 1),
        ('日程没有 ISO date', mut(lambda g: g['events'][0].pop('date')), 1),
        ('星期对不上（年份写错）',
         mut(lambda g: g['events'][0].__setitem__('date', '2026-01-08')), 1),
        ('日程落在 covers 之外',
         mut(lambda g: (g['events'][0].__setitem__('date', '2027-01-15'),
                        g['events'][0].__setitem__('day', '周五 01-15'))), 1),
        ('events 为空', mut(lambda g: g.__setitem__('events', [])), 1),
        ('日程没有 items', mut(lambda g: g['events'][0].__setitem__('items', [])), 1),
        ('lean 写错', mut(lambda g: g['views'][0].__setitem__('lean', 'bullish')), 1),
        ('转述没有署名', mut(lambda g: g['views'][0].__setitem__('who', '')), 1),
        ('views 不是数组', mut(lambda g: g.__setitem__('views', None)), 1),
        ('views 为空是允许的（拿不到就空着）',
         mut(lambda g: g.__setitem__('views', [])), 0),
        ('checks 为空是允许的', mut(lambda g: g.__setitem__('checks', [])), 0),
        # ⑦ Deribit 衍生数字。正反两向：只验「带数字的被拦住」会让这一条看起来很好，
        # 而它真正的风险是把一个**干净的**日程项也拦掉（那样下一个人会去放宽它）。
        ('带「最大痛点」', mut(lambda g: g['events'][0]['items'].append(
            '15:00 Deribit 到期，最大痛点 49,000')), 1),
        ('带未平仓张数', mut(lambda g: g['events'][0]['items'].append(
            '15:00 Deribit 8JAN27 到期：未平仓 12,289 BTC')), 1),
        ('带名义与比例', mut(lambda g: g.__setitem__('one_line',
            'Deribit 周五到期名义约 6.00 亿美元，不到上次 21.0 万 BTC 的 6%')), 1),
        ('干净的日程项要放行（到期日 + 官方链接）',
         mut(lambda g: g['events'][0]['items'].append(
             '15:00 Deribit 8JAN27 期权到期（官方页 '
             'https://www.deribit.com/options/BTC）。规模不在公开页面上转发')), 0),
        ('不提 Deribit 时的亿/万要放行（ETF、成交额都会用到）',
         mut(lambda g: g.__setitem__('one_line', '现货 ETF 上周净流出约 13 亿美元')), 0),
    ]
    ok = 0
    for name, doc, want in cases:
        got = 1 if check(doc) else 0
        flag = '✓' if got == want else '✗'
        ok += got == want
        print('%s %-34s 期望%s 实得%s  %s'
              % (flag, name, want, got, ('；'.join(check(doc))[:70] if check(doc) else ''))
              )
    print('\n%d / %d' % (ok, len(cases)))
    return 0 if ok == len(cases) else 1


if __name__ == '__main__':
    raise SystemExit(main())
