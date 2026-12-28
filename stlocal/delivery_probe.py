"""Inspect one first solution or a raw IC tail ID and run a custom address tape."""
from argparse import ArgumentParser
from collections import Counter
import json

from .delivery_domain import essential, generate, groups, recover
from .delivery_trials import connect_pair, desired
from .edition import spec
from .logic import bit_rows, bits_of
from .m40 import exported
from .m49 import archive
from .native_search import probe as isolated
from .selectors import gate


def select(group, truth, order, tail, adapter):
    family, mode, engine = group.split("/")
    if tail is not None:
        if family != "raw" or engine == "reversible" or type(tail) is not int or tail < 1:
            raise ValueError("tail needs a 1-based raw IC candidate")
        panel = exported("M35", "M35-orders.json.gz")["4/"+mode+"/"+engine]
        if tail > len(panel["rows"]) or panel["rows"][tail-1][0] is None:
            raise ValueError("not a successful standalone candidate")
        tree = generate(4, group)[tail-1]
        expected = panel["rows"][tail-1][0]
        if adapter:
            zero = 4+int(mode == "direct")
            tree = gate(tree, zero+1, zero, engine)
        actual = isolated(4, tree, engine, mode, tuple(bit_rows(5)), spec("M27")["limits"])
        return tree, expected, {"id": tail, "adapter": adapter, "isolated": actual[0] == expected}
    if adapter:
        raise ValueError("adapter requires a raw tail ID")
    batch = archive()[group]
    found = batch["orders"][order]["first"].get(str(truth))
    if found is None:
        raise ValueError("no first hit in that 512-candidate prefix")
    position, ident = found
    core = recover(batch["rows"][str(ident)], engine, 4)
    return core, truth, {"id": ident, "rank": position, "order": order}


def replay(group, program, truth, tape, seed):
    cfg = spec("M49")
    if not 1 <= len(tape) <= 16 or any(type(x) is not int or x not in range(16) for x in tape):
        raise ValueError("expected 1 to 16 addresses between 0 and 15")
    if type(seed) is not int or not 0 <= seed <= 7:
        raise ValueError("seed must be a three-bit integer")
    row = tuple(b for x in tape for b in bits_of(x, 4))+bits_of(seed, 3)
    target = desired(truth, row)
    net, run, units = connect_pair(group, program, len(tape))
    results = {}
    for first, second in (("fifo", "lifo"), ("lifo", "fifo")):
        bill = Counter()
        out, back = run(net, row, first, second, cfg["limits"], bill)
        results[first] = {"forward_ok": out == target, "restored": back == row, "work": dict(bill),
                          "final_state": out[-3:] if isinstance(out, tuple) else out,
                          "recovered": back[-3:] if isinstance(back, tuple) else back}
    return {"addresses": tape, "initial": row[-3:], "expected": target[-3:],
            "reference_if_forward_again": desired(truth, target)[-3:],
            "installed": units, "inverse": "events" if group.endswith("reversible") else "separate IC",
            "orders": results}


def probe(group, truth=0xa088, order="ports", tape=(0, 7, 11, 14), seed=5, tail=None, adapter=False):
    if group not in groups(spec("M49")) or order not in ("ports", "original"):
        raise ValueError("unknown group or order")
    item, target, decision = select(group, truth, order, tail, adapter)
    return {"group": group, "function": f"0x{target:04x}", "essential": essential(target, 4),
            **decision, **replay(group, item, target, tape, seed)}


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("group", choices=groups(spec("M49")))
    p.add_argument("--order", choices=("ports", "original"), default="ports")
    choice = p.add_mutually_exclusive_group()
    choice.add_argument("--truth", type=lambda v: int(v, 0), default=0xa088)
    choice.add_argument("--tail", type=int)
    p.add_argument("--adapter", action="store_true")
    p.add_argument("--seed", type=int, default=5)
    p.add_argument("--tape", type=int, nargs="+", default=[0, 7, 11, 14])
    try:
        print(json.dumps(probe(**vars(p.parse_args())), indent=2))
    except ValueError as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
