"""deribit_expiry 的判据。正反两向 —— 只验「算得出来」会让两道闸门看起来很好。"""
import contextlib, datetime as dt, io, json, unittest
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
        r = de.one('8JAN27', de.parse(chain(NORMAL)))
        self.assertEqual(r['max_pain_usd'], 49000)
        self.assertEqual(r['expiry'], '2027-01-08')
        self.assertAlmostEqual(r['oi_btc'], 1420.0)
        self.assertAlmostEqual(r['notional_usd'], 1420.0 * 49000.0)
        self.assertEqual(r['strike_range'], [40000, 58000])

    def test_refuses_when_expiry_absent(self):
        with self.assertRaises(SystemExit) as c:
            with contextlib.redirect_stderr(io.StringIO()):
                de.one('9JAN27', de.parse(chain(NORMAL)))
        self.assertEqual(c.exception.code, 2)

    def test_refuses_when_max_pain_sits_on_the_edge(self):
        # 全部是看跌 ⇒ payout 对 K 单调递减 ⇒ 极小值必然落在最高那个行权价上。
        # 那不是一个真的极小，是链的边界。
        rows = [(40000, 0, 100), (45000, 0, 100), (49000, 0, 100),
                (53000, 0, 100), (58000, 0, 100)]
        err = io.StringIO()
        with self.assertRaises(SystemExit) as c:
            with contextlib.redirect_stderr(err):
                de.one('8JAN27', de.parse(chain(rows)))
        self.assertEqual(c.exception.code, 2)
        self.assertIn('端点', err.getvalue())

    def test_refuses_when_index_outside_strike_range(self):
        rows = chain(NORMAL)
        for x in rows:                      # 指数价挪到链外
            x['estimated_delivery_price'] = 70000.0
        err = io.StringIO()
        with self.assertRaises(SystemExit) as c:
            with contextlib.redirect_stderr(err):
                de.one('8JAN27', de.parse(rows))
        self.assertEqual(c.exception.code, 2)
        self.assertIn('之外', err.getvalue())

    def test_unparseable_names_are_reported_not_silently_dropped(self):
        rows = chain(NORMAL) + [{'instrument_name': 'BTC-8JAN27-49000-C-WEIRD',
                                 'open_interest': 999.0,
                                 'estimated_delivery_price': 49000.0}]
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            r = de.one('8JAN27', de.parse(rows))
        self.assertIn('解析不了', err.getvalue())
        self.assertAlmostEqual(r['oi_btc'], 1420.0)      # 那 999 没被算进去

    def test_put_call_split_adds_up(self):
        r = de.one('8JAN27', de.parse(chain(NORMAL)))
        self.assertAlmostEqual(r['oi_call_btc'] + r['oi_put_btc'], r['oi_btc'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
