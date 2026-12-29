"""Inspect one verified M56 contract or compare two physically different consumer wirings."""
from argparse import ArgumentParser
import json

from .edition import spec
from .logic import bits_of
from .scope_grammar import lower, ordered
from .scope_service import service
from .scope_wiring import restore


def describe(row, x, y, z):
    index = 2*x+y
    observations = row["trials"][index][2*z:2*z+2]

    def show(value):
        return f"{value:06b}" if type(value) is int else value

    return {"passes_every_row": not row["bad"], "failed_rows": f"0x{row['bad']:08x}",
            "observation": [{"schedule": order, "result": show(out), "return": show(back),
                             "forward_events": fw, "return_events": rev}
                            for order, (out, back, fw, rev) in zip(("fifo", "lifo"), observations,
                                                                   strict=True)]}


def wiring(engine, pos, name, x, y, z):
    cfg = spec("M56")
    if pos not in range(1, 257) or x not in range(16) or y not in (0, 1) or z not in (0, 1):
        raise ValueError("expected an ID in 1..256 and address and bit values in range")
    standalone, _, _ = restore()
    info = standalone[engine][pos-1]
    src = ordered(cfg)[pos-1]
    if info["truth"] is None:
        return {"candidate": src.key, "failed_standalone": info["status"]}
    program, truth = lower(src, engine), info["truth"]
    Y = y ^ (truth >> x & 1)
    a, b, _, d = bits_of(x, 4)
    h = {"tap": Y, "left": Y & (1-a), "right": a & Y, "choose": b if Y else d}[name]
    answer = {"candidate": src.key, "truth": f"0x{truth:04x}", "consumer": name,
              "input": f"{x:04b}{y}{z}", "expected": f"{x:04b}{Y}{z ^ h}",
              "noncanonical": bool(info["open"]["bad"] >> (2*x+y) & 1)}
    for dual in ([False, True] if name in ("left", "right") else [False]):
        row = service(engine, program, truth, name, cfg["limits"], dual=dual)
        answer["dual" if dual else "original"] = describe(row, x, y, z)
    return answer


def contract(engine, policy, demand, target, quarter):
    cfg = spec("M56")
    if target not in range(65536) or quarter not in range(1, 5):
        raise ValueError("expected a 16-bit truth table and a quarter in 1..4")
    _, physical, _ = restore()
    record = physical[engine]["logs"][demand][policy]
    prefix = record["prefixes"][quarter-1]
    if target in prefix["delivered"]:
        manifest = record["manifest"][str(target)]
    elif target in prefix["missed"]:
        manifest = None
    else:
        raise ValueError("target is outside the selected finite tasks")
    rows = [row for row in record["rows"] if row["truth"] == target and row["end"] <= prefix["cap"]]
    return {"required": cfg["requests"][demand], "truth": f"0x{target:04x}",
            "work_cap": prefix["cap"], "spent": prefix["spent"], "halt": prefix["halt"],
            "delivered": manifest, "paid_candidates": rows}


def main():
    cfg = spec("M56")
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--engine", choices=cfg["engines"], default="IC-S")
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--id", type=int)
    selection.add_argument("--target", type=lambda s: int(s, 0))
    parser.add_argument("--context", choices=cfg["contexts"], default="right")
    parser.add_argument("--x", type=int, default=1)
    parser.add_argument("--y", type=int, choices=(0, 1), default=1)
    parser.add_argument("--z", type=int, choices=(0, 1), default=1)
    parser.add_argument("--demand", choices=cfg["requests"], default="all")
    parser.add_argument("--policy", choices=cfg["strategies"], default="learn")
    parser.add_argument("--quarter", type=int, choices=range(1, 5), default=4)
    args = parser.parse_args()
    try:
        if args.target is None:
            result = wiring(args.engine, 100 if args.id is None else args.id,
                            args.context, args.x, args.y, args.z)
        else:
            result = contract(args.engine, args.policy, args.demand, args.target, args.quarter)
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
