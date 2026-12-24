"""Replay recorded candidate populations under equal per-interface probe limits."""
from collections import Counter
import gzip
from hashlib import sha256
from random import Random
from struct import Struct

from .baseline import SUMMARY
from .components import M2_ID
from .edition import spec
from .evidence import canonical, check, parse, path_for
from .search import contracts
from .sensitivity import sensitivity

ITEM = Struct("<IB")


def ranks(method, rng, tiers, cap):
    if method == "fixed":
        return list(range(cap))
    if method == "uniform":
        return rng.sample(range(sum(tiers)), cap)
    if method != "short_first":
        raise ValueError("unknown search strategy")
    order = []
    start = 0
    for size in tiers:
        order.extend(rng.sample(range(start, start + size), min(size, cap - len(order))))
        if len(order) == cap:
            break
        start += size
    return order


def spend(stream, count, budget):
    """Sequential charges. An unfinished probe list never verifies an assignment."""
    paid = 0
    for j, (rank, first_failure) in enumerate(stream):
        required = first_failure or count
        if paid + required > budget:
            return {"status": "cutoff", "completed": j, "paid": budget,
                    "stopped_at": rank, "partial": budget - paid}
        paid += required
        if not first_failure:
            return {"status": "found", "completed": j + 1, "paid": paid, "rank": rank}
    return {"status": "absent_in_prefix", "completed": len(stream), "paid": paid}


def experiment():
    cfg = spec("M9")["discovery"]
    path = path_for("M2")
    doc = parse(path.read_bytes())
    check(sha256(canonical(doc)).hexdigest(), M2_ID)
    key = "M2-probes.bin.gz"
    raw = gzip.decompress((path.parent / key).read_bytes())
    check(sha256(raw).hexdigest(), doc["raw_sha256"][key])
    population = doc["result"]
    ic = parse(SUMMARY.read_bytes())["m4"]["by_task"]
    check({k: row[1] for k, row in ic.items()}, cfg["candidate_caps"])
    expectation = sensitivity(population, ic, raw, 4)
    names = {t.name: t for t in contracts()}
    table = {}
    for name, prior in sorted(cfg["candidate_caps"].items()):
        task = names[name]
        row = population["catalog"][name]
        base = len(population["inventory"][str(task.width)]["alphabet"])
        table[name] = {"tiers": [base ** i for i in range(5)], "offset": row["offset"],
                       "cap": min(prior, row["count"]), "probes": len(tuple(task.cases()))}
    archive, details, totals = bytearray(), {}, {}
    for method in cfg["orders"]:
        repeats = 1 if method == "fixed" else cfg["repetitions"]
        trials = []
        summary = {mode: Counter() for mode in ("ample", "tight")}
        for j in range(repeats):
            cases = {}
            for name, t in table.items():
                rng = Random(f'{cfg["seed"]}/{method}/{j}/{name}')
                order = ranks(method, rng, t["tiers"], t["cap"])
                if len(set(order)) != t["cap"]:
                    raise ValueError("repeated or missing candidate")
                stream = [(i, raw[t["offset"] + i]) for i in order]
                record = {"offset_bytes": len(archive)}
                for i, code in stream:
                    archive.extend(ITEM.pack(i, code))
                for mode, budget in (("ample", t["cap"] * t["probes"]), ("tight", t["cap"])):
                    outcome = spend(stream, t["probes"], budget)
                    record[mode] = outcome
                    summary[mode].update({outcome["status"]: 1, "paid": outcome["paid"],
                                          "completed": outcome["completed"]})
                    if outcome["status"] == "found":
                        summary[mode]["first_hit_probes"] += outcome["paid"]
                        summary[mode]["first_hit_candidates"] += outcome["completed"]
                cases[name] = record
            trials.append(cases)
        totals[method] = {"trials": repeats}
        for mode, counts in summary.items():
            series = [sum(case[mode]["status"] == "found" for case in trial.values())
                      for trial in trials]
            totals[method][mode] = {"total": dict(counts), "coverage": series,
                                    "mean_coverage": sum(series) / repeats}
        if method == "fixed":
            check(totals[method]["ample"]["mean_coverage"], float(expectation["fixed_prefix"]))
        else:
            totals[method]["expected_ample"] = expectation[method + "_expected"]
        details[method] = trials
    return ({"contracts": table, "strategies": totals, "record_bytes": ITEM.size},
            bytes(archive), canonical(details))
