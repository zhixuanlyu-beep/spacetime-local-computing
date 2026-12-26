"""M20 post-hoc stress test. Compare each paired forecast with stronger whole controls."""
import argparse
import gzip
from hashlib import sha256
import json

from .edition import spec
from .evidence import check, parse, path_for


def read():
    name = "M20-allocations.json.gz"
    p = path_for("M20")
    data = gzip.decompress((p.parent/name).read_bytes())
    check(sha256(data).hexdigest(), parse(p.read_bytes())["raw_sha256"][name])
    return parse(data)["forecast"]


def charge(record, cap, shape, placement, price, prefix):
    """Service cost, plus optional cold prefix and selected external planning price."""
    if type(price) is not int or price < 0:
        raise ValueError("the price must be a nonnegative integer")
    prior = record["prefix"] if prefix else 0
    direct = f"{cap}/direct/{placement}"
    if shape == "local":
        return prior + record["local"][direct][0]["work"]
    if shape == "cold":
        return prior + record["fixed"]["cold"][0]["work"]
    label = direct if shape == "direct" else f"{cap}/{shape}"
    choice = record["layouts"][label]["history"]
    return prior + choice["service"] + price*choice["selector"]


def control(records, cap, shape, price, seed):
    """Permit an optimistic whole-program reference to switch policy on each stream."""
    out = {}
    for prefix, kind in ((False, "suffix"), (True, "all")):
        split = charge(records["parts"], cap, shape, seed, price, prefix)
        best = min((charge(records[method], cap, policy, seed, price, prefix), method, policy)
                   for method in ("portfolio", "fused")
                   for policy in ("cold", "local", "direct", "padded", "packed"))
        out[kind] = {"saving": best[0]-split, "parts": split, "whole": best}
    return out


def stress(raw, price=1):
    limits = spec("M20")["limits"]
    rows = {}
    for name, group in raw.items():
        for cap in limits["gate_sites"]:
            for shape in limits["shapes"]:
                cases = [control(group["modules"], cap, shape, price, "id" if seed is None else seed)
                         for seed in limits["placements"]]
                floors = {k: min(c[k]["saving"] for c in cases) for k in ("suffix", "all")}
                rows[f"{name}/{cap}/{shape}"] = {"passes": min(floors.values()) > 0,
                                                 "worst_margin": floors, "placements": cases}
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--price", type=int, default=1, help="charge per external selector operation")
    parser.add_argument("--details", action="store_true", help="emit all five placements for every group")
    args = parser.parse_args()
    if args.price < 0:
        parser.error("the price must be nonnegative")
    rows = stress(read(), args.price)
    passed = {key: row["worst_margin"] for key, row in rows.items() if row["passes"]}
    result = {"posthoc": True, "price": args.price, "tested": len(rows), "passed": passed}
    if args.details:
        result["comparisons"] = rows
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
