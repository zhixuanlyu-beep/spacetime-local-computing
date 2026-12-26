"""Run a fresh small synthesis or reproduce the particle-controlled two-packet experiment."""
import argparse
from dataclasses import asdict
import json
import sys
from hashlib import sha256

from .boolean import checked_roles, diagram, validate
from .causal_clock import background
from .components import load_library
from .edition import spec
from .evidence import check, parse
from .logic import bits_of
from .m16 import observe, programs
from .m18 import experiment
from .motifs import recipes
from .protocol import ROOT
from .regions import compile_cover, cover, scan
from .synthesis import search


def substitute(width, truth, best, candidates, roles):
    """Use the sealed expanded book, never any test vectors or scores."""
    from .m21 import ORDER_BOOK
    raw = (ROOT/"experiments/m21_order_library.json").read_bytes()
    check(sha256(raw).hexdigest(), ORDER_BOOK)
    keys = parse(raw)["books"]["learned"]
    values = tuple((truth >> j) & 1 for j in range(1 << width))
    report = {"keys": keys}
    for source, order in (("ordered", tuple(range(width))), ("best_order", best)):
        graph = diagram(values, order)
        options, tally = scan(graph, roles)
        gain, chosen = cover(len(graph.nodes), options, set(keys))
        name = "mined_"+source
        if chosen:
            candidates[name] = compile_cover(graph, chosen, roles)
            check(len(candidates[name].gates)+gain, len(candidates[source].gates))
        report[source] = {"gate_saving": gain, "intervals": [asdict(c) for c in chosen],
                          "tally": tally}
    return report


def synthesize(width, truth, sample=None, target=0, include_dictionary=False, use_regions=False):
    validate(width, truth)
    if sample is not None and (not isinstance(sample, str) or len(sample) != width or set(sample)-set("01")):
        raise ValueError("输入数据必须恰好为指定宽度的二进制串")
    if type(target) is not int or target not in (0, 1):
        raise ValueError("目标初值必须为 0 或 1")
    library = load_library()
    catalog = ()
    roles = checked_roles(library)
    entry = None
    dictionary = None
    if include_dictionary:
        if width < 5:
            raise ValueError("六组件语法仅定义在 5 至 7 个输入位上")
        catalog = recipes(spec("M14"), library)
        summary, choices = search(width, (truth,), tuple(r.masks for r in catalog),
                                  tuple(len(r.program.gates) for r in catalog))
        terms = choices[truth]
        if terms:
            entry = terms[0][0]
        dictionary = {"candidates": summary["candidates"], "matches": sum(n for _, n in terms),
                      "first": asdict(entry) if entry else None}
    candidates, cost = programs(width, truth, entry, catalog, library, roles)
    if use_regions:
        cost["regions"] = substitute(width, truth, cost["best_order"], candidates, roles)
    verified = {name: observe(truth, p) for name, p in candidates.items()}
    chosen = min(candidates, key=lambda k: (verified[k]["gates"], verified[k]["scratch"], k))
    p = candidates[chosen]
    inputs = bits_of(0, width) if sample is None else tuple(map(int, sample))
    net = p.net()
    start = net.load(p.frame(inputs, (target,)))
    result = net.run(start, "fifo", outputs=p.outputs)
    observed = (truth >> int(sample or "0", 2)) & 1
    if result.final.bits != p.frame(inputs, (target ^ observed,)):
        raise ValueError("example failed output or cleanup contract")
    restored = net.run(result.final, "lifo", backward=True)
    if restored.final != start:
        raise ValueError("example failed to reverse")
    return {"width": width, "table_hex": format(truth, f"0{max(1, (1 << width)//4)}x"),
            "compile": cost, "dictionary": dictionary, "verified": verified, "chosen": chosen,
            "program": [gate.as_list() for gate in p.gates], "output_port": p.outputs[0],
            "sample": {"input": sample or "0"*width, "function": observed, "target": target,
                       "input_frame": start.bits, "output_frame": result.final.bits,
                       "restored_frame": restored.final.bits, "forward_order": result.order,
                       "reverse_order": restored.order}}


def clocks(local, gray, phase, wire, right):
    if not isinstance(local, str) or len(local) != 4 or set(local)-set("0123"):
        raise ValueError("四格粒子状态应为 0 到 3 的四个数字")
    if type(phase) is not int or phase not in (0, 2) or not all(type(v) is bool for v in (gray, wire, right)):
        raise ValueError("分析相位仅可取 0 或 π，开关必须为布尔值")
    start = background(20, tuple(map(int, local)), (0, 2, 2) if gray else ())
    report, _, traces = experiment(start, phase, wire, right=right, guard=True)
    return {"input": local, "gray": gray, "phase_pi": phase//2, "feedback": wire, "right_first": right,
            "result": report, "fired_positions": traces, "exact_recovery": True}


def table_number(value):
    return int(value, 16 if value.lower().startswith("0x") else 10)


def main(argv=None):
    parser = argparse.ArgumentParser(description="可逆局域计算 · 独立复现实验")
    tools = parser.add_subparsers(dest="command", required=True)
    synth = tools.add_parser("synth", help="按真值表合成电路，枚举输入及目标初值并回退")
    synth.add_argument("width", type=int, choices=range(1, 8), help="输入位数")
    synth.add_argument("table", type=table_number, help="十进制整数或带 0x 的十六进制真值向量")
    synth.add_argument("--input", help="示例输入，如 0101，高位在左")
    synth.add_argument("--target", type=int, choices=(0, 1), default=0, help="目标初值")
    synth.add_argument("--dictionary", action="store_true", help="另做六组件穷举，仅限 5 至 7 位")
    synth.add_argument("--regions", action="store_true", help="尝试用 M21 训练库替换决策图中的局部结构")
    clock = tools.add_parser("clock", help="局部粒子、钟与反馈回路")
    clock.add_argument("--cells", default="0010", help="从 −2 到 +1 的四格状态")
    clock.add_argument("--gray", action="store_true", help="在右侧加入含两粒子的灰链")
    clock.add_argument("--phase", choices=("0", "pi"), default="0", help="第一轮分析相位")
    clock.add_argument("--disconnect", action="store_true", help="断开反馈")
    clock.add_argument("--right-first", action="store_true", help="优先请求右侧依赖")
    args = parser.parse_args(argv)
    try:
        if args.command == "synth":
            result = synthesize(args.width, args.table, args.input, args.target, args.dictionary, args.regions)
        else:
            result = clocks(args.cells, args.gray, 2*int(args.phase == "pi"),
                            not args.disconnect, args.right_first)
    except ValueError as exc:
        parser.error(str(exc))
    json.dump(result, sys.stdout, ensure_ascii=False, indent=2)
    print()


if __name__ == "__main__":
    main()
