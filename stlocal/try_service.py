"""Run two custom task lists with the M26 selector and actual resident graphs."""
import argparse
from hashlib import sha256
import json

from .billing import exercise, run
from .boolean import checked_roles, validate
from .components import load_library
from .edition import spec
from .evidence import check, parse
from .forecast import compile_table, Catalog
from .m21 import ORDER_BOOK
from .m26 import check_pairing
from .protocol import ROOT


def trial(width, before, after, sites=31, price=1, repetitions=8):
    """Each suffix table is requested four times as often as its prefix peer."""
    if not (type(width) is int and 2 <= width <= 6 and 1 <= len(before) <= 8
            and len(before) == len(after) and type(sites) is int and 1 <= sites <= 512
            and type(price) is int and price >= 0 and type(repetitions) is int
            and 1 <= repetitions <= 16):
        raise ValueError("请给出 2 至 6 位输入、等长的两组 1 至 8 张表、1 至 512 个门位、非负单价和 1 至 16 次前段重复")
    src = (ROOT/"experiments/m21_order_library.json").read_bytes()
    check(sha256(src).hexdigest(), ORDER_BOOK)
    books = parse(src)["books"]
    books = {k: books[k] for k in spec("M26")["books"]}
    roles = checked_roles(load_library())
    size = len(before)*repetitions
    limits = {**spec("M26")["limits"], "width": width, "functions_per_half": len(before),
              "capacity": [sites], "prefix": size, "test": 4*size}
    methods = {}

    def compile_group(tables):
        rows = []
        for truth in tables:
            validate(width, truth)
            # Constants and projections have no internal BDD node to split.
            columns = [sum((x >> j & 1) << x for x in range(1 << width)) for j in range(width)]
            mask = (1 << (1 << width))-1
            if truth in (0, mask) or truth in columns or (truth ^ mask) in columns:
                raise ValueError("常量和单线投影没有可分段的决策节点")
            forms, observations = compile_table(width, truth, roles, books)
            rows.append({"truth": hex(truth), "gates": observations["covers"]["learned"]["gates"],
                         "saved": observations["covers"]["learned"]["saved"],
                         "regions": [c["key"] for c in observations["covers"]["learned"]["regions"]]})
            for key, blocks in forms.items():
                if key not in methods:
                    methods[key] = Catalog(key)
                methods[key].add(width, truth, blocks)
        return rows

    prior = compile_group(before)
    fixed = {k: m.decide(limits) for k, m in methods.items()}
    catalogs = {k: tuple(m.recipes) for k, m in methods.items()}
    cfg = {"methods": list(methods), "limits": {**limits, "cell_span": {k: 512 for k in methods}}}
    prefix = {k: run(m.stream(limits, prefix=True), catalogs[k], cfg, ()) for k, m in methods.items()}
    check_pairing({k: [r] for k, r in prefix.items()}, books)
    test = compile_group(after)
    service = {k: exercise(m, catalogs[k], fixed[k], limits, cfg, True) for k, m in methods.items()}
    check_pairing({k: r["runs"] for k, r in service.items()}, books)
    scores = {}
    for key, batch in service.items():
        ref = batch["policies"][str(sites)]["history"]
        data = batch["runs"][ref["run"]]
        bill, actual = data["audit"], data["measured"]
        paid = bill["billed"]+price*ref["selector"]
        scores[key] = {"prefix": prefix[key]["audit"]["billed"], "test_cold": batch["runs"][0]["audit"]["billed"],
                       "test_history": paid, "total_history": prefix[key]["audit"]["billed"]+paid,
                       "selection": price*ref["selector"], "retained_sites": actual["sites"],
                       "calls": actual["calls"], "hits": actual["hits"],
                       "macro_forward_hits": bill["categories"].get("macro_forward_hits", 0),
                       "macro_cleanup_hits": bill["categories"].get("macro_cleanup_hits", 0)}
    return {"width": width, "capacity": sites, "selector_price": price,
            "prefix_tables": prior, "test_tables": test, "prefix_jobs": size,
            "test_jobs": size*4, "tariff": "M26 ready library, excludes training and compilation",
            "methods": scores}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("width", type=int)
    for key in ("prefix", "test"):
        parser.add_argument("--"+key, required=True, type=lambda x: int(x, 0), nargs="+")
    parser.add_argument("--sites", type=int, default=31)
    parser.add_argument("--price", type=int, default=1)
    parser.add_argument("--repetitions", type=int, default=8)
    args = parser.parse_args()
    try:
        data = trial(args.width, args.prefix, args.test, args.sites, args.price, args.repetitions)
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(data, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
