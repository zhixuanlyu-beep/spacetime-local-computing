"""M49. Re-enumerate ranks, check endpoints and reconstruct whole-transaction budgets."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/"tools"), str(ROOT)]
from check_cells import alternative
from check_native import match
from check_observer_graphs import load, require
from delivery_oracle import check_row, digest, full_support, gate_chain, syntax, tapes, terms, truth

BINS = ("found", "validated", "delivered")
STEPS = ("probe", "validation", "service")


def verify_batch(group, core, function, streams, row, ident, deep):
    # Check all expected outputs and return values against the published
    # digest. Also reduce IC with an independent highest-pair splice rule.
    _, mode, engine = group.split("/")
    n = len(streams[0])
    pairs, count = tapes(streams, function)
    match(row["passed"], True)
    match(row["wrong_order"], count)
    match(row["loads_per_order"], len(pairs))
    match(row["length"], n)
    for run in row["orders"].values():
        match(run["outputs"], digest(pairs))
        match([run["wrong"], run["missing"], run["bad_return"], run["witness"]], [[], [], [], None])
    if engine == "reversible":
        ng = len(core["gates"])+4
        width = 7+core["zero"]
        match(row["installed"]["gate_sites"], ng)
        match(row["installed"]["data_bits"], n*4+3+core["zero"])
        for run in row["orders"].values():
            bill = run["charges"]
            match(bill["gate_firings_each_way"], ng*n*len(pairs))
            match(bill["lane_returns_each_way"], width*n*len(pairs))
            match(bill["clean"], core["zero"]*n*len(pairs))
            match([bill["forward"], bill["reverse"]], [(width+ng)*n*len(pairs)]*2)
        for end, start in pairs:
            match(gate_chain(core, start), end)
            match(gate_chain(core, end, True), start)
        return len(pairs)

    from stlocal.delivery_chain import ChainIC
    f, b = (ChainIC(4, core, engine[-1], mode, n, inv) for inv in (False, True))
    for label, net in zip(("forward", "reverse"), (f, b)):
        cells = len(net.kinds)-net.outputs
        match(row["installed"][label+"_cells"], cells)
        for run in row["orders"].values():
            bill = run["charges"]
            match(bill[label+"_initial"], cells*len(pairs))
            match(bill[label+"_loads"], len(pairs))
            require(bill[label+"_peak"] >= cells, "live peak")
    chosen = range(len(pairs)) if deep else [ident % len(pairs)]
    for j in chosen:
        end, start = pairs[j]
        actual = alternative(f, start, 40000, 20000)
        match(actual, end)
        match(alternative(b, actual, 40000, 20000), start)
    return len(chosen)


def schedule(panel, tests, order):
    events, found = [], {}
    for rank, i in enumerate(order["ids"], 1):
        data = panel["rows"][str(i)]["observation"]
        prices, t = [data[5][0]+data[6][0], 0, 0], data[0]
        if t is None or str(t) in found:
            t = None
        else:
            found[str(t)] = [rank, i]
            record = tests[str(i)]
            match(record["truth"], t)
            for j in (1, 2):
                batch = record[STEPS[j]]
                prices[j] = sum(run["charges"][d] for run in batch["orders"].values()
                                for d in ("forward", "reverse"))
        events.append((prices, t))
    match(found, order["first"])
    return events


def budget(events, cutoff, price, step):
    total, chosen, n, blocked = [0, 0, 0], set(), 0, None
    for money, t in events:
        if price is None:
            if n == cutoff:
                break
        else:
            left = price-sum(total[:step])
            if sum(money[:step]) > left:
                for k, v in enumerate(money[:step]):
                    if left < v:
                        blocked = {"phase": STEPS[k], "price": v, "paid_in_phase": left}
                        break
                    left -= v
                break
        n += 1
        total = [a+b for a, b in zip(total, money)]
        if t is not None:
            chosen.add(t)
    payment = {"count": n, "censored": False}
    if price is not None:
        cost = sum(total[:step])
        payment.update(limit=price, spent=cost, partial=0)
        if blocked:
            payment.update(blocked=blocked, next_full=cost+sum(events[n][0][:step]), partial=price-cost)
        elif cost < price:
            payment.update(censored=True)
    return chosen, payment, total


def inspect_prices(panel, tested, checks, summary, cfg):
    orders = {k: schedule(panel, tested, v) for k, v in panel["orders"].items()}
    for label, rows in checks["cuts"].items():
        step = None if label == "fixed" else STEPS.index(label)+1
        deltas, censored = [], False
        for j in cfg["budgets"]:
            x = summary["budgets"][label][str(j)]
            cost = sum(sum(t[:step]) for t, _ in orders["original"][:j]) if step else None
            first, second = result = [budget(orders[k], j, cost, step) for k in ("original", "ports")]
            for name, (tables, paid, work) in zip(("original", "ports"), result):
                match(rows[str(j)]["payments"][name], paid)
                censored |= paid["censored"]
                point = checks["points"][name][str(paid["count"])]
                match(point["tables"], {k: sorted(tables) for k in BINS})
                match(x[name], {**paid, "counts": [len(tables)]*3, "work": work, "total": sum(work),
                                "full_support": [sum(full_support(t) for t in tables)]*3})
            gain, loss = second[0]-first[0], first[0]-second[0]
            deltas.append(len(gain)-len(loss))
            match(rows[str(j)]["sets"], {k: {"gained": sorted(gain), "lost": sorted(loss)} for k in BINS})
        match(summary["decisions"][label], {"delta": deltas, "censored": censored,
               "passes": None if censored else min(deltas) >= 0 and max(deltas) > 0})


def check_domain(group, panel, history):
    source, code, permutations = syntax(group)
    match(code, panel["syntax"])
    match(len(source), panel["size"])
    for order, indices in permutations.items():
        match(digest(indices), panel["orders"][order]["permutation"])
        match(panel["orders"][order]["ids"], indices[:512])
    requested = set().union(*(set(v[:512]) for v in permutations.values()))
    match(set(map(int, panel["rows"])), requested)
    old = history.get(group.replace("raw/", "4/"), {}).get("rows", [])
    for i in requested:
        check_row(group, source[i-1], panel["rows"][str(i)], old[i-1] if i <= len(old) else None)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--all-ic", action="store_true", help="also splice every IC validation and service row")
    args = parser.parse_args()
    cfg = json.loads((ROOT/"experiments/m49.json").read_bytes())
    data = (ROOT/"experiments/m49_successor.json").read_bytes()
    match(sha256(data).hexdigest(), cfg["context_sha256"])
    streams = json.loads(data)["streams"]
    report = json.loads((ROOT/"results/M49.json").read_bytes())
    name = "M49-delivery.json.gz"
    raw = load("results/"+name, report["raw_sha256"][name])
    batch = load("experiments/m49_first.json.gz", report["result"]["frozen"])
    ref = json.loads((ROOT/"results/M35.json").read_bytes())
    name = "M35-orders.json.gz"
    history = load("results/"+name, ref["raw_sha256"][name])
    match(raw["semantic_only"]["truths"], sorted({truth(v) for v in terms()}))
    totals = Counter()
    for group, panel in batch.items():
        check_domain(group, panel, history)
        trial = raw["groups"][group]
        tests = trial["tested"]
        ids = {i for v in panel["orders"].values() for _, i in v["first"].values()}
        match(set(map(int, tests)), ids)
        for i in sorted(ids):
            record = tests[str(i)]
            core = panel["rows"][str(i)]["core"]
            for label, suite in (("validation", [[x] for x in range(16)]), ("service", streams)):
                count = verify_batch(group, core, record["truth"], suite, record[label], i, args.all_ic)
                totals[group.split("/")[-1]+"_independent_roundtrips"] += count
        inspect_prices(panel, tests, trial["comparison"], report["result"]["panels"][group], cfg)
        totals.update(candidates=len(panel["rows"]), programs=len(ids))
        print("verified", group, len(ids), flush=True)
    for k in ("candidates", "programs"):
        match(totals[k], report["result"]["counts"][k])
    print("M49 OK", dict(totals))


if __name__ == "__main__":
    main()
