import contextlib, copy, datetime as dt, io, json, os, sys, tempfile, unittest
from pathlib import Path
from bundle_pack import (FILES, MON_POST, monitor_public, pack, publish, regime_count_ok,
                         regime_fired_ok, regime_missing_redact, regime_null_components, regime_redact)

NOW=dt.datetime(2026,12,21,20,0,0,tzinfo=dt.timezone.utc)   # 要晚于夹具里最晚那个 generated_at

# 组合判据：有分量按授权撤下时，公开那一份不许带着按完整分量算的计数 ——
# 两个数一减就把撤下的那一项定死了。**正反两向都验**：没有撤下的分量时
# 一个字节都不许动，否则这个判据就成了「永远在隐去」，而那和它不存在一样说明不了问题。
def _feed():
 return Path(__file__).resolve().parent/'feed'
def _copy_feed(dst,mutate=None):
 for k in (*FILES,):
  d=json.loads((_feed()/(k+'.json')).read_text(encoding='utf-8'))
  if mutate and k=='market': mutate(d)
  (dst/(k+'.json')).write_text(json.dumps(d,ensure_ascii=False),encoding='utf-8')

class RegimeRedaction(unittest.TestCase):
 # 判据不是「有没有 null」，是**公开的那些分量撑不撑得起这个计数**
 # （部署方 2026-12-31 的意见）。正反两向：撑不起的一律隐去，
 # 而「全是 false、计数真的是 0」这种**真正完整的零**必须照旧发布 ——
 # 只验前者的话，一个「永远在隐去」的判据看起来和它一样好。
 def _side(self,vals,count=None,of=None,fired=False):
  c=dict(zip('abcd',vals))
  t=sum(1 for v in c.values() if v is True)
  return {'count':t if count is None else count,
          'of':len(c) if of is None else of,'fired':fired,'components':c}
 def _g(self,d,b):
  return {'regime_flags':{'verdict':'可判','danger':d,'bottoming':b}}
 def test_redacts_when_a_component_is_withheld(self):
  m=self._g(self._side([True,False,True,None],count=3),
            self._side([False,False,False,None],count=0))
  self.assertEqual(regime_redact(m),
                   ['danger.count','danger.fired','bottoming.count','bottoming.fired'])
  for side in ('danger','bottoming'):
   self.assertIsNone(m['regime_flags'][side]['count'])
   self.assertIsNone(m['regime_flags'][side]['fired'])
   self.assertEqual(m['regime_flags'][side]['of'],4)          # of 是规则的大小，留着
 def test_untouched_when_the_components_carry_the_count(self):
  m=self._g(self._side([True,False,True,True]),self._side([False,False,False,False]))
  before=json.dumps(m,sort_keys=True,ensure_ascii=False)
  self.assertEqual(regime_redact(m),[])                        # 「没有可隐去的」要说得出来
  self.assertEqual(json.dumps(m,sort_keys=True,ensure_ascii=False),before)
 def test_a_genuine_complete_zero_is_published(self):
  m=self._g(self._side([False]*4),self._side([False]*4))
  self.assertEqual(regime_redact(m),[])
  self.assertEqual(m['regime_flags']['danger']['count'],0)     # 真的零，不是「不知道」
 def test_inconsistent_shapes_are_all_treated_as_unverifiable(self):
  cases={
   'count 和真值个数对不上': self._side([True,False,True,True],count=2),
   'of 和分量个数对不上':   self._side([True,False,True,True],of=5),
   'count 不是整数':        self._side([True,False,True,True],count='3'),
   'count 是布尔':          self._side([True,False,True,True],count=True),
   '分量不是严格布尔':      self._side([1,0,1,1],count=3),
   '分量是字符串':          self._side(['true','false','true','true'],count=3),
  }
  for why,side in cases.items():
   with self.subTest(why=why):
    m=self._g(side,self._side([False]*4))
    self.assertEqual(regime_redact(m),['danger.count','danger.fired'],why)
    self.assertEqual(m['regime_flags']['bottoming']['count'],0,'另一侧不该被牵连')
  for why,bad in (('缺 components',{'count':3,'of':4,'fired':False}),
                  ('components 是空的',{'count':0,'of':0,'fired':False,'components':{}}),
                  ('components 是数组',{'count':0,'of':4,'fired':False,'components':[]})):
   with self.subTest(why=why):
    m=self._g(bad,self._side([False]*4))
    self.assertEqual(regime_redact(m),['danger.count','danger.fired'],why)
 def test_only_fired_is_dropped_when_only_fired_contradicts(self):
  # count 撑得起 ⇒ 它仍然可信，不该被一个坏掉的 fired 牵连（部署方 2026-12-31 的意见）。
  for why,fired in (('fired 和 count===of 对不上',True),   # 3/4 却说发火了
                    ('fired 不是布尔','false'),
                    ('fired 是数',1),
                    ('fired 缺失',None)):
   with self.subTest(why=why):
    d=self._side([True,False,True,True]); d['fired']=fired
    if fired is None: d.pop('fired')
    m=self._g(d,self._side([False]*4))
    self.assertEqual(regime_redact(m),['danger.fired'] if fired is not None else [],why)
    self.assertEqual(m['regime_flags']['danger']['count'],3,'撑得起的计数不该被牵连')
 def test_a_genuine_complete_fire_is_published(self):
  d=self._side([True]*4); d['fired']=True
  b=self._side([False]*4)
  m=self._g(d,b)
  self.assertEqual(regime_redact(m),[])
  self.assertEqual(m['regime_flags']['danger']['count'],4)
  self.assertIs(m['regime_flags']['danger']['fired'],True)
 def test_the_two_layers_say_different_things(self):
  good=self._side([True,False,True,True])          # count 撑得起、fired 自洽
  self.assertTrue(regime_count_ok(good)); self.assertTrue(regime_fired_ok(good))
  bad_fired=self._side([True,False,True,True]); bad_fired['fired']=True
  self.assertTrue(regime_count_ok(bad_fired))      # 这一层仍然成立
  self.assertFalse(regime_fired_ok(bad_fired))     # 而那一层不成立
  bad_count=self._side([True,False,True,True],count=2)
  self.assertFalse(regime_count_ok(bad_count)); self.assertFalse(regime_fired_ok(bad_count))
 def test_a_missing_side_does_not_touch_the_other(self):
  m={'regime_flags':{'verdict':'可判','danger':self._side([False]*4)}}
  self.assertEqual(regime_redact(m),[])
  self.assertEqual(m['regime_flags']['danger']['count'],0)
 def test_shape_surprises_do_not_raise(self):
  for m in ({}, {'regime_flags':None}, {'regime_flags':{'danger':None}},
            {'regime_flags':{'danger':{'components':None}}},
            {'regime_flags':{'danger':{'components':{'a':None}}}}):
   self.assertIsInstance(regime_redact(m),list)
 def test_end_to_end_through_pack(self):
  with tempfile.TemporaryDirectory() as d:
   src=Path(d); _copy_feed(src)
   ref=_feed(); now=dt.datetime.now(dt.timezone.utc)
   keep=pack(src,ref,'9dfcf3f7d30d3bc672d6bfa95015b7518c35868e',now)
   self.assertEqual(keep['market']['regime_flags']['danger']['count'],3)   # 对照：没撤下就不动
  def hide(mk): mk['regime_flags']['danger']['components']['stable_30d']=None
  with tempfile.TemporaryDirectory() as d:
   src=Path(d); _copy_feed(src,hide)
   b=pack(src,_feed(),'9dfcf3f7d30d3bc672d6bfa95015b7518c35868e',dt.datetime.now(dt.timezone.utc))
   dg=b['market']['regime_flags']['danger']
   self.assertIsNone(dg['count']); self.assertIsNone(dg['fired'])
   self.assertIsNone(dg['components']['stable_30d'])
   self.assertEqual(b['market']['regime_flags']['bottoming']['count'],0)   # 那一侧分量全公开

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
class MonitorLog(unittest.TestCase):
 # 监测那一支丢掉的键名是**上游原样写下来的**，不像 comp_names 那边过了 NAME ——
 # 没有任何形状检查，只有 load() 那个 512KB 总上限。所以日志只记个数。
 # 名字仍然在返回值里（MonitorProjection 那一格逐个核着它），只是不进 journal。
 def test_main_logs_a_count_not_the_upstream_key_names(self):
  from bundle_pack import main
  with tempfile.TemporaryDirectory() as d:
   src=Path(d)/'in.json'; dst=Path(d)/'monitor.json'
   src.write_text(json.dumps(_mon(),ensure_ascii=False),encoding='utf-8')
   err=io.StringIO(); argv=sys.argv
   sys.argv=['bundle_pack.py','--monitor',str(src),str(dst)]
   try:
    with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()): main()
   finally: sys.argv=argv                                  # 原样存、原样还
   out=err.getvalue()
   for k in ('text','text_omitted','detail','marks','chars','post_id','posted_at'):
    self.assertNotIn(k,out,'上游来的键名不许进日志')
   self.assertRegex(out,r'丢掉清单外的字段 7 个')
   self.assertEqual(json.loads(dst.read_text(encoding='utf-8'))['upstream_keys_dropped'],7)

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
 def test_whitelisted_field_must_be_a_string_or_null(self):
  # 放行的是口径说明，不是数。收到「标量」为止的话，上游哪天把它换成一个数字或布尔，
  # 它会原样进公开那一份、再被页面当成一句说明渲染出来，而那不报错。
  for bad in ({'note':'x'},['x'],0,1,3.14,True,False):
   with self.subTest(bad=repr(bad)), self.assertRaisesRegex(ValueError,'string or null'):
    self._pack(lambda o,b=bad:o['orderflow'].__setitem__('depth_note',b))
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

# 组合判据的「缺数分量名」：参考件里这个键是 **null**，而生成侧 2026-12-31 19:12Z
# 起写成数组 —— 于是 projection 的标量逃生口放不过去，整轮同步 exit 1、线上冻在上一批。
# 放行分两层，**两层的轻重是分开定的**：
#   · 形状（comp_names，在 projection 里）：不是数组、不是字符串、不像标识符、重复、
#     超长、撞 DENY/SECRET —— **一律响亮地拒**，整份不发。
#   · 成员资格（regime_missing_redact，在 pack 里）：名字没出现在公开的 components
#     里、或它在那里不是 null —— **隐去 missing、照常发**，顺带印到 stderr。
#     危险的那一半已经被上一层拦住了，这一层剩下的只是生成侧跟自己不一致。
# 正反两向：真批次那个形状必须原样活下来，否则这就是一道「永远在隐去」的闸门。
class MissingNames(unittest.TestCase):
 REV='9dfcf3f7d30d3bc672d6bfa95015b7518c35868e'
 # 真批次 2026-12-31T19:12:01Z 的 regime_flags 原样（公开镜像 market.json，
 # sha256 950d6f4497a84a6c…）。只嵌这一棵子树，其余字段仍用参考件 —— 为一格测试
 # 把 70KB 的三份批次钉进仓库，下一批就成了一份会过期的「真数据」。
 REAL={'as_of':'2026-12-31','source':'宏观组合判据（计数规则；**切点按用户要求不导出**）',
       'verdict':'不可判','missing':['stable_30d'],
       'danger':{'count':None,'of':4,'fired':None,
                 'components':{'dxy_20d':True,'curve':False,'rate3m_60d':True,'stable_30d':None}},
       'bottoming':{'count':None,'of':4,'fired':None,
                    'components':{'dxy_20d':False,'curve':True,'rate3m_60d':False,'stable_30d':None}}}
 def _pack(self,mutate):
  ref=_feed()
  with tempfile.TemporaryDirectory() as d:
   src=Path(d)
   for k in FILES:
    o=json.loads((ref/(k+'.json')).read_text(encoding='utf-8'))
    if k=='market': mutate(o)
    (src/(k+'.json')).write_text(json.dumps(o,ensure_ascii=False),encoding='utf-8')
   return pack(src,ref,self.REV,dt.datetime.now(dt.timezone.utc))['market']
 def _with_missing(self,names,null_one='stable_30d'):
  """把参考件那一份改成「有一个分量撤下了」的形状，再放上 missing。"""
  def mutate(o):
   g=o['regime_flags']; g['verdict']='不可判'; g['missing']=names
   for side in ('danger','bottoming'):
    g[side]['components'][null_one]=None; g[side]['count']=None; g[side]['fired']=None
  return mutate

 def test_old_null_still_passes(self):
  m=self._pack(lambda o:o['regime_flags'].__setitem__('missing',None))
  self.assertIn('missing',m['regime_flags'])          # 键在
  self.assertIsNone(m['regime_flags']['missing'])      # 值是 null，不是被剥掉

 def test_real_batch_shape_survives_verbatim(self):
  m=self._pack(lambda o:o.__setitem__('regime_flags',copy.deepcopy(self.REAL)))
  g=m['regime_flags']
  self.assertEqual(g['missing'],['stable_30d'])
  self.assertEqual(g['verdict'],'不可判')
  for side in ('danger','bottoming'):                  # 两侧的计数仍然隐藏
   self.assertIsNone(g[side]['count']); self.assertIsNone(g[side]['fired'])
   self.assertEqual(g[side]['of'],4)
  self.assertNotIn('aggregate',m); self.assertNotIn('cadence',m)   # 禁发的两块照旧不在

 def test_empty_array_passes(self):
  self.assertEqual(self._pack(self._with_missing([]))['regime_flags']['missing'],[])

 def test_wrong_container_types_are_refused(self):
  for bad in ('stable_30d',{'a':1},0,1,3.14,True,False):
   with self.subTest(bad=repr(bad)), self.assertRaises(ValueError):
    self._pack(self._with_missing(bad))

 def test_wrong_element_types_are_refused(self):
  for bad in ([1],[True],[None],[['stable_30d']],[{'a':1}],['stable_30d',2]):
   with self.subTest(bad=repr(bad)), self.assertRaisesRegex(ValueError,'不是字符串'):
    self._pack(self._with_missing(bad))

 def test_free_text_is_refused(self):
  # 名字只许 [a-z][a-z0-9_]{0,31} ⇒ 没有空格、没有标点、没有大写、最长 32 字符。
  for bad,why in ((['Stable_30d'],'大写'),(['stable 30d'],'带空格'),(['a.b'],'带点'),
                  ([''],'空串'),(['a'*33],'33 字符'),(['a@b.co'],'像邮箱'),
                  (['\u7f3a\u6570'],'中文'),(['a\x00b'],'控制字符')):
   with self.subTest(why=why), self.assertRaisesRegex(ValueError,'合法标识符'):
    self._pack(self._with_missing(bad))

 def test_deny_and_secret_still_apply_and_are_load_bearing(self):
  from bundle_pack import NAME
  for bad in ('api_key','account','token','ghp_abcdefghijklmnop'):
   with self.subTest(bad=bad):
    self.assertIsNotNone(NAME.fullmatch(bad),'光靠 NAME 放得过去，所以这两道扫描不是多余的')
    with self.assertRaisesRegex(ValueError,'拒绝清单或密钥形状'):
     self._pack(self._with_missing([bad]))

 def test_duplicates_and_overlong_lists_are_refused(self):
  with self.assertRaisesRegex(ValueError,'重复'):
   self._pack(self._with_missing(['stable_30d','stable_30d']))
  with self.assertRaisesRegex(ValueError,'超长'):
   self._pack(self._with_missing(['a%d'%i for i in range(9)]))

 def test_unknown_name_is_redacted_not_published(self):
  # 形状合法而名字对不上 ⇒ 隐去，不致命：页面照样说「不可判」，只是不点名。
  for names,why in ((['unknown_one'],'不在 components 里'),
                    (['dxy_20d'],'在 components 里，但它不是 null'),
                    (['curve','stable_30d'],'一真一假')):
   with self.subTest(why=why):
    g=self._pack(self._with_missing(names))['regime_flags']
    self.assertIn('missing',g); self.assertIsNone(g['missing'])

 def test_allowed_set_is_read_from_the_published_components(self):
  # 白名单不是手写的：它就是公开那一份里值为 null 的分量 ⇒ missing 的信息量是零。
  m=self._pack(self._with_missing(['stable_30d']))
  self.assertEqual(regime_null_components(m),{'stable_30d'})
  self.assertEqual(m['regime_flags']['missing'],['stable_30d'])
  four=['dxy_20d','curve','rate3m_60d','stable_30d']
  def mutate(o):
   g=o['regime_flags']; g['verdict']='不可判'; g['missing']=list(four)
   for side in ('danger','bottoming'):
    g[side]['count']=None; g[side]['fired']=None
    for k in four: g[side]['components'][k]=None
  self.assertEqual(self._pack(mutate)['regime_flags']['missing'],four)

 def test_redact_helper_handles_junk_without_raising(self):
  for junk in ('stable_30d',[1],{'a':1},[None]):
   with self.subTest(junk=repr(junk)):
    m={'regime_flags':{'missing':junk,'danger':{},'bottoming':{}}}
    self.assertEqual(regime_missing_redact(m),['<形状不对>'])
    self.assertIsNone(m['regime_flags']['missing'])
  self.assertEqual(regime_missing_redact({}),[])
  self.assertEqual(regime_missing_redact({'regime_flags':None}),[])

 def test_the_two_layers_do_not_interfere(self):
  # 计数那一层只动 count/fired，这一层只读 components ⇒ 先后无关。
  m=self._pack(self._with_missing(['stable_30d']))
  m['regime_flags']['danger'].update(count=3,fired=False)      # 造一个能被反推的旧形状
  self.assertEqual(regime_redact(m),['danger.count','danger.fired'])
  self.assertEqual(regime_missing_redact(m),[])
  self.assertEqual(m['regime_flags']['missing'],['stable_30d'])

 def test_only_this_exact_path_is_relaxed(self):
  from bundle_pack import projection
  for path in (('market','regime_flags','missings'),('market','regime_flags',),
               ('regime_flags','missing'),('market','orderflow','depth_note')):
   with self.subTest(path=path), self.assertRaisesRegex(ValueError,'unexpected field type'):
    projection(['stable_30d'],[None],path=path)
  self.assertEqual(projection(['stable_30d'],[None],path=('market','regime_flags','missing')),
                   ['stable_30d'])

 def test_typed_keys_clear_the_deny_list(self):
  from bundle_pack import DENY, TYPED
  self.assertTrue(TYPED)
  for p in TYPED: self.assertIsNone(DENY.search(p[-1]),p)

 def test_log_records_a_count_not_the_name(self):
  # 部署方 2027-01-01：未知标识符只记个数，不把输入值印进 journal。
  err=io.StringIO()
  with contextlib.redirect_stderr(err):
   g=self._pack(self._with_missing(['unknown_one']))['regime_flags']
  self.assertIsNone(g['missing'])                       # 照旧隐去
  self.assertNotIn('unknown_one',err.getvalue())        # 而名字一个字都不印
  self.assertRegex(err.getvalue(),r'已隐去 missing（1 项）')

 def test_our_own_labels_are_still_named(self):
  # 计数那一层印的是我们自己的字面量，不是上游来的值 —— 不该跟着变成一个数。
  err=io.StringIO()
  with contextlib.redirect_stderr(err):
   self._pack(lambda o:o['regime_flags']['danger'].__setitem__('count',99))
  self.assertIn('danger.count',err.getvalue())

if __name__=='__main__':unittest.main()
