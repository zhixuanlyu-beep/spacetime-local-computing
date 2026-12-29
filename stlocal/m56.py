"""M56. Discover finite, verified continuation contracts and keep every failed retry."""
from collections import Counter
import sys

from .edition import spec
from .evidence import canonical, check
from .scope_boundary import FROZEN, GRAMMAR, frozen
from .scope_grammar import catalogue, lower, ordered
from .scope_policy import summarize
from .scope_service import service


def connected(cfg, engine, probes):
    records = {}
    for pos, (source, observed) in enumerate(zip(ordered(cfg), probes, strict=True), 1):
        truth = observed["truth"]
        if truth is not None:
            program = lower(source, engine)
            records[str(pos)] = {name: service(engine, program, truth, name, cfg["limits"])
                                 for name in cfg["contexts"]}
        if not pos % 64:
            print("M56 connected", engine, pos, file=sys.stderr, flush=True)
    return records


def measurement(cfg, probes, records):
    kinds = Counter(row["status"] for row in probes)
    valid = [row for row in probes if row["truth"] is not None]
    bad = [row["open"]["bad"] for row in valid]
    check(len(records), len(valid))
    summary = {"counts": dict(kinds), "standalone": len(valid),
               "distinct": len({row["truth"] for row in valid}),
               "noncanonical": sum(bool(mask) for mask in bad),
               "bad_rows": sum(mask.bit_count() for mask in bad),
               "probe_events": sum(row["work"] for row in probes),
               "open_events": sum(sum(row["open"]["cost"]) for row in valid),
               "peak_probe": max(space for row in probes for _, space in row["rates"])}
    totals, space, states = Counter(), Counter(), Counter()
    by_context = {}
    for name in cfg["contexts"]:
        item = Counter()
        for data in records.values():
            r = data[name]
            item["failures"] += int(bool(r["bad"]))
            item["bad_rows"] += r["bad"].bit_count()
            item["work"] += sum(r["cost"])
            for unit, amount in r["space"].items():
                value = max(amount) if type(amount) is list else amount
                space[unit] = max(space[unit], value)
            for i, group in enumerate(r["trials"]):
                for j, (answer, back, fw, rev) in enumerate(group):
                    item.update(calls=1, forward=fw, reverse=rev, returns=int(back is not None),
                                undecodable=int(isinstance(answer, str)),
                                not_restored=int(back is not None and back != 2*i+j//2))
        if item["work"] != item["forward"]+item["reverse"]:
            raise ArithmeticError("incomplete physical bill")
        by_context[name] = dict(item)
        totals.update(item)
    for data in records.values():
        pattern = "".join("0" if data[name]["bad"] else "1" for name in cfg["contexts"])
        states[pattern] += 1
    return {**summary, "contexts": by_context, "performance": dict(totals),
            "maximum": dict(space), "patterns": dict(states)}


def outcomes(cfg, engine, probes, records, goals):
    requests, logs = {}, {}
    for request in cfg["requests"]:
        summary, log = summarize(probes, records, cfg, request, goals)
        requests[request], logs[request] = summary, log
    return {"audit": measurement(cfg, probes, records), "requests": requests}, logs


def artifacts():
    cfg = spec("M56")
    primary = frozen(cfg)
    tasks = catalogue(cfg)["goals"]
    summary, archive = {}, {}
    for engine in cfg["engines"]:
        probes = primary[engine]
        records = connected(cfg, engine, probes)
        summary[engine], log = outcomes(cfg, engine, probes, records, tasks)
        archive[engine] = {"services": records, "logs": log}
    result = {"grammar": GRAMMAR, "standalone": FROZEN, "contexts": list(cfg["contexts"]),
              "target_count": len(tasks), "engines": summary}
    return result, {"M56-contracts.json.gz": canonical(archive)}
