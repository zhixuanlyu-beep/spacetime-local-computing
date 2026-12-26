"""Inspect a M35 first-discovery ID, prefix budget and actual continuations."""
import argparse
import gzip
from hashlib import sha256
import json

from .continuation import check_first
from .edition import spec
from .evidence import check, parse, path_for
from .logic import bit_rows
from .m35 import prior
from .native import describe
from .native_search import probe
from .ranking import candidates, ordering


def query(n, table, *, mode="wrapped", engine="IC-S", budget=64, order=None, actions=None):
    if (type(n) is not int or n not in (2, 3, 4) or type(table) is not int
            or not 0 <= table < 1 << (1 << n)):
        raise ValueError("expected a valid truth table for 2, 3 or 4 inputs")
    if ((actions is not None and (type(actions) is not int or actions < 0))
            or type(budget) is not int or budget < 0):
        raise ValueError("expected a non-negative budget")
    cfg, old = spec("M35"), spec("M27")
    if mode not in cfg["modes"] or engine not in (*cfg["engines"], "reversible"):
        raise ValueError("bad engine or boundary")
    name = "M35-orders.json.gz"
    data = gzip.decompress((path_for("M35").parent / name).read_bytes())
    check(sha256(data).hexdigest(), parse(path_for("M35").read_bytes())["raw_sha256"][name])
    item = parse(data)[f"{n}/{mode}/{engine}"]
    if order is not None and order not in item["orders"]:
        raise ValueError("unregistered order for this engine")
    trees = candidates(n, mode, engine)
    scores = (item["rows"] if n in cfg["holdout"] else
              prior(cfg)[1][f"{n}/{mode}"][engine]["rows"][:len(trees)])
    output = {"engine": engine, "mode": mode, "n": n, "table": hex(table),
              "limit": len(trees), "candidate_budget": budget if actions is None else None,
              "action_budget": actions, "orders": {}, "replayed": {}}
    for label, plan in item["orders"].items():
        if order is not None and label != order:
            continue
        if order is None and label.startswith("random_"):
            continue
        first = plan["first"].get(str(table))
        if first is None:
            output["orders"][label] = None
            continue
        pos, i = first
        seq = ordering(trees, n, mode, label)
        check(seq[pos-1], i)
        work = sum(scores[j-1][5][0]+scores[j-1][6][0] for j in seq[:pos])
        output["orders"][label] = {"rank": pos, "original_id": i, "probe_actions_to_hit": work,
                                   "within_budget": pos <= budget if actions is None else work <= actions}
        if str(i) in output["replayed"]:
            continue
        tree = trees[i-1]
        row = probe(n, tree, engine, mode, tuple(bit_rows(n+1)), old["limits"])
        check(row, scores[i-1])
        check(row[0], table)
        result = check_first(n, mode, engine, tree, table, cfg, old["limits"])
        check(result, item["services"][str(i)])
        output["replayed"][str(i)] = {
            "program": describe(tree, engine), "failed_contexts": result["failed"],
            "witnesses": {key: tests[0]["first_error"] for key, tests in result["cases"].items()
                          if tests[0]["first_error"] is not None}}
    return output


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("n", type=int, choices=(2, 3, 4))
    parser.add_argument("table", type=lambda x: int(x, 0))
    parser.add_argument("--engine", choices=("IC-S", "IC-P", "reversible"), default="IC-S")
    parser.add_argument("--mode", choices=("wrapped", "direct"), default="wrapped")
    parser.add_argument("--order", help="ports, shape, original, reverse, or random_35001 to random_35008")
    cap = parser.add_mutually_exclusive_group()
    cap.add_argument("--budget", type=int, default=64)
    cap.add_argument("--actions", type=int, help="sum of both probe schedulers, including failures")
    try:
        record = query(**vars(parser.parse_args(argv)))
    except ValueError as error:
        parser.error(str(error))
    print(json.dumps(record, indent=2))


if __name__ == "__main__":
    main()
