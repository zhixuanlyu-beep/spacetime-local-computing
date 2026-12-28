"""Retrospective comparison of the Python and JavaScript M49 archives.

Only immutable data are inputs. No simulator, library or generation code.
Charges are compared directly where the instructions coincide and repriced
separately where the two specified implementations have different boundaries.
"""
from argparse import ArgumentParser
from collections import Counter
import gzip
from hashlib import sha256
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "benchmarks/M49-cross.json"


def read(path):
    data = (ROOT / path).read_bytes()
    return json.loads(gzip.decompress(data) if path.endswith(".gz") else data)


def js(name):
    return read("independent/m49/" + name + ".json")


def check(a, b, context):
    if a != b:
        raise ValueError((context, a, b))


def channels(stage):
    orders = list(stage["orders"].values())
    totals = Counter()
    peak = 0
    invalid = set()
    for order in orders:
        totals.update(order["charges"])
        for code in ("wrong", "bad_return", "missing"):
            totals[code] += len(order[code])
            invalid.update(i//4 for i in order[code])
        for k in ("forward_peak", "reverse_peak"):
            peak = max(peak, order["charges"].get(k, 0))
    return [2*stage["loads_per_order"], totals["forward"], totals["reverse"],
            peak, totals["wrong"], totals["missing"], totals["bad_return"],
            sum(1 << i for i in invalid)]


def interfaces():
    cases = js("cases")
    first = js("predictions")
    tails = read("benchmarks/M49-tails.json.gz")
    summary = {}
    for name, group in cases.items():
        entries = tails["raw/"+name]
        observations = group["profiles"]
        masks = dict(first[name]["noncanonical"])
        ids = []
        corrected = []
        check(sorted(map(int, entries)), [r[0] for r in group["cases"]], name)
        for ident, truth, single, stream, repair in group["cases"]:
            row = entries[str(ident)]
            trial = row["original"]
            check(trial["truth"], truth, (name, ident))
            for a, b in ((trial["validation"], observations[single]),
                         (trial["service"], observations[stream])):
                observed = channels(a)
                expected = [b[k] for k in ("checks", "forward", "reverse", "peak",
                                           "wrong", "missing", "badReturn")]
                check(observed[:7], expected, (name, ident, a["length"]))
                if a["length"] == 1:
                    check(observed[7], b["mask"], (name, ident, "row failures"))
                    check(b["mask"], masks.get(ident, 0), (name, ident, "frame"))
                check(not a["passed"], bool(b["first"]), (name, ident, "failure"))
            check("adapter" in row, repair >= 0, (name, ident, "eligibility"))
            if repair >= 0:
                ids.append(ident)
                fixed = row["adapter"]["fixed"]
                check(fixed, observations[repair]["fixed"], (name, ident, "repair"))
                if fixed:
                    corrected.append(ident)
        check(ids, sorted(masks), (name, "predicted IDs"))
        summary[name] = {"checked": len(entries), "failed": len(ids), "repaired": corrected}
    return summary


def timing(data):
    saved = read("benchmarks/M49-time.json")
    digest = sha256((ROOT / "results/M49.json").read_bytes()).hexdigest()
    check(saved["result_sha256"], digest, "timing digest")
    keys = {"work", "forward", "reverse", "material", "peak", "forward_peak", "reverse_peak"}
    check(len(saved["panels"]), 2*len(data), "timings")
    count = 0
    for name, prices in saved["panels"].items():
        tag, method = name.rsplit("/", 1)
        points = data[tag]["comparison"]["points"][method]
        check(sorted(map(int, prices)), [64, 256, 512], name)
        for size, row in prices.items():
            sample = points[size]
            check(sample["counts"][::2], [row["count"], row["complete"]], name)
            check(row["charges"], {phase: {k: v for k, v in fields.items() if k in keys}
                                   for phase, fields in sample["costs"].items()}, (name, size))
            count += 1
    return count


def compare(name, old, primary, prefix, service):
    s = {i: (truth, probe, material) for i, truth, probe, material in prefix["checks"]}
    a = {int(i): v["observation"] for i, v in old["rows"].items()}
    h = {i: (truth, one, many) for i, truth, one, many in service}
    b = {int(i): v for i, v in primary.items()}
    gate = name.endswith("reversible")
    selector = name.startswith("selectors/")
    for i in a.keys() & s.keys():
        check(a[i][0], s[i][0], (name, i, "truth"))
        if not (gate and selector):
            check((a[i][5][0]+a[i][6][0], a[i][2]), s[i][1:], (name, i, "probe"))
    for i in b.keys() & h.keys():
        truth, one, many = h[i]
        check(truth, b[i]["truth"], (name, i, "first"))
        for label, rec in (("validation", one), ("service", many)):
            batch = b[i][label]
            check(batch["passed"], rec[-1] is None, (name, i, "delivered"))
            check(batch["wrong_order"], rec[4], (name, i, "negative control"))
            check(2*batch["loads_per_order"], rec[0], (name, i, "checks"))
            if gate and selector:
                continue
            charges = channels(batch)
            if gate:
                lanes = sum(x["charges"]["lane_returns_each_way"] for x in batch["orders"].values())
                for which in (1, 2):
                    charges[which] -= lanes
            else:
                check(charges[3], rec[3], (name, i, "peak"))
            check(charges[1:3], rec[1:3], (name, i, "actions"))
    original = old["orders"]["original"]["ids"]
    check(original, prefix["orders"]["original"], (name, "original"))
    x, y = old["orders"]["ports"]["ids"], prefix["orders"]["ports"]
    return {"probe_ids": [len(a), len(s), len(a.keys() & s.keys())],
            "first_ids": [len(b), len(h), len(b.keys() & h.keys())],
            "different_ports_ranks": sum(i != j for i, j in zip(x, y, strict=True))}


def prices(ids, terms, lanes):
    seen = set()
    running = 0
    yield running, frozenset()
    for i in ids:
        truth, probe, gates, width = terms[i]
        running += probe
        if truth not in seen:
            running += gates + (1024*width if lanes else 0)
            seen.add(truth)
        yield running, frozenset(seen)


def support(f):
    return all(any((f >> j ^ f >> (j ^ d)) & 1 for j in range(16)) for d in (1, 2, 4, 8))


def factors(old, primary, prefix, service):
    # Same 802 measured IDs and 309 first IDs, both programs implement
    # the same tables. Each eligible step has 1024 single-lane traversals
    # across validation and service, both directions and both policies.
    python = {}
    for i, piece in old["rows"].items():
        truth, _, size = piece["observation"][:3]
        python[int(i)] = (truth, 64*size, 1024*(size+4), 7+piece["core"]["zero"])
    for i, record in primary.items():
        _, _, gates, width = python[int(i)]
        actual = sum(sum(channels(record[k])[1:3]) for k in ("validation", "service"))
        check(actual, gates+1024*width, (i, "python gate model"))
    other = {}
    for i, truth, probe, size in prefix["checks"]:
        other[i] = (truth, probe, 1024*(size+4), None)
    for i, truth, one, many in service:
        f, p, gates, _ = other[i]
        check(sum(one[1:3])+sum(many[1:3]), gates, (i, "JS gate model"))
        check(one[3], many[3], (i, "lanes"))
        other[i] = (f, p, gates, one[3])
    check(set(python), set(other), "selector IDs")
    check({int(i) for i in primary}, {r[0] for r in service}, "first IDs")
    orders = {"variables": old["orders"]["ports"]["ids"], "symbols": prefix["orders"]["ports"]}
    rows = []
    for name, terms in (("scratch", python), ("direct", other)):
        for lanes in (False, True):
            limit, before = list(prices(prefix["orders"]["original"], terms, lanes))[-1]
            for rule, ids in orders.items():
                curve = list(prices(ids, terms, lanes))
                j = max(i for i, (paid, _) in enumerate(curve) if paid <= limit)
                cost, tables = curve[j]
                rows.append(dict(compiler=name, lane_cost=lanes, rule=rule, limit=limit, prefix=j,
                                 spent=cost, original=len(before), delivered=len(tables),
                                 full=sum(map(support, tables)), lost=len(before-tables),
                                 gained=len(tables-before)))
    return rows


def report():
    primary = read("results/M49-delivery.json.gz")["groups"]
    old = read("experiments/m49_first.json.gz")
    prefixes, executed = js("prefixes"), js("service")
    parts = {}
    for key, terms in old.items():
        parts[key] = compare(key, terms, primary[key]["tested"], prefixes[key], executed[key])
    name = "selectors/wrapped/reversible"
    rows = factors(old[name], primary[name]["tested"], prefixes[name], executed[name])
    return {"interfaces": interfaces(), "panels": parts, "timed_points": timing(primary),
            "selector_prices": rows}


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    result = report()
    if parser.parse_args().write:
        OUT.write_text(json.dumps(result, indent=2, sort_keys=True)+"\n", encoding="utf-8")
    check(read("benchmarks/M49-cross.json"), result, "paired archive")
    print("M49 cross-check", sum(row["checked"] for row in result["interfaces"].values()),
          "programs,", result["timed_points"], "timed points")
