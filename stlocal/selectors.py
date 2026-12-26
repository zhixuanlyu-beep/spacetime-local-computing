"""Post-hoc M27 controls. Keep primary ranks and rejected contexts unchanged."""
import argparse
from collections import Counter
import gzip
from hashlib import sha256
from itertools import product
import json

from .edition import spec
from .evidence import canonical, check, parse, path_for
from .interaction import G
from .logic import bit_rows
from .native import NativeIC, population
from .native_search import classify, probe
from .native_service import serve
from .paired import expected
from .protocol import ROOT

PROTOCOL = "e94970b02f194373ab0e1b76d81aad535ebbbec4320372400c4585246919115a"
SUMMARY = ROOT/"benchmarks/M27-selectors.json"
RAW = ROOT/"benchmarks/M27-selectors.json.gz"


def primary():
    registration = (ROOT/"experiments/m27_selectors.json").read_bytes()
    check(sha256(registration).hexdigest(), PROTOCOL)
    doc = parse(path_for("M27").read_bytes())
    name = "M27-native.json.gz"
    data = gzip.decompress((ROOT/"results"/name).read_bytes())
    check(sha256(data).hexdigest(), doc["raw_sha256"][name])
    check(doc["raw_sha256"][name], parse(registration)["prior_raw"])
    return doc["result"], parse(data)


def expressions(m):
    yield from range(m)
    yield from product(range(m), repeat=3)
    for where in range(3):
        for word in product(range(m), repeat=5):
            yield word[:where]+(word[where:where+3],)+word[where+3:]


def interpret(term, symbols):
    if type(term) is int:
        return symbols[term]
    condition, yes, no = term
    return interpret(yes if interpret(condition, symbols) else no, symbols)


def reference(term, samples, wrapped):
    bits = []
    for sample in samples:
        x = sample[:-1] if wrapped else sample
        b = interpret(term, x+(0, 1))
        bits.append(str((sample[-1] ^ b) if wrapped else b))
    return "".join(bits)


def gate(control, yes, no, engine):
    menu = G, 0, yes, no
    if engine == "IC-S":
        return G, 1, control, menu
    if engine == "IC-P":
        return G, 1, control, (G, 0, menu, None)
    raise ValueError("unknown IC engine")


def lower(term, engine):
    if type(term) is int:
        return term
    return gate(*(lower(child, engine) for child in term), engine)


def panel(n, mode, engine, source, cfg):
    limits = cfg["limits"]
    budgets = limits["budgets"][str(n)]
    cap = max(budgets)
    m = n+2+int(mode == "direct")
    one = m+m**3
    samples = tuple(bit_rows(n+1))
    found, simulated = {}, {}
    counts, failures = Counter(), Counter()
    rows = []
    for rank, term in enumerate(expressions(m), 1):
        wanted = reference(term, samples, mode == "wrapped")
        truth = classify(n, [wanted, wanted])[0]
        if truth is not None:
            simulated.setdefault(truth, rank)
        if rank > cap:
            continue
        tree = lower(term, engine)
        row = probe(n, tree, engine, mode, samples, limits)
        rows.append(row)
        counts["initial_cells"] += row[2]
        counts["fifo_interactions"] += row[5][0]
        counts["lifo_interactions"] += row[6][0]
        if row[3] != wanted or row[4] != wanted:
            failures["semantic_mismatch"] += 1
        if row[0] is not None:
            found.setdefault(row[0], (rank, tree))
        else:
            failures[row[1]] += 1
    check(rank, m+m**3+3*m**5)
    check(len(rows), cap)
    witnesses = {t: tree for t, (_, tree) in found.items()}
    service, examples = serve(n, mode, engine, witnesses, cfg)
    reference_ranks = source["reversible"]["discovery"]["first"]
    native = source[engine]["discovery"]["first"]
    valid = set(service["served"])
    curves = {}
    for k in sorted({*budgets, one}):
        tables = {t for t, (i, _) in found.items() if i <= k}
        rev = {t for t, i in enumerate(reference_ranks) if i and i <= k}
        curves[str(k)] = {"observed": len(tables), "served": len(valid & tables),
                          "primary_ic": sum(i is not None and i <= k for i in native),
                          "primary_reversible": len(rev), "ic_only": sorted(tables-rev),
                          "reversible_only": sorted(rev-tables)}
    return {"executed": cap, "one_selector_end": one, "all_syntax": rank,
            "semantic_full_count": len(simulated), "executed_rows_per_order": cap*len(samples),
            "observed": sorted(found), "controls": curves, "service": service,
            "cost": dict(counts), "rejections": dict(failures)}, {"rows": rows, "first": examples}


def errors(n, candidate, t, context, cfg):
    """Do not conflate wrong forward readout, recovery of expected output, and round trip."""
    forward = NativeIC(n, candidate, "S", "direct", context)
    back = NativeIC(n, candidate, "S", "direct", context, True)
    limits = cfg["limits"]
    totals = Counter()
    examples = {}
    for row in bit_rows(n+2):
        want = expected(n, t, row, context)

        def apply(net, data):
            return net.run(data, limit=limits["service_work"],
                           live_limit=limits["service_space"]).outputs

        out = apply(forward, row)
        reverse, ideal = apply(back, out), apply(back, want)
        for key, actual, target in (("forward", out, want), ("undo_actual", reverse, row),
                                    ("undo_ideal", ideal, row)):
            totals[key] += int(actual != target)
            if actual != target:
                examples.setdefault(key, {"input": row, "expected": want, "received": out,
                                          "recovered": reverse, "from_ideal": ideal})
    return {"errors": dict(totals), "examples": examples}


def repairs(n, raw, panel, cfg):
    rejected = sorted(map(int, panel["service"]["rejected"]))
    first = panel["discovery"]["first"]
    options = {t: [] for t in rejected}
    summary = {}
    candidates = population(n, "direct", "IC-S", cfg)
    for rank, ((_, tree), item) in enumerate(zip(candidates, raw["rows"], strict=True), 1):
        truth = item[0]
        if truth not in options:
            continue
        result, evidence = serve(n, "direct", "IC-S", {truth: tree}, cfg)
        ok = truth in result["served"]
        options[truth].append({"rank": rank, "served": ok, "batch": evidence[str(truth)]})
        if rank == first[truth]:
            check(ok, False)
            # A fresh S selector before fanout, connected to a one and a zero.
            normalized = gate(tree, n+2, n+1, "IC-S")
            fixed, after = serve(n, "direct", "IC-S", {truth: normalized}, cfg)
            summary[str(truth)] = {"original_rank": rank, "adapter": fixed,
                                   "contexts": {k: errors(n, tree, truth, k, cfg)
                                                for k in ("and", "xor")}}
            options[truth][-1]["repair"] = after[str(truth)]
    for t, cases in options.items():
        valid = [row["rank"] for row in cases if row["served"]]
        summary[str(t)].update({"candidates": len(cases), "served": len(valid),
                                "first_served": min(valid) if valid else None})
    return summary, {str(t): rows for t, rows in options.items()}


def experiment():
    cfg = spec("M27")
    doc, raw = primary()
    results, trials = {}, {}
    for n in cfg["widths"]:
        for mode in cfg["modes"]:
            key = f"{n}/{mode}"
            source = doc["panels"][key]
            results[key], trials[key] = {}, {}
            for engine in ("IC-S", "IC-P"):
                data, evidence = panel(n, mode, engine, source, cfg)
                results[key][engine] = data
                trials[key][engine] = evidence
                print(key, engine, len(data["observed"]), data["rejections"], flush=True)
            if mode == "direct":
                summary, cases = repairs(n, raw[key]["IC-S"], source["IC-S"], cfg)
                results[key]["repairs"] = summary
                trials[key]["repairs"] = cases
    payload = canonical(trials)
    return {"protocol": PROTOCOL, "raw_sha256": sha256(payload).hexdigest(),
            "panels": results}, payload


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="replace only the diagnostic archive")
    args = parser.parse_args()
    result, data = experiment()
    if args.write:
        SUMMARY.write_text(json.dumps(result, sort_keys=True, indent=2)+"\n", encoding="utf-8")
        RAW.write_bytes(gzip.compress(data, mtime=0))
    else:
        check(result, parse(SUMMARY.read_bytes()))
        if gzip.decompress(RAW.read_bytes()) != data:
            raise ValueError("diagnostic archive differs")
        print("M27 IC selector controls match.")


if __name__ == "__main__":
    main()
