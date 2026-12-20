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

这四个路径目前**线上全是 404**（只有 `/` 在服务），所以它们是这次部署的判据。
页面打开后顶部应显示「N 分钟前更新」，而不是「数据读取失败」。

---

## 二、数据同步（cron，每小时）

交易系统（东京）每小时把三个 JSON 推到一个**只放数据的公开仓库**；服务器拉过来：

```
7 * * * * /path/to/sync_feed.sh >>/var/log/btc-feed.log 2>&1
```

配置走 `feed.env`（不进仓库，格式见 `feed.env.example`）：

```
FEED_SRC=https://raw.githubusercontent.com/<owner>/<repo>/main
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

## 四、实盘轨迹那一页要在东京重建

`trades/index.html` 由 `build.py` 从交易库生成，而**开发这台是只读副本**，
比权威机落后（当前落后一笔）。所以它印的样本数会小于研究台。要两边对齐，
得在拿得到库的机器（东京）上跑：

```bash
BTC_FEATURES_DB=<库路径> python3 build.py
```

这件事**不归部署方**，列在这里只是说明两个数字为什么会差一笔。
