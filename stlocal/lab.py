"""Small synthesis, particle-controlled pulses and recovery from a chosen record."""
import argparse
from dataclasses import asdict, replace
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


def origins(one, two, ranked=False, trace=False):
    """Execute both starting cuts, then swap only their retained boundary records."""
    from .cut_memory import Audit, Window, receive, send
    from .ballot import Ballot

    seed = background(20, (0, 0, 1, 0), (0, 2, 2))
    if ranked:
        book = Ballot()
        size = book.size
    else:
        book = Window(2)
        size = 1 << book.width
    cases, starts, observations = [], [], []
    for choice in (one, two):
        if type(choice) is not int or not 0 <= choice < size:
            raise ValueError(f"编号必须在 0 至 {size-1} 之间")
        if ranked:
            prefix = book.prepare(seed, choice)
        else:
            prefix = tuple(x for bit, x in enumerate(book.sources) if choice >> bit & 1)
        start = seed
        for x in prefix:
            start = start.fire(x)
        audits = (Audit([]), Audit([]))
        end = send(start, book, 2, True, audits=audits, guard=True)
        if receive(end, book, 2, True) != start:
            raise ValueError("未恢复输入")
        starts.append(start)
        observations.append(end)
        case = {"choice": choice, "preliminary": prefix, "events": [len(a.events) for a in audits],
                "record": format(end.register, f"0{book.width}b"), "recovered": True}
        if trace:
            case["firings"] = [a.events for a in audits]
        cases.append(case)
    a, b = observations
    swapped = replace(a, register=b.register)
    return {"family_size": size, "record_bits": book.width, "cases": cases,
            "different_origins": starts[0] != starts[1], "same_graph_with_tags": a.world == b.world,
            "same_fields": (a.first, a.second) == (b.first, b.second),
            "swapping_record_recovers_second": receive(swapped, book, 2, True) == starts[1]}


def table_number(value):
    return int(value, 16 if value.lower().startswith("0x") else 10)


def echo_case(cells, gray, k, mask, quarter, link, trace=False):
    from .cut_memory import Window
    from .cut_unitary import diagnostics
    from .m23 import prelim
    from .quantum_graph import compile_cut

    if not isinstance(cells, str) or len(cells) != 4 or set(cells)-set("0123"):
        raise ValueError("四格粒子状态应为 0 到 3 的四个数字")
    if type(gray) is not bool or type(link) is not bool:
        raise ValueError("灰链和接线开关必须为布尔值")
    window = Window(k)
    if type(mask) is not int or not 0 <= mask < (1 << window.width):
        raise ValueError(f"提前触发掩码必须在 0 至 {(1 << window.width)-1} 之间")
    seed = background(max(20, 8*k+4), tuple(map(int, cells)), (0, 2, 2) if gray else ())
    start = prelim(seed, window, mask)
    circuit = compile_cut(start, window, guard=True)
    optics = diagnostics(*circuit.layouts(link), quarter)
    branches = []
    for port, p in enumerate(optics["first_port"]):
        leg = circuit.continuations[port if link else 0]
        world = leg.travel.end
        branches.append({"port": port, "probability": p, "active": world.active,
                         "vertices": len(world.ring.sites()), "second": leg.report(trace)})
    return {"input": cells, "turns": k, "wire": link, "quarter": quarter, "mask": mask,
            "record": format(circuit.register, f"0{window.width}b"), "first": circuit.first.report(trace),
            "branches": branches, "probe_quarters": [0, 1, 2, 3], "diagnostics": optics,
            "both_graph_inverses": True}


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
    origin = tools.add_parser("origin", help="比较两个初始切面，并只交换回退记录")
    origin.add_argument("first", type=table_number, help="第一个初始切面的编号")
    origin.add_argument("second", type=table_number, help="第二个初始切面的编号")
    origin.add_argument("--ranked", action="store_true", help="使用允许重复触发的前缀编号")
    origin.add_argument("--trace", action="store_true", help="列出各轮正向事件")
    echo = tools.add_parser("echo", help="保留两个端口，测接线相位与回波")
    echo.add_argument("--cells", default="0010", help="从 −2 到 +1 的四格粒子状态")
    echo.add_argument("--gray", action="store_true", help="设置右侧灰链 022")
    echo.add_argument("--turns", type=int, choices=(1, 2, 3), default=2, help="每束光的中心返回次数")
    echo.add_argument("--mask", type=table_number, default=0, help="测量前已触发的外部位置掩码")
    echo.add_argument("--quarter", type=int, choices=range(4), default=1, help="第一束分析相位，以 π/2 为单位")
    echo.add_argument("--disconnect", action="store_true", help="不让第一端口切换接线")
    echo.add_argument("--trace", action="store_true", help="包含两种推进顺序和逆过程的事件")
    args = parser.parse_args(argv)
    try:
        if args.command == "synth":
            result = synthesize(args.width, args.table, args.input, args.target, args.dictionary, args.regions)
        elif args.command == "origin":
            result = origins(args.first, args.second, args.ranked, args.trace)
        elif args.command == "echo":
            result = echo_case(args.cells, args.gray, args.turns, args.mask, args.quarter,
                               not args.disconnect, args.trace)
        else:
            result = clocks(args.cells, args.gray, 2*int(args.phase == "pi"),
                            not args.disconnect, args.right_first)
    except ValueError as exc:
        parser.error(str(exc))
    json.dump(result, sys.stdout, ensure_ascii=False, indent=2)
    print()


if __name__ == "__main__":
    main()
