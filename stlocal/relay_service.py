"""Reconstruct continuation failures and paid switching without rerunning searches."""
from collections import Counter, defaultdict
import gzip

from .demand_probe import replay
from .edition import spec
from .evidence import check, parse
from .protocol import ROOT


def value(node, values):
    if type(node) == int:
        return values[node]
    i, u, v = node
    return value(u if value(i, values) else v, values)


def service(term, truth, row):
    """Check the complete forward and recovered words and both priority orders."""
    failure = 0
    for i, trials in enumerate(row["trials"]):
        x, b = divmod(i, 2)
        y = b ^ (truth >> x & 1)
        z = value(term, [int(h) for h in f"{x:04b}"]+[y, 0, 1])
        for j, observed in enumerate(trials):
            wanted = (x << 2)+(y << 1)+(z ^ (j//2))
            if observed[:2] != [wanted, i*2+j//2]:
                failure |= 1 << i
        check(len(trials), 4)
        check(trials[::2], trials[1::2])
        check(row["cost"][i], sum(a+b for _, _, a, b in trials))
    check(len(row["trials"]), 32)
    check(failure, row["bad"])
    return failure


def consumer(raw, summary):
    data = parse(gzip.decompress((ROOT/"experiments/m62_forecasts.json.gz").read_bytes()))
    cfg = spec("M62")
    names, methods = list(cfg["contexts"]), list(cfg["predictors"])
    rows, counts, outcomes = {}, Counter(), {}
    for engine, table in raw.items():
        observations = data[engine]
        rows[engine] = {}
        tally = defaultdict(Counter)
        for key, services in table["services"].items():
            source = observations[int(key)-1]
            truth = source["truth"]
            if truth is None:
                raise ArithmeticError("failed standalone in service list")
            cells = {}
            for name, term in cfg["contexts"].items():
                actual = services[name]
                bad = service(term, truth, actual)
                masks = source["forecast"][name]
                for kind, test in masks.items():
                    tally[kind].update(services=1, eligible=int(bad == 0), wrong_masks=int(test != bad),
                                       missed_rows=(bad & ~test).bit_count(), extra_rows=(test & ~bad).bit_count(),
                                       false_permits=int(not test and bad != 0),
                                       false_refusals=int(not bad and test != 0))
                cells[name] = [bad, *[masks[s] for s in methods], actual["cost"]]
                counts.update(contexts=1, calls=4*len(actual["trials"]))
            rows[engine][key] = {"table": truth, "cells": cells}
            counts["programs"] += 1
        check(tally, summary["engines"][engine]["diagnosis"]["totals"])
        outcomes[engine] = tally
    witness = replay("IC-P", 14, "nested", 2, 0, 0)
    check(witness["fifo"], raw["IC-P"]["services"]["14"]["nested"]["trials"][4][0])
    check([witness["forecast_masks"]["demand"], witness["failed_row"],
           witness["supplement"]["measured_closed_cells"], witness["supplement"]["matches"]],
          ["0x00000000", True, 8, True])
    return (dict(rows=rows, terms=cfg["contexts"], names=names, methods=methods, witness=witness),
            dict(totals=dict(counts), outcomes=outcomes))


def path_cost(matrix):
    """A shortest path over window boundaries. Retirements are in the matrix."""
    prices = [0]+[None]*20
    count = 0
    for i in range(20):
        for rule, block in matrix.items():
            if len(block[i]) != 20-i:
                raise ArithmeticError(("missing interval", i, rule))
            for j, fee in enumerate(block[i], i+1):
                candidate = prices[i]+fee+(3 if i else 0)
                if prices[j] is None or candidate < prices[j]:
                    prices[j] = candidate
                count += 1
    return prices[-1], count


TRAFFIC = {"initial", "final", "control", "tags_read", "tags_write", "history", "selector_io"}
ADAPTIVE = ("switch", "wait", "many")


def paid(bill):
    return [sum(bill.values()), sum(x for k, x in bill.items() if k in TRAFFIC)]


def accounts(runs, details, matrix, counts):
    out = {}
    for strategy, run in runs.items():
        fee, traffic = paid(run["bill"])
        check(fee, run["charge"])
        check(fee, details["prices"][strategy])
        if strategy not in ADAPTIVE:
            check(fee, matrix[strategy][0][-1])
        counts.update(runs=1, jobs=run["counts"]["calls"], traffic=traffic)
        out[strategy] = [fee, traffic]
    for rate in (0, 1, 4):
        prices = {p: x+(rate-1)*y for p, (x, y) in out.items()}
        low, owner = min((x, p) for p, x in prices.items() if p not in ADAPTIVE)
        if rate == 1:
            check([low, owner], details["fixed"])
        gap = {p: prices[p]-low for p in ADAPTIVE}
        check(gap, details["gap"] if rate == 1 else details["repriced"][str(rate)])
    return out


def timeline(record, data):
    windows, start, rules, total = [], 0, [], 0
    for j, row in enumerate(record["windows"]):
        mode = row["mode"]
        if j and rules[-1] != mode:
            total += 3+data["matrix"][rules[-1]][start][j-start-1]
            start = j
        rules.append(mode)
        windows.append([mode, row["hits"], *paid(row["bill"])])
    total += data["matrix"][rules[-1]][start][19-start]
    monitor = sum(record["bill"].get(k, 0) for k in ("selector_io", "threshold", "statistic"))
    check(total+monitor, record["charge"])
    return windows


def switching(raw, summary):
    dataset = parse(gzip.decompress((ROOT/"experiments/m63_programs.json.gz").read_bytes()))
    counts, panel, extremes = Counter(), {}, []
    for group, items in raw.items():
        common = {}
        streams = dataset["cases"][group.rsplit("/", 2)[0]]["orders"]
        for tail, data in items.items():
            key = f"{group}/{tail}"
            check(streams[tail][:64], streams["pairs"][:64])
            for rule, run in data["runs"].items():
                prefix = run["windows"][:4]
                check(common.setdefault(rule, prefix), prefix)
            details = summary["conditions"][key]
            prices = accounts(data["runs"], details, data["matrix"], counts)
            low, edges = path_cost(data["matrix"])
            check(low, data["oracle"]["best"])
            check(low, details["oracle"])
            if min(fee for fee, _ in prices.values()) < low:
                raise ArithmeticError("invalid oracle")
            windows = {p: timeline(data["runs"][p], data) for p in ADAPTIVE}
            panel[key] = {"prices": prices, "fits": details["fits"], "oracle": low,
                          "windows": windows, "plan": data["oracle"]["plan"]}
            counts.update(conditions=1, intervals=edges)
            extremes.append([details["gap"]["switch"], key])
        counts["prefixes"] += len(common)
    for col in ("prefixes", "conditions", "runs", "jobs", "traffic"):
        check(counts[col], summary["counts"][col])
    check([min(extremes), max(extremes)], [summary["overall"]["extremes"]["switch"][k]
                                           for k in ("best", "worst")])
    counts["wins"] = sum(x < 0 for x, _ in extremes)
    check(counts["wins"], summary["overall"]["totals"]["switch"]["1_wins"])
    return {"cases": panel, "banks": spec("M63")["banks"]}, dict(counts)
