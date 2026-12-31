# Spacetime Local Computing · 可逆局域计算

**如果只给出输入、允许的观察和资源上限，能找到可以保存、组合和反复执行的局部结构吗？**

[第八份报告](EIGHTH_REPORT.md) · [下载离线实验册](https://github.com/zhixuanlyu-beep/spacetime-local-computing/raw/refs/tags/M65/docs/relay.html) · [复现说明](docs/REPLICATION.md) · [后续计划](FOLLOW_UP.md) · [全部阶段](PLAN.md)

**第九轮进展**　[M66　不给取读时刻，能否共用同一份程序](docs/M66.md)。从第一次开始的 r+1 次写入恰好需要 r+1 种时刻提示，不用知道钟频率。窗口扩大后，5 位记忆的 92 个可读情形可以分成 18 组。只用单条奇偶则需要 20 组。

[M67　读数程序能由观察站自己调用吗](docs/M67.md)。标记触发写入和可逆后继，两个布局中 1,092 次读数与逻辑运行一致。共享带提前一格后，128 次调用只有 38 次在实际输入上做对。工作位仍能全部归零。

[M68　一次相位选择能否改变长期平均钟速](docs/M68.md)。带独立累计指针时，初始相位 0 与 π 的平均触发数每圈相差约 0.29289，1,024 圈时为 0.29256。[计数分布图](docs/counts.svg)同时显示两组的重叠和独立留痕后的变化。[解析证明](docs/M68-current.md)区分单次累计和多次制备的平均。

[M69　把记录送走以后](docs/M69.md)。每次都用新的空白位，即使记录很弱，初相造成的平均钟速差也会消失。借到累计钟，取回最早两位就能恢复未知态。[哪些组合足以恢复](docs/M69-masks.md)可由异或判定。若每份完整记录各有一半概率可取，长期精确恢复率为 1/3。

[M70　给三种实现相同的读数与后继](docs/M70.md)。完整校准并选择规范接线后，三者同样能一次交付 92 项。把记录先压成四位却漏掉 132 项。[逐站读取器](docs/M70-scan.md)能找到这 132 项，代价是逐站借位、通信和反算。

[M71　保存证书，还是装好的门图](docs/M71.md)。同样做完 80 份校正并拒绝 20 份，五个槽位时只留证书更省，空间够时留图更好。[提前结束校准](docs/M71-anytime.md)将新组 100 次冷装的制备降到 484 份。普通读数分布相同的装置可能需要完全不同的程序。

**第八轮结论**　[M59　快慢比还要事先规定吗](docs/M59.md)。保留环与两颗粒子，只把 `110` 换成 `101`，长期触发比从 9/8 变为 9/7。中心各走 56 次后，快站分别走了 63 和 72 次。代价是两端各加三位物质延迟，规则指定遇到 `01` 接弦。

[M60　不同步的两个分量还能干涉吗](docs/M60.md)。相同的 86 条站点指令让两种分量分别执行 84 和 78 个事件。只在第一圈隔离一位，下一圈一次接弦的概率从 0 变成 1/2。[换到延迟匹配的环](docs/M60-align.md)，同一程序能覆盖任意二进制占据，不再需要逐组搜索。

[M61　谁来决定何时取读](docs/M61.md)。一枚独立标记让观察站自己取读。首次可在第 118 至 134 次许可间发生，结果一致。观察记忆装满后可能读到多次取读的奇偶。[整机回返](docs/M61-orbits.md)表明主例有 1、2、3 位记忆时，持续向前 24 圈即可恢复全部输入。

[M62　如何预判找到的程序能接哪些后继](docs/M62.md)。只看分支会漏掉 IC-P 的 4 份失败。[局部端口规则](docs/M62-frames.md)解释了 153,600 次 IC 调用，在 732 棵新树上的预测也吻合。两种 IC 的检查费用低于逐行验证，门图没有额外收益。

[M63　学会保留什么时，请求已经变了](docs/M63.md)。每 16 次请求切换一次规则，最贵时多付 46,542。[改成逐次决定是否逐出](docs/M63-burst.md)，在 52/72 个新前缀组里降低最坏损失，但两批总费用的变化方向相反。

[M64　能从读数发现可逆程序吗](docs/M64.md)。只操作暂存与记忆就能回答 688/864 个留出问题。恰好在下一次读数能确定区分输入的 176 个问题里，这两个部位看不出区别。[可读性证明与互补读法](docs/M64-access.md)给出成立条件和反例。

[M65　重放六组实验](docs/M65.md)。在同一页对比局部事件和全环工作、可读性和预测能力、首解和接续、单段费用和长期损失。[第八份报告](EIGHTH_REPORT.md)列出仍需提供的条件。

**第七轮结论**　[探测站何时能自己写下相位信号](docs/M52.md)。零态开关下，656 组中有 88 组第一次写入就能区分输入相位。换成正负本征态各有 176 组，亮暗方向可以翻转。

[M53　把记录移出站以后](docs/M53.md)，外部仍能分辨来路。完整保留记录和只存奇偶，会改变后来粒子的干涉。一次比较中左输出从 55/64 降到 21/64。[返回时间公式](docs/M53-return.md)还能直接预测哪些历史可能出现。

[M54　输入相位能改变连接，连接能影响后来的粒子吗](docs/M54.md)。在设计的快慢环上能。首次连接被[单独改变一次](docs/M54-splice.md)后，一例中第八次粒子读数从 1 降到 0。关钟或断开反馈，后续物质差异消失。每对访问的快慢站总次数比仍为 3∶2。

[M55　只从探测站辨认装置](docs/M55.md)。120 个候选中有 96 种可区分行为。[固定问题](docs/M55-margin.md)最少 29 题，[按读数追问](docs/M55-adaptive.md)最少 9 题。每题独立制备 912 次时，这套 9 题策略的[最差成功率](docs/M55-shots.md)为 99.0281%。

[M56　把后继接线写进交付条件](docs/M56.md)。两种 IC 首次找到的 64 个独立解各只有 20 个能接齐四种后继。付费重试能补齐。只改[逻辑等价的接线](docs/M56-wiring.md)，每侧又有 24 个曾经合格的程序失效。

[M57　把保留程序的记忆也算进去](docs/M57.md)。在两批新表的 162 个条件中，整图都达到最低价，固定按间隔到期只在 43 个条件最低。读写免费时分组有 4 次优势。[精确临界价和预选代价](docs/M57-price.md)给出何时失去优势，以及看不到未来时至少可能多付多少。

[M58　重做六组检验](docs/M58.md)。单次改接后，10 站装置的两种粒子读数在第 8 次同为 25/64，到第 14 次才分开。11 站装置在第 8 次已从 1 变成 0。离线页保留两项结果，可以逐次核对。

**第六轮结论**　[相位能否被一个站读出，程序能否连续服务，保留它能否省工作](SIXTH_REPORT.md)，三项可以分别检验。先在[六组离线实验](docs/M51.md)中试着让位置记录消失，或把首解预算切换成总费用。

[换了一批请求，哪些程序值得留下](docs/M50.md)。在同一批 48 张表的 45 个条件中，固定整图按近期复用间隔到期，44 个条件比最佳分组省。唯一反例是随机表分块、容量 62。学习分组没有同时达到命中和严格节省的要求。

[首解能否连续服务](docs/M49.md)。给定 512 个共同语法候选，端口排序把覆盖从 128 张提高到 239 张。计入验收、连续服务和回退，原预算下 IC 交付 135 张，可逆门图 137 张。[独立实现](independent/m49/README.md)中的门图只计门事件，交付 141 张。两版在原生 IC 中都找到了 295 个单独通过但接续失败的程序。

[只从末端读数学习新装置](docs/M48.md)。48 个有限接口全部能精确预测并可逆执行，包括 37 种未出现过的行为。另一台装置只需 3 个有理坐标，但连续输入 0 会让概率分母每步扩大 5 倍。

[只改变概率写出](docs/M47.md)，36 个预测器各走一步的合计门数从 41,244 降到 18,092，临时换码补测降到 14,012。编译需要更长时间。若从指定初态以外进入，电路可逆也可能给出错误读数。

[一个开关分量前进，另一个等待](docs/M46.md)。两个分量可以跨越不同访问段。320 次连续运行均能换序回退。发出许可只需 n+7 个可变位，回退还要知道入口方向和已经完成的访问对数。

[把两种物质位置送到同一台局部分束器](docs/M45.md)。保留位置记录会遮住条纹，沿相邻边传回记录并撤销可以恢复。72 种固定装置下，任意两条等长输入的场重叠只可能取 −1、−1/2、0、1/2、1。长度不同有反例。

```sh
python -m stlocal.binding_probe new burst --capacity 5 --policy proof --rank
python -m stlocal.sign_probe --steps 6 --mask 9 --engine IC-S
python -m stlocal.tag_probe --steps 6 --mask 9
python -m stlocal.count_probe --steps 4 --size 4 --distribution
python -m stlocal.station_probe --visits 9 15
python -m stlocal.hint_probe --capacity 3 --cut 10
python tools/check_eighth.py
python -m stlocal.decoder_probe --capacity 2 --sector 1 --cut 4 --trace
python -m stlocal.admission_probe first uniform rapid 124 single --start 79 --length 3
python -m stlocal.demand_probe --id 14 --context nested --x 2 --y 0 --z 0
python -m stlocal.latch_probe --phase 1 --capacity 3 --reads 6
python -m stlocal.return_probe --matched
python -m stlocal.stream_probe --bits 101 --visits 56
python tools/check_seventh.py
python -m stlocal.finite_probe repeat uniform runs 62 large --method groups/no_book:lru --rate 25927/33936 --length 0
python -m stlocal.scope_probe --engine IC-S --id 100 --context right
python -m stlocal.question_probe --target 37 --adaptive 9 --samples 912 --seed 17
python -m stlocal.feedback_probe --splice --trace
python -m stlocal.history_probe 2 4 --word 4 --site 6 --clock k1 --phase 3
python -m stlocal.detector_probe 2 4 --word 8 --site 7 --switch minus
python -m stlocal.online_probe routed change 124 --job 73 --length 11
python -m stlocal.delivery_probe raw/direct/IC-S --tail 4550 --seed 1 --tape 0
python -m stlocal.holdout_probe tilted/20/off/joint --word 1011 --mask 0xfac
python -m stlocal.holdout_probe rational/p --word 0000
python -m stlocal.numerator_probe z/01/keep/none joint --mask 0x57203
python -m stlocal.issuer_probe --fringe
python -m stlocal.issuer_probe 5 6 --order first --step 20
python -m stlocal.mixer_probe 5 6 --pair 4
python -m stlocal.matter_overlap --compare z/1/off/none 0000 1001
```

**结论取决于任务。** 当任务需要从观测学习、保留隐藏信息并逐步回退时，可逆局域图有明确价值。在原生程序发现与跨任务复用上，应同时保留 IC 和整图对照。现有数据不足以支持全面替换原项目。

| 可以自己检验的问题 | 结果与范围 |
|---|---|
| 粒子能否改变哪个站先触发 | [真实接弦](docs/M43.md)在 320 次确定开关运行中有 276 次改变接弦顺序。[开关叠加](docs/M46.md)时，可在指定的共同首尾之间让两个分量进度不同 |
| 只读末端概率能否学出可回退程序 | [追问线性依赖](docs/M41.md)后 36 个接口都能精确预测。[换线](docs/M42.md)后全部能在预算内执行，[改进读出](docs/M47.md)后最多 1,096 个门、161 根线 |
| 哪种候选应先试 | [四输入附带异或的 IC-S](docs/M35.md)在前 64 个候选里可接续的表从 6 张增至 59 张。相同探测预算下是 58 张 |
| 经常复用的程序是否更省 | [多输出分组](docs/M36.md)在 9 个换新条件都命中，0 个省过整图。即使知道未来并放开静态容量，原价下至少多用 3,889 单位工作 |

也可用[第五轮实验室](docs/M44.md)试着移动粒子、更改相位、倒放门图或调整规划费用。页面内含四组实验所需的数据，无需联网。安装 Python 依赖后也能重放以下例子。

```sh
python -m stlocal.chamber_probe 5 6 --load first
python -m stlocal.chamber_probe 5 6 --load other
python -m stlocal.switch_probe z/01/keep/none joint --word 1000 --track 5
python -m stlocal.rank_probe 4 0xf0cc --order ports --actions 190656
python -m stlocal.group_probe formula 62 --task 3
```

<details>
<summary>第五轮的阶段结果与更多命令</summary>

[让相位反馈控制快站到中心的连接](docs/M43.md)。320 次连续运行都能从未对齐的切面换序回退，其中 276 次改变了接弦先后。相干叠加只在成对边界验证。长期 3∶2 来自人为安排的补偿。

[从混合读数找出可逆换线](docs/M42.md)。在原 20 万门预算内，36 个接口全部可以运行。原来超限的四个模型最多用 2,772 门、168 根线。对原有算术电路，门数与线数都下降。对能够分开制备钟模式的观察者，仍需在门和线之间选择。

[追问消失的线性区别](docs/M41.md)。只给混合末端读数，独立修正后 36 个接口都能精确预测。其中 32 个能在预算内执行，4 个 69 维模型仍超过 20 万门。

[撤去分模式传感器，只学末端的未来读数](docs/M40.md)。同一个接口需要 36,864 行确定性表，用 35 个有理线性坐标就能精确预测。但 36 项只找回 26 项，电路通常更贵。报告逐项区分维数不够、无法反推和已验证可逆。

[四张小表共同写出末端读数](docs/M39.md)。允许分别制备四种钟模式后，原来卡在学习或编译预算的 28 个接口都能精确执行。单张表最大 96 行。保留各模式的分子可以减少门数，同时增加线数，8 个小接口仍推荐直接编译。

[根据可逆性冲突选择查询](docs/M38.md)，同样从深度 3 开始，原来的 216 个接口全部找回。加入输入能选择分析相位的装置，又找回 52/72 个接口。余下 20 个都超出 512 个状态的预算，可现场比较证明下界的任意两个前缀。

[把局部观察者编译成门图](docs/M37.md)，54 类末端分布可以用 M2 的可逆材料精确写出。合取共享把合计门数从 63,008 降到 18,392。隐藏内部表后，观察深度 3 时，216 个接口有 192 个能从查询找回完整转移。

[多输出分组](docs/M36.md)在 9 个换新条件中都命中了可复用的程序，却没有省过整图。即使提前知道下一批任务并允许保留前段任意合法片段，原计价下仍多用至少 3,889 单位工作。能否省下来还取决于留存价格和选择方法。

[只改搜索顺序](docs/M35.md)，四输入附带异或接口的 IC-S 在前 64 个候选里能找到并接续 59 张表，原序为 6 张。给同样的探测交互预算仍有 58 张。完整两节点域只有 70 张，换成 IC-P 没有排序增益。

[连续运行的局部相位反馈](docs/M34.md)在 18 个留出入口上都能改变光路接线。把临时读数改成永久留存，第三次可以从接线概率看出差别，第四次只看路径就够了。固定实验设置后，经典有限状态表也能精确预测任意长驱动的末次端口分布。

[把粒子与灰链放回循环](docs/M33.md)后，可以从两段外弧的方向直接算出粒子的共同周期。36 组长程试验中粒子都能回到原位，完整名字却没有一次重复。只读黑站还有可能漏掉一整颗粒子。

[镜像双柱的持续循环](docs/M32.md)给出了一个无需外部重置的方向模型。两弧每站的长期触发比是 2∶1。把两根柱改为同向后，八站环上就能找到两个分别合法、合在一起却会形成有向环的动作。

```sh
python -m stlocal.twin_probe 2 2
python -m stlocal.twin_probe 2 2 --layout same --prefix 1 5 6 2
python -m stlocal.mirror_probe 2 2 --hidden
python -m stlocal.mirror_probe 2 2 --d 4 --free --high --cycles 14
python -m stlocal.pulse_probe 3 8 --count 4
python -m stlocal.observer_probe 100 --compare k1/0/keep/none
python -m stlocal.rank_probe 4 0xf0cc
python -m stlocal.rank_probe 2 0xc --mode direct --order original
python -m stlocal.group_probe formula 62 --task 3
python -m stlocal.rent_probe formula 62 1/2
python -m stlocal.compiled_probe --ring 3 8 --count 4
python -m stlocal.discover_probe k1/1/erase/none g 0 --material
python -m stlocal.active_probe k1/0/keep/none g
python -m stlocal.active_probe z/01/keep/none joint --pair 0 512
python -m stlocal.factor_probe z/01/keep/none joint --word 1000
python -m stlocal.predictive_probe z/01/keep/none g --gates
python -m stlocal.dependence_probe z/02/keep/none g --gates
python -m stlocal.switch_probe z/01/keep/none joint --track 5 --word 1000
python -m stlocal.chamber_probe 5 6
python -m stlocal.chamber_probe 5 6 --permanent
```

</details>

<details>
<summary>前四轮报告与已知限制</summary>

**研究入口**　[第四份综合报告](FOURTH_REPORT.md) · [下载离线实验手册](https://github.com/zhixuanlyu-beep/spacetime-local-computing/raw/refs/tags/M31/docs/fieldbook.html) · [手册用法和失败前缀](docs/M31.md) · [后续计划](FOLLOW_UP.md) · [阶段记录](PLAN.md)

[有限环的方向余量](docs/M30.md) · [尺度预测与短环反例](docs/M29.md) · [观察者需要几位](docs/M28.md) · [原生搜索与反例](docs/M27.md) · [学习片段的实际部署](docs/M26.md) · [第三份综合报告](THIRD_REPORT.md) · [自己试一张表或一组粒子](docs/M19.md)

[四步覆盖](docs/M25.md) · [可变图相干反馈](docs/M24.md) · [回退需要几位](docs/M23.md) · [IC 配对](docs/M22.md) · [自动提取局部结构](docs/M21.md) · [部署与回收](docs/M20.md) · [第二份报告](SECOND_REPORT.md)

- 三输入、附带异或接口、各试 9,155 个候选时，可逆图可接续 75 张表，IC-S 为 32 张，IC-P 为 5 张。把 IC 搜索改成组合选择器并允许更多内部节点，两种编码都达到 140 张。只有在具体的材料、接口与预算下才能比较覆盖。
- 输入是完整真值表且任务宽度不超过七位时，可以从局域门自动合成可回退的图。两类通用编译器覆盖本轮全部 75 个样本。只允许六个预制子图时覆盖 45 个。
- 从训练电路自动提取三输入局部结构后，20 个新公式中有 12 个选序电路变短，44 张随机表没有变化。训练和全图变量选序另计。
- 把学习库直接部署在另一组 32 张六输入表上，按前段预测保留片段。31 门位下的换新公式共用 80,821 单位工作，择短整图为 62,704。2,016 次命中全部来自普通节点。统一取反接口可以让学习片段也命中，计入接线和控制后仍多花 256。
- 先尝试保留整图。相同门位上限下，每组处理 256 个任务，择短整图在 15 个条件中的 13 个稳定少做工作。另两组的结果随槽位分配变化。更换任务但继续使用相同的两个小组件时，31 门位上预装组件能节省工作。计入选择的单价提高后，优势消失。
- 在中心点自身两次返回之间，改变一个粒子位可以让钟口的真实触发数从 2∶2 变成 4∶2。改变分析相位后，接通反馈的 512 对样本全部改变第二轮接线，断线为 0 对。膨胀边规则、钟和光学操作由人指定。
- 每轮中心返回 4、5、6、7、8、10、12 次时，七个留出尺度的 448 组大环输入全部符合逐站预测。缩短环后，230 组的钟口读数仍对，总事件数却变了。四态钟还会把相差整圈的更新隐藏起来。
- 在同一单柱规则下，短环每完成一次接柱返回，外弧就少一条反向边。新公式用两侧需求的最大值预测每站工作，解释了上述差异。2,688 组穷举和 104 组长序列均预测到完成或停止的位置。暂停接柱不能补充余量。
- 单看带时间标签的末态图和全部光场，仍可能有 20,020 个不同的起点。对这组有限切面，多保留 15 位恰好能全部恢复。用 `python -m stlocal.lab origin 0 20019 --ranked` 实际交换两个起点的记录。
- 在这 20,020 个起点上，观察者逐站读回方向，无论保存 20 位还是压缩到 15 位，每程都要 1,136 跳。提早算编号增加 15 位工作空间。延后压缩可以复用原来的线，分臂方案需要 21,518 个多控翻转。
- 同时保留两种接线后，300 个双端口设置都能继续，其中 126 个要扩大观察区。给接通分支加相位再倒放，可以区分相干与混合。试试 `python -m stlocal.lab echo --gray --quarter 1`。

首轮在有限可逆端口图上找到了 34 个组件，组成三个新任务。全加器连续处理 16 份输入时，一张驻留图只布置 20 个门，16 张并列图需要 320 个。两种方式都执行 320 次门事件。驻留图的因果深度更高。

**建议保留可逆图与 IC 两条实验线。** 可逆图适合逐步回退、检查隐藏信息和计算复用成本。对相同的 3,520 个候选，IC 的两种编码与可逆图都找到了全部 16 张二输入表及 199 张三输入表。把共同语法从三条指令放宽到四条，剩下 57 张表全部补齐。每种实现合计通过 816 批服务。换规则在训练时减少了门数，三个留出组合的门数却都增加了。

[首轮研究报告](REPORT.md) · [首轮离线版](https://github.com/zhixuanlyu-beep/spacetime-local-computing/raw/refs/tags/M8/docs/report.html) · [证据台账](docs/CLAIM_LEDGER.md) · [路线图](PLAN.md) · [持续集成](https://github.com/zhixuanlyu-beep/spacetime-local-computing/actions/workflows/audit.yml)

</details>

## 从原项目延续什么

沿用 [Local Native Computing 的研究路线](https://github.com/zhixuanlyu-beep/local-native-computing/blob/168f4f2db34e620d4eb74e74ee66a5b9043aa253/docs/RESEARCH_FRAMEWORK.md)，先声明观测，再限制局部材料，执行、读出并保存有证据的结构。首轮聚焦**发现与复用**。原项目的完整编译器和程序激活协议没有迁移。

| 研究问题 | 可运行的实验 | 主要边界 |
|---|---|---|
| 哪个输出已经稳定 | [M1 局部令牌与因果切面](stlocal/net.py) | 固定有限接线，正反两向检查 |
| 给出真值表能找到什么 | [M2 枚举与反例](stlocal/search.py) | 最多四条线、四个门 |
| 换输入或任务后能留下什么 | [M3 组件与驻留复用](docs/REUSE.md) | 组合接线由人指定，输入预装 |
| 与 IC 的结果有多一致 | [M4 可见接口与因子链](docs/COMPARISON.md) | 固定档案，计费单位不同 |
| 换一条规则能降低成本吗 | [M5 三位交换搜索](stlocal/m5.py) | 训练 16 个函数，留出三个组合 |
| 连线如何影响局部钟 | [M6 路由与可逆缓冲](docs/ROUTING.md) | 每臂一或两个站点，最多四次汇合 |
| 什么时候能看见条纹 | [M7 四态钟与环境](docs/INTERFERENCE.md) | 16 维幺正模型，拓扑作经典控制 |
| 结论对搜索顺序是否敏感 | [M8 汇总与顺序分析](REPORT.md) | 标明事后分析，保留失败结果 |

## 第二轮与后续验证

| 问题 | 机制与证据 |
|---|---|
| 改用可逆规则能否改善发现 | [M9 配平搜索与迁移](docs/M9.md) · [M15 从观测到组合](docs/M15.md) · [M16 同门集对照](docs/M16.md) |
| 成本受哪种边界影响 | [M14 局部留存与控制器回退](docs/M14.md) · [M17 子图、整图和放置](docs/M17.md) |
| 接线能否受相位控制 | [M10 确定端口](docs/M10.md) · [M12 内部观察者](docs/M12.md) · [M13 有限接线叠加](docs/M13.md) |
| 论文示例能否产生不同钟速 | [M11 图示转录和反例](docs/M11.md) · [M18 粒子触发的局部钟](docs/M18.md) |

时空方向受 Arrighi、Costes、Maignan 的 [Space-time reversible graph rewriting](https://arxiv.org/abs/2510.03296) 启发。这里仅构造有限模型，未复现第六节的完整动力学。模型使用局部使能条件，调度顺序不充当物理时间。量子振幅、内部钟和分束器是给定结构，未导出引力。

## 运行

Python 3.11 或 3.12。下载仓库后在根目录执行。安装依赖后，常规验证可离线运行。

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python -m stlocal verify
```

也可以直接合成一张新真值表，或指定中央四格粒子运行两轮钟实验。下面第一条计算三输入奇偶，目标初值为 1，输入为 111，输出目标为 0。第二条用 M21 学习库替换两个区间，得到 8 门实现。后两条只改变反馈线的连接。详见[命令与读数](docs/M19.md)。

```sh
python -m stlocal.lab synth 3 0x96 --input 111 --target 1
python -m stlocal.lab synth 6 0x0400400008008000 --regions --input 001111 --target 1
python -m stlocal.lab clock --cells 0010 --gray
python -m stlocal.lab clock --cells 0010 --gray --disconnect
```

用自己的两组表[比较常驻和整图的成本](docs/M26.md)。

```sh
python -m stlocal.try_service 6 --prefix 0x00ffed12ffffffff --test 0x0000408000008040 --sites 31
```

用同一张表[重放不同生成器找到的程序](docs/M27.md)，或查看单独读出成功、接入下游后失败的例子。

```sh
python -m stlocal.native_probe 3 0xca --context xor --input 11111
python -m stlocal.native_probe 2 0xc --mode direct --context and --input 0001
```

用同一末态[交换记录或断开链路](docs/M28.md)，观察逆演化到达哪个起点、已完成的步骤能否撤销。

```sh
python -m stlocal.rail_probe --origin 0 --swap 20019
python -m stlocal.rail_probe --mode raw --origin 14 --blocked 0
```

用同样的图[移动钟口或改变环长](docs/M29.md)。第二条显示周期坐标如何对齐，第三条展示钟相同而总事件数改变的短环。

```sh
python -m stlocal.scale_probe 6 --setting equal_inner
python -m stlocal.scale_probe 2 --radius 13 --seam --quarter 2
python -m stlocal.scale_probe 2 --radius 3 --center 0
```

[预测短环能走多远](docs/M30.md)。第一条先接柱、停一次、再次接柱。第二条让移动粒子控制切换。

```sh
python -m stlocal.ring_probe 3 1 --levels 101
python -m stlocal.ring_probe 5 15 --center 0
```

想看一个实际的发现过程，可以重放 AND 的空程序与首个通过的候选。

```sh
python -m stlocal.probe binary_08 0
python -m stlocal.probe binary_08 10
```

0 号候选在第七个探针失败。输入与目标为 `110`，应得 `111`，实际仍为 `110`。10 号候选使用一个 CCX，保留两个输入并按 AND 的结果翻转第三位。

八份手册都能下载后用浏览器离线打开。GitHub 的文件页只显示源码。

- [第八轮](docs/relay.html) 对比实际触发、下一圈接弦与局部观察，换后继、请求和取读权限。见[第八份报告](EIGHTH_REPORT.md)。
- [第七轮](docs/observatory.html)（[第七份报告](SEVENTH_REPORT.md)） 可以逐次核对写入和记录处置，干预第一对接弦，选两个装置寻找区分题，换后继的接线或调节记忆读写价。
- [第六轮](docs/conditions.html) 可以改变局部读出相位、选择异步切面、按二进制输入计算精确概率，查找可交付目标，比较指定策略和事后最低价。
- [第五轮](docs/laboratory.html) 可以对照物质、接弦与相位，实际运行可逆预测器，检查搜索前缀与部署成本。
- [第四轮](docs/fieldbook.html) 可以翻转短环外边、逐步查看受阻位置、调节钟口、比较记录和查询每一笔部署成本。
- [第三轮](docs/atlas.html) 可以逐表查看最短程序、改变保留价格、回放切面编号和比较相干回波。
- [第二轮](docs/explorer.html) 可以切换放置、逐门执行、逐事件回放图和移动路径记录。
- [首轮](docs/report.html) 保留 36 个任务与 19 组干涉对照。

## 复核证据

- [M0 实验协议](docs/PROTOCOL.md) 和[冻结清单](experiments/protocol.json) 给出输入、预算与判定准则。
- `python -m stlocal verify` 重新计算 M1 至 M71 的 Python 实验，核对 JSON、解压后的原始记录与离线报告。`python -m stlocal run` 会重建这些文件。
- 另可重建[首解交付](independent/m49/README.md)和[在线驻留](independent/m50/README.md)的独立实验。使用 Node.js 18 以上版本，无需安装额外依赖。可运行 `node independent/m49/run.cjs direct/IC-S 4550` 检查首个失败。
- [复现指南](docs/REPLICATION.md) 说明如何从三份原始 IC 档案重建精简表、检查个别阶段及验证浏览器读数。
- [阶段标签](https://github.com/zhixuanlyu-beep/spacetime-local-computing/tags) 保留 M0 至 M71 的代码和证据。八份综合报告分别对应 `M8`、`M19`、`M25`、`M31`、`M44`、`M51`、`M58`、`M65`，`main` 是最近已推送阶段。
