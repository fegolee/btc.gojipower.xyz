# btc.gojipower.xyz 数据文件约定（给生成脚本）

页面 index.html 不写死数字，启动时和每 5 分钟读取 data/ 下 6 个 JSON 文件。字段样例见 data/*.json（当前是 12-20 的快照）。

| 文件 | 内容 | 建议来源 | 频率 |
|---|---|---|---|
| edition.json | generated_at、expires_at（生成后 75 分钟）、各数据源状态 | 生成脚本自己写 | 每次生成 |
| market.json | 宏观读数、组合判据、接下来看什么、订单流（flow） | macro_1d / macro_1h、15 分钟订单流快照 | 每 15 分钟到 2 小时 |
| consensus.json | 本周一句话、日程、各家观点、对照清单 | 周日例行前瞻（目前是 Claude Doc），或由监测 Agent 生成 | 每周日 |
| strategies.json | primary（主力候选的 n、胜率、保本线、盈亏比、出场分布）、rows、carry | joint_state_obs + flow_1m（和现有“实盘轨迹”页同源）、研究记录 | 每小时 |
| research.json | 数据层状态、研究日志、Q29 时间表 | 研究仓库提交记录、容器健康检查 | 每次提交 |
| monitor.json | 最近 7 天每日简报 posts:[{date,text,url}] | 监测 Agent 每日帖 | 每天 |

规则：
- 每个文件带 as_of（数据日期）和 source。缺数据就写 null，页面显示“待接数据源”，不要填估算值。
- 只导出白名单字段。不导出账户、仓位规模、资金、API 密钥、服务器地址、容器名、提交号。
- 宏观判据的切点不公开（FegoLee 未决定前一律不导出）。出场分布可以公开（12-20 定为放完整版）。
- 第三方简报（如 10x Research）只写一句自己的转述并注明来源，不贴原文。
- 写文件用临时名再改名，和 cloud_snapshot 一样加单写入锁。
