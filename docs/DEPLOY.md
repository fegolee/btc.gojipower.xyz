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

**这支脚本不碰 `index.html`、`data/`、`fonts/`**，只写 `feed/` 下那三个文件。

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

## 五、这一次剩下什么（2026-12-21，算于本次提交）

首次部署已经完成，站在服务。源头那一侧也通了——公开数据仓库每小时在更新
（东京生成 → Mac mini 每 15 分钟搬运 → 公开仓库）。剩两步：

```
① 部署 site-v2 当前 SHA        线上是首次部署那一版，不含此后四个修正
② 装上面那条 cron              线上 feed 仍是部署时那份快照
```

**次序建议先 ① 后 ②**，理由不是安全而是可读性：①里有一条修正专门管
「数据旧了要如实说」，先装 cron 的话页面会拿到新数据、而仍不会诚实报旧。
（两个次序都不会坏：生产方 1.0.1 → 1.1.0 是**次版本**号变更，只加字段。）

①要核的四条（替换掉上面那四个已经恒真的）：

```bash
# 页面是不是新那一版——比 sha256，不比眼睛
curl -s https://btc.gojipower.xyz/ | shasum -a 256
# 和本地 `shasum -a 256 index.html` 对上

curl -s https://btc.gojipower.xyz/feed/market.json \
  | python3 -c 'import json,sys;d=json.load(sys.stdin);print(d["schema_version"],d["generated_at"])'
# 期望 1.1.0 和一个当天的时刻

curl -I https://btc.gojipower.xyz/sync_feed.sh    # **必须 404**——它不该在 web root 里
curl -I https://btc.gojipower.xyz/deploy.sh       # 必须 404
```

②要核的一条：**等过了下一个整点第 7 分钟**，再取一次 `feed/market.json`，
`generated_at` 应当**往前走了**。一次取到 200 证明不了同步在跑——
那可能只是①装上去的那份快照（本仓库为「管子通着和里面有东西是两件事」付过代价）。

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
