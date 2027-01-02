#!/usr/bin/env python3
"""部署前的闸门：仓库里那几份和**线上**差在哪，以及整份部署会把线上改成什么。

为什么要有它（2027-01-02）：`deploy.sh` 是整份送的（`FILES` 里 index.html、
trades/index.html、data/consensus.json 一起 scp 过去）。那一天部署方在服务器上
做了一版**去掉许可声明**的前瞻修复并上线，而仓库 HEAD 两页都还带着那段声明、
`data/consensus.json` 的 `source` 文字也被他改过。于是：

    任何一次「从仓库整份部署」都会把那段声明重新挂回线上，并盖掉他改的文字，
    **而 deploy.sh 一个字都不会说** —— 它只印「→ 文件 (N 字节) / ✓ 已部署」。

许可声明挂不挂是所有者的决定，不是一次 scp 的副作用。所以这一支的用途只有一个：
**让那个副作用在部署之前变成一句话**，而不是事后从线上指纹里读出来。

与别的判据的分工，写清楚免得被误读：
  · 它**不判对错**。仓库和线上不一致可能完全正常（线上落后一版、或所有者刻意
    只上了其中一部分）。它判的是「整份部署会改变什么」。
  · 非零退出码的意思是**「别直接跑 deploy.sh 整份送」**，不是「有东西坏了」。
  · **刻意不进读数册子、不进任何 cron**：这个分歧会一直存在到所有者拍板，
    而「一个永远为真的判据会把它所在那支脚本的退出码一起作废」。
    它是部署前手工跑的，不是每轮体检。
  · 取不到线上 ⇒ 退出 2 并说明，**不当成一致**（「不知道」和「否」要分得开）。

用法：
    python3 check_live_drift.py                 # 对 https://btc.gojipower.xyz
    python3 check_live_drift.py --base URL
    python3 check_live_drift.py --selftest      # 判据自己的正反两向
"""
import argparse, hashlib, io, json, os, re, sys, urllib.error, urllib.request

BASE = 'https://btc.gojipower.xyz'
# 只看 deploy.sh 的 FILES 里「页面与编辑内容」那几份。字体不会变，
# feed/ 那三个由 sync_feed.sh 每小时覆盖（数据同步和代码部署本来就分开），
# 拿它们比会每小时都红一次 —— 那正是「天天误报的告警没人看」。
WATCH = ['index.html', 'trades/index.html', 'data/consensus.json']
LIC = re.compile(r'id="lic"')
HERE = os.path.dirname(os.path.abspath(__file__))


def sha(b):
    return hashlib.sha256(b).hexdigest()


def fetch(url, timeout=25):
    req = urllib.request.Request(url, headers={'User-Agent': 'goji-drift-check/1'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def lic_on(b):
    """这一份里有没有那段许可声明。按 id="lic" 判，不按「CC BY-NC-SA」判：
    后者在正文里提一句也会命中，而我们问的是**那个块在不在**。"""
    try:
        return bool(LIC.search(b.decode('utf-8')))
    except UnicodeDecodeError:
        return False


def source_of(b):
    try:
        return json.loads(b.decode('utf-8')).get('source', '')
    except Exception:
        return None


def report(base=BASE, fetcher=fetch, root=HERE, out=print):
    """-> (退出码, 行数)。2 = 许可声明的状态会被改 / 取不到线上；1 = 别的编辑文字会被盖。"""
    worst, lines = 0, []

    def say(s):
        lines.append(s)
        out(s)

    for rel in WATCH:
        local_p = os.path.join(root, rel)
        if not os.path.exists(local_p):
            say('✗ %s 仓库里没有这个文件' % rel)
            worst = max(worst, 2)
            continue
        local = io.open(local_p, 'rb').read()
        try:
            live = fetcher(base.rstrip('/') + '/' + rel)
        except Exception as e:                                   # 取不到 ⇒ 不知道
            say('✗ %s 取不到线上那一份（%s）—— 这一项判不了，不算一致' % (rel, e))
            worst = max(worst, 2)
            continue
        if sha(local) == sha(live):
            say('✓ %-22s 一致（%s…）' % (rel, sha(local)[:12]))
            continue
        say('· %-22s 不一致  仓库 %s…  线上 %s…' % (rel, sha(local)[:12], sha(live)[:12]))
        if rel.endswith('.html'):
            a, b = lic_on(local), lic_on(live)
            if a != b:
                say('    ⚠ 整份部署会**%s**这一页的许可声明（仓库 %s / 线上 %s）'
                    '—— 挂不挂是所有者的决定，不是一次 scp 的副作用'
                    % ('挂上' if a else '撤掉', '有' if a else '无', '有' if b else '无'))
                worst = max(worst, 2)
            else:
                say('    许可声明两侧状态相同（%s），差的是别的地方' % ('有' if a else '无'))
                worst = max(worst, 1)
        else:
            sa, sb = source_of(local), source_of(live)
            if sa is None or sb is None:
                say('    ⚠ 有一侧不是合法 JSON，没法逐字段比')
                worst = max(worst, 2)
            elif sa != sb:
                say('    ⚠ 整份部署会盖掉线上的 source 文字（线上那一份可能是别人改过的）')
                worst = max(worst, 1)
            else:
                say('    source 相同，差的是别的字段')
                worst = max(worst, 1)
    if worst == 0:
        say('\n仓库和线上这三份一致，整份部署不会改变任何东西。')
    else:
        say('\n退出码 %d：**别直接跑 deploy.sh 整份送**。先看上面那几行说它会改什么。'
            '\n这不等于「有东西坏了」—— 线上落后一版、或所有者刻意只上了一部分，都会让它非零。' % worst)
    return worst, lines


def selftest():
    """正反两向。只验「不一致会被发现」会漏掉「一致时它还说话吗」。"""
    import tempfile
    ok = 0
    cases = []
    LICHTML = b'<html><footer><p id="lic">CC BY-NC-SA 4.0</p></footer></html>'
    BARE = b'<html><footer><p>no notice</p></footer></html>'
    J1 = json.dumps({'source': 'A', 'as_of': '2027-01-02'}, ensure_ascii=False).encode()
    J2 = json.dumps({'source': 'B', 'as_of': '2027-01-02'}, ensure_ascii=False).encode()

    def run(name, local, live, want):
        nonlocal ok
        d = tempfile.mkdtemp()
        os.makedirs(os.path.join(d, 'trades')); os.makedirs(os.path.join(d, 'data'))
        for rel, b in local.items():
            io.open(os.path.join(d, rel), 'wb').write(b)
        def f(url):
            rel = url.split('://', 1)[1].split('/', 1)[1]
            if rel not in live:
                raise urllib.error.URLError('404')
            return live[rel]
        rc, _ = report(base='http://x', fetcher=f, root=d, out=lambda s: None)
        good = rc == want
        ok += good
        print('%s %-40s 期望%s 实得%s' % ('✓' if good else '✗', name, want, rc))
        cases.append(good)

    same = {'index.html': LICHTML, 'trades/index.html': LICHTML, 'data/consensus.json': J1}
    run('三份完全一致 → 0', same, dict(same), 0)
    run('仓库有声明、线上没有 → 2',
        same, {'index.html': BARE, 'trades/index.html': BARE, 'data/consensus.json': J1}, 2)
    run('线上有声明、仓库没有 → 2（反向也要抓）',
        {'index.html': BARE, 'trades/index.html': BARE, 'data/consensus.json': J1},
        {'index.html': LICHTML, 'trades/index.html': LICHTML, 'data/consensus.json': J1}, 2)
    run('只有 source 不同 → 1（不是 2：它不改许可状态）',
        same, {'index.html': LICHTML, 'trades/index.html': LICHTML, 'data/consensus.json': J2}, 1)
    run('页面不同而许可状态相同 → 1',
        same, {'index.html': LICHTML + b'<!--x-->', 'trades/index.html': LICHTML,
               'data/consensus.json': J1}, 1)
    run('线上取不到 → 2（不许当成一致）', same, {'index.html': LICHTML}, 2)
    run('线上那份不是合法 JSON → 2',
        same, {'index.html': LICHTML, 'trades/index.html': LICHTML,
               'data/consensus.json': b'not json'}, 2)
    print('\n%d / %d' % (ok, len(cases)))
    return 0 if ok == len(cases) else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--base', default=BASE)
    ap.add_argument('--selftest', action='store_true')
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    rc, _ = report(base=a.base)
    return rc


if __name__ == '__main__':
    raise SystemExit(main())
