# 数据文件约定

页面不写死数字。启动时和每 5 分钟各读一次，**两个来源，别混**：

| 目录 | 谁写 | 文件 | 字段约定在哪 |
|---|---|---|---|
| `feed/` | 交易系统的**权威机**，每小时 | `market.json`｜`strategies.json`｜`research.json` | **在生产方那一侧**：`ai-btc-trader` 的 `exports/btc_site/SCHEMA.md` |
| `data/` | **本仓库**维护的编辑内容 | `consensus.json`｜`monitor.json` | 见下 |

## `feed/` 的字段这里不抄一份

生产方已经声明了契约（`schema_version`、每块自带 `units` 与 `freshness`、
切点明确不导出），并写明「消费方照它开发」。**在这里抄第二份就会漂**——
而字段含义漂了不报错，只会让页面上的数悄悄变味。要查字段去读那一份。

`schema_version` 的主版本变了就是破坏性改动，页面要跟着改。

## 取数地址可以换，不用改代码

```js
window.GOJI_FEED_BASE = 'https://.../btc-site-data/main/'   // 跨域直取
// 不设则用同源的 feed/（由部署步骤同步进 webroot）
```

两种接法都不用动渲染代码。`data/` 的地址固定，因为它跟着本仓库走。

## 新鲜度由生产方自己算，这里不设统一阈值

每一块带自己的 `freshness{as_of, age_hours, tolerance_hours, is_stale}`，
而**容忍各不相同**（宏观日线和 15 分钟订单流不可能用一把尺子）。页面：

* 顶部「几分钟前更新」取三个 `feed/` 文件里**最新**的 `generated_at`
* 任何一块 `is_stale` → 挂「数据已过期」横幅
* 读不到某个文件 → 那几块各自印「读不到 feed/xxx.json」，**不显示上一次的值**
  （没有办法告诉读者它有多旧，那就不如不显示）

原来有一个 `data/edition.json` 手写 `expires_at`，已经删掉：它是一个要记得
去更新的状态，而每块自己的 `freshness` 本来就在说同一件事。

## `data/` 两个文件的约定

`consensus.json`：`as_of`、`week`、`one_line`、`events[{day, key?, items[]}]`、
`views[{who, date, lean, text}]`、`checks[{what, how}]`。
**「接下来看什么」直接由 `events` 里 `key:true` 的那些渲染**——原来它在
`market.watch` 里另写一份，于是同一件事（Deribit 到期）写在两处。

`monitor.json`：`as_of`、`posts[{date, text, url}]`。缺就 `as_of: null`、
`posts: []`，页面显示「待接数据源」。

## 几条硬规矩

* **缺数据写 `null`，不填估算值。** 页面把 `null` 渲染成「待接数据源」或「—」。
* **不导出**账户、仓位规模、资金、API 密钥、服务器地址、容器名、提交号。
* **宏观判据的切点不公开**（生产方已在导出侧把它挡掉）。
* **第三方简报只写一句自己的转述并注明来源**，不贴原文；
  而能自己算的数就自己算——Deribit 的名义与最大痛点现在是按公开接口算的，
  原来那个 6.4 万是转述来的，实测是 6.2 万。
* 生产方的文案里有 `**粗体**` 和 `` `代码` ``，页面先转义再转成标签；
  **别用 `textContent` 直接印**，星号会原样显示。
