"""Reprice recorded M14 work without selecting a new controller."""
import argparse
from collections import defaultdict
from fractions import Fraction
import gzip
from hashlib import sha256
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def price(m, install, site, coin):
    """Unit price for all other local actions. Site rent is an extra price."""
    if min(install, site, coin) < 0:
        raise ValueError("prices must be nonnegative")
    e = m["events"]
    structure = sum(e.get(k, 0) for k in ("description", "emit", "witnesses", "install", "connect",
                                          "validate", "disconnect", "retire"))
    if sum(e.values()) != m["work"] or sum(e.values()) - structure != m["no_build_price"]:
        raise ValueError("inconsistent recorded counts")
    return (m["work"] + structure*(install-1) + site*m["gate_intervals"]
            + (coin-1)*e.get("coin", 0))


def reprice(count, kind, install, site, coin):
    folder = ROOT / "results"
    report = json.loads((folder / "M14.json").read_text(encoding="utf-8"))
    name = "M14-retention.json.gz"
    data = gzip.decompress((folder / name).read_bytes())
    if sha256(data).hexdigest() != report["raw_sha256"][name]:
        raise ValueError("unexpected M14 measurements")
    result = {}
    for key, group in json.loads(data).items():
        family, n, mode = key.split("/")
        if int(n) != count or kind != mode:
            continue
        prices = defaultdict(list)
        for strategy, row in group.items():
            label = "random" if strategy.startswith("random_") else strategy
            prices[label].append(price(row["metrics"], install, site, coin))
        result[family] = {k: float(sum(v) / len(v)) for k, v in prices.items()}
    if not result:
        raise ValueError("no such workload length and fault condition")
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--jobs", type=int, default=256)
    cli.add_argument("--fault", action="store_true")
    for key, default in (("install", 1), ("site", 0), ("coin", 1)):
        cli.add_argument("--" + key, type=Fraction, default=Fraction(default))
    args = cli.parse_args()
    rows = reprice(args.jobs, "fault" if args.fault else "normal", args.install, args.site, args.coin)
    print("family\t" + "\t".join(next(iter(rows.values()))))
    for family, row in rows.items():
        print(family + "\t" + "\t".join(str(v) for v in row.values()))
