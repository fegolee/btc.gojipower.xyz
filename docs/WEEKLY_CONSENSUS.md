# 周度前瞻：每周日重写 `data/consensus.json`

## 交付物写成一句话

**下一周（周一 → 周日）的日程与共识，长在线上那一份 `data/consensus.json` 里，
而且 `covers.until` 指向那一周的周日。**

它不需要那一周已经开始，也不需要日程是全的——**拿不到的就不写**，
不许为了填满而猜一个时间。

## 为什么有这一份文档

2026-12-20 写了一份，然后**十三天没有人动它**。
2027-01-02 的线上：页面写着「12 月 21 日这周」「圣诞周」「周五 Deribit 年末到期」，
首页第一张卡把 **12-23 的 PCE 当成「接下来」**，而那一块的标签是绿的「真实数据」。
原因有两层，两层都修了：

* **没有人写它。** 它的 `source` 字段当时写着「周日例行前瞻」，而那个例行**从来没建出来**
  ——两个仓库里没有任何代码、cron 或定时任务碰过它。这份文档 + 周日那个定时任务
  就是那个例行。
* **它也没有过期闸门。** `dtag` 对「没有 freshness」的回退是当成真实数据
  ⇒ 那个绿标签**永远不可能变红**。全站十几块各有容忍，
  **唯独唯一一块不会自己更新的没有闸门**，于是「新鲜」和「十三天没人管」长得一模一样。
  现在按 `covers.until` 判，三态：真实数据 / 已过期 / 判不了。

## 每周日做什么

```bash
cd ~/Documents/openaicodex/btc-gojipower-site
python3 weekly_consensus.py --check        # 先看上一份过期了没有、结构还对不对
python3 deribit_expiry.py                  # 列出最近的到期日
python3 deribit_expiry.py --expiry 8JAN27  # 算下一周那个
# …写 data/consensus.json…
python3 weekly_consensus.py --check        # 判据全过才提交
python3 test_deribit_expiry.py             # 动过 deribit_expiry.py 才需要
```

### 1. 日程：官方源优先，第三方日历只用来补

| 要什么 | 去哪拿 |
|---|---|
| 美国就业、CPI、PPI、JOLTS | **BLS 年度日程** `bls.gov/schedule/2027/` —— 一年前就定死，最权威 |
| GDP、PCE、个人收支 | **BEA** `bea.gov/news/schedule` |
| FOMC 会议与纪要 | **美联储** `federalreserve.gov/monetarypolicy/fomccalendars.htm` |
| ISM、ADP、密歇根、中国 PMI/CPI、欧元区 CPI | 公开周历（搜「economic calendar week of …」），**至少两家对得上才写** |
| Deribit 到期 | `python3 deribit_expiry.py --expiry <TAG>` |
| BTC 区间涨跌 | 币安日线自算，**不要引用别人报的百分比** |

**第三方日历会和官方源打架，以官方为准。** 2027-01-02 的现场：
有一家周历把「12 月 FOMC 纪要」放在 1 月 6 日，而美联储自己的新闻稿写着
**2026-12-30 已经发布**。照那家写就会在页面上登记一个不存在的事件。

**时间一律写曼谷时间。** 冬令时里 美东 → 曼谷 = **+12 小时**
（08:30 ET → 20:30；10:00 ET → 22:00）。Deribit 到期是 08:00 UTC → **15:00**。
**拿不准的时间不写**——只写事件名，比写一个错的时刻好。

### 2. 各家怎么看：拿不到就空着

* 每条必须有 `who`（署名）、`date`、`lean`（`bull` / `bear` / `squeeze`）、`text`。
* **付费简报只留一句转述加署名**（10x Research 这类）。拿不到这一周的，就不写。
* **绝不搬上一周的。** 页面对空数组有一句自己的话
  （「这一周没有可公开转述的观点……不搬上一周的」），那句话比一条过期的转述有用。
* 年初/年末那几周公开的多半是**年度展望**，不是周度判断——照写，但在 `who` 里标明。

### 3. 拿我们自己的数据对照

四条里现在只有一条真的读得到。**每一条都要说清楚我们能不能查**，
因为「判不了」和「没问题」是两件事：

| 对照项 | 本站能不能查 |
|---|---|
| 资金费率与持仓量 | **能** —— `feed/bundle.json` 的 `market.orderflow`（币安单一交易所，不是聚合） |
| 稳定币供应 | 有 `macro.stablecoin_total_busd` 这一列，**当期是 null**（就是组合判据印的 `stable_30d`） |
| ETF 流向 | **不能** —— 研究库有 `etf_flow_1d`，没导出到站点 feed |
| 交易所余额 | **不能** —— 研究库有 `exch_balance_1d`，没导出到站点 feed |

**`checks` 里不许抄实时读数。** 抄一次，下周这一份就在说旧数——
而那正是这一整件事要修的毛病。指向页面上那一块就行。

### 4. 提交与上线

```bash
git add data/consensus.json && git commit -F <正文文件>
git push origin HEAD:site-hardening
```

**生产不由这边碰。** 提交完把 SHA 给部署方（fego-air），由他在 Lee 同意后部署。
上线之后自己核一次：`curl -s https://btc.gojipower.xyz/data/consensus.json`
的 `covers.until` 是不是新的那一周——**判部署只认产出，不认回执**。

## 硬规矩

* **`covers` 必须是周一到周日**，`as_of` 不晚于 `covers.from`。事后补写的不叫前瞻。
* **每条日程必须有 ISO `date`。** 页面筛「接下来看什么」只认它，**不许去解析 `day`**
  ——「周三 12-23」不带年份，跨年那一下会把它当成今年的 12-23（11 个月之后），
  **而答错的方向恰好是「它还没到」**，也就是这件事最初的那个 bug。
  没有 `date` 的关键日，页面**不显示但会点名**。
* **`key: true` 按「这一天有没有可能真的推动行情」给**，不要为了填满首页那张卡而凑。
  一周只有一个关键日是常态，写「只有一个」比凑三个有用。
* **过期那一份不要删。** 新的一份直接覆盖；在新的写好之前，
  页面会老老实实标「已过期 · 只覆盖到 X」，那比空白诚实。
