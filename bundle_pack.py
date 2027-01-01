import argparse, datetime as dt, fcntl, json, math, os, re, sys, tempfile
from pathlib import Path
FILES=('market','strategies','research')
REV=re.compile(r'[0-9a-f]{40}\Z')
DENY=re.compile(r'private|password|secret|api.?key|credential|token|wallet|email|account|headers',re.I)
SECRET=re.compile(r'-----BEGIN|(?:gh[pousr]_|sk-)[A-Za-z0-9_-]{16,}|[\w.%+-]+@[\w.-]+\.[a-z]{2,}|[\x00-\x08\x0b\x0c\x0e-\x1f]',re.I)
MAX=512*1024
def die(msg): raise ValueError(msg)
# —— 参考件缺键时仍然放行的**逐条路径白名单** ————————————————————————
# `projection()` 是「照参考件的形状放行」，所以生产方**新加的叶子键会被静默剥掉**：
# 不报错、不计数，而 `schema_version` 照样是新的 —— 它自己是个老键，任何按
# 「已知键」过滤的中间层都让它原样通过，于是**版本号更新、内容更旧**。
#
# 2026-12-31 对着公开镜像逐个叶子比了一遍，线上这一份被剥掉 30 个：
#   aggregate.*  24 个   cadence.*  4 个   ← 整块，部署方 2026-12-29 明确说不恢复
#   orderflow.depth_note              ← 「数据已撤下……空值是『不发布』，不是 0」
#   orderflow.funding.scope           ← 「单一交易所（币安 BTCUSDT 永续），不是聚合」
# 后两个是**已发布块里的孤儿叶子**，而两个都是我们自己的口径说明、不是数据：
# 缺了前者，页面只能印一句自己兜底的「这一轮没有这个数」；缺了后者，页面只能
# **手写**一个口径断言 —— 而本仓库的规矩是「会被原样印在页面上的断言，
# 能从数据里读就不要手写」。
#
# 为什么是逐条路径、不是整份放宽参考件：放宽会把 aggregate/cadence 一起放出去，
# 而那是另一个还没定的决定。放行的只有「参考件里有没有它」这一条，
# `DENY`、`SECRET`、500 字长度**一个都没松**。
#
# 白名单里的值**必须是字符串或 null**（部署方 2026-12-31 的意见，比「标量」更紧）：
# 这两条放行的东西都是口径说明，**不是数**。收到「标量」为止的话，上游哪天把
# `depth_note` 换成一个数字或布尔，它会原样出现在公开那一份里、再被页面当成一句说明
# 渲染出来，而那不报错。至于 dict / list：`known` 为空集时 dict 会静默投影成 `{}`，
# 那正是「失败态和正常态的输出不可区分」。两类都要响亮地拒，不是静默发一个空壳。
PASS={('market','orderflow','depth_note'),
      ('market','orderflow','funding','scope')}
# —— 这一条路径**换了类型**：参考件是 null，新批次是数组 ——————————————————
# 上面那张 PASS 管的是「参考件里没有这个键」。`regime_flags.missing` 是另一种断法：
# 键在参考件里、值是 `null` ⇒ `types` 是空集 ⇒ 下面那个标量逃生口只放标量过
# （实测参考件是 null 时一个**字符串**照样过），**容器一律 die('unexpected field type')**。
# 2026-12-31 19:12Z 那一批生成侧把它从 null 改成 `["stable_30d"]`，于是整轮同步 exit 1、
# 线上冻在上一批 —— 而页面那一半（f4e72db）修了也没用：它根本拿不到这个字段。
#
# 放行的是**这一条精确路径**，而且只认「分量名」这一种形状：
#   · null，或长度 ≤8 的数组；元素必须是字符串、匹配 NAME、不重复
#   · NAME 只许 [a-z][a-z0-9_]{0,31} ⇒ 没有空格、没有标点、最长 32 字符
#   · 仍然逐个过 DENY 与 SECRET —— 两道都**不是多余的**：`api_key` 匹配 NAME 也匹配
#     DENY，`ghp_` 接 16 位小写同时匹配 NAME 与 SECRET。
#   · 报错时**不印那个值**：NAME 还没过的时候它没被核过，而 SECRET 命中的那一个
#     恰恰是最不该印进 journal 的。只印类型、长度和个数。
# 其余路径一个都没放宽：别的 null 参考位上放一个数组，照旧 die('unexpected field type')。
NAME=re.compile(r'[a-z][a-z0-9_]{0,31}\Z')
NAMES_MAX=8
def comp_names(v):
 if type(v) is not list: die('分量名清单只认数组或 null，收到 '+type(v).__name__)
 if len(v)>NAMES_MAX: die('分量名清单超长：%d 项'%len(v))
 for x in v:
  if type(x) is not str: die('分量名不是字符串，收到 '+type(x).__name__)
  if not NAME.fullmatch(x): die('分量名不是合法标识符（只许 [a-z][a-z0-9_]{0,31}），长 %d'%len(x))
  if DENY.search(x) or SECRET.search(x): die('分量名撞上拒绝清单或密钥形状')
 if len(set(v))!=len(v): die('分量名清单里有重复')
 return list(v)
TYPED={('market','regime_flags','missing'):comp_names}
for _p in PASS|set(TYPED):           # 白名单是手写的，撞上拒绝清单就是我的 bug，导入时就拒
 if DENY.search(_p[-1]): die('白名单里的键名撞上拒绝清单：'+_p[-1])
def unique(pairs):
 d={}
 for k,v in pairs:
  if k in d: die('duplicate field')
  d[k]=v
 return d
def load(p):
 with p.open('rb') as f: raw=f.read(MAX+1)
 if len(raw)>MAX: die('oversize input')
 return json.loads(raw,object_pairs_hook=unique,parse_constant=lambda s:die('non-finite JSON'))
def stamp(s):
 if type(s) is not str or not re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?Z',s): die('invalid UTC timestamp')
 return dt.datetime.fromisoformat(s[:-1]+'+00:00')
def projection(v,samples,depth=0,path=()):
 if depth>14: die('too deep')
 types={type(x) for x in samples if x is not None}
 if v is None: return None
 if path in TYPED: return TYPED[path](v)
 if type(v) not in types and not (type(v) in (int,float) and types.intersection((int,float))) and (types or type(v) not in (str,int,float,bool)): die('unexpected field type')
 if type(v) is str:
  if len(v)>500 or SECRET.search(v): die('unapproved text')
  return v
 if type(v) in (int,float):
  if not math.isfinite(v) or abs(v)>1e18: die('invalid number')
  return v
 if type(v) is bool: return v
 if type(v) is dict:
  known={k for d in samples if type(d) is dict for k in d if not DENY.search(k)}
  extra={k for k in v if path+(k,) in PASS}
  for k in extra:
   if not (v[k] is None or type(v[k]) is str):
    die('whitelisted field must be a string or null: '+'.'.join(path+(k,)))
  return {k:projection(v[k],[d[k] for d in samples if type(d) is dict and k in d],depth+1,path+(k,)) for k in v if k in known or k in extra}
 if type(v) is list:
  if len(v)>1000: die('array longer than public limit')
  sample=[x for a in samples if type(a) is list for x in a]
  if v and not sample: die('unapproved nonempty array')
  return [projection(x,sample,depth+1,path+('[]',)) for x in v]
 die('unsupported field')
# —— 行业监测简报的**公开投影** ——————————————————————————————————
# 部署方 2026-12-22 的验收意见：公开版先**仅保留获准公开的标题、发帖日期和原文链接**；
# 不带正文、内部备注或未知字段；原文链接只允许 HTTPS 与明确获准的来源域名。
#
# 为什么是一张**写死的白名单**，而不是像 bundle 那样拿参考件做投影：
# 参考件那条路是「照着上一版的形状放行」，而上一版的形状**里面就有正文**
# —— 拿它来投影只会把正文原样放出去。这里要的恰好相反：**列出允许的，其余一律丢。**
#
# 为什么丢在**装入这一步**，而不是靠页面不渲染：
# 页面不渲染正文，不等于正文没发布 —— 文件就摆在 web 根目录下，谁都下得到。
# 所以未获准的正文**不许落进 feed/**，而这一步是唯一拦得住它的地方。
#
# 丢掉清单外的字段是**静默的**，所以它必须被数出来：计数进文件（`upstream_keys_dropped`）。
# 「静默跳过」和「没有可丢的」要分得开。
# **而名字只进返回值，不进日志**（部署方 2027-01-01 的意见）：这里被丢掉的键名是
# 上游原样写下来的，它不像 comp_names 那边过了 NAME —— 没有任何形状检查，只有
# load() 那个 512KB 总上限兜着。日志只记个数，要看名字去读返回值或上游那份文件。
MON_TOP=('schema_version','generated_at','as_of','source','deny_scanned')
MON_FRESH=('as_of','as_of_epoch','age_hours','is_stale','tolerance_hours','baseline_mode','baseline')
MON_POST=('posted_date','stream','title','url')
MON_STREAM=('label','covers','posted_at_utc','available','n')
MON_HOSTS=('binance.com','www.binance.com')
MON_DATE=re.compile(r'\d{4}-\d\d-\d\d\Z')
MON_URL=re.compile(r'https://([a-z0-9.-]+)/[^\s"<>]*\Z')
MON_NOTE=('这一份是**公开投影**：只保留标题、发帖日期与原文链接。'
          '正文、内部备注与清单外的字段都不在这里，逐字原文看 `url` 那一页。')
def _mon_scalar(v,limit=500):
 if v is None: return None
 if type(v) is bool: return v
 if type(v) is str:
  if len(v)>limit or SECRET.search(v): die('monitor: unapproved text')
  return v
 if type(v) in (int,float):
  if not math.isfinite(v) or abs(v)>1e18: die('monitor: invalid number')
  return v
 die('monitor: unsupported field')
def _mon_title(t):
 # 标题过长 / 命中保密扫描时**丢这一条并计数**，不要整次拒装：
 # 整次拒装会让这条线卡在上一份上，而卡住的原因只是上游某一条标题反常。
 if type(t) is not str: return None
 t=t.strip()
 if not t or len(t)>300 or SECRET.search(t): return None
 return t
def monitor_public(d,now):
 if type(d) is not dict: die('monitor: not an object')
 if type(d.get('schema_version')) is not str or not re.fullmatch(r'1\.\d+\.\d+',d['schema_version']): die('monitor: unsupported schema')
 if stamp(d.get('generated_at'))>now+dt.timedelta(minutes=2): die('monitor: future generation')
 stamp(d.get('as_of'))
 if type(d.get('posts')) is not list: die('monitor: missing posts')
 if len(d['posts'])>2000: die('monitor: too many posts')
 if type(d.get('streams')) is not dict: die('monitor: missing streams')
 if type(d.get('freshness')) is not dict: die('monitor: missing freshness')
 out={k:_mon_scalar(d[k]) for k in MON_TOP if k in d}
 out['freshness']={k:_mon_scalar(d['freshness'][k]) for k in MON_FRESH if k in d['freshness']}
 out['streams']={}
 for name,st in d['streams'].items():
  if type(name) is not str or not re.fullmatch(r'[a-z0-9_]{1,16}',name): die('monitor: bad stream name')
  if type(st) is not dict: die('monitor: bad stream')
  out['streams'][name]={k:_mon_scalar(st[k]) for k in MON_STREAM if k in st}
 posts=[];no_title=0;bad_date=0;no_link=0;unknown=set()
 for q in d['posts']:
  if type(q) is not dict: die('monitor: bad post')
  unknown|={k for k in q if k not in MON_POST}
  if not MON_DATE.fullmatch(str(q.get('posted_date') or '')): bad_date+=1; continue
  t=_mon_title(q.get('title'))
  if t is None: no_title+=1; continue
  o={'posted_date':q['posted_date'],'title':t}
  s=q.get('stream')
  if type(s) is str and s in out['streams']: o['stream']=s
  u=q.get('url'); m=MON_URL.fullmatch(u) if type(u) is str and len(u)<=500 else None
  if m and m.group(1) in MON_HOSTS: o['url']=u
  else: no_link+=1
  posts.append(o)
 out['posts']=posts
 out['posts_n']=len(posts)
 out['posts_dropped_no_title']=no_title
 out['posts_dropped_bad_date']=bad_date
 out['posts_without_link']=no_link
 out['upstream_keys_dropped']=len(unknown)
 out['public_note']=MON_NOTE
 return out,sorted(unknown)
# —— 组合判据的**公开隐去** ——————————————————————————————————————
# 生产方按数据授权撤下一个分量时，形状是「键留着、值为 null」，而 `count` 仍是按
# **完整**分量算出来的。于是公开分量里的真值个数与 `count` 一减，撤下的那一项就被
# 定死 —— 两侧各自都定得死，不是「可能反推」。**而具体哪一天、减出来是什么，
# 这里不写**：这份源码同样是公开的（部署方 2026-12-31 的意见）。
# 撤下的理由是数据授权，**而一个布尔同样是从那个数派生出来的** ——
# 所以隐去的边界要和撤下的边界一致。
#
# 为什么拦在**装入这一步**，而不是只靠页面不显示：页面不显示不等于没发布 ——
# `feed/bundle.json` 就摆在 web 根目录下，谁都下得到（同简报正文那一节的理由）。
#
# 隐去 `count` 与 `fired`（`fired == (count==of)`，分量全公开为 true 时它同样
# 把那一项定死）；`of` 留着 —— 它是规则的大小，`note` 里本来就写着。
#
# 它是**条件**的：分量撑得起这个计数时一个字节都不动。所以生产方哪天把计数改成按
# 公开分量算，这一段自己就不再生效，**不需要有人记得来拆掉它**。
# 返回被隐去的字段名 —— 「静默隐去」和「没有可隐去的」要分得开。
#
# `regime_count_ok` 判的不是「有没有 null」，而是**公开的那些分量撑不撑得起这个计数**
# （部署方 2026-12-31 的意见，比按 null 判更紧）：缺 components、空的 components、
# 分量不是严格布尔、`count`/`of` 不是整数、`of` 和分量个数对不上、`count` 和真值
# 个数对不上 —— 任何一种都不算「撑得起」。于是「全是 false、计数真的是 0」照旧发布，
# 而任何对不上的形状一律把 count 与 fired 隐去。页面里有一份同样的（`COMPLETE`）。
# `type(x) is int` 在 Python 里**排除** bool（`type(True) is bool`），正是要的。
#
# 两侧**各判各的**：泄露是逐侧发生的（一侧的 count 只定得死它自己那一侧的分量），
# 所以这里只隐去对不上的那一侧，不牵连另一侧。页面那一边是整块一起判，
# 理由不同 —— 一侧印计数另一侧不印，读者没法读。
# 一致性分**两层**，因为它们该隐去的东西不一样（部署方 2026-12-31 的意见）：
#   `regime_count_ok` —— 公开的分量撑不撑得起这个 `count`。撑不起 ⇒ `count` 与
#                        `fired` 都不可信，两个都隐去。
#   `regime_fired_ok` —— 在上一层成立的前提下，`fired` 是不是严格布尔、且恰好等于
#                        `count==of`。只有它对不上 ⇒ `count` 仍然是可信的，
#                        **只隐去 `fired`**，不牵连一个撑得起的计数。
# 「真正完整的 0/4」在两层上都过关：count 0、of 4 ⇒ `0==4` 为 False ⇒ fired 必须是
# False，正是它该有的值，所以照旧发布。
def regime_count_ok(side):
 if type(side) is not dict: return False
 c=side.get('components')
 if type(c) is not dict or not c: return False
 if not all(v is True or v is False for v in c.values()): return False
 if type(side.get('count')) is not int or type(side.get('of')) is not int: return False
 return side['of']==len(c) and side['count']==sum(1 for v in c.values() if v is True)
def regime_fired_ok(side):
 if not regime_count_ok(side): return False
 return type(side.get('fired')) is bool and side['fired']==(side['count']==side['of'])
def regime_redact(market):
 g=market.get('regime_flags')
 if type(g) is not dict: return []
 hit=[]
 for side in ('danger','bottoming'):
  s=g.get(side)
  if type(s) is not dict: continue
  if regime_fired_ok(s): continue
  for f in (('count','fired') if not regime_count_ok(s) else ('fired',)):
   if s.get(f) is not None:
    s[f]=None; hit.append(side+'.'+f)
 return hit
# —— `missing` 里允许出现哪些名字 ——————————————————————————————————
# **不是一张手写白名单**：取公开那一份**自己的** components 里值为 null 的那些键。
# 于是这个字段携带的信息量恰好是 **零** —— 页面本来就能自己算出同一张表
# （`hid = keys.filter(k => d.components[k] == null)`），所以放行它不等于多发一个数。
# 手写一份名字会和生成侧的 DANGER、页面的 COMP 各自漂（「同一个集合写在两处」）。
#
# 对不上时**隐去、不致命**，而这个轻重是分开定的：危险的那一半（自由文本、密钥形状、
# 非字符串）已经由 comp_names 在 projection 里**响亮地拒**掉了；到这一层剩下的只是
# 「生成侧和它自己的 components 不一致」，为一次不一致把整份 feed 冻住，是拿一个更大的
# 故障换一个小的 —— 页面少一句「缺数的分量是谁」，照样说「不可判」。
# 隐去是静默的，所以它必须被数出来、印到 stderr。
def regime_null_components(market):
 g=market.get('regime_flags')
 if type(g) is not dict: return set()
 out=set()
 for side in ('danger','bottoming'):
  s=g.get(side)
  if type(s) is dict and type(s.get('components')) is dict:
   out|={k for k,v in s['components'].items() if v is None}
 return out
def regime_missing_redact(market):
 g=market.get('regime_flags')
 if type(g) is not dict: return []
 m=g.get('missing')
 if m is None: return []
 if type(m) is not list or any(type(x) is not str for x in m):
  g['missing']=None; return ['<形状不对>']
 bad=sorted(set(m)-regime_null_components(market))
 if bad: g['missing']=None
 return bad
def pack(src,reference,rev,now):
 if not REV.fullmatch(rev): die('invalid commit')
 data={k:projection(load(src/(k+'.json')),[load(reference/(k+'.json'))],path=(k,)) for k in FILES}
 for k,v in data.items():
  if type(v) is not dict or not re.fullmatch(r'1\.\d+\.\d+',v.get('schema_version','')): die('unsupported schema')
  if stamp(v.get('generated_at'))>now+dt.timedelta(minutes=2): die('future generation')
  b=v.get('baseline')
  if type(b) is not dict or b.get('mode') not in ('now','snapshot') or type(b.get('epoch')) is not int or stamp(b.get('iso')).timestamp()!=b['epoch'] or b['epoch']>stamp(v['generated_at']).timestamp(): die('invalid baseline')
 if len({v['generated_at'] for v in data.values()})!=1 or len({v['schema_version'] for v in data.values()})!=1 or len({(v['baseline']['mode'],v['baseline']['epoch'],v['baseline'].get('host_role')) for v in data.values()})!=1: die('mixed batch')
 p=data['strategies'].get('primary',{})
 if type(p.get('n')) is not int or type(p.get('not_loss_n')) is not int or not 0<=p['not_loss_n']<=p['n'] or type(p.get('trades')) is not list or len(p['trades'])!=p['n']: die('invalid trade counts')
 if not all(t.get('side') in ('long','short') and type(t.get('ts_epoch')) is int and
            type(t.get('entry')) in (int,float) and t['entry']>0 and
            type(t.get('net_r')) in (int,float)
            for t in p['trades']): die('invalid trade records')
 if not all(type(data[k].get(f)) is t for k,f,t in [('market','orderflow',dict),('market','macro',dict),('research','data_layers',list)]): die('missing public section')
 # 这一条印的是**我们自己的**字面量（danger.count…），不是上游来的值，所以照旧印名字。
 redacted=regime_redact(data['market'])
 if redacted: print('组合判据：有分量不公开，已隐去 '+'、'.join(redacted),file=sys.stderr)
 dropped=regime_missing_redact(data['market'])
 # 只记个数，不印名字：名字是上游来的。这里它已经过了 comp_names 的 NAME+DENY+SECRET，
 # 所以今天是有界的 —— 而那个「有界」依赖上面那一层一直在，**一个计数什么都不依赖**。
 if dropped: print('组合判据：缺数分量名对不上公开的 components，已隐去 missing（%d 项）'%len(dropped),file=sys.stderr)
 return dict(commit=rev,generated_at=data['market']['generated_at'],**data)
def publish(bundle,dst,interrupted=False):
 with (dst.parent/'.publish.lock').open('a') as lock:
  fcntl.flock(lock,fcntl.LOCK_EX)
  return _publish(bundle,dst,interrupted)
def _publish(bundle,dst,interrupted=False):
 if dst.exists():
  old=load(dst)
  if stamp(old['generated_at'])>=stamp(bundle['generated_at']): return False
 payload=(json.dumps(bundle,ensure_ascii=False,allow_nan=False,separators=(',',':'))+'\n').encode()
 if len(payload)>MAX: die('oversize bundle')
 fd,f=tempfile.mkstemp(dir=dst.parent,prefix='.bundle-')
 try:
  with os.fdopen(fd,'wb') as out:
   out.write(payload);out.flush();os.fsync(out.fileno())
   os.fchmod(out.fileno(),0o644)
  if interrupted: die('test: interrupted before publish')
  os.replace(f,dst)
  fd=os.open(dst.parent,os.O_RDONLY)
  try: os.fsync(fd)
  finally: os.close(fd)
 finally:
  if os.path.exists(f): os.unlink(f)
 return True
def main():
 # 两种模式。监测那一支**刻意不复用 pack()**：pack 走的是「照参考件放行」，
 # 而监测要的是「照白名单放行」—— 两者的默认方向相反，混在一条路里迟早会放错。
 a=argparse.ArgumentParser()
 a.add_argument('--monitor',action='store_true',help='装行业监测简报的公开投影：SOURCE DESTINATION')
 a.add_argument('rest',nargs='*')
 args=a.parse_args()
 now=dt.datetime.now(dt.timezone.utc)
 if args.monitor:
  if len(args.rest)!=2: a.error('--monitor 要两个参数：SOURCE DESTINATION')
  out,unknown=monitor_public(load(Path(args.rest[0])),now)
  if unknown: print('monitor: 丢掉清单外的字段 %d 个'%len(unknown),file=sys.stderr)
  print('published' if publish(out,Path(args.rest[1])) else 'unchanged')
  return
 if len(args.rest)!=4: a.error('要四个参数：SOURCE REFERENCE COMMIT DESTINATION')
 src,ref,rev,dst=args.rest
 print('published' if publish(pack(Path(src),Path(ref),rev,now),Path(dst)) else 'unchanged')
if __name__=='__main__': main()
