# 复现指南

## M49 起的独立实验

使用仓库的 `main` 分支或相应阶段提交。Node.js 18 以上版本可以直接重放，无需第三方模块。按 [M49 说明](../independent/m49/README.md)和 [M50 说明](../independent/m50/README.md)运行，或执行 `python -m unittest discover -s tests -p 'test_independent_m*.py'`。未安装 Node.js 时，Python 测试会明确跳过 JS 物理重放。下文的固定版本命令用于复现 M71 及以前的实验。

## 1　固定版本

在有 Git 和 Python 3.11 或 3.12 的环境执行。也可下载 [M71 源码压缩包](https://github.com/zhixuanlyu-beep/spacetime-local-computing/archive/refs/tags/M71.zip)，解压后从创建虚拟环境开始。

```sh
git clone --branch M71 --depth 1 https://github.com/zhixuanlyu-beep/spacetime-local-computing.git
cd spacetime-local-computing
python -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python -m stlocal verify
```

Windows PowerShell 可用 `.venv\Scripts\Activate.ps1` 激活。安装阶段需能取得 [固定依赖](../requirements.txt)。标准验证既不读取 Git 历史，也不访问网络。M0 的协议在每次构建前校验，M1 至 M71 逐一重算。只复现首轮可选择 `M8` 标签。发现不一致会抛出异常并以非零返回码退出。

## 2　分开重放各层

| 想复核的内容 | 命令 |
|---|---|
| 六事件图的全部顺序 | `python -m stlocal verify M1` |
| 一条拒绝证据、一个通过的候选 | `python -m stlocal.probe binary_08 0` 和 `python -m stlocal.probe binary_08 10` |
| 发现、复用、IC 配对和规则搜索 | `python -m stlocal verify M2 M3 M4 M5` |
| 路由、干涉、逐层汇总 | `python -m stlocal verify M6 M7 M8` |
| 预算、IC 迁移与反馈 | `python -m stlocal verify M9 M10` |
| 转录、观察者、相干匹配 | `python -m stlocal verify M11 M12 M13` |
| 留存、匿名观测、同门集合成与同容量部署 | `python -m stlocal verify M14 M15 M16 M17` |
| 粒子接边、局部钟反馈与逆向恢复 | `python -m stlocal verify M18` |
| 只检查汇总引用、派生读数与两份离线报告 | `python -m stlocal verify M19` |
| [放置、预测与定价对照](M20.md) | `python -m stlocal verify M20` 和 `python -m stlocal.advantage` |
| [自动提取、替换与跨任务验证](M21.md) | `python -m stlocal verify M21` |
| [同源程序的 IC 配对](M22.md) | `python -m stlocal verify M22`，单机计时 `python tools/bench_paired.py` |
| [回退的最小切面记录](M23.md) | `python -m stlocal verify M23`，现场交换记录 `python -m stlocal.lab origin 0 1` |
| [可变图上的相干反馈](M24.md) | `python -m stlocal verify M24`，切换相位 `python -m stlocal.lab echo --gray --quarter 1` |
| [四步覆盖、逐表证书与第三份报告](M25.md) | `python -m stlocal verify M25`，独立枚举 `python tools/check_horizon.py` |
| [学习片段的实际部署与接口补测](M26.md) | `python -m stlocal verify M26`，独立复核 `python tools/check_service.py` 和 `python tools/check_adapter.py` |
| [原生搜索与选择器补测](M27.md) | `python -m stlocal verify M27`，`python -m stlocal.selectors`，`python tools/check_selectors.py` |
| [有界观察者、原地压缩和中断](M28.md) | `python -m stlocal verify M28`，`python tools/check_rail.py` 和 `python -m stlocal.rail_packing` |
| [跨尺度预测与边界反例](M29.md) | `python -m stlocal verify M29`，`python tools/check_scales.py`，`python tools/retest_boundary.py` 和 `python -m stlocal.cut_orders` |
| [短环方向余量与逐站预测](M30.md) | `python -m stlocal verify M30`，`python tools/check_rings.py` |
| [第四轮综合与最后一段的唯一顺序](M31.md) | `python -m stlocal verify M31`，`python tools/check_forced.py` |
| [镜像双柱的方向循环与同向冲突](M32.md) | `python -m stlocal verify M32`，`python tools/check_twins.py` |
| [粒子回归、灰链上界和名字成本](M33.md) | `python -m stlocal verify M33`，`python tools/check_material.py`，`python tools/check_periods.py` |
| [局部相位反馈与经典可辨识性](M34.md) | `python -m stlocal verify M34`，`python tools/check_pulses.py`，`python tools/check_observers.py` |
| [端口排序与两节点覆盖上限](M35.md) | `python -m stlocal verify M35`，`python tools/check_priorities.py`，`python tools/check_support.py` |
| [多输出复用与留存价格](M36.md) | `python -m stlocal verify M36`，`python tools/check_groups.py`，`python tools/check_hindsight.py`，`python tools/check_rent.py` |
| [可逆观察器与末端读数学习](M37.md) | `python -m stlocal verify M37`，`python tools/check_observer_graphs.py`，`python tools/check_discovery.py` |
| [用可逆性冲突选择查询](M38.md) | `python -m stlocal verify M38`，`python tools/check_active.py` |
| [四个模式合成末端读数](M39.md) | `python -m stlocal verify M39`，`python tools/check_bundles.py` |
| [只用混合读数的可逆线性预测](M40.md) | `python -m stlocal verify M40`，`python tools/check_predictive.py` |
| [追问消失的线性区别](M41.md) | `python -m stlocal verify M41`，`python tools/check_dependence.py` |
| [从混合读数提取带符号的可逆换线](M42.md) | `python -m stlocal verify M42`，`python tools/check_switches.py` |
| [使相位反馈控制实际接弦](M43.md) | `python -m stlocal verify M43`，`python tools/check_chambers.py` |
| [第五轮复核与离线实验室](M44.md) | `python -m stlocal verify M44`，`python tools/check_releases.py`（完整克隆） |
| [局部物质干涉与五种场重叠值](M45.md) | `python -m stlocal verify M45`，`python tools/check_mixers.py`，`python -m stlocal.matter_overlap`，`python tools/check_overlap.py` |
| [不同进度的相干等待](M46.md) | `python -m stlocal verify M46`，`python -m stlocal.issuer_study` 和 `python tools/check_issuer.py` |
| [限制读出输入与临时换码](M47.md) | `python -m stlocal verify M47`，`python -m stlocal.rail_study` 和 `python tools/check_readout.py` |
| [只凭末端读数迁移到新装置](M48.md) | `python -m stlocal verify M48`，`python tools/check_holdout.py`，`python -m stlocal.magnitude_study` 和 `python tools/check_magnitudes.py` |
| [首解的验收与回退](M49.md) | `python -m stlocal verify M49`，`python tools/check_delivery_pair.py`。另有两套物理重放器，详见阶段说明。 |
| [在线保留与到期](M50.md) | `python -m stlocal verify M50`，`python independent/m50/audit.py` 和[逐项重放](../independent/m50/README.md) |
| [第六轮复核与离线实验室](M51.md) | `python -m stlocal verify M51`，`python tools/check_sixth.py`，`python tools/check_releases.py`（完整克隆） |
| [局部触发与首访相位](M52.md) | `python -m stlocal verify M52`，`python tools/check_detector.py` 和 `python tools/check_first_record.py` |
| [有限记录、返回时间与干涉](M53.md) | `python -m stlocal verify M53`，`python tools/check_history.py` 和 `python tools/check_returns.py` |
| [相位、接弦与反馈](M54.md) | `python -m stlocal verify M54`，`python tools/check_feedback.py` 和[单次干预](M54-splice.md) |
| [不完整读数和最少追问](M55.md) | `python -m stlocal verify M55`、`python tools/check_questions.py`、[固定问题](M55-margin.md)、[按读数追问](M55-adaptive.md)及[抽样](M55-shots.md) |
| [程序发现和后继接线](M56.md) | `python -m stlocal verify M56`、`python -m stlocal.scope_wiring`、`python tools/check_scope_bills.py`、`node tools/check_scope.cjs` |
| [有界在线记忆和保留成本](M57.md) | `python -m stlocal verify M57`、`node tools/check_finite.cjs`、`python -m stlocal.finite_price`、`python tools/check_finite_price.py` |
| [第七轮复核与离线实验室](M58.md) | `python -m stlocal verify M58`、`python tools/check_seventh.py`、`python tools/check_releases.py`（完整克隆） |
| [物质流决定快慢站长期触发比](M59.md) | `python -m stlocal verify M59`、`python tools/check_stream.py` |
| [不同事件数的相干回返与下一圈接弦](M60.md) | `python -m stlocal verify M60`、`python -m stlocal.align`、`python tools/check_return.py` |
| [由循环标记触发的内部取读](M61.md) | `python -m stlocal verify M61`、`python tools/check_observer.py`、`python -m stlocal.observer_orbit`、`python tools/check_orbits.py` |
| [从后继的局部结构预测服务资格](M62.md) | `python -m stlocal verify M62`、`node tools/check_demand.cjs`、`python tools/check_demand.py`、`python -m stlocal.port_supplement` |
| [只靠历史改变程序保留方式](M63.md) | `python -m stlocal verify M63`、`node tools/check_switch.cjs`、`python -m stlocal.burst_trial`、`node tools/check_burst.cjs` |
| [从局部读数学习可逆程序](M64.md) | `python -m stlocal verify M64`、`python tools/check_decoder.py`、`python -m stlocal.access_trial` |
| [第八轮复核与离线实验册](M65.md) | `python -m stlocal verify M65`、`python tools/check_eighth.py`、`python tools/check_releases.py`（完整克隆） |
| [隐藏取读时刻与频率的代价](M66.md) | `python -m stlocal verify M66`、`python -m stlocal.hint_trial`、`python tools/check_advice.py` |
| [观察站自行触发、接续与清理](M67.md) | `python -m stlocal verify M67`、`python -m stlocal.timing_trial`、`python tools/check_station.py` |
| [累计读数、相位和长期平均钟速](M68.md) | `python -m stlocal verify M68`、`python -m stlocal.current_trial`、`python tools/check_counts.py`、`python -m stlocal.count_chart` |
| [外移记录、弱耦合与精确恢复](M69.md) | `python -m stlocal verify M69`、`python -m stlocal.mask_trial`、`python tools/check_records.py` |
| [同一读数合约下的发现和连续交付](M70.md) | `python -m stlocal verify M70`、`python -m stlocal.scan_trial`、`python tools/check_sign_tables.py`、`node tools/check_signs.cjs` |
| [校准证书、驻留程序与身份费用](M71.md) | `python -m stlocal verify M71`、`python -m stlocal.anytime_trial`、`python tools/check_bindings.py` |
| 重建所有实验结果和页面 | `python -m stlocal run` |
| 隔离重建并比较，不覆盖当前结果 | `python tools/rebuild.py` |

`verify` 是只读操作。`run` 会改写指定结果，建议在独立副本运行。M3、M4、M5 读取冻结的 M2，M7 需要 M6 的路由轨迹。M8 读取 M1 至 M7 的既有归档并重新计算汇总。M19 再核对 M8 与 M9 至 M18 的既有证据及其交叉引用。M25 核对 M19 至 M24 的记录，重做最短长度搜索和新增见证的服务测试，生成第三份离线手册。M31 核对 M25 至 M30，并重算选择器与末尾压缩两项补测。M44 从 M31 至 M43 的档案重建实验室，重新验证 M31、混合读数门图的指定输入、接弦记录、搜索前缀和部署计价。M51 逐一检查 M0 至 M50 的归档，重算第六轮六组读数与费用。M53 对照 M52 的奇偶效应。M58 对照 M51 至 M57 的归档与 48 份输入，重做两台装置的干预、接口读数与定价。M65 对照 M58 至 M64 的归档，重算六组跨阶段读数和费用，独立脚本再核对 42 份输入。M67 读取 M66 的逐项档案及已封存的分支树。单独核对汇总阶段不会重跑全部前置实验。需要从空的 `results` 重建时，运行全部阶段。默认单进程，若有空余核心可用 `python -m stlocal verify --workers 3` 或 `python tools/rebuild.py --workers 3`。并行任务等待同批次的依赖完成。单独点名的少数阶段仍需要已经存在的前置证据。

[隔离重建脚本](../tools/rebuild.py) 创建临时目录，只带入 `stlocal` 和 `experiments`。脚本从没有结果的状态运行整个流程，逐项比较 71 份 JSON、71 份解压证据和 8 个离线页面。Python 3.12 的 CI 额外执行此检查。M29 的边界补测与依赖图核对见 [M29](M29.md)，第三种顺序的完整图重放另行运行。M28 单独核对固定的 M23 档案，另用 `test_rail.py` 重建原地压缩补测。M27 的选择器补测也可单独运行，完整命令见 [M27](M27.md)。M26 的事后接口干预在 `benchmarks`，由 `test_service.py` 单独重算。

## 3　复核 IC 原始档案

本仓库附 [精简测量表](../experiments/ic-summary.json)。它由三个已公布的 Git 文件生成。若要复核抽取过程，运行下列命令之一。完整读入时建议至少 1 GB 可用内存。

```sh
python -m stlocal.baseline --fetch
python -m stlocal.baseline --directory /path/to/archives
```

第一条只读指定提交中的三个文件。第二条使用已经下载的同名文件。文件名、来源、比较边界见 [IC 对照说明](COMPARISON.md)。成功时打印精简表的规范 JSON 摘要 `474dfadcfd7563a7681ba5694fcfb1ba6def89203a1c1cd18a2f3b21b4bd35d7`。该过程验证测量、资源恒等式和结果，未执行上游 IC 引擎。

## 4　数据格式

[检查点清单](../experiments/checkpoints.json) 记录 M0 至 M7 各标签的提交及摘要。[M19 清单](../experiments/m19.json) 接续固定 M8 至 M18，[M25 清单](../experiments/m25.json)接续固定 M19 至 M24，[M31 清单](../experiments/m31.json)固定 M25 至 M30 和六份补测文件。[M44 清单](../experiments/m44.json)固定 M31 至 M43，并补上 16 份诊断与计时及 25 份登记输入。[M51 清单](../experiments/m51.json)固定 M44 至 M50，加入本轮 72 份文件及其首次提交，其中 30 份来自独立实现。[M58 清单](../experiments/m58.json)固定 M51 至 M57 和 48 份新输入，其中含 20 份实验文件、16 份补测和 12 份主结果及解压记录。[M65 清单](../experiments/m65.json)固定 M58 至 M64 和 42 份新输入，含 20 份实验文件、10 份补测和 12 份主结果及解压记录。M0 对协议原始字节计算摘要，各阶段结果对规范 JSON 计算。规范 JSON 采用 UTF-8、键排序、紧凑分隔符、有限数字，不接受重复键。每份 JSON 中的 `raw_sha256` 针对解压后的字节，不依赖 gzip 时间戳或压缩库版本。验证还会比较重算的原始字节和归档。

| 原始文件 | 索引或内容 |
|---|---|
| `M48-transfer.json.gz` | [M48](M48.md) 的全词检验、带符号坐标和门图。采集封存在 `experiments/m48_candidates.json.gz`，补测另存 `benchmarks/M48-magnitudes.json.gz` |
| `M49-delivery.json.gz` | [M49](M49.md) 的逐程序回程、各档前缀和失败对照。候选封存在 `experiments/m49_first.json.gz`。 |
| `M52-records.json.gz` | [M52](M52.md) 的两组取样切面与 164 个装置的完整效应矩阵。首访补测另存 `benchmarks/M52-first.json`。 |
| `M53-histories.json.gz` | [M53](M53.md) 的 96 组历史、奇偶、撤销写入对照和传递日志。另有 [M53-return](M53-return.md)。 |
| `M54-feedback.json.gz` | [M54](M54.md) 的 2,560 对访问、7,680 次探测和显式输入重放。一次干预另存 `benchmarks/M54-splice.json.gz`。 |
| `M55-questions.json.gz` | [M55](M55.md) 的各条追问记录和标签对证据。自适应、固定问题集与抽样证明另见 `benchmarks/M55-*`。 |
| `M56-contracts.json.gz` | [M56](M56.md) 的主接续、搜索账单和许可范围。等价换线另见 `benchmarks/M56-wiring.json.gz`。 |
| `M57-invoices.json.gz` | [M57](M57.md) 的所有控制器账单和共有前段状态。精确最优区间和预选分布见 `benchmarks/M57-price.json.gz`。 |
| `M59-streams.json.gz` | [M59](M59.md) 的双向闭包、全部空延迟整圈、异步停止、正逆见证与失配对照。 |
| `M60-common.json.gz` | [M60](M60.md) 的三种搜索、物理地址、各分量实际动作和相干读数。另见 `benchmarks/M60-align.json.gz` 中的延迟匹配与反例。 |
| `M61-observer.json.gz` | [M61](M61.md) 的全量触发与记录分布，含 12 个极端取读见证。整机回返另见 `benchmarks/M61-orbits.json.gz`。 |
| `M62-demand.json.gz` | [M62](M62.md) 的完整物理验收、收费日志、四档预算与重排结果。补测在 `benchmarks/M62-frames.json.gz`。 |
| `M63-switching.json.gz` | [M63](M63.md) 的逐窗口账单、打包状态、区间费用和最优路径。逐请求决策与容量下界另见 `benchmarks/M63-burst.json.gz`。 |
| `M64-readout.json.gz` | [M64](M64.md) 的完整制备、程序和逐切面检查。补测见 `benchmarks/M64-access.json.gz`。 |
| `M66-advice.json.gz` | [M66](M66.md) 的观察向量、精确重叠、冲突、候选和提示分配。决策树见 `benchmarks/M66-hints.json.gz`。 |
| `M67-station.json.gz` | [M67](M67.md) 的站内门、两种次序和工作量。四套控制器与起点对照见 `benchmarks/M67-timing.json.gz`。 |
| `M68-counts.json.gz` | [M68](M68.md) 的无绕回计数、约化态、不同宽度与实际发令。补测见 `benchmarks/M68-current.json.gz`，`python -m stlocal.count_chart` 核对[静态图](counts.svg)。 |
| `M69-records.json.gz` | [M69](M69.md) 的新位矩、有限环境、访问集合和信使程序。`benchmarks/M69-masks.json.gz` 保存最短奇偶、不可分对、加权成功率和缺钟界。 |
| `M70-signs.json.gz` | [M70](M70.md) 的校准、程序、接续与费用。`benchmarks/M70-scan.json.gz` 保存新装置对照、有限表、逐站电路及阻断检查。 |
| `M71-bindings.json.gz` | [M71](M71.md) 的保留状态、账单和提示临界价。`benchmarks/M71-anytime.json.gz` 保存完整表族、停止决策及提前校准后的费用。 |
| `M65-relay.json.gz` | [M65](M65.md) 的六组复核与单页内嵌数据。 |
| `M58-observatory.json.gz` | [M58](M58.md) 的六组读数与复核记录。离线页内嵌同一份 `book`。 |
| `M51-conditions.json.gz` | [M51](M51.md) 的 6 组交叉检查。网页数据在 `M51.json` 的 `result.book`。 |
| `M50-online.json.gz` | [M50](M50.md) 的 4,050 份完整账单，原始安装器和单次轨迹重放见[说明](../independent/m50/README.md)。 |
| `M47-readout.json.gz` | [M47](M47.md) 的三种范围、多项式和门图。换码补测与计时另存 `benchmarks/M47-recode.json.gz` 和 `benchmarks/M47-time.json` |
| `M46-pulses.json.gz` | [M46](M46.md) 的双分量切面、场矩阵摘要及运行。许可器的 4 种优先策略另存 `benchmarks/M46-local.json.gz` |
| `M45-mixers.json.gz` | [M45](M45.md) 的位置、取样、传递、逐时点的场重叠和读出编号。任意等长输入的补测另存 `benchmarks/M45-overlap.json` |
| `M44-audit.json.gz` | 局部边缘概率对照的摘要、指定重放词的分子、首解和逐项费用。字段索引见 [M44](M44.md) |
| `M43-chambers.json.gz` | 方向、控制矩阵、物质位串、位置叠加、断路和连续运行的两种顺序，见 [M43](M43.md) |
| `M42-switches.json.gz` | `cases` 中有轨道、变号和账单，`programs` 存实际可逆门图，见 [M42](M42.md) |
| `M41-dependency.json.gz` | 四种策略、线性冲突修复与新门图。学习批次为 `experiments/m41_guesses.json.gz`，见 [M41](M41.md) |
| `M40-predictors.json.gz` | 混合读数模型、秩下界和算术门图。学习批次为 `experiments/m40_guesses.json.gz`，见 [M40](M40.md) |
| `M39-bundles.json.gz` | 分模式小表、寄存器、合并程序和代价。学习批次为 `experiments/m39_guesses.json.gz`，见 [M39](M39.md) |
| `M38-active.json.gz` | 主验证的状态表、成败与门图，学习批次在 `experiments/m38_guesses.json.gz`。独立复核与下界见 [M38](M38.md) |
| `M37-circuits.json.gz` | `views` 包含每个接口类别的双射、编号、逐门接线和验收，`campaign` 含 24 个驱动词上的实跑。末端学习为[单独补测](M37.md) |
| `M36-groups.json.gz` | `formula`、`routed`、`uniform` 各含前段、换新任务和调用记录。两项事后优化有各自的结果与证书，见 [M36](M36.md) |
| `M35-orders.json.gz` | `宽度/接口/引擎` 下有排序、首解、工作预算和接续。只有四输入附带新探测行，二、三输入取 M27 的原始档案 |
| `M34-pulses.json.gz` | [M34](M34.md) 的光学匹配、相位、后续接线和压力测试 |
| `M33-material.json.gz` | [M33](M33.md) 的粒子通道、灰链、名字和单独的回归记录 |
| `M32-directions.json.gz` | [M32](M32.md) 的两柱方向循环和同向反例 |
| [M2-probes.bin.gz](../results/M2-probes.bin.gz) | 各任务 `offset` 和 `count` 定位一字节一候选。零表示相容，正值是首个失败探针的一基编号 |
| [M3-traces.json.gz](../results/M3-traces.json.gz) | 单次迁移及连续任务的位、游标事件、逆序选择与读出时点 |
| [M4-orders.json.gz](../results/M4-orders.json.gz) | 因子链按长度、变换、调度保存实际门顺序 |
| [M5-probes.bin.gz](../results/M5-probes.bin.gz) | 交换对偏移后按二元掩码和候选编号排列，拒绝码同 M2 |
| [M6-routes.json.gz](../results/M6-routes.json.gz) | 每个布线和载荷的正反轨迹、站点、钟读数与包内连线 |
| [M7-ticks.json.gz](../results/M7-ticks.json.gz) | 真实轨迹中的钟事件顺序与可见度 |

后续逐例记录按 [M9](M9.md)、[M10](M10.md)、[M11](M11.md)、[M12](M12.md)、[M13](M13.md)、[M14](M14.md)、[M15](M15.md)、[M16](M16.md)、[M17](M17.md) 和 [M18](M18.md) 的首行链接定位。M19 直接从这些文件导出交互页所需的片段，[字段索引](M19.md) 给出每列含义。

例如，直接读出两次汇合的 2、1 布线的首个 FIFO 样本。

```python
import gzip
import json

with gzip.open("results/M6-routes.json.gz", "rt", encoding="utf-8") as f:
    case = json.load(f)["2-1/2"][0]
print(case["proof"]["orders"])              # 9
print(case["runs"]["fifo"]["ticks"])        # [4, 2]
```

摘要用于防止把不同版本的结果混在一起。需要检查代码来源时，请独立核对 Git 提交和阶段标签。

## 5　离线交互版

下载 [docs/relay.html](relay.html) 后离线查看第八轮实验。`python tools/check_eighth.py` 核对 42 份输入、档案和页内资料。`python tools/check_relay.py --browser /path/to/chromium` 可另查交互、读数与布局。见 [M65](M65.md)。

下载 [docs/observatory.html](observatory.html) 后离线查看第七轮实验。`python tools/check_seventh.py` 从归档核对页内资料，`python tools/check_observatory.py --browser /path/to/chromium` 可另用 Playwright 检查交互、精确读数和布局。见 [M58](M58.md)。

下载 [docs/conditions.html](conditions.html) 查看第六轮的六组交互实验。`python tools/check_conditions.py --browser /path/to/chromium` 可选用 Playwright 核对页面上的精确整数计算与不同屏宽下的操作，详见 [M51](M51.md)。

下载 [docs/laboratory.html](laboratory.html) 查看第五轮的接弦、门图、搜索和复用。`python -m stlocal verify M44` 检查结果与网页。可另用 `python tools/check_laboratory.py --browser /path/to/chromium` 运行[浏览器复核](../tools/check_laboratory.py)。范围和数据结构见 [M44](M44.md)。

下载 [docs/fieldbook.html](fieldbook.html) 查看有限环、局部钟、观察者、原生发现与复用的账单。运行 `python -m stlocal verify M31` 验证归档和页面，另可用 `python tools/check_fieldbook.py --browser /path/to/chromium` 核对浏览器读数与宽度。范围见 [M31](M31.md)。

下载 [docs/atlas.html](atlas.html) 查看第三份报告的发现、复用、回退与干涉实验。`python -m stlocal verify M25` 核对结果和网页字节。可另用 `python tools/check_atlas.py --browser /path/to/chromium` 运行[浏览器复核](../tools/check_atlas.py)。脚本遍历所有控件状态和十种窗口宽度，需要 Playwright 与本地 Chromium。具体范围见[读数说明](M25.md)。

下载 [docs/explorer.html](explorer.html) 可复查第二份报告。对应[模板](../stlocal/explorer.template.html)和[浏览器脚本](../tools/check_explorer.py)独立于首轮。下面最后一条命令需要额外安装 Playwright 并提供本地 Chromium，验证 30 组部署、270 条电路的起点与终点、16 组图事件的全部切面和 202 种光学条件，在六种宽度下分别检查明暗主题。

```sh
python -m stlocal verify M19
python -m stlocal.lab synth 3 0x96 --input 111 --target 1
python -m stlocal.lab clock --cells 0010 --gray
python tools/check_explorer.py --browser /path/to/chromium
```

下载 [docs/report.html](report.html) 后直接用浏览器打开。所有测量数据嵌在文件中，不加载远程资源。链接只有在主动点击时才导航。模板在 [stlocal/report.template.html](../stlocal/report.template.html)。`python -m stlocal run M8` 重新生成页面，`python -m stlocal verify M8` 检查页面是否与模板及数据一致。

另有可选的[浏览器测试](../tools/check_report.py)。在装有 Playwright 和本地 Chromium 的独立开发环境执行 `python tools/check_report.py --browser /path/to/chromium`。已安装 Playwright 自带浏览器时可以省略 `--browser`。检查过程在离线上下文载入页面内容，覆盖 15 种部署、36 个任务、19 个干涉条件及 6 种宽度。它不属于核心依赖或默认 CI。

## 6　核对历史标签

标签审计是可选步骤。在包含全部历史和标签的 Git 克隆中运行 `python tools/check_releases.py`。[脚本](../tools/check_releases.py) 检查 M0 至 M64 的提交、祖先关系、各标签原始结果、64 个解压数据文件、22 份补测与计时、25 份登记输入、第六轮 72 份记录、第七轮 48 份记录和第八轮 42 份记录。它另查前段决策与预测批次的提交先后，不能据此证明首次运行时间。它不连接远端。浅克隆和源码压缩包没有完整的 Git 历史，可以直接做前五节的复核。
