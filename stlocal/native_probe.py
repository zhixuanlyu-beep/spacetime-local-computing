"""Run a particular M27 first witness, including its downstream connection."""
import argparse
import gzip
from hashlib import sha256
import json

from .edition import spec
from .evidence import check, parse
from .logic import Gate, bit_rows
from .native import NativeIC, reversible
from .paired import expected
from .selectors import RAW, SUMMARY, primary


def evaluate(n, mode, engine, tree, context, sample):
    if engine == "reversible":
        program = reversible(n, tuple(map(Gate.parse, tree)), mode, context)
        net = program.net()
        start = net.load(program.frame(sample[:n], sample[n:]))
        end = net.run(start)
        recovered = net.run(end.final, "lifo", backward=True)
        if recovered.final != start:
            raise ValueError("未恢复原始输入与边位置")
        out = end.final.bits
        check(out[n:n+program.scratch], (0,)*program.scratch)
        undo = recovered.final.bits
        return out[:n]+out[n+program.scratch:], undo[:n]+undo[n+program.scratch:], len(end.order)
    graph = NativeIC(n, tree, engine[-1], mode, context)
    observed = graph.run(sample)
    reverse = NativeIC(n, tree, engine[-1], mode, context, True)
    recovered = reverse.run(observed.outputs, policy="lifo")
    return observed.outputs, recovered.outputs, observed.interactions


def query(n, table, mode="wrapped", context="alone", bits=None):
    cfg = spec("M27")
    if (type(n) is not int or n not in cfg["widths"] or type(table) is not int
            or not 0 <= table < 1 << (1 << n) or mode not in cfg["modes"]
            or context not in cfg["limits"]["contexts"]):
        raise ValueError("选择二或三输入的完整真值表和已登记的边界")
    ctx = context if context != "alone" else None
    width = n+1+int(bool(ctx))
    if bits is not None and (not isinstance(bits, str) or len(bits) != width or set(bits)-set("01")):
        raise ValueError(f"输入串应含 {width} 个二进制数字，包括所有目标初值")
    samples = (tuple(map(int, bits)),) if bits else tuple(bit_rows(width))
    ref, archive = primary()
    key = f"{n}/{mode}"
    quota = max(cfg["limits"]["budgets"][str(n)])
    blob = gzip.decompress(RAW.read_bytes())
    records = parse(SUMMARY.read_bytes())
    check(sha256(blob).hexdigest(), records["raw_sha256"])
    sup = parse(blob)[key]
    results = {}
    for method, data in (("native", archive[key]), ("selectors", sup)):
        for engine in cfg["engines"]:
            if engine not in data:
                continue
            name = method+"/"+engine
            item = data[engine]["first"].get(str(table))
            if item is None:
                results[name] = None
                continue
            if method == "native":
                panel = ref["panels"][key][engine]
                rank = panel["discovery"]["first"][table]
            else:
                panel = records["panels"][key][engine]
                rank = next(i for i, r in enumerate(data[engine]["rows"], 1) if r[0] == table)
            row = {"rank": rank, "within_budget": rank <= quota, "core": item["core"],
                   "all_contexts_passed": table in panel["service"]["served"],
                   "probes": len(samples), "failures": 0}
            for x in samples:
                want = expected(n, table, x, ctx)
                observed, recovered, count = evaluate(n, mode, engine, item["core"], ctx, x)
                failed = observed != want or recovered != x
                row["failures"] += int(failed)
                if "example" not in row or failed and row["failures"] == 1:
                    row["example"] = {"input": x, "expected": want, "actual": observed,
                                      "restored": recovered, "forward_steps": count}
            results[name] = row
    return {"inputs": n, "table": hex(table), "paired_budget": quota,
            "mode": mode, "context": context, "methods": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("width", type=int)
    parser.add_argument("table", type=lambda x: int(x, 0))
    parser.add_argument("--mode", choices=["wrapped", "direct"], default="wrapped")
    parser.add_argument("--context", choices=["alone", "and", "xor"], default="alone")
    parser.add_argument("--input", help="source bits followed by dirty targets")
    args = parser.parse_args()
    try:
        data = query(args.width, args.table, args.mode, args.context, args.input)
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(data, indent=2))


if __name__ == "__main__":
    main()
