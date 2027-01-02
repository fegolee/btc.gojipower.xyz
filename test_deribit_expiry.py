"""deribit_expiry 的判据。正反两向 —— 只验「算得出来」会让两道闸门看起来很好。"""
import calendar, contextlib, datetime as dt, io, json, unittest
import deribit_expiry as de


def chain(rows):
    """rows: [(strike, call_oi, put_oi)] -> 接口那一份的形状"""
    out = []
    for k, c, p in rows:
        out.append({'instrument_name': 'BTC-8JAN27-%d-C' % k,
                    'open_interest': c, 'estimated_delivery_price': 49000.0})
        out.append({'instrument_name': 'BTC-8JAN27-%d-P' % k,
                    'open_interest': p, 'estimated_delivery_price': 49000.0})
    return out


# 请求时刻：日期元组 + calendar.timegm，**不许手写 epoch**。
# 取 2027-01-01 20:48 UTC，就是真实那一次的时刻，好让「持仓时刻 12:48」可读。
REQ = calendar.timegm((2027, 1, 1, 20, 48, 0, 0, 0, 0))

# 一条正常的链：痛点在中间（两边 OI 对称地压向 49000）
NORMAL = [(40000, 0, 500), (45000, 0, 200), (49000, 10, 10),
          (53000, 200, 0), (58000, 500, 0)]


class Dates(unittest.TestCase):
    def test_year_comes_from_the_tag_not_from_today(self):
        # 跨年那一下：2027-01-02 读 '25DEC26' 必须是 2026-12-25，不是 2027-12-25。
        # 这正是 2027-01-02 首页把 12-23 当成「接下来」的那个 bug 的同一个形状。
        self.assertEqual(de.expiry_date('25DEC26'), dt.date(2026, 12, 25))
        self.assertEqual(de.expiry_date('8JAN27'), dt.date(2027, 1, 8))
        self.assertEqual(de.expiry_date('26MAR27'), dt.date(2027, 3, 26))


class Gates(unittest.TestCase):
    def test_normal_chain_reports(self):
        r = de.one('8JAN27', de.parse(chain(NORMAL)), REQ)
        self.assertEqual(r['max_pain_usd'], 49000)
        self.assertEqual(r['expiry'], '2027-01-08')
        self.assertAlmostEqual(r['oi_btc'], 1420.0)
        self.assertAlmostEqual(r['notional_usd'], 1420.0 * 49000.0)
        self.assertEqual(r['strike_range'], [40000, 58000])

    def test_refuses_when_expiry_absent(self):
        with self.assertRaises(SystemExit) as c:
            with contextlib.redirect_stderr(io.StringIO()):
                de.one('9JAN27', de.parse(chain(NORMAL)), REQ)
        self.assertEqual(c.exception.code, 2)

    def test_refuses_when_max_pain_sits_on_the_edge(self):
        # 全部是看跌 ⇒ payout 对 K 单调递减 ⇒ 极小值必然落在最高那个行权价上。
        # 那不是一个真的极小，是链的边界。
        rows = [(40000, 0, 100), (45000, 0, 100), (49000, 0, 100),
                (53000, 0, 100), (58000, 0, 100)]
        err = io.StringIO()
        with self.assertRaises(SystemExit) as c:
            with contextlib.redirect_stderr(err):
                de.one('8JAN27', de.parse(chain(rows)), REQ)
        self.assertEqual(c.exception.code, 2)
        self.assertIn('端点', err.getvalue())

    def test_refuses_when_index_outside_strike_range(self):
        rows = chain(NORMAL)
        for x in rows:                      # 指数价挪到链外
            x['estimated_delivery_price'] = 70000.0
        err = io.StringIO()
        with self.assertRaises(SystemExit) as c:
            with contextlib.redirect_stderr(err):
                de.one('8JAN27', de.parse(rows), REQ)
        self.assertEqual(c.exception.code, 2)
        self.assertIn('之外', err.getvalue())

    def test_unparseable_names_are_reported_not_silently_dropped(self):
        rows = chain(NORMAL) + [{'instrument_name': 'BTC-8JAN27-49000-C-WEIRD',
                                 'open_interest': 999.0,
                                 'estimated_delivery_price': 49000.0}]
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            r = de.one('8JAN27', de.parse(rows), REQ)
        self.assertIn('解析不了', err.getvalue())
        self.assertAlmostEqual(r['oi_btc'], 1420.0)      # 那 999 没被算进去

    def test_oi_as_of_is_eight_hours_before_the_request(self):
        """持仓时刻必须比「算于」早 8 小时，而且两个都要在结果里。
        只印「算于」就是把一个 8 小时前的持仓说成当前的 —— 那正是 2027-01-02
        部署方复核时点出来的第一条。"""
        r = de.one('8JAN27', de.parse(chain(NORMAL)), REQ)
        self.assertEqual(r['as_of_utc'], '2027-01-01T20:48:00Z')
        self.assertEqual(r['oi_as_of_utc'], '2027-01-01T12:48:00Z')
        self.assertEqual(r['oi_delay_hours'], 8)
        self.assertIs(r['publishable'], False)     # 条款 32.3

    def test_refuses_when_release_fingerprint_absent(self):
        """闸门③：2026-11-10 那次发布引入的 volume_realtime / volume_delayed
        不在 ⇒ 「晚 8 小时」那个标注无从证实 ⇒ 宁可不印。fail-closed。"""
        class Fake:
            def __init__(self, body): self.body = body.encode()
            def read(self, *a): return self.body
            def __enter__(self): return self
            def __exit__(self, *a): return False
        payload = {'result': [{'instrument_name': 'BTC-8JAN27-49000-C',
                               'open_interest': 1.0,
                               'estimated_delivery_price': 49000.0}]}
        orig = de.urllib.request.urlopen
        de.urllib.request.urlopen = lambda *a, **k: Fake(json.dumps(payload))
        try:
            err = io.StringIO()
            with self.assertRaises(SystemExit) as c:
                with contextlib.redirect_stderr(err):
                    de.fetch()
            self.assertEqual(c.exception.code, 2)
            self.assertIn('volume_realtime', err.getvalue())
            # 反向：把那两个字段加回去就该放行
            payload['result'][0]['volume_realtime'] = 0.0
            payload['result'][0]['volume_delayed'] = 0.0
            rows, req = de.fetch()
            self.assertEqual(len(rows), 1)
            self.assertGreater(req, 0)
        finally:
            de.urllib.request.urlopen = orig

    def test_missing_oi_is_not_zero(self):
        """缺值与零要分开。`or 0.0` 会把真的 0 读成缺失，两者都当 0 加进去，
        而「这条合约没报持仓」从此看不见。"""
        rows = chain(NORMAL)
        rows.append({'instrument_name': 'BTC-8JAN27-60000-C',
                     'open_interest': None, 'estimated_delivery_price': 49000.0})
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            r = de.one('8JAN27', de.parse(rows), REQ)
        self.assertIn('没报未平仓', err.getvalue())
        self.assertAlmostEqual(r['oi_btc'], 1420.0)          # 缺的那条没混进和里
        self.assertEqual(r['strike_range'], [40000, 60000])  # 行权价照样挂在链上
        # 反向：真的 0 不该被报成缺值
        rows2 = chain(NORMAL)
        rows2.append({'instrument_name': 'BTC-8JAN27-60000-C',
                      'open_interest': 0.0, 'estimated_delivery_price': 49000.0})
        err2 = io.StringIO()
        with contextlib.redirect_stderr(err2):
            r2 = de.one('8JAN27', de.parse(rows2), REQ)
        self.assertNotIn('没报未平仓', err2.getvalue())
        self.assertAlmostEqual(r2['oi_btc'], 1420.0)

    def test_put_call_split_adds_up(self):
        r = de.one('8JAN27', de.parse(chain(NORMAL)), REQ)
        self.assertAlmostEqual(r['oi_call_btc'] + r['oi_put_btc'], r['oi_btc'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
