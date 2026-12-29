"""Check the M62 frame algebra against locked challenges, primary logs and paid search."""
from argparse import ArgumentParser
from collections import Counter
import gzip
from hashlib import sha256
import json

from .demand_policy import search
from .demand_service import frozen
from .edition import spec
from .evidence import canonical, check, parse
from .port_algebra import potential, predict, proof, raw, representatives
from .port_challenge import PROTOCOL, registration
from .port_replay import FORECAST, challenge
from .protocol import ROOT

REPORT = ROOT/"benchmarks/M62-frames.json"
RAW = ROOT/"benchmarks/M62-frames.json.gz"


def primary():
    data = gzip.decompress((ROOT/"results/M62-demand.json.gz").read_bytes())
    check(sha256(data).hexdigest(), registration()["main_raw_sha256"])
    return parse(data)


def compare(cfg, rep, probes, services, tables):
    cases = Counter()
    errors = []
    for k, contexts in services.items():
        row = probes[int(k)-1]
        truth = row["truth"]
        info = row["open"]

        def opened(x, bit):
            i = 2*x+bit
            b = bit ^ ((truth >> x) & 1)
            if info["cost"][i] % 2:
                raise ArithmeticError("unequal standalone charges")
            return (raw(rep, b) if info["bad"] >> i & 1 else str(b), info["cost"][i]//2)

        for name, term in cfg["contexts"].items():
            physical = contexts[name]
            screen = representatives(truth, tables[name])
            for method, bad in (("port_open", info["bad"]), ("port_link", physical["bad"])):
                wrong = bool(bad & screen) != bool(physical["bad"])
                cases[method+"_wrong"] += int(wrong)
                if wrong:
                    errors.append([int(k), name, method, screen, bad, physical["bad"]])
            cases["services"] += 1
            for slot in range(64):
                forecast = predict(rep, term, truth, slot, opened)
                for policy in (0, 1):
                    actual = physical["trials"][slot >> 1][2*(slot & 1)+policy]
                    cases["calls"] += 1
                    cases["work"] += sum(forecast[2:4])
                    cases["mismatches"] += int(actual != forecast[:4])
                    if actual != forecast[:4]:
                        errors.append([int(k), name, slot, policy, forecast, actual])
    return dict(cases), errors


def report():
    cfg = spec("M62")
    domain, rows = frozen(cfg, False)
    parent = primary()
    metrics, records = challenge()
    result = {"challenge": metrics, "protocol": PROTOCOL, "forecasts": FORECAST, "engines": {}}
    data = {"challenge": records, "engines": {}}
    for engine in ("IC-S", "IC-P"):
        rep = engine[-1]
        cases = proof(rep)["cases"]
        tables = {name: potential(rep, term) for name, term in cfg["contexts"].items()}
        evidence = parent[engine]
        services = evidence["services"]
        audit, errors = compare(cfg, rep, rows[engine], services, tables)
        scores, runs = {}, {}
        amended = {**cfg, "strategies": [*cfg["strategies"], "port_open", "port_link"]}
        lookup = {"goals": domain["goals"],
                  "tables": {k: {**v, **tables[k]} for k, v in domain["tables"].items()}}
        for name in tables:
            stats, log = search(amended, engine, lookup, rows[engine], services, name)
            for p in cfg["strategies"]:
                check(log["policies"][p], evidence["runs"][name]["policies"][p])
            scores[name] = {p: {**stats["policies"][p], "robustness": stats["robustness"][p],
                                "preferred": p in stats["preferred"]} for p in ("port_open", "port_link")}
            runs[name] = {"policies": {p: log["policies"][p] for p in scores[name]},
                          "reorders": [{p: item[p] for p in scores[name]} for item in log["reorders"]]}
        result["engines"][engine] = {"local": len(cases), "moves": sum(len(v["moves"]) for v in cases.values()),
                                     "screens": tables, "primary": audit, "search": scores}
        data["engines"][engine] = {"proof": proof(rep), "errors": errors, "runs": runs}
    result["raw_sha256"] = sha256(canonical(data)).hexdigest()
    return result, data


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    summary, data = report()
    if args.write:
        RAW.write_bytes(gzip.compress(canonical(data), mtime=0))
        REPORT.write_text(json.dumps(summary, indent=2, sort_keys=True)+"\n", encoding="utf-8")
    else:
        check(summary, parse(REPORT.read_bytes()))
        if gzip.decompress(RAW.read_bytes()) != canonical(data):
            raise ArithmeticError("altered frame evidence")
    print("M62 trees", summary["challenge"])
    for engine, item in summary["engines"].items():
        print(engine, item["local"], item["moves"], item["primary"])


if __name__ == "__main__":
    main()
