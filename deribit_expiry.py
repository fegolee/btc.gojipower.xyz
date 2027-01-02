#!/usr/bin/env python3
"""Deribit BTC 期权到期：未平仓、名义、最大痛点 —— **只给自己看，不许发布**。

⚠ 两条硬约束，2027-01-02 去读原文核实过，都不是推断：

  **① 这些数字不得出现在任何公开页面上。** Deribit 条款 32.3（Terms of Service –
     DRB Panama Inc.，版本 2026-02-02）原话：
       "The use of market data and/or **derived data** is for personal use only.
        You are not allowed to **aggregate, resell, publish**, forward or in any
        other way process market data and/or derived data (except for personal
        use) **without prior written approval from us**."
     未平仓总量、名义、最大痛点正是**聚合后的衍生数据**。自己算得出来不等于
     有再分发的许可。→ 这支脚本的产出只进判断，不进 data/consensus.json；
     `weekly_consensus.py` 有一道会拒绝的判据守着这件事。
     （条款约束的是 "Clients"，而我们是匿名读公开接口的一方，这一条适用到什么
      程度我判不了——而公开站上去掉这几个数的代价几乎是零，所以按保守那一侧做。）

  **② 未平仓晚 8 小时，接口里没有任何字段说它是哪一刻的。**
     Deribit 2026-11-10 发布说明原话：
       "open interest in public market data, for example in public/ticker, …
        **public/get_book_summary_by_currency**, is now reported with an
        **8-hour delay**: it shows the open interest as of 8 hours ago. This
        applies to all futures and options instruments, whether or not any
        trades were delayed. **Real-time open interest is no longer available
        through the API.**"
     实测：`creation_timestamp` = **请求时刻**（2027-01-02 06:00:40 请求，字段
     回 06:00:38，差 0.0 分钟）⇒ 它给的不是持仓的那一刻。所以持仓时刻只能
     **推**（请求时刻 − 8h），下面 oi_as_of_utc 就是这么来的，而**推不出校验**。
     实时持仓现在拿不到，这不是能修掉的东西。

为什么是一支脚本而不是每周手算：2026-12-20 那一份写着「按 Deribit 公开接口自算」，
而仓库里**没有任何代码**，于是下一个写周报的人得把口径重新推一遍
（「描述过的检查不等于建过的检查」）。手算每次错得不一样，脚本错得一样、而且改得掉。

口径，写死在这里，不要每周重新决定：
  * 未平仓按 **BTC 张数**（Deribit 的 open_interest 就是张数，1 张 = 1 BTC）。
  * 名义 = 张数 × **指数价**（estimated_delivery_price），不是标记价、不是远期。
    —— 三个价在同一个 payload 里、差几个点，混用不报错。
  * 最大痛点 = 让**全部持有人**到期内在价值合计最小的那个行权价：
        payout(K) = Σ_call OI_i·max(K−K_i,0) + Σ_put OI_i·max(K_i−K,0)

两道闸门，都会拒绝印数，因为这两种情形下那个数是假的：
  ① **最大痛点落在行权价链的两端** ⇒ 链没有把极小值夹住，那个「极小」是边界
     自我实现的（同「窗内极值规则在序列两端必然自我实现」）。
  ② **指数价落在行权价链之外** ⇒ 这条链压根没覆盖当前市场。
  ③ **2026-11-10 那次发布不在效力内** ⇒ 上面那个「晚 8 小时」的标注就是一句猜测。
     指纹取同一次发布引入的 volume_realtime / volume_delayed 这组字段在不在
     ——它们和持仓延迟是同一条发布说明里的同一件事。
     fail-closed：哪天 Deribit 去掉这组字段而延迟还在，这支脚本会拒绝印数而不是
     印一个标注错了的数。

用法：
    python3 deribit_expiry.py                 # 列出最近几个到期
    python3 deribit_expiry.py --expiry 8JAN27 # 算某一个
    python3 deribit_expiry.py --expiry 8JAN27 --json
"""
import argparse, json, re, sys, time, urllib.request, datetime as dt

OI_DELAY_H = 8          # Deribit 2026-11-10 发布说明，见模块头 ②

URL = ('https://www.deribit.com/api/v2/public/get_book_summary_by_currency'
       '?currency=BTC&kind=option')
PAT = re.compile(r'^BTC-(\d{1,2}[A-Z]{3}\d{2})-(\d+)-([CP])$')
MON = {m: i + 1 for i, m in enumerate(
    'JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC'.split())}


def die(msg):
    print('拒绝印数：' + msg, file=sys.stderr)
    raise SystemExit(2)


def expiry_date(tag):
    """'8JAN27' -> date(2027,1,8)。年份从 tag 读，**不许用当前年份推**
    —— 跨年那一下正好反过来（2027-01-02 读 '25DEC26' 会被当成今年的 12-25）。"""
    return dt.date(2000 + int(tag[-2:]), MON[tag[-5:-2]], int(tag[:-5]))


def fetch(url=URL, timeout=30):
    """-> (rows, 请求时刻的 epoch)。请求时刻要带出来：持仓那一刻只能由它减 8h 推。"""
    req = time.time()
    with urllib.request.urlopen(url, timeout=timeout) as r:
        d = json.load(r)
    if not isinstance(d.get('result'), list) or not d['result']:
        die('接口没有返回 result 列表')
    rows = d['result']
    miss = [k for k in ('volume_realtime', 'volume_delayed') if k not in rows[0]]
    if miss:                                                    # 闸门 ③
        die('接口返回里没有 %s —— 2026-11-10 那次发布引入的字段不在，'
            '于是「未平仓晚 8 小时」这个标注无从证实。宁可不印。'
            % '、'.join(miss))
    return rows, req


def parse(rows):
    """-> {tag: {'strikes': {K: {'C': oi, 'P': oi}}, 'index': 指数价}}"""
    out, skipped, nooi = {}, 0, 0
    for x in rows:
        m = PAT.match(x.get('instrument_name', ''))
        if not m:
            skipped += 1
            continue
        tag, k, cp = m.group(1), int(m.group(2)), m.group(3)
        e = out.setdefault(tag, {'strikes': {}, 'idx': []})
        # **缺值与零要分开**：`x.get('open_interest') or 0.0` 会把真的 0 读成缺失，
        # 两者都当 0 加进去、而「这条合约没报持仓」从此看不见（同「`bool()` 判
        # 有没有报，会把真的零读成缺失」）。真缺的数出来、不混进和里。
        v = x.get('open_interest')
        leg = e['strikes'].setdefault(k, {'C': 0.0, 'P': 0.0})
        if v is None:
            nooi += 1          # 没报持仓：行权价照样挂在链上（链的范围不变），只是它不贡献
        else:
            leg[cp] += float(v)
        p = x.get('estimated_delivery_price')
        if p:
            e['idx'].append(float(p))
    # 解析不了的**要报出来**：静默跳过和「本来就没有」长得一模一样
    if skipped:
        print('注意：%d 条合约名解析不了，没有计入' % skipped, file=sys.stderr)
    if nooi:
        print('注意：%d 条合约没报未平仓（缺值，不是 0），没有计入' % nooi,
              file=sys.stderr)
    for e in out.values():
        e['index'] = sorted(e['idx'])[len(e['idx']) // 2] if e['idx'] else None
        del e['idx']
    return out


def max_pain(strikes):
    """-> (K*, payout_usd, 是否落在两端)"""
    ks = sorted(strikes)
    pay = []
    for K in ks:
        v = 0.0
        for Ki, oi in strikes.items():
            if K > Ki:
                v += oi['C'] * (K - Ki)
            elif Ki > K:
                v += oi['P'] * (Ki - K)
        pay.append(v)
    i = min(range(len(ks)), key=lambda j: pay[j])
    return ks[i], pay[i], (i == 0 or i == len(ks) - 1)


def one(tag, data, req_epoch):
    if tag not in data:
        die('这个到期日不在接口返回里：%s（有的是 %s）'
            % (tag, '、'.join(sorted(data, key=expiry_date)[:8])))
    e = data[tag]
    st = e['strikes']
    oi = sum(v['C'] + v['P'] for v in st.values())
    calls = sum(v['C'] for v in st.values())
    puts = sum(v['P'] for v in st.values())
    idx = e['index']
    if idx is None:
        die('这个到期日没有指数价，算不出名义')
    lo, hi = min(st), max(st)
    if not (lo <= idx <= hi):                                   # 闸门 ②
        die('指数价 %.0f 落在行权价链 [%d, %d] 之外，这条链没覆盖当前市场'
            % (idx, lo, hi))
    K, pay, edge = max_pain(st)
    if edge:                                                    # 闸门 ①
        die('最大痛点落在行权价链的端点（%d，链是 [%d, %d]）——'
            '那个「极小」是边界自我实现的，不是真的极小' % (K, lo, hi))
    d = expiry_date(tag)
    return {
        'expiry': d.isoformat(),
        'weekday': '一二三四五六日'[d.weekday()],
        'tag': tag,
        'oi_btc': round(oi, 1),
        'oi_call_btc': round(calls, 1),
        'oi_put_btc': round(puts, 1),
        'put_call_oi_ratio': round(puts / calls, 3) if calls else None,
        'index_usd': round(idx, 1),
        'notional_usd': round(oi * idx, 0),
        'max_pain_usd': K,
        'strike_range': [lo, hi],
        'as_of_utc': dt.datetime.utcfromtimestamp(req_epoch).strftime(
            '%Y-%m-%dT%H:%M:%SZ'),
        # 持仓是 8 小时之前那一刻的（见模块头 ②）。这一对**不许合成一个时刻**：
        # 「算于」和「持仓是哪一刻的」差 8 小时，只印前者就是把它说成当前。
        'oi_as_of_utc': dt.datetime.utcfromtimestamp(req_epoch - OI_DELAY_H * 3600)
            .strftime('%Y-%m-%dT%H:%M:%SZ'),
        'oi_delay_hours': OI_DELAY_H,
        'publishable': False,    # 条款 32.3，见模块头 ①
    }


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--expiry', help='例如 8JAN27')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args(argv)
    rows, req = fetch()
    data = parse(rows)
    if not a.expiry:
        print('到期日            星期  未平仓(BTC)')
        for tag in sorted(data, key=expiry_date)[:10]:
            st = data[tag]['strikes']
            oi = sum(v['C'] + v['P'] for v in st.values())
            d = expiry_date(tag)
            print('%s  周%s   %10.0f   (%s)' % (
                d.isoformat(), '一二三四五六日'[d.weekday()], oi, tag))
        return 0
    r = one(a.expiry, data, req)
    if a.json:
        print(json.dumps(r, ensure_ascii=False, indent=1))
    else:
        print('%s 周%s（%s）' % (r['expiry'], r['weekday'], r['tag']))
        print('  未平仓   %.0f BTC（看涨 %.0f / 看跌 %.0f，put/call %s）'
              % (r['oi_btc'], r['oi_call_btc'], r['oi_put_btc'],
                 r['put_call_oi_ratio']))
        print('  指数价   $%s' % format(r['index_usd'], ',.1f'))
        print('  名义     $%.2f 亿（= 未平仓 × 指数价）'
              % (r['notional_usd'] / 1e8))
        print('  最大痛点 $%s（行权价链 %s–%s）'
              % (format(r['max_pain_usd'], ','),
                 format(r['strike_range'][0], ','),
                 format(r['strike_range'][1], ',')))
        print('  算于     %s' % r['as_of_utc'])
        # 这一对必须并排印。只印「算于」就是把一个 8 小时前的持仓说成当前的。
        print('  持仓时刻 %s（接口把未平仓延后 %d 小时发布，且没有字段说它是哪一刻的'
              '——这是推的，不是读的）' % (r['oi_as_of_utc'], r['oi_delay_hours']))
        print('  ⚠ 这些数字只给自己判断用，**不得发布**（Deribit 条款 32.3，见本文件开头）')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
