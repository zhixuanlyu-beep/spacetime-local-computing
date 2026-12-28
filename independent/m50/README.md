# M50　亲自重放一次驻留决策

[研究结论](../../docs/M50.md) · [主实验登记](protocol.json) · [补测登记](challenge.json) · [主结果](results.json) · [补测结果](extra-results.json)

从仓库根目录运行。Node.js 18 及以上，无第三方模块。完整重放会在每次缺失时安装门图，沿每根线的实际端口执行，再用另一种调度做逆向诊断。只想看一次换新时的费用和准入情况，可以先用 Python 3.11 或 3.12。

```sh
python -m stlocal.online_probe routed change 124 --job 73 --length 11
node independent/m50/frontier.cjs routed change shortest 124 > gap.json
node independent/m50/runs.cjs formula change groups/learned 62 lease > lease.json
```

第一个命令报告 320 次请求的总价和编号 73 至 83 的动作。后两个输出整条轨迹，包含每次调用后的线值。查看 `gap.json` 中的对应区间可以执行以下命令。

```sh
node -e 'const r=require("./gap.json"); console.table(r.trace.filter(x=>x.job>=73 && x.job<=83),["job","id","admit","hit","sites"])'
```

## 选择输入

| 参数 | 取值 |
|---|---|
| 任务族 | `formula`、`routed`、`uniform` |
| 主实验顺序 | `repeat` 旧表轮转，`change` 换一批表轮转，`blocks` 换表后连续重复同一张 8 次 |
| 追加顺序 | `shuffled` 换表后打乱每轮，`revisit` 新旧分段交替 |
| 程序 | `whole`、`groups`、`arrival`、`parts` 后接 `/learned` 或 `/no_book`。还有 `shortest`、`shortest_plus` |
| 可驻留门数 | 31、62、124。另有 512 个临时位置 |
| 主策略 | `cold`、`first`、`lru`、`one`、`lease` |
| 追加策略 | `gap` |
| 可选限制 | 分组类非冷策略可禁存 `bundle`，其中带学习的还能单独禁存 `macro` |

`runs.cjs` 的单条重放只接受主顺序和主策略，参数为任务族、顺序、程序、容量、策略、可选限制。`frontier.cjs` 的单条重放固定为 `gap`，接受五种顺序，省去策略一项。Python 版接受全部组合，例如下列三个命令。

```sh
python -m stlocal.online_probe formula change 62 --name groups/learned --rule lease --primary --ready
python -m stlocal.online_probe uniform blocks 62 --rule lru --rate 1
python -m stlocal.online_probe routed shuffled 124 --name arrival/learned --ban macro --rule one --job 64
```

## 逐项重建

```sh
node independent/m50/runs.cjs
node independent/m50/analysis.cjs
node independent/m50/frontier.cjs
python independent/m50/audit.py
python -m unittest tests.test_online_billing -v
```

- `runs.cjs` 检查小规模最优值、跨顺序前缀和 1,998 条门图运行。`analysis.cjs` 复算主比较。`frontier.cjs` 重放额外 2,052 条，复算加入新控制后的比较。
- 只想从 M36 输入重建两个数据集，可执行 `node independent/m50/export.cjs --out new-m50`。目标目录必须尚不存在。生成 9 份主表、3 份追加表和 2 份统计。导出器无需读取 M50 旧结果。
- `audit.py` 用 [Python 程序](../../stlocal/online_billing.py)从 [M36](../../docs/M36.md) 按程序身份、每次调用和存活区间重新计价。它与标准 `stlocal verify M50` 共用 Python 实现，两者合计只算一条核验路径。另一条是 JavaScript 安装器。小规模上还用允许随意提前清退的全枚举对照离线最优值。
- [Python 测试](../../tests/test_online_billing.py)核对各个价格和训练开关下的胜负、独立重放的到期与逐出，以及非法接线和未清理工作位的拒绝。

## 如何读记录

`row` 是一条完整实验的账单。`base` 已含安装、验证、占用、标签、门执行、线回程、父工作区和最终退役。另加 `λ × (layout + policy)`，从零训练时再加 `learning`。`bound.exact` 是相同整图程序、预知未来且不收决策费时的基础费用。`bound.lower` 是放宽约束后的下界。不要把下界当成已达到的价格。

`suffix` 按 `node`、`bundle`、`macro`、`whole` 分组。每组 8 个计数，每两个为正向和回退。依次记录全部调用、同一请求内命中、先前同表请求命中、先前异表请求命中。后两对中的正向计数才进入主要判据。

JavaScript 轨迹的 `job` 从 0 开始，`t` 从 1 开始。`id` 按程序首次调用次序分配。`origin` 的 0 至 3 分别表示缺失、同请求、早先同表、早先异表。`removed` 的条目为程序编号和最后计租调用号。若在调用 t 前到期，只计至 t−1，若在 t 内因容量逐出则计至 t。`intervals` 中的 [a,b,id] 产生 b−a 次租金。末行 `teardown` 清空全部驻留。Python 窗口将 `removed` 拆为 `expired` 和 `victims`，并给出调用后的 `active` 与本次程序的到期号。

`front` 是前 64 个请求结束时已收费用，含单价 1 的布局和决策，未收未来拆除及训练。`close` 给出完整事件计数。冷对照的安装账和输出逐项与已封存的 M36 对照。手动保存的单条轨迹仅用于诊断，无需提交。
