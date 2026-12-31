import copy, datetime as dt, json, os, tempfile, unittest
from pathlib import Path
from bundle_pack import FILES, MON_POST, monitor_public, pack, publish

NOW=dt.datetime(2026,12,21,20,0,0,tzinfo=dt.timezone.utc)   # 要晚于夹具里最晚那个 generated_at

class AtomicFeed(unittest.TestCase):
 def test_publish_and_keep_prior(self):
  root=Path(__file__).resolve().parent/'feed'
  b=pack(root,root,'9dfcf3f7d30d3bc672d6bfa95015b7518c35868e',dt.datetime.now(dt.timezone.utc))
  with tempfile.TemporaryDirectory() as d:
   out=Path(d)/'bundle.json'
   self.assertTrue(publish(b,out)); prior=out.read_bytes()
   c=copy.deepcopy(b)
   for key in (*FILES,None):
    if key is None: c['generated_at']='2026-12-20T18:42:38Z'
    else: c[key]['generated_at']='2026-12-20T18:42:38Z'
   with self.assertRaisesRegex(ValueError,'interrupted'): publish(c,out,interrupted=True)
   self.assertEqual(out.read_bytes(),prior)
   self.assertTrue(publish(c,out))
   self.assertFalse(publish(b,out))
# 行业监测简报的公开投影。**样本一律是合成的**（部署方 2026-12-22 的要求）：
# 未获准的正文不许进公开仓库，也不许进站点 —— 包括进一个测试夹具。
# 合成正文那一段的用处恰好是反过来的：它让「正文被丢掉了」成为一句**可验的断言**。
def _post(**over):
 p={'posted_date':'2026-12-21','stream':'radar','posted_at':'2026-12-21T02:10:00Z',
    'title':'合成标题：这一条用来验投影',
    'text':'合成正文，这一段绝不许出现在公开那一份里。\n\n- 合成项目符号',
    'marks':['bold','para'],'chars':123,'post_id':'1','detail':'full','text_omitted':None,
    'url':'https://www.binance.com/square/post/1'}
 p.update(over);return p
# 上游那些**内部字段**：一个都不该出现在公开那一份里
INTERNAL=('posts_full','posts_summary','posts_omitted_deny','posts_omitted_marks',
          'text_format','covers_note','posts_note','render_note','authority_note',
          'baseline','cadence')
def _mon(**over):
 d={'schema_version':'1.7.0','generated_at':'2026-12-21T18:00:00Z','as_of':'2026-12-21T03:36:00Z',
    'source':'合成样本','deny_scanned':True,
    'freshness':{'as_of':'2026-12-21T03:36:00Z','as_of_epoch':1798342560,'age_hours':14.4,
                 'is_stale':False,'tolerance_hours':30.0,'baseline_mode':'now','baseline':'now'},
    'streams':{'radar':{'label':'今日要点','covers':'前一个 UTC 日','posted_at_utc':'02:10',
                        'available':True,'reason':'内部字段，不该出去','n':2},
               'btc':{'label':'BTC 24h 综述','covers':'发帖前 24 小时','posted_at_utc':'03:37',
                      'available':True,'reason':None,'n':1}},
    'posts':[_post()],
    'posts_full':1,'posts_summary':0,'posts_omitted_deny':0,'posts_omitted_marks':0,
    'text_format':'markdown-lite',
    'covers_note':'【勿外传】一','posts_note':'【勿外传】二','render_note':'【勿外传】三',
    'authority_note':'【勿外传】四',
    'baseline':{'mode':'now','epoch':1798351200,'iso':'2026-12-21T18:00:00Z',
                'host_role':'authority','note':'【勿外传】五'},
    'cadence':{'produce_minutes':60,'mirror_minutes':15,'delivery_floor_hours':1.5,
               'note':'【勿外传】六'}}
 d.update(over);return d

class MonitorProjection(unittest.TestCase):
 def ok(self,**over):
  out,unknown=monitor_public(_mon(**over),NOW);return out,unknown

 def test_strips_body_and_internal_fields(self):
  out,unknown=self.ok()
  self.assertEqual(sorted(out['posts'][0]),sorted(MON_POST))      # 恰好这四个键
  blob=json.dumps(out,ensure_ascii=False)
  self.assertNotIn('合成正文',blob)                                # 正文
  # 哨兵刻意不用「内部备注」四个字：它们出现在我自己写的 public_note 里，
  # 于是这一格查到的会是我那句话、而不是一次泄露（第一版就这么红过一次）
  self.assertNotIn('【勿外传】',blob)                               # 四条 *_note 与两个块里的 note
  self.assertNotIn('内部字段，不该出去',blob)                       # streams[].reason
  for k in INTERNAL: self.assertNotIn(k,out)
  for k in ('text','text_omitted','detail','marks','chars','post_id','posted_at'):
   self.assertNotIn(k,out['posts'][0])
  # 丢掉清单外的字段是静默的 ⇒ 必须数得出来，而且名字要报给运维
  self.assertEqual(out['upstream_keys_dropped'],7)
  self.assertEqual(unknown,['chars','detail','marks','post_id','posted_at','text','text_omitted'])
  # 而该留的那些要**逐字**留着
  self.assertEqual(out['posts'][0]['title'],'合成标题：这一条用来验投影')
  self.assertEqual(out['posts'][0]['url'],'https://www.binance.com/square/post/1')
  self.assertEqual(out['streams']['radar'],
    {'label':'今日要点','covers':'前一个 UTC 日','posted_at_utc':'02:10','available':True,'n':2})
  self.assertEqual(out['freshness']['tolerance_hours'],30.0)
  self.assertEqual(out['posts_n'],1)

 def test_link_allowlist(self):
  # 不在名单里就**只丢链接、留标题**，并计数 —— 丢掉整条会因为一个链接的域名
  # 把一条获准公开的标题也藏起来，而那不是部署方要的那件事
  for u in ('http://www.binance.com/square/post/1',      # 不是 https
            'https://evil.example/square/post/1',        # 域名不在名单
            'https://www.binance.com.evil/post/1',       # 后缀骗术
            'https://user@www.binance.com/post/1',       # 带 userinfo
            'https://www.binance.com:8443/post/1',       # 带端口
            'https://www.binance.com',                   # 没有路径
            None, 123, ''):
   out,_=self.ok(posts=[_post(url=u)])
   self.assertEqual(out['posts_n'],1,u)
   self.assertNotIn('url',out['posts'][0],u)
   self.assertEqual(out['posts_without_link'],1,u)
  # 反向：名单里的两个都要过，而且逐字不变
  for u in ('https://www.binance.com/square/post/1','https://binance.com/zh-CN/square/post/2'):
   out,_=self.ok(posts=[_post(url=u)])
   self.assertEqual(out['posts'][0]['url'],u)
   self.assertEqual(out['posts_without_link'],0,u)

 def test_drops_bad_title_or_date(self):
  for t in (None,'','   ',123,'x'*301,'联系 a@b.com'):   # 最后一个命中保密扫描
   out,_=self.ok(posts=[_post(title=t)])
   self.assertEqual(out['posts'],[],repr(t))
   self.assertEqual(out['posts_dropped_no_title'],1,repr(t))
   self.assertEqual(out['posts_dropped_bad_date'],0,repr(t))
  for d in (None,'','2026-12','2026-12-21T02:10:00Z','昨天',20261221):
   out,_=self.ok(posts=[_post(posted_date=d)])
   self.assertEqual(out['posts'],[],repr(d))
   self.assertEqual(out['posts_dropped_bad_date'],1,repr(d))
  # 反向：好的那一条不许被这两道闸门顺手丢掉
  out,_=self.ok()
  self.assertEqual((out['posts_dropped_no_title'],out['posts_dropped_bad_date']),(0,0))

 def test_unknown_stream_is_dropped_from_post(self):
  out,_=self.ok(posts=[_post(stream='nope')])
  self.assertNotIn('stream',out['posts'][0])      # 指向一个不存在的流 ⇒ 不写
  self.assertEqual(out['posts_n'],1)              # 而帖子本身留着
  out,_=self.ok()
  self.assertEqual(out['posts'][0]['stream'],'radar')

 def test_rejections(self):
  bad=[('not an object',[]),
       ('not an object','x'),
       ('unsupported schema',_mon(schema_version='2.0.0')),
       ('unsupported schema',_mon(schema_version=17)),
       ('future generation',_mon(generated_at='2027-01-01T00:00:00Z')),
       ('invalid UTC timestamp',_mon(as_of='2026-12-21')),
       ('invalid UTC timestamp',_mon(generated_at=None)),
       ('missing posts',_mon(posts={})),
       ('too many posts',_mon(posts=[_post() for _ in range(2001)])),
       ('missing streams',_mon(streams=[])),
       ('missing freshness',_mon(freshness='新鲜')),
       ('bad stream name',_mon(streams={'RADAR':{'label':'大写'}})),
       ('bad stream name',_mon(streams={'':{'label':'空'}})),
       ('bad stream',_mon(streams={'radar':'不是对象'})),
       ('bad post',_mon(posts=['不是对象'])),
       ('unsupported field',_mon(freshness={'as_of':{'嵌':'套'}})),
       ('unapproved text',_mon(source='x'*501))]
  for msg,d in bad:
   with self.assertRaisesRegex(ValueError,msg):monitor_public(d,NOW)

 def test_survives_upstream_dropping_body_fields(self):
  # 上游哪天不再给正文（`text` / `marks` / `chars` 之类），这一支**必须照常装得上**，
  # 而且公开出去的 `posts` 要和现在逐字节相同 —— 变的只有「丢掉了几个清单外的字段」。
  # 这条保证是对上游那一侧许下的（他们要据此决定先改哪一边），所以它不许只停在
  # 一次测量上：**描述过的检查不等于建过的检查**。
  full,_=self.ok()
  stripped=_mon()
  for q in stripped['posts']:
   for k in ('text','marks','chars','detail','post_id','posted_at','text_omitted'): q.pop(k,None)
  thin,unknown=monitor_public(stripped,NOW)
  self.assertEqual(thin['posts'],full['posts'])          # 公开那一份逐字相同
  self.assertEqual(full['upstream_keys_dropped'],7)
  self.assertEqual((thin['upstream_keys_dropped'],unknown),(0,[]))
  # 再狠一步：顶层也只剩必需的那几个 —— 仍然装得上，少的只有那两个可选键
  bare=_mon()
  for q in bare['posts']:
   for k in list(q):
    if k not in MON_POST: q.pop(k)
  for k in list(bare):
   if k not in ('schema_version','generated_at','as_of','posts','streams','freshness'): bare.pop(k)
  out,_=monitor_public(bare,NOW)
  self.assertEqual(out['posts'],full['posts'])
  self.assertNotIn('source',out); self.assertNotIn('deny_scanned',out)
  self.assertEqual(out['posts_n'],1)

 def test_publish_mode_and_monotonic(self):
  out,_=self.ok()
  with tempfile.TemporaryDirectory() as d:
   dst=Path(d)/'monitor.json'
   old=os.umask(0o077)
   try: self.assertTrue(publish(out,dst))
   finally: os.umask(old)
   self.assertEqual(oct(dst.stat().st_mode & 0o777),'0o644')   # 服务器要读得到
   prior=dst.read_bytes()
   self.assertEqual(json.loads(prior.decode())['posts_n'],1)
   newer,_=self.ok(generated_at='2026-12-21T19:00:00Z')
   with self.assertRaisesRegex(ValueError,'interrupted'):publish(newer,dst,interrupted=True)
   self.assertEqual(dst.read_bytes(),prior)                    # 半路断掉不许留半份
   self.assertTrue(publish(newer,dst))
   self.assertFalse(publish(out,dst))                          # 旧的那份装不回去


# 参考件缺键时的逐条路径放行。**正反两向**：白名单里那两条要过得去，
# 而白名单**外**的新叶子、以及整块的 aggregate/cadence 必须照旧被剥掉 ——
# 只验前者的话，「加了一条白名单」和「把参考件整份放宽了」看起来一模一样。
class PassThrough(unittest.TestCase):
 REV='9dfcf3f7d30d3bc672d6bfa95015b7518c35868e'
 def _pack(self,mutate):
  """参考件用仓库里那份 1.4.0，源是它的副本加上 mutate 的改动 —— 这正是线上的形状。"""
  ref=Path(__file__).resolve().parent/'feed'
  with tempfile.TemporaryDirectory() as d:
   src=Path(d)
   for k in FILES:
    o=json.loads((ref/(k+'.json')).read_text(encoding='utf-8'))
    if k=='market': mutate(o)
    (src/(k+'.json')).write_text(json.dumps(o,ensure_ascii=False),encoding='utf-8')
   return pack(src,ref,self.REV,dt.datetime.now(dt.timezone.utc))['market']
 def test_whitelisted_leaves_survive(self):
  NOTE='数据已撤下：等数据商确认能不能公开转发。这里的空值是「不发布」，不是取数失败，也不是 0。'
  SCOPE='单一交易所（币安 BTCUSDT 永续），不是聚合'
  m=self._pack(lambda o:(o['orderflow'].__setitem__('depth_note',NOTE),
                         o['orderflow']['funding'].__setitem__('scope',SCOPE)))
  self.assertEqual(m['orderflow']['depth_note'],NOTE)
  self.assertEqual(m['orderflow']['funding']['scope'],SCOPE)   # 嵌一层也要认得出路径
 def test_whitelisted_null_survives_as_null(self):
  m=self._pack(lambda o:o['orderflow'].__setitem__('depth_note',None))
  self.assertIn('depth_note',m['orderflow'])                   # 键在
  self.assertIsNone(m['orderflow']['depth_note'])              # 而值是 null，不是被剥掉
 def test_whitelist_does_not_relax_the_scanners(self):
  for bad,why in (('请联系 ops@example.com 要授权','像邮箱'),
                  ('x'*501,'超过 500 字'),
                  ('-----BEGIN PRIVATE KEY-----','像凭据')):
   with self.subTest(why=why), self.assertRaises(ValueError):
    self._pack(lambda o,b=bad:o['orderflow'].__setitem__('depth_note',b))
 def test_whitelisted_field_must_be_scalar(self):
  for shape in ({'note':'x'},['x']):
   with self.subTest(shape=type(shape).__name__), self.assertRaisesRegex(ValueError,'scalar'):
    self._pack(lambda o,s=shape:o['orderflow'].__setitem__('depth_note',s))
 def test_other_new_keys_are_still_dropped(self):
  m=self._pack(lambda o:(o['orderflow'].__setitem__('zzz_note','白名单外的新叶子'),
                         o.__setitem__('aggregate',{'scope':'全市场'}),
                         o.__setitem__('cadence',{'produce_minutes':60})))
  self.assertNotIn('zzz_note',m['orderflow'])
  self.assertNotIn('aggregate',m)
  self.assertNotIn('cadence',m)
 def test_whitelist_keys_clear_the_deny_list(self):
  from bundle_pack import DENY, PASS
  self.assertTrue(PASS)
  for p in PASS: self.assertIsNone(DENY.search(p[-1]),p)

if __name__=='__main__':unittest.main()
