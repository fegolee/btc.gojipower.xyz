import copy, datetime as dt, json, os, tempfile, unittest
from pathlib import Path
from bundle_pack import FILES, monitor, pack, publish, stamp

NOW=dt.datetime(2026,12,21,18,0,0,tzinfo=dt.timezone.utc)

class AtomicFeed(unittest.TestCase):
 def test_publish_and_keep_prior(self):
  root=Path(__file__).resolve().parent/'feed'
  b=pack(root,root,'9dfcf3f7d30d3bc672d6bfa95015b7518c35868e',dt.datetime.now(dt.timezone.utc))
  with tempfile.TemporaryDirectory() as d:
   out=Path(d)/'bundle.json'
   self.assertTrue(publish(b,out)); prior=out.read_bytes()
   c=copy.deepcopy(b)
   # **这个时刻要从数据里推，不许写死。** 原来写的是 2026-12-20T18:42:38Z，
   # 那是当时 feed/ 里那份参考件的 generated_at 加一秒；参考件一刷新
   # （1.4→1.5→1.6→1.7，每次都往前走），它就变成了一个**更旧**的时刻，
   # 于是 publish() 在单调性那一步就 return False，**走不到 interrupted 那一行**
   # ——测试报的是「ValueError 没抛」，而它指着一个不存在的原因。
   # 实测它从 cc1d144（我刷 1.5.0 那次）起就红了，连着三次提交没人跑它。
   later=(stamp(b['generated_at'])+dt.timedelta(seconds=1)).strftime('%Y-%m-%dT%H:%M:%SZ')
   for key in (*FILES,None):
    if key is None: c['generated_at']=later
    else: c[key]['generated_at']=later
   with self.assertRaisesRegex(ValueError,'interrupted'): publish(c,out,interrupted=True)
   self.assertEqual(out.read_bytes(),prior)
   self.assertTrue(publish(c,out))
   self.assertFalse(publish(b,out))

class MonitorFeed(unittest.TestCase):
 """行业监测那一份：**单独装，不走 projection**。

 正反两向。只验「该拦的拦住了」会让一道恒为真的闸门看起来很好，而这里
 最该守的恰恰是**放行**那一侧：这一份存在的全部理由就是它不被参考件剥键。
 """
 def doc(self,**kw):
  d=dict(schema_version='1.7.0',generated_at='2026-12-21T16:41:16Z',
         as_of='2026-12-21T03:37:09Z',posts=[],posts_full=0,posts_summary=0,
         streams={'radar':{'label':'今日要点'}},freshness={'as_of_epoch':1797824229})
  d.update(kw);return d
 def put(self,d,path):
  path.write_text(json.dumps(d,ensure_ascii=False),encoding='utf-8');return path
 def test_round_trip_and_monotonic(self):
  with tempfile.TemporaryDirectory() as t:
   t=Path(t);src=self.put(self.doc(),t/'src.json');out=t/'monitor.json'
   old=os.umask(0o077)                      # sync_feed.sh 开头就是这个
   try:
    self.assertTrue(publish(monitor(src,NOW),out))
    # **0644**：手搓 mv 在 umask 077 下会装出 0600，而 web server 读不到。
    # 这一格就是那个坑的判据。
    self.assertEqual(oct(out.stat().st_mode & 0o777),'0o644')
    self.assertEqual(json.loads(out.read_text(encoding='utf-8'))['schema_version'],'1.7.0')
    prior=out.read_bytes()
    self.assertFalse(publish(monitor(src,NOW),out))          # 同一份 → 不动
    self.assertEqual(out.read_bytes(),prior)
    older=self.put(self.doc(generated_at='2026-12-20T16:41:16Z'),t/'old.json')
    self.assertFalse(publish(monitor(older,NOW),out))        # 更旧 → 不动
    self.assertEqual(out.read_bytes(),prior)
    newer=self.put(self.doc(generated_at='2026-12-21T17:41:16Z'),t/'new.json')
    self.assertTrue(publish(monitor(newer,NOW),out))         # 更新 → 装
   finally: os.umask(old)
 def test_keeps_keys_a_reference_would_strip(self):
  # **放行那一侧**：bundle 那条路会按参考件把未知键剥掉，这条路不许剥。
  with tempfile.TemporaryDirectory() as t:
   t=Path(t)
   src=self.put(self.doc(covers_note='x',text_format='markdown-lite',
                         posts=[{'posted_date':'2026-12-21','text_omitted':'deny_scan'}]),t/'s.json')
   d=monitor(src,NOW)
   for k in ('covers_note','text_format'): self.assertIn(k,d)
   self.assertEqual(d['posts'][0]['text_omitted'],'deny_scan')
 def test_rejects(self):
  bad={'少 posts':dict(posts=None),'posts 不是数组':dict(posts={}),
       '少 streams':dict(streams=None),'posts_full 不是整数':dict(posts_full='3'),
       '版本号格式不对':dict(schema_version='2.0.0'),'版本号不是字符串':dict(schema_version=17),
       'as_of 不是 UTC 时刻':dict(as_of='2026-12-21 03:37:09'),
       'generated_at 在未来':dict(generated_at='2027-01-01T00:00:00Z')}
  with tempfile.TemporaryDirectory() as t:
   t=Path(t)
   for name,kw in bad.items():
    with self.subTest(name):
     with self.assertRaises(ValueError): monitor(self.put(self.doc(**kw),t/'b.json'),NOW)
   (t/'dup.json').write_text('{"schema_version":"1.7.0","schema_version":"1.7.0"}',encoding='utf-8')
   with self.assertRaises(ValueError): monitor(t/'dup.json',NOW)   # load() 的重复键闸门
 def test_not_in_bundle_files(self):
  # 进了 FILES 就等于一次把 projection 和批次检查都套上去，而那两样正是
  # 单独放一个文件要避开的。这一格守的是那个决定本身。
  self.assertNotIn('monitor',FILES)
if __name__=='__main__':unittest.main()
