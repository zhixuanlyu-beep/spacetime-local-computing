"""Independent reconstruction of M62 screens, invoices and all 128 alternate orders."""
from collections import Counter
import gzip
from hashlib import sha256
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ALL = 2**32-1


def require(ok, context):
    if not ok:
        raise ValueError(context)


def read(file, digest=None):
    data = (ROOT/file).read_bytes()
    if file.endswith(".gz"):
        data = gzip.decompress(data)
    if digest:
        require(sha256(data).hexdigest() == digest, file)
    return json.loads(data)


def masks(engine, name, truth):
    structural = sensitivity = exact = 0
    candidates, ports = [0, 0], [0, 0]
    for i in range(32):
        x, y = divmod(i, 2)
        a, b, c = x >> 3, (x >> 2) & 1, (x >> 1) & 1
        f = (truth >> x) & 1
        demanded = {"guard": b, "both": a*c, "nested": a, "idle": 0, "prune": 0}.get(name, 1)
        influence = {"guard": b, "early": b, "both": a*c, "nested": a*c,
                     "copy": 1, "self": 1}.get(name, 0)
        structural |= demanded << i
        sensitivity |= influence << i
        if engine == "reversible":
            continue
        if engine == "IC-S":
            active = demanded and y == f
            bad = active
        else:
            active = demanded
            bad = {"guard": 1, "nested": 1, "self": y ^ f}.get(name, demanded)
        if active:
            candidates[f] |= 1 << i
        if bad:
            ports[f] |= 1 << i
            exact |= 1 << i
    first = lambda groups: sum(mask & -mask for mask in groups)
    return ({"open": ALL, "influence": sensitivity, "demand": structural,
             "compressed": first(candidates), "connected": first(candidates),
             "port_open": first(ports), "port_link": first(ports)}, candidates, exact)


def offer(engine, name, probe, physical, rule):
    truth = probe["truth"]
    charges = [["probe", "", ALL, probe["work"], None]]
    if truth is None:
        return "invalid", charges
    options, groups, raw = masks(engine, name, truth)
    prev = probe["open"]["bad"]
    expected = {p: options[p] & prev for p in ("open", "influence", "demand")}
    expected.update(none=0, compressed=sum(m for m in groups if m & -m & prev))
    require(expected == probe["forecast"][name], ("forecast", engine, name, truth))
    require(raw & prev == physical["bad"], ("corrected mask", engine, name, truth))

    def check(phase, rows):
        use = phase == "open"
        entry = probe["open"] if use else physical
        cost = sum(c for i, c in enumerate(entry["cost"]) if rows & (1 << i))
        failed = entry["bad"] & rows
        charges.append([phase, "open" if use else name, rows, cost, failed])
        return failed

    rest = ALL
    mask = options.get(rule, 0)
    if mask:
        direct = rule in ("connected", "port_link")
        if check("screen" if direct else "open", mask):
            return "reject", charges
        if direct:
            rest -= mask
    for rows in ([1 << i for i in range(32)] if rule == "stream" else [rest]):
        if check("validate", rows):
            return "failed", charges
    return "deliver", charges


def verify_log(rows, probes, choices, log, goals, cap, stats):
    work, found, prior = 0, {}, set()
    retries = refused = 0
    count, costs, groups = Counter(), Counter(), Counter()
    for i, (record, probe, (decision, invoice)) in enumerate(zip(log["rows"], probes, choices, strict=True), 1):
        t = probe["truth"]
        if t in found:
            decision, invoice = "skip", invoice[:1]
        work += sum(c[3] for c in invoice)
        require(record == {"id": i, "truth": t, "charges": invoice, "result": decision,
                           "end": work}, ("price", i, decision))
        for phase, _, mask, price, _ in invoice:
            costs[phase] += price
            groups[phase] += mask.bit_count()
        count[decision] += 1
        if decision not in ("skip", "invalid"):
            retries += t in prior
            prior.add(t)
            clean = not rows[i-1]["bad"]
            refused += decision == "reject" and clean
            if decision == "deliver":
                require(clean, ("unsafe", i))
                found[t] = i
    require(log["work"] == stats["work"] == work and stats["available"] == len(found)
            and {str(t): i for t, i in found.items()} == log["manifest"], "manifest")
    require((count == stats["decisions"] and costs == stats["costs"] and groups == stats["row_checks"]
             and stats["false_refusals"] == refused and stats["retries"] == retries
             and stats["failed_validations"] == count["failed"]), "outcomes")
    for k, part in enumerate(log["prefixes"], 1):
        limit = k*cap//4
        got, paid, halt = [], 0, None
        for r in log["rows"]:
            for phase, name, mask, price, _ in r["charges"]:
                if paid+price > limit:
                    halt = [r["id"], phase, name, mask, limit-paid, price]
                    break
                paid += price
            if halt:
                break
            if r["result"] == "deliver":
                got.append(r["truth"])
        require(part == {"cap": limit, "spent": min(work, limit), "halt": halt,
                         "delivered": sorted(got), "missed": sorted(set(goals)-set(got))}
                and stats["prefixes"][k-1] == len(got), ("budget", k))


def permutations():
    return [sorted(range(80), key=lambda i: sha256(f"M62/reorder/{j}/{i+1}".encode()).digest())
            for j in range(128)]


def verify_order(runs, offers, probes, metrics, orders):
    prices = {k: [(probes[i]["truth"], probes[i]["work"], sum(x[3] for x in invoice), a == "deliver")
                  for i, (a, invoice) in enumerate(cases)] for k, cases in offers.items()}
    delta = {k: [] for k in offers}
    for order, trial in zip(orders, runs, strict=True):
        answers = {}
        for key, costs in prices.items():
            paid, delivered = 0, {}
            for i in order:
                t, one, total, good = costs[i]
                paid += one if t in delivered else total
                if good and t not in delivered:
                    delivered[t] = paid
            answers[key] = (paid, list(delivered.values()))
        cap = answers["full"][0]//2
        expected = {p: [paid, len(end), sum(x <= cap for x in end)] for p, (paid, end) in answers.items()}
        require(trial == expected, "permutation prices")
        for key, values in expected.items():
            delta[key].append(values[2]-max(expected["full"][2], expected["stream"][2]))
    for p, gaps in delta.items():
        expect = dict(win=sum(x > 0 for x in gaps), tie=gaps.count(0), loss=sum(x < 0 for x in gaps),
                      min=min(gaps), max=max(gaps), sum=sum(gaps))
        require(metrics[p] == expect, ("permutation gaps", p))


def main():
    result = read("results/M62.json")
    domain = read("experiments/m62_catalogue.json.gz", result["result"]["catalogue"])
    forecast = read("experiments/m62_forecasts.json.gz", result["result"]["forecasts"])
    records = read("results/M62-demand.json.gz", result["raw_sha256"]["M62-demand.json.gz"])
    extra = read("benchmarks/M62-frames.json")
    supplementary = read("benchmarks/M62-frames.json.gz", extra["raw_sha256"])
    orders = permutations()
    n = 0
    for engine, raw in records.items():
        probes = forecast[engine]
        for name, docs in raw["runs"].items():
            summary = result["result"]["engines"][engine]["search"][name]
            metrics, totals = dict(summary["robustness"]), dict(summary["policies"])
            logs, trials = dict(docs["policies"]), docs["reorders"]
            if engine != "reversible":
                ex = supplementary["engines"][engine]["runs"][name]
                logs.update(ex["policies"])
                trials = [{**a, **b} for a, b in zip(trials, ex["reorders"], strict=True)]
                add = extra["engines"][engine]["search"][name]
                totals.update(add)
                metrics.update({k: v["robustness"] for k, v in add.items()})
            rows = [raw["services"].get(str(j), {}).get(name) for j in range(1, 81)]
            offers = {}
            for p, log in logs.items():
                cases = [offer(engine, name, probe, r, p) for probe, r in zip(probes, rows, strict=True)]
                verify_log(rows, probes, cases, log, domain["goals"], logs["full"]["work"], totals[p])
                offers[p] = cases
                n += 1
            verify_order(trials, offers, probes, metrics, orders)
    print("M62 invoices OK", n, "runs,", n*128, "reorders")


if __name__ == "__main__":
    main()
