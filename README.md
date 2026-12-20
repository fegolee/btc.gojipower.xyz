# btc.gojipower.xyz

GojiPower 的 BTC 永续合约研究台。版式参考 6c.wtf，配色用 gojipower.xyz。

> **所有策略都还在研究测试，没有通过任何裁决门槛。本站不提供投资建议。**

## 两部分

| 路径 | 内容 | 怎么更新 |
|---|---|---|
| `index.html` | 研究台：今日市场、本周共识、策略与前瞻、研究日志、行业监测、准入标准、数据源 | 页面不写死数字，读 `feed/*.json`（交易系统产）与 `data/*.json`（编辑内容）渲染，每 5 分钟重读一次 |
| `trades/index.html` | 实盘轨迹：联合状态的逐笔成交钉在 K 线上 | `build.py` 生成（见下） |

页面顶部显示数据几分钟前更新；任何一块超出**它自己那张表的容忍**，页面会提示数据已过期——容忍由生产方算，这里不设统一阈值。

## 数据文件

字段约定见 [`docs/DATA_SPEC.md`](docs/DATA_SPEC.md)。每个文件带 `as_of` 和 `source`，缺的写 `null`，页面显示「待接数据源」，不放估算值。

- 宏观判据的切点不公开。
- 不导出账户、仓位规模、资金、密钥、服务器地址、容器名、提交号。

## 实盘轨迹页怎么构建

```bash
BTC_FEATURES_DB=/path/to/btc_features.sqlite3 python3 build.py
python3 build.py --check     # 只核数据，不写文件
```

产出 `trades/index.html`，一个自包含的文件。底料库不在这个仓库里，要在拿得到它的机器上跑。

## 部署

```bash
cp deploy.env.example deploy.env   # 填服务器、目录、密钥路径；deploy.env 不会提交
./deploy.sh
```

服务器地址和密钥路径不写进仓库。

## 目录

```
index.html          ← 研究台
feed/*.json         ← 交易系统每小时重写（权威机产）；仓库里是快照，服务器上由 sync_feed.sh 覆盖
sync_feed.sh        ← 在服务器上按小时同步 feed/（和 deploy.sh 分开：代码要核验，数据不要）
data/*.json         ← 编辑内容：本周共识、行业监测
fonts/              ← 自托管字体（latin 子集，OFL 1.1）
trades/index.html   ← 实盘轨迹（build.py 产出）
build.py            ← 实盘轨迹生成器，只用标准库
ds/                 ← 实盘轨迹的组件源码
docs/DATA_SPEC.md   ← 数据文件约定
docs/DEPLOY.md      ← 给部署方：部署清单、cron、部署后要核的四条
deploy.sh           ← 部署脚本，配置读 deploy.env
```

两个页面都是 `noindex`，先不进搜索结果。
