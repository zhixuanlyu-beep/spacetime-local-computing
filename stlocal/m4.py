"""Paired comparison with the pinned IC archives at the observable boundary."""
from hashlib import sha256
from itertools import combinations
from collections import Counter

from .baseline import SUMMARY
from .chains import bit_parallel, compile_chain, reference, transforms, width
from .components import assemble, load_library, Program
from .evidence import canonical, parse, path_for
from .logic import bit_rows
from .protocol import protocol
from .resident import Resident

IC_ID = "474dfadcfd7563a7681ba5694fcfb1ba6def89203a1c1cd18a2f3b21b4bd35d7"


def coverage(ic, lib):
    base = {k for k, (num, _) in ic["by_task"].items() if num}
    current = set(lib)
    discovery = parse(path_for("M2").read_bytes())["result"]
    # Post-hoc sensitivity only: same candidate cap, different primitive tables.
    catalog = discovery["catalog"]
    prefix = {k for k in current if catalog[k]["selected"]["rank"] < ic["by_task"][k][1]}
    examined = sum(min(r["count"], ic["by_task"][k][1]) for k, r in catalog.items())
    return {"ic": len(base), "here": len(current), "common": sorted(base & current),
            "posthoc_ic_cap": {"covered": sorted(prefix), "examined": examined,
                               "lost_ic_tasks": sorted(base - prefix)},
            "ic_only": sorted(base - current), "here_only": sorted(current - base),
            "ic_assignments": sum(v[1] for v in ic["by_task"].values()),
            "here_assignments": discovery["assignments"]}


def compare_rankings(rows):
    counts = Counter()
    for x, y in combinations(rows, 2):
        a = x["gates"] - y["gates"]
        b = min(x["ic_worst_SP"]) - min(y["ic_worst_SP"])
        if a == 0 or b == 0:
            counts["both_tie" if a == b else "one_tie"] += 1
        else:
            counts["same" if a * b > 0 else "reversed"] += 1
    return {k: counts[k] for k in ("same", "reversed", "both_tie", "one_tie")}


def paired_m4(ic, lib):
    p = assemble("shared_and", lib)
    net = p.net()
    out = []
    for bits, y, variant, policy, vector in ic["shared_and"]:
        start = net.load(p.frame(tuple(bits)))
        run = net.run(start, policy, outputs=p.outputs)
        if run.final.bits != p.frame(tuple(bits), (y,)):
            raise ValueError("M4 observable mismatch")
        out.append({"inputs": bits, "out": y, "variant": variant, "policy": policy,
                    "ic_IWAP": vector, "gates": len(p.gates), "bits": p.width,
                    "readable": run.readable})
    return out


def paired_m5(ic, lib):
    out = []
    for work, policy, strategy, reserve, xs, ys, vector in ic["selected"]:
        arch = lib["binary_08" if work == "and_A" else "copy_A"]
        prog = Program(len(xs[0]), 0, 1, arch.word, ((arch.name, arch.fingerprint),))
        machine = Resident(prog, len(xs))
        start = machine.load(tuple(map(tuple, xs)))
        end, trace, audit = machine.run(start, policy)
        actual = machine.outputs(end)
        for i, (src, y) in enumerate(zip(xs, ys, strict=True)):
            r = list(actual[i]) if work == "and_A" else [src[0], *actual[i]]
            offset = (prog.inputs + 1) * i
            if r != y or list(end.data[offset:offset + prog.inputs]) != src:
                raise ValueError("M5 data mismatch")
        if machine.run(end, policy, True)[0] != start or machine.replay(start, trace) != end:
            raise ValueError("M5 round trip")
        out.append({"work": work, "policy": policy, "ic_strategy": strategy,
                    "ic_reserve": reserve, "count": len(xs), "ic_IWAP": vector,
                    "resident": machine.resources(), "depth": audit["depth"]})
    return out


def paired_chain(n, ic, library, policies):
    expected = "".join(str(reference(n, x)) for x in bit_rows(width(n)))
    if expected != ic["outputs"]:
        raise ValueError("chain truth table mismatch")
    costs = {(tuple(r["order"]), tuple(r["flags"]), r["representation"]): r
             for r in ic["transforms"]}
    rows, programs, orders = [], [], []
    for order, flags in transforms(n):
        p, ops = compile_chain(n, order, flags, library)
        programs.append(p)
        pair = [costs[order, flags, rep] for rep in ("S", "P")]
        if not all(r["ops"] == ops for r in pair):
            raise ValueError("IR operations mismatch")
        runs = {}
        for policy in policies:
            table, run = bit_parallel(p, policy)
            if table != expected:
                raise ValueError("wrong bit-plane output")
            runs[policy] = {"order": run.order, "readable": run.readable}
        orders.append(runs)
        rows.append({"order": order, "flags": flags, "ops": ops, "bits": p.width,
                     "depth": p.net().depth, "gates": len(p.gates),
                     "ic_worst_SP": [r["worst"] for r in pair],
                     "ic_peak_SP": [r["peak"] for r in pair]})
    if 2 * len(rows) != len(ic["transforms"]):
        raise ValueError("different transform inventory")
    best = min(r["gates"] for r in rows)
    ties = [i for i, r in enumerate(rows) if r["gates"] == best]
    ic_best = min(min(r["ic_worst_SP"]) for r in rows)
    ic_ties = [i for i, r in enumerate(rows) if ic_best in r["ic_worst_SP"]]
    # Execute actual, individual tokens for direct, IC's winner and our winner.
    rechecked = sorted({0, ic_ties[0], ties[0]})
    for i in rechecked:
        p = programs[i]
        net = p.net()
        for bits, value in zip(bit_rows(p.inputs), expected, strict=True):
            start = net.load(p.frame(bits))
            for policy in policies:
                run = net.run(start, policy, outputs=p.outputs)
                if (run.final.bits != p.frame(bits, (int(value),))
                        or run.order != orders[i][policy]["order"]
                        or run.readable != orders[i][policy]["readable"]
                        or net.run(run.final, policy, backward=True).final != start):
                    raise ValueError("single case or inverse disagrees")
    return ({"size": n, "inputs": len(expected), "ones": expected.count("1"),
             "gate_min": best, "best_indices": ties, "ic_fifo_min": ic_best,
             "ic_best_indices": ic_ties, "paired_transforms": rows,
             "pairwise_ranking": compare_rankings(rows),
             "bit_plane_cases": len(expected) * len(rows) * len(policies),
             "individual_cases": len(expected) * len(rechecked) * len(policies),
             "individual_indices": rechecked}, orders)


def artifacts():
    ic = parse(SUMMARY.read_bytes())
    if sha256(canonical(ic)).hexdigest() != IC_ID:
        raise ValueError("unexpected IC archive extract")
    config = protocol()
    lib = load_library()
    result = {"ic_extract": IC_ID, "coverage": coverage(ic["m4"], lib),
              "shared_and": paired_m4(ic["m4"], lib),
              "reuse_observations": paired_m5(ic["m5"], lib), "chains": {}}
    order_streams = {}
    for n in config["chain_sizes"]:
        row, orders = paired_chain(n, ic["m7"]["chains"][str(n)], lib, config["schedules"])
        result["chains"][str(n)] = row
        order_streams[str(n)] = orders
    return result, {"M4-orders.json.gz": canonical(order_streams)}
