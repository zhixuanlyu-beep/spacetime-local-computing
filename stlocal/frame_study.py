"""M49 proof graph and post-capture local price predictions."""
from argparse import ArgumentParser
import gzip
from hashlib import sha256
import json

from .delivery_domain import generate, sequence
from .evidence import canonical, check, parse
from .frame_cost import census, check_prices, oracle
from .frame_rules import tables, work
from .m40 import exported
from .m49 import archive, SEAL
from .protocol import ROOT

PROTOCOL = "a9e637f6392728d42ceaaabbe00fc978573e372d1744f80d29666cec58a8319e"
RAW = ROOT/"benchmarks/M49-frames.json.gz"
REPORT = ROOT/"benchmarks/M49-frames.json"


def binding():
    data = (ROOT/"experiments/m49_frames.json").read_bytes()
    check(sha256(data).hexdigest(), PROTOCOL)
    cfg = parse(data)
    check(cfg["frozen_first"], SEAL)
    raw = gzip.decompress((ROOT/"results/M49-delivery.json.gz").read_bytes())
    check(sha256(raw).hexdigest(), cfg["execution_raw"])


def analyze():
    binding()
    proof = tables(100000)
    tariff = work(proof)
    captured = archive()
    old = exported("M49", "M49-delivery.json.gz")
    details, reports = {}, {}
    for rep in ("S", "P"):
        group = "selectors/wrapped/IC-"+rep
        trial = old["groups"][group]
        batch = captured[group]
        menu = [v for items in proof[rep].values() for v in items]
        items = generate(4, group)
        predict = oracle(tariff[rep])
        rows = [predict(term) for term in items]
        check(sorted({t for t, *_ in rows}), old["semantic_only"]["truths"])
        check_prices(rows, batch, trial["tested"])
        results = {}
        for method in ("original", "ports"):
            rank = sequence(4, group, items, method)
            points = trial["comparison"]["points"][method]
            results[method] = census(rows, rank, points)
        saving = {v-s for _, _, v, s in rows}
        if len(saving) != 1:
            raise ValueError("nonconstant stream savings")
        reports[rep] = {"rates": tariff[rep], "predicted": results, "network_count": len(menu),
                        "cuts": sum(m["cuts"] for m in menu), "orders": sum(m["orders"] for m in menu),
                        "checked_probes": len(batch["rows"]), "checked_first": len(trial["tested"]),
                        "per_order_direction_saving": saving.pop()}
        details[rep] = rows
    raw = canonical({"proof": proof, "predicted": details})
    return {"protocol": PROTOCOL, "raw_sha256": sha256(raw).hexdigest(), "groups": reports}, raw


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("--write", action="store_true")
    args = p.parse_args()
    report, raw = analyze()
    if args.write:
        REPORT.write_text(json.dumps(report, indent=2, sort_keys=True)+"\n", encoding="utf-8")
        RAW.write_bytes(gzip.compress(raw, mtime=0))
    else:
        check(report, parse(REPORT.read_bytes()))
        if raw != gzip.decompress(RAW.read_bytes()):
            raise ValueError("different frame certificates")
    for rep, row in report["groups"].items():
        print(rep, row)


if __name__ == "__main__":
    main()
