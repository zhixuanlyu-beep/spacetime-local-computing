"""Reconstruct both M48 recodings from arithmetic bit planes and replay gates."""
from collections import Counter
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"tools"))
from check_holdout import files
from check_observer_graphs import load, require
from check_predictive import circuit
from check_switches import check_values
from transfer_model import reference


def signed_planes(basis, numeric, method):
    live = {j for _, j, _ in basis["pieces"]}
    blocks = {j: b for b in basis["blocks"] for j in b["indices"]}
    pos, columns, projected = 0, [], []
    for j in range(len(basis["rows"])):
        block = blocks[j]
        bits = block["bits"]
        pair = [numeric[pos+s*bits:pos+(s+1)*bits] for s in range(2)]
        pos += 2*bits
        count = len(columns)
        if method == "binary":
            columns.extend(xs[k] for k in range(bits) for xs in pair)
        else:
            weights = {abs(Fraction(*basis["initial"][s]))/Fraction(*block["unit"])
                       for s in block["indices"]}
            values = [[sum(bit << i for i, bit in enumerate(v)) for v in zip(*xs)] for xs in pair]
            for a in sorted(weights-{0}):
                require(a.denominator == 1, "nonintegral amplitude")
                columns.extend([int(x == a.numerator) for x in xs] for xs in values)
        if j in live and any(p[j] != [j, 1] for p in basis["moves"]):
            projected.extend(columns[count:])
    require(pos == len(numeric), "arithmetic width")
    return columns, len(projected), len(set(zip(*projected)))


def verify_cases(source, report, raw, cfg, spec):
    programs, seen = set(), set()
    selected = {k for k, v in source["cases"].items() if v["plans"]["recoded"]["status"] == "not ternary"}
    require(set(report["cases"]) == selected, "cohort")
    for key in sorted(selected):
        case = source["cases"][key]
        row = report["cases"][key]
        table, _ = reference(key, cfg)
        model = case["learners"][cfg["primary"]]["trial"]["model"]
        den = case["denominator"]
        basis = raw["bases"][case["plans"]["split"]["basis"]]
        numeric = check_values(basis, table, model)
        for method in spec["methods"]:
            columns, width, count = signed_planes(basis, numeric, method)
            for cap in spec["limits"]:
                item = row[method+str(cap)]
                if width > cap:
                    require(item == {"status": "variables"}, "limit")
                    continue
                require(item["status"] == "executed" and item["variables"] == width and
                        item["patterns"] == count and item["minimal"] == len(table), "projected domain")
                bill = item["hardware"]
                require(bill["wires"] <= cfg["limits"]["wires"] and bill["gates"] <= cfg["limits"]["events"]
                        and bill["rows_per_order"] == 2*len(table), "hardware limits")
                graph = bill["graph"]
                signature = (key, method, graph)
                if signature not in seen:
                    circuit(model, bill, columns, table, report["programs"][graph], den, bits=1)
                    seen.add(signature)
                else:
                    require(row[method+str(spec["limits"][0])] == item, "reused program")
                programs.add(graph)
        print("verified", key, len(table), flush=True)
    require(programs == set(report["programs"]), "program coverage")


def totals(old, cases, summary, label, names):
    choices, statuses = Counter(), Counter()
    gates = wires = 0
    for k in names:
        prior = old["cases"][k]["hardware"]
        price = prior["split"]
        if k not in cases:
            choices["recoded"] += 1
            price = prior["recoded"]
        else:
            option = cases[k][label]
            statuses[option["status"]] += 1
            new = option.get("hardware", price)
            diff = [new[z]-price[z] for z in ("gates", "wires")]
            if max(diff) <= 0 and min(diff) < 0:
                price = new
                choices["new"] += 1
            else:
                choices["split"] += 1
        gates += price["gates"]
        wires += price["wires"]
    require(summary["choices"] == choices and summary["stops_and_passes"] == statuses
            and summary["deployed"]["candidate"] == {"gates": gates, "wires": wires}, "policy totals")


def main():
    cfg, result, raw, sealed = files()
    source = (ROOT/"experiments/m48_magnitudes.json").read_bytes()
    spec = json.loads(source)
    summary = json.loads((ROOT/"benchmarks/M48-magnitudes.json").read_bytes())
    require(sha256(source).hexdigest() == summary["protocol"] and
            sha256((ROOT/"results/M48.json").read_bytes()).hexdigest() == spec["result_sha256"], "seals")
    report = load("benchmarks/M48-magnitudes.json.gz", summary["raw_sha256"])
    verify_cases(sealed, report, raw, cfg, spec)
    for key, names in [("finite", set(raw["cases"])-{"rational/p"}), ("novel_behaviors", result["novel"])]:
        for method in spec["methods"]:
            for cap in spec["limits"]:
                label = method+str(cap)
                totals(raw, report["cases"], summary["groups"][key][label], label, names)
    print("M48 magnitudes OK", len(report["cases"]), len(report["programs"]))


if __name__ == "__main__":
    main()
