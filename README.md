# Spacetime Local Computing

**能否从可观察的要求出发，发现能在异步网络中执行、还原并复用的局部结构？**

本项目将这个问题拆为三个可被反例推翻的实验。第一，有限可逆规则能覆盖哪些布尔接口。第二，换任务或连续装入新数据时，哪些结构可继续使用，代价是多少。第三，连线能否改变一只钟经历的局部事件数，进而改变干涉读数。

原始动机来自 [Local Native Computing](https://github.com/zhixuanlyu-beep/local-native-computing) 和 Arrighi、Costes、Maignan 的 [Space-time reversible graph rewriting](https://arxiv.org/abs/2510.03296)。实验模型只覆盖有限情形。原论文第六节的任意长灰链、量子拓扑和引力涌现均超出首轮证据范围。

## 运行

使用 Python 3.11 或 3.12，在仓库根目录执行。

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python -m stlocal verify
```

`python -m stlocal run M1` 在本地重新生成指定报告。`python -m stlocal verify M1` 从实验定义重新计算，并严格核对归档。省略阶段名会依次处理全部已实现的阶段。

## 阅读路径

- [实验协议](docs/PROTOCOL.md) 记录模型边界、任务与比较方法。
- [预登记清单](experiments/protocol.json) 固定搜索空间、案例和预算。
- [证据台账](docs/CLAIM_LEDGER.md) 区分已复现结果、反例和待验证假设。
- [实施及后续计划](PLAN.md) 跟踪每个里程碑。
