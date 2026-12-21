import argparse, datetime as dt, fcntl, json, math, os, re, tempfile
from pathlib import Path
FILES=('market','strategies','research')
REV=re.compile(r'[0-9a-f]{40}\Z')
DENY=re.compile(r'private|password|secret|api.?key|credential|token|wallet|email|account|headers',re.I)
SECRET=re.compile(r'-----BEGIN|(?:gh[pousr]_|sk-)[A-Za-z0-9_-]{16,}|[\w.%+-]+@[\w.-]+\.[a-z]{2,}|[\x00-\x08\x0b\x0c\x0e-\x1f]',re.I)
MAX=512*1024
def die(msg): raise ValueError(msg)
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
def projection(v,samples,depth=0):
 if depth>14: die('too deep')
 types={type(x) for x in samples if x is not None}
 if v is None: return None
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
  return {k:projection(v[k],[d[k] for d in samples if type(d) is dict and k in d],depth+1) for k in v if k in known}
 if type(v) is list:
  if len(v)>1000: die('array longer than public limit')
  sample=[x for a in samples if type(a) is list for x in a]
  if v and not sample: die('unapproved nonempty array')
  return [projection(x,sample,depth+1) for x in v]
 die('unsupported field')
def pack(src,reference,rev,now):
 if not REV.fullmatch(rev): die('invalid commit')
 data={k:projection(load(src/(k+'.json')),[load(reference/(k+'.json'))]) for k in FILES}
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
 return dict(commit=rev,generated_at=data['market']['generated_at'],**data)
MON_KEYS=(('posts',list),('streams',dict),('freshness',dict),('posts_full',int),('posts_summary',int))
def monitor(src,now):
 # 行业监测那一份**刻意不走 projection()**：它不在 bundle 里、没有参考件，
 # 而「按参考件过滤」正是单独放一个文件要避开的那一样——2026-12-21
 # `aggregate` 与 `cadence` 就是被它静默剥掉的，而版本号写着 1.6.0。
 # 也**刻意不做 mixed-batch 那组检查**：它不在那一批里，生成侧也没把它纳进
 # 自己的批次闸门，「四份同戳」是正常态的性质、不是不变量。
 # 做的只有「装上去之后页面读得动」这几条；体积上限（MAX）与重复键拒绝
 # 由 load() 自带，不另设第二个数（第二个数会和生成侧那个硬顶各自漂）。
 d=load(src)
 if type(d) is not dict: die('monitor: not an object')
 if type(d.get('schema_version')) is not str or not re.fullmatch(r'1\.\d+\.\d+',d['schema_version']): die('monitor: unsupported schema')
 if stamp(d.get('generated_at'))>now+dt.timedelta(minutes=2): die('monitor: future generation')
 stamp(d.get('as_of'))
 for k,t in MON_KEYS:
  if type(d.get(k)) is not t: die('monitor: missing %s'%k)
 return d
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
 # 两种用法共用 publish()（锁 / 单调 / 0644 / 原子 + fsync）。**0644 那一条是承重的**：
 # sync_feed.sh 开头是 umask 077，所以在 bash 里手搓 `mv tmp dst` 会装出一个
 # 0600、web server 读不到的文件，而 bundle.json 一直没事正是因为这里 fchmod 过。
 a=argparse.ArgumentParser()
 a.add_argument('--monitor',action='store_true',help='装行业监测那一份：只验，不投影、不批次检查')
 a.add_argument('args',nargs='*',metavar='ARG')
 ns=a.parse_args();now=dt.datetime.now(dt.timezone.utc)
 if ns.monitor:
  if len(ns.args)!=2: a.error('--monitor 要两个参数：<源文件> <目标文件>')
  b,dst=monitor(Path(ns.args[0]),now),Path(ns.args[1])
 else:
  if len(ns.args)!=4: a.error('要四个参数：<源目录> <参考件目录> <提交> <目标文件>')
  b,dst=pack(Path(ns.args[0]),Path(ns.args[1]),ns.args[2],now),Path(ns.args[3])
 print('published' if publish(b,dst) else 'unchanged')
if __name__=='__main__': main()
