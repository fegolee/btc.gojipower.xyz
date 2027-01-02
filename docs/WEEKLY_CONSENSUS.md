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
| Deribit 到期 | `python3 deribit_expiry.py --expiry <TAG>`，**数字只给自己判断，不许进这一份**（见下） |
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

## 币安：自算的数字也受管，而那不等于不能发布 —— 差的是署名与许可声明

第二轮复核提出来的，原文去读了（Binance API Market Data Terms，版本 1.0，
2026-12-04）。结论和转述不完全一样，所以三条都抄原话：

> **2.4** "Use of any data **derived from, calculated with, or extracted from**
>  the Datasets (including charts, models, and derivative analytical indicators)
>  is strictly governed by these API Market Data Terms."
> **3.1** "Datasets are provided to You under the Creative Commons
>  Attribution-NonCommercial-ShareAlike 4.0 International Public License
>  ("CC BY-NC-SA 4.0") …"
> **4.5** "You shall ensure that any **redistributed derivative work** based on
>  the Datasets provides **appropriate attribution to Binance** and **remains
>  licensed under the identical CC BY-NC-SA 4.0 terms**."

**2.4 是对的那一半**：「我自己算的」不构成例外，派生一并受管。
**而 3.1 与 4.5 是另一半**：CC BY-NC-SA 4.0 是一份**公开许可，它是自动授予的**，
4.5 直接写明衍生作品要怎么再发布。不自动的是**商用**（3.4：商用须另签书面协议）。

→ 所以对我们这种非商用研究站，合法的路是存在的，它的条件是三件具体的事：
**署名给币安**、**把衍生内容按 CC BY-NC-SA 4.0 挂出许可声明**、**确实非商用**。
→ **而这件事的范围远不止这一份周报。** 站上整个 `feed/` 里的价格、持仓、资金费
都是币安派生的，每小时一次。要按这个读法办，动作是「给站点加署名与许可声明」，
**不是「从周报里删两个百分比」**——删数字解决不了它。

**2027-01-02：所有者定了「挂上」，声明已经在两个公开页面的页脚上。**

    index.html         页脚 `<p id="lic">`
    trades/index.html  页脚 `<div id="lic">` —— **这一页整页的 K 线与逐笔几何
                       都是币安 1m 棒派生的，而它原来的页脚一个提供方都没写**

声明里每一句都对着条款里的一件事，不是一段客气话：署名给币安 + 许可名逐字
`CC BY-NC-SA 4.0` + 许可链接（`rel="license"`）+ 指向条款原文 +
**说明做过改动**（我们做的是聚合与派生计算，不是原样转发）+
**衍生内容同样以 CC BY-NC-SA 4.0 提供**（4.5 的 "identical … terms"）+
非商用那几件**事实**（不售卖数据、不提供付费信号、无广告、无付费订阅）
——陈述事实，不替谁下「我们合乎非商用定义」这个法律结论。

**范围那一句是承重的**：「其他来源不在此许可之内」。站上还有 CoinGlass 的聚合
口径与公开宏观序列，把声明写宽就等于**把别人的数据标成币安的，还替它宣布了一个
我们无权给的许可**。判据里专门有一格防这个方向。

判据 `node test_licence_notice.js`（12 格，正反两向）：两个页面各一格，外加九种
坏法各一格（整条被删、id 被改、许可链接丢、`rel="license"` 丢、条款链接丢、
许可名被改成 CC BY 4.0、trades 那条被删、非商用那句被删、范围被写宽）。
**没有这道判据，这条声明在下一次改版里被顺手删掉，和它从没挂过长得一模一样**
——而页面照常显示，没有任何东西会红。

→ **而「声明挂上了」不等于「那几个数可以回来了」。** 4.5 的条件现在满足了，
所以周报里的收盘价与涨跌幅**技术上可以恢复**；而把它们拿掉是部署方复核时要求的，
要不要恢复是他们的决定，不是顺手做的事。
→ **仍然没做的一件**：`feed/` 每小时生成的那三个 JSON 本身不带许可字段。
声明挂在页面上，覆盖的是**展示**；数据文件被人直接取走时不带这句话。
要不要给 feed 加一个 `licence` 字段是生成侧的决定，不在这个仓库里。

## Deribit：两条硬约束，2027-01-02 去读原文核实过

部署方复核 `eb4d57a` 时点出来的，两条都不是推断——原文都去读了。

**① 这些数字不得出现在公开页面上。** Terms of Service – DRB Panama Inc.
（版本 2026-02-02）32.3 原话：

> "The use of market data and/or **derived data** is for personal use only.
>  You are not allowed to **aggregate, resell, publish**, forward or in any other
>  way process market data and/or derived data (except for personal use)
>  **without prior written approval from us**."

未平仓总量、名义、最大痛点正是**聚合后的衍生数据**。**自己算得出来不等于有再分发
的许可**，这两件事常常被当成一件。
→ 所以 `deribit_expiry.py` 的产出**只进判断**：用它决定这次到期要不要当成事件，
而 `data/consensus.json` 里只写**到期日 + 官方链接**。
→ 这一条有一道会拒绝的判据守着（`weekly_consensus.py` 的第 ⑦ 条），
**不是只写在这份文档里**——下一个写周报的人不会读文档，但他一定会跑 `--check`。
（条款约束的是 "Clients"，而我们是匿名读公开接口的一方，这一条适用到什么程度
判不了。而公开页面上去掉这几个数的代价几乎是零，所以按保守那一侧做。）

**② 未平仓晚 8 小时，而接口里没有任何字段说它是哪一刻的。**
Deribit 2026-11-10 发布说明原话：

> "open interest in public market data, for example in public/ticker, …
>  **public/get_book_summary_by_currency**, is now reported with an
>  **8-hour delay**: it shows the open interest as of 8 hours ago. … **Real-time
>  open interest is no longer available through the API.**"

实测 `creation_timestamp` = **请求时刻**（2027-01-02 06:00:40 请求，字段回 06:00:38），
所以它给的不是持仓那一刻。持仓时刻只能**推**（请求 − 8h），而推不出校验。
→ 脚本现在把「算于」和「持仓时刻」**并排印**：只印前者就是把一个 8 小时前的持仓
说成当前的。
→ 闸门 ③ 按同一次发布引入的 `volume_realtime` / `volume_delayed` 在不在判那次发布
是否在效力内；不在就拒绝印数（fail-closed）。

## 硬规矩

* **`covers` 必须是周一到周日**，`as_of` 不晚于 `covers.from`。事后补写的不叫前瞻。
* **每条日程必须有 ISO `date`。** 页面筛「接下来看什么」只认它，**不许去解析 `day`**
  ——「周三 12-23」不带年份，跨年那一下会把它当成今年的 12-23（11 个月之后），
  **而答错的方向恰好是「它还没到」**，也就是这件事最初的那个 bug。
  没有 `date` 的关键日，页面**不显示但会点名**。
* **别替研究下判断。** 「这一周唯一的一线数据」是一个研究结论，而这一份是编辑
  内容、零前向权重 —— 写成「这一份的编辑优先观察项」。同理：
  「负资金费 + 不再创新低是轧空的**前提条件**」改成「**可能**的预警，**不是必要条件**」；
  「稳定币供应**通常**比价格先转向」改成「**待验证的假设**」。
  这三句都属于本仓库量过命中率 0/6 的那一类：讲得通、而没有任何前向记录。
* **`key: true` 按「这一天有没有可能真的推动行情」给**，不要为了填满首页那张卡而凑。
  一周只有一个关键日是常态，写「只有一个」比凑三个有用。
* **过期那一份不要删。** 新的一份直接覆盖；在新的写好之前，
  页面会老老实实标「已过期 · 只覆盖到 X」，那比空白诚实。
* **每一条带时刻的都要当场换算一次再写下来**，不要凭印象。2027-01-02 这一份里
  我把 JOLTS 与 ISM 服务业（都是 10:00 ET = **22:00** 曼谷）写成了 23:00，提交之后
  自己逐条核才发现。而那次临时写的核对脚本还报了第三条错 —— 那是它自己的假阳：
  **一个 `items` 字符串里写了两件事**（「21:45 …PMI 终值；22:00 建筑支出」），
  按 item 取第一个时刻就会把后一件也判成 21:45。
  → 一条 item 里别塞两个时刻；真要塞，核的时候按分号拆开。
* **页面上那一块的标签是「编辑前瞻 · 编于 YYYY-MM-DD」，不是绿色的「真实数据」。**
  全站 `real` 这个类的含义是「自动同步的实时事实」，而这一块是人写的前瞻。
  同一套标签词汇用在两类东西上，读的人分不出来。
* **`as_of` 会被印在页面上，所以它必须是合法日期。** 原来页面只校验 `covers`，
  于是 `as_of` 缺失时标签直接印出「真实数据 · undefined」。
  现在缺失、非法、或者晚于 `covers.from`，一律「判不了」。
* **覆盖范围必须是周一到周日整 7 天**，页面那一侧也查（`node test_consensus_gate.js`）。
  这和本脚本的判据重叠，而那不是「同一个集合写在两处」：本脚本管**写的时候**
  别写错，页面那一侧管**文件已经坏了**时别替它背书（手改、半截部署、旧文件残留
  都绕得过本脚本）。两层的失效模式不同。
* **任何百分比都要连口径一起写**，并且优先自算。BTC 的区间涨跌写清
  「按币安 BTCUSDT 日线收盘，哪一天收盘 → 哪一天收盘」；别人报的数
  （ETF 流向这类我们读不到的）**只进 `views` 并署名**，不进 `one_line` 当事实，
  而且**本站核不了的就不转发具体数字**。
  2027-01-02 的现场：同一个「2026 全年 ETF 净流出」两家追踪器差 1.6 亿、
  截止日也不同——两个都讲得通，而我们一个都核不了。
* **覆盖范围由 `covers` 说了算，`week` 只是给人读的。** 页面的标题现在从
  `covers` 渲染（`周度前瞻 · 2027-01-04 → 2027-01-10`），不信自由文本
  ——后者写错了没有任何东西会说话。
