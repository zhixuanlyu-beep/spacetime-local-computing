"""Verify M47 temporary encodings and parity recipes after the primary result."""
from argparse import ArgumentParser
from collections import Counter
import gzip
from hashlib import sha256
import json

from .boolean import checked_roles
from .components import load_library
from .edition import spec
from .evidence import canonical, check, parse, path_for
from .m39 import store
from .m40 import exported, references
from .m47 import comparisons, lift
from .mode_batch import targets
from .predictive_checks import certify
from .protocol import ROOT
from .rail_compile import check_deposit
from .rail_polynomial import fit
from .rail_recode import CAPS, STYLES, variants

PROTOCOL = "8dcf1a484f070791174c421b8e438fa42647922ba152907cd39a4a3fce14fa0f"
REPORT = ROOT/"benchmarks/M47-recode.json"
RAW = ROOT/"benchmarks/M47-recode.json.gz"


def binding():
    source = (ROOT/"experiments/m47_recode.json").read_bytes()
    check(sha256(source).hexdigest(), PROTOCOL)
    check(sha256(path_for("M47").read_bytes()).hexdigest(), parse(source)["result_sha256"])


def panel(rows, style, option):
    chosen, recipes, previous, cross = [], [], [], []
    for row, baseline in rows:
        data = row[style][option]
        chosen.append(data["hardware"])
        recipes.append(data["recipe"])
        previous.append(baseline["hardware"][style])
        cross.append(baseline["hardware"]["reachable"])
    return {"vs_same": comparisons(list(zip(chosen, previous, strict=True))),
            "vs_reachable": comparisons(list(zip(chosen, cross, strict=True))),
            "basis": dict(Counter(d["basis"] for d in recipes)),
            "parity_used": sum(bool(d["groups"]) for d in recipes),
            "peak": {k: max(r[k] for r in chosen) for k in ("gates", "wires", "temporary")},
            "parts": {k: sum(row["breakdown"][k] for row in chosen)
                      for k in ("old", "new", "controlled", "unconditional")},
            "comparison": {other: comparisons([(x, base["earlier"][other])
                                               for x, (_, base) in zip(chosen, rows, strict=True)
                                               if other in base["earlier"]])
                           for other in ("cache", "recompute", "direct")}}


def analyze():
    binding()
    old = exported("M42", "M42-switches.json.gz")["cases"]
    primary = exported("M47", "M47-readout.json.gz")["cases"]
    roles, cap = checked_roles(load_library()), spec("M47")["limits"]
    fit.cache_clear()
    bank = {name: {s: variants(case["basis"], case["output_den"], s, cap, roles) for s in STYLES}
            for name, case in old.items()}
    fit.cache_clear()
    programs, cases = {}, {}
    for name, pair in targets():
        for view, table in references(pair, cap["states"]):
            key = name+"/"+view
            designs = bank[key]
            sample = designs["simplex"]["same"]
            embedding, required = lift(sample.layout, table)
            item = {}
            for style, options in designs.items():
                data = {"prices": options["same"].prices}
                first = primary[key]["hardware"][style]
                check(data["prices"]["plain"]["direct"], [first["breakdown"]["old"], first["temporary"]])
                for j, (label, variant) in enumerate(options.items()):
                    if (variant.layout != sample.layout or not required <= set(variant.table)
                            or style == "reachable" and set(variant.table) != required):
                        raise ArithmeticError("changed domain or assignment")
                    graph = variant.graph
                    check_deposit(variant, variant.outer())
                    cost = certify(graph, roles, embedding)
                    if (cost["temporary"] > min(first["temporary"]+j, old[key]["hardware"]["temporary"])
                            or cost["gates"] > first["gates"]):
                        raise ArithmeticError("missed fallback")
                    data[label] = {"recipe": variant.recipe.report(),
                                   "hardware": store(programs, graph.program, cost)}
                item[style] = data
            cases[key] = item
    raw = canonical({"cases": cases, "programs": programs})
    groups = {}
    unique = {}
    for name in sorted(cases):
        unique.setdefault(primary[name]["behavior"], name)
    for key, names in (("all", sorted(cases)), ("distinct", sorted(unique.values())),
                       ("prior_limit", [n for n in cases if primary[n]["old_limit"]])):
        rows = [(cases[k], primary[k]) for k in names]
        groups[key] = {s: {op: panel(rows, s, op) for op in CAPS} for s in STYLES}
    report = {"protocol": PROTOCOL, "raw_sha256": sha256(raw).hexdigest(), "groups": groups}
    return report, raw


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    report, raw = analyze()
    if args.write:
        REPORT.write_text(json.dumps(report, sort_keys=True, indent=2)+"\n", encoding="utf-8")
        RAW.write_bytes(gzip.compress(raw, mtime=0))
    else:
        check(report, parse(REPORT.read_bytes()))
        if raw != gzip.decompress(RAW.read_bytes()):
            raise ValueError("different recoding evidence")
    for style, options in report["groups"]["all"].items():
        for cap, row in options.items():
            print(style, cap, row["parts"], row["vs_same"])


if __name__ == "__main__":
    main()
