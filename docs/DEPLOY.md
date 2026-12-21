# 部署与数据同步（给部署方）

两件事，**刻意分开**：代码部署要人工核验，数据同步不要。合成一步就等于
要么每小时免审部署代码，要么数据只能跟着人工节奏走。

---

## 一、代码部署（人工核验后执行，不定期）

要放进 web root 的文件**以 `deploy.sh` 里的 `FILES` 为准**——这里不抄一份，
抄了会漂。目录结构：

```
<web root>/
  index.html            研究台
  trades/index.html     实盘轨迹子页
  data/*.json           编辑内容（本仓库维护）
  feed/*.json           交易系统产出的**快照**；上线后由 cron 覆盖
  fonts/*.woff2         自托管字体（OFL 1.1，见 fonts/LICENSE.md）
```

`deploy.sh` 已经做了两件事：每个文件先传临时名再**原子改名**（消费者永远读不到
半个文件），以及开跑前检查清单里的文件都在。配置走 `deploy.env`（不进仓库，
格式见 `deploy.env.example`）。

**不需要任何服务端运行时**：全是静态文件，页面在浏览器里取 JSON。

### 部署后请核这几条

```bash
curl -I https://btc.gojipower.xyz/                      # 200
curl -s  https://btc.gojipower.xyz/feed/market.json | head -c 60   # 不是 404
curl -I  https://btc.gojipower.xyz/trades/              # 200
curl -I  https://btc.gojipower.xyz/fonts/ibm-plex-sans-var.woff2   # 200
```

页面打开后顶部应显示「N 分钟前生成」，而不是「数据读取失败」。

> **这四条在 2026-12-20 首次部署时全是 404，那一次它们是判据；现在全是 200。**
> 所以**它们已经不再是判据**——一个「上线之前是 404」的检查，上线之后恒为真，
> 而恒为真的检查会把它所在那一列的信号一起作废。这一次要核的是别的东西，
> 见下面「这一次剩下什么」。

---

## 二、数据同步（cron，每小时）

交易系统（东京）每小时把三个 JSON 推到一个**只放数据的公开仓库**；服务器拉过来：

`sync_feed.sh` **不经 `deploy.sh`**（见上面那条理由），所以它要自己放到服务器上，
**而且不要放进 web root**——放进去它就能被 `https://…/sync_feed.sh` 取走。
放在部署用户自己的目录或 `/opt/` 下、`chmod +x` 即可；它只需要写 `<web root>/feed/`。

```
7 * * * * /path/to/sync_feed.sh >>/var/log/btc-feed.log 2>&1
```

配置走 `feed.env`（不进仓库，格式见 `feed.env.example`）：

```
FEED_REPO=<owner>/<repo>        # 不是 raw 基址——见下面「为什么钉提交」
FEED_DIR=<web root>/feed
```

只依赖 `curl` 与 `python3`。四道闸门，任何一道不过就**不装那个文件、保留原来那份**
（取不到 / 解析不了 / 不是这个契约 / 比现有的旧）。退出码非 0 表示这一轮有文件
没装上——页面会按各块自己的 `freshness` 如实显示「已超容忍」，不会显示坏数据。

**这支脚本不碰 `index.html`、`data/`、`fonts/`**，只写 `<web root>/feed/` 下
**两个**文件：

```
feed/bundle.json    那三份合成一份（走 projection：参考件里没有的键会被剥掉）
feed/monitor.json   行业监测简报，**单独取、单独装、不走 projection**
```

监测那一段排在 bundle **之后**而且**非致命**：它要读两个仓库里的两张表，
失效面比那三份加起来都多，取不到不该连带掐掉 bundle 的更新。它失败时
stderr 说一句、保留上一份，而**退出码仍是 0**——所以
「这一轮 monitor 没装上」要看日志，不看退出码。

---

## 三、两件不要做的

* **不要把 `sync_feed.sh` 并进 `deploy.sh`**，理由见开头。
* **不要给同步进程写 web root 以外的权限**。它只需要写 `<web root>/feed/`。

---

## 四、实盘轨迹那一页不再需要重建

~~它原来由 `build.py` 从交易库生成，所以要在拿得到库的机器上手工重跑才同步。~~
**2026-12-21 起它和研究台读同一份 `feed/strategies.json`**，所以：

* **部署方这边什么都不用做**，它跟着 feed 自动更新；
* 两个页面的样本数**从此不会再差开**（此前实测 83 对 85，那是两个来源，不是 bug）；
* 逐笔与示例图的数据要等生产方把 `primary.trades[]` / `primary.charts[]` 加进去，
  **在那之前那两块会显示「待接数据源」并说明原因**——页面不会空着也不会编数。

---

## 五、这一次剩下什么（2026-12-21 晚，算于本次提交）

原来这一节写的两项（部署页面、装 cron）都已经完成：站在服务，
`feed/bundle.json` 每小时在更新。**而这一节自己过期了**——它曾经写着
「期望 1.1.0」，而生产侧此刻是 1.7.0。下面是重写过的当前状态。

```
① 部署当前页面      线上 index.html 还是 0765f5c 那一版
② 换上新的参考件    线上 bundle **缺 `aggregate` 与 `cadence`**
③ 装 monitor 那条路  线上 feed/monitor.json 是 **404**
```

三项都在同一个提交里，**一次部署 + 一次换脚本就全齐**。

### ① 页面（`deploy.sh`）

```bash
curl -s https://btc.gojipower.xyz/index.html | shasum -a 256
# 现在是 a1b4891f66ba3275…（= 0765f5c），部署后应当等于本地 `shasum -a 256 index.html`
```

### ② 参考件：**这一条不换，新字段会继续静默消失**

`bundle_pack.pack()` 按 `<脚本目录>/feed/` 里那三份**参考件**做 projection，
参考件里没有的键被**剥掉而不报错**（`published`、退出码 0）。
线上此刻就在演这件事：

```
生产侧（公开镜像）  market 1.7.0，顶层 8 个键，含 aggregate / cadence
线上 bundle         market 1.6.0，顶层 **6** 个键，**两个都没有**
```

所以 `deploy.sh` 之外还要让服务器上那份 `sync_feed.sh` 旁边的 `feed/` 参考件
跟着本仓库一起更新——它们随本次提交已经刷到 1.7.0。
**判据不是版本号**：版本号本身是个老键，它永远原样通过，所以它会和内容分家，
而分家的方向是「版本号更新、内容更旧」。要判就数键：

```bash
curl -s https://btc.gojipower.xyz/feed/bundle.json \
  | python3 -c 'import json,sys;m=json.load(sys.stdin)["market"];print(m["schema_version"],sorted(m))'
# 期望 1.7.0，而且 aggregate 与 cadence 都在
```

### ③ 行业监测那条装入路径（线上现在是 404）

`sync_feed.sh` 末尾多了一段（随本次提交）：按同一个 `$sha` 取 `monitor.json`，
交给 `bundle_pack.py --monitor` 装到 `<web root>/feed/monitor.json`。
**装法与 cron 都不变**，它只多写一个文件，仍然只需要写 `feed/` 的权限。

两件事值得知道，因为它们是这条路径的设计而不是巧合：

* **不走 projection**，所以它不会被参考件剥键——这正是把它放在 bundle
  外面的全部理由。
* **别把 `monitor` 加进 `bundle_pack.FILES`**：那会一次把 projection 和
  批次检查都套上去，正好是两边都同意不要的那两样。测试里有一格守着它。
* **0644 不是顺手**：`sync_feed.sh` 开头是 `umask 077`，所以在 bash 里手搓
  `mv tmp dst` 装出来的是 0600、web server 读不到；`bundle.json` 一直没事
  是因为 `bundle_pack._publish()` 里有一句 `os.fchmod(…,0o644)`。
  所以装入**一律走 `publish()`**，别手搓。测试里有一格在 `umask 077` 下
  断言 0644，反向验过（把那句 fchmod 拿掉 → 它报 `'0o600' != '0o644'`）。

核它：

```bash
curl -s https://btc.gojipower.xyz/feed/monitor.json \
  | python3 -c 'import json,sys;d=json.load(sys.stdin);print(d["schema_version"],len(d["posts"]),d["as_of"])'
# 期望 1.7.0、155 条上下、一个当天的时刻
```

本地端到端跑过（`umask 077`、真源文件）：装出来 **0644 / 118,033 字节**
（源 134,213，紧凑序列化省 12%）、19 个顶层键一个没少、再跑一次 `unchanged`。

### 顺带：那套测试一直没人跑

```bash
cd <仓库> && python3 test_bundle_pack.py
```

README 与本文件里**此前一个字都没提过它**，而它从 `cc1d144`（刷 1.5.0 参考件
那次）起就是红的，连着三次提交没人发现：它把一个时刻写死成了当时参考件的
`generated_at` 加一秒，参考件一往前刷，那个「更新的时刻」就变成了更旧的，
于是 `publish()` 在单调性那一步就返回、走不到被测的那一行——
**而它报的是「ValueError 没抛」，指着一个不存在的原因**。
已改成从数据推。**换参考件之后请跑一次。**

---

### 一个会被当成故障的正常状态

数据源那一侧有**三段延迟**，而它们会叠：

```
交易系统每小时生成     ≤ 60 分
中继每 15 分钟搬一次   ≤ 15 分
raw 的 CDN 缓存        ≤  5 分   ← **这一段最容易被误读**
                       最坏 ≈ 80 分钟
```

`raw.githubusercontent.com` 的响应头是 `cache-control: max-age=300`。
所以**刚推上去就去 raw 核对会看到旧的，那不是推失败**。同步脚本本身不受影响
（它每小时才跑一次，而且「比已装的旧就不装」这道闸门在这种情况下只是空转），
**但人工排查时会在这里白花一轮**。要当场看源头就绕开 CDN 走 API：

```bash
curl -s -H 'Accept: application/vnd.github.raw' \
  https://api.github.com/repos/fegolee/fegolee-btc-site-data/contents/market.json \
  | python3 -c 'import json,sys;print(json.load(sys.stdin)["generated_at"])'
```

**而「这一份多久前生成」和「各块数据自己多旧」是两回事**，页面上也是分开显示的
（顶部说生成时刻，每块的标签说那块数据的年龄）。上面这 80 分钟说的只有前者。

---

## 六、同步为什么钉一个提交，以及怎么验它

**旧版逐个从 `main` 取、逐个替换，两个毛病都不报错**：三份可能来自不同提交
（取第一份和第三份之间上游推了一次）；一份不过闸门时前面那几份**已经装进去了**。

现在：**先解析出一个提交 SHA（走 API，因为 raw 有 5 分钟缓存），三份都从它取、
都过完闸门，才整批替换；任何一份不过，一份都不装。** 提交 SHA 写进
`feed/source.json`，所以「这三份是不是同一批」是个可事后核对的事实。

残留窗口说清楚：三次改名之间有几毫秒。彻底消掉它要「目录软链整体切换」，
那要动站点配置，这里没做。

### 验收它（本地就能跑，不碰生产）

`FEED_API` / `FEED_RAW` 可以指向一个本地假源 —— **它们存在的唯一理由就是让
下面这条跑得起来**，因为在真仓库上造不出「三份里只坏一份」，而一条跑不起来的
验收和没有验收在报告里长得一模一样。

```bash
# 期望：坏一份 → 整批不装、退出码非 0、上一批原样；三份全好 → 整批装上、退出码 0
FEED_REPO=o/r FEED_API=http://127.0.0.1:8810 FEED_RAW=http://127.0.0.1:8810 \
  FEED_DIR=/tmp/t ./sync_feed.sh; echo "退出码 $?"
```

**退出码不要经过管道读** —— `./sync_feed.sh | sed …; echo $?` 读到的是 `sed` 的。

### 页面那两条状态验收（同一个标签页）

页面暴露了 `window.GOJI_RELOAD()`：**不刷新**地重读一次。它存在就是为了这两条
——刷新会把状态清掉，于是「警示消失了」和「它从没出现过」就分不开。

```
① 让某一块过期  → 顶栏点名那一块、其余各块仍标「在容忍内」
② 改回新鲜 → GOJI_RELOAD() → 顶栏熄，不用刷新
③ 取数失败 → 顶栏说「无法判断各块新旧」；放回文件 → GOJI_RELOAD() → 熄
```
