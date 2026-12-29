"""Independent check of the M56 payments, contracts and finite test-set minima.

No imports from the simulator. Use check_scope.cjs separately for physical trials.
"""
from collections import Counter
from functools import reduce
import gzip
from hashlib import sha256
import json
from operator import and_
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FULL = (1 << 32)-1
CONTEXTS = ["tap", "left", "right", "choose"]
RULES = ["first", "full", "stream", "two", "learn", "open", "used"]
USE = {"left": 65535, "right": 65535 << 16}


def load(path, digest=None):
    buf = (ROOT/path).read_bytes()
    if path.endswith(".gz"):
        buf = gzip.decompress(buf)
    if digest is not None:
        require(sha256(buf).hexdigest() == digest, path)
    return json.loads(buf)


def require(value, context):
    if not value:
        raise ValueError(f"disagrees at {context}")


def positions(mask):
    return [i for i in range(32) if (mask >> i) & 1]


def check_panel(panel, defects, engine, active):
    """Exhibit disjoint necessary tests and, for S, two further necessary tests."""
    masks = set(defects)-{0}
    minimal = {m for m in masks if all(v == m or (v & m) != v for v in masks)}
    chosen = panel["mask"]
    require(panel["rows"] == positions(chosen) and set(panel["constraints"]) == minimal,
            "panel contents")
    require(all(m & chosen for m in masks), "coverage")
    bound = 0
    if engine != "reversible":
        for addr in range(16):
            if (1 << (addr*2)) & active:
                required = (2 if engine == "IC-S" else 3) << (addr*2)
                require(required in minimal, "missing necessary address")
                bound += 1
        if engine == "IC-S":
            # Required singletons all have y=1. No y=0 row covers every remaining mask.
            evens = [m for m in minimal if not (m & 0xaaaaaaaa)]
            require(evens and not reduce(and_, evens), "two further tests")
            bound += 2
    require(bound == panel["size"] == len(panel["rows"]), "minimality")


def check_edges(engine, sources, probes, services, prior, dual, transfer):
    valid = {str(i) for i, p in enumerate(probes, 1) if p["truth"] is not None}
    require(set(services) == set(dual) == set(prior["unrestricted"]) == valid, "domain")
    for k in valid:
        probe = probes[int(k)-1]
        slot = sources[int(k)-1].split("/")[-1]
        mask = 0
        for j in range(32):
            armed = (probe["truth"] >> (j//2)) & 1
            raw = (slot == "front" and armed) or (slot == "back" and not armed)
            if raw and (engine == "IC-P" or (engine == "IC-S" and armed == j % 2)):
                mask |= 1 << j
        require(probe["open"]["bad"] == prior["unrestricted"][k] == mask, "raw arm")
        for c, case in services[k].items():
            require(case["bad"] == mask & USE.get(c, FULL), (k, c, "original"))
        for c, case in dual[k].items():
            require(case["bad"] == mask, (k, c, "dual"))
    for c in CONTEXTS:
        before = prior["primary"][c]
        check_panel(before, [s[c]["bad"] for s in services.values()], engine, USE.get(c, FULL))
        if c not in USE:
            continue
        changed = transfer[c]
        require(changed["old"] == before, "unchanged primary detector")
        check_panel(changed["new"], [s[c]["bad"] for s in dual.values()], engine, FULL)
        lost = sorted(int(k) for k in valid if dual[k][c]["bad"] and not services[k][c]["bad"])
        missed = sorted(int(k) for k in valid
                        if dual[k][c]["bad"] and not (dual[k][c]["bad"] & before["mask"]))
        require(lost == missed == [row[0] for row in changed["lost"]], "lost witnesses")
        require(len(missed) == changed["counts"]["new_uncovered"], "transferred misses")


def plan(names, rule, screens):
    if rule in ("used", "open"):
        yield "open", "open", USE.get(names[0], FULL) if len(names) == 1 and rule == "used" else FULL
    if rule in ("two", "learn"):
        for c in names:
            yield "screen", c, screens[c]
    for c in names:
        mask = FULL - screens.get(c, 0)
        if rule == "stream":
            for i in range(32):
                yield "validate", c, 1 << i
        elif mask:
            yield "validate", c, mask


def check_run(names, rule, probes, services, run, stats):
    screens = dict.fromkeys(names, 3) if rule in ("two", "learn") else {}
    completed, attempted, costs, decisions = {}, set(), Counter(), Counter()
    total = retries = refusals = escapes = 0
    for i, (p, row) in enumerate(zip(probes, run["rows"], strict=True), 1):
        t = p["truth"]
        charge = sum(rate[0] for rate in p["rates"])
        bill = [["probe", "", FULL, charge, None]]
        extra = {}
        if t is None:
            status = "invalid"
        elif str(t) in completed or (rule == "first" and t in attempted):
            status = "skip"
        else:
            retries += int(t in attempted)
            attempted.add(t)
            cases = services[str(i)]
            good = all(cases[n]["bad"] == 0 for n in names)
            for phase, c, mask in plan(names, rule, screens):
                case = p[c] if c == "open" else cases[c]
                indices = positions(mask)
                work = sum(case["cost"][r] if c == "open" else
                           sum(f+b for _, _, f, b in case["trials"][r]) for r in indices)
                failed = case["bad"] & mask
                bill.append([phase, c, mask, work, failed])
                if failed:
                    status = "failed" if phase == "validate" else "reject"
                    escapes += int(status == "failed" and rule not in ("full", "stream"))
                    refusals += int(status == "reject" and good)
                    if rule == "learn" and status == "failed":
                        j = min(positions(failed))
                        extra["learn"] = [c, j]
                        screens[c] += 1 << j
                    break
            else:
                require(good, "false delivery")
                status = "deliver"
                completed[str(t)] = {"id": i, "allowed": names,
                                     "excluded": [c for c in CONTEXTS if c not in names]}
        for stage, _, _, amount, _ in bill:
            costs[stage] += amount
            total += amount
        decisions[status] += 1
        require(row == dict(id=i, truth=t, charges=bill, end=total, result=status, **extra),
                (rule, i, "invoice"))
    require(run["work"] == total and run["memory"] == screens and run["manifest"] == completed,
            (rule, "scope"))
    require(stats == dict(decisions=dict(decisions), retries=retries, work=total, phases=dict(costs),
                          retained=sum(m.bit_count() for m in screens.values()), escaped=escapes,
                          available=len(completed), false_refusals=refusals,
                          prefixes=[len(p["delivered"]) for p in run["prefixes"]]), (rule, "summary"))

def check_limits(run, baseline, goals):
    for q, record in zip(range(1, 5), run["prefixes"], strict=True):
        cap = q*baseline//4
        done = set()
        halt = None
        for row in run["rows"]:
            if row["end"] <= cap:
                if row["result"] == "deliver":
                    done.add(row["truth"])
                continue
            # Locate the first interrupted charge by subtracting the unpaid tail.
            after = row["end"]
            for phase, name, mask, amount, _ in reversed(row["charges"]):
                after -= amount
                if after <= cap:
                    halt = [row["id"], phase, name, mask, cap-after, amount]
                    break
            require(halt, "unaccounted prefix")
            break
        require(record == dict(cap=cap, spent=min(cap, run["work"]), halt=halt,
                               delivered=sorted(done), missed=sorted(set(goals)-done)), (q, "prefix"))


def check_filters(names, probes, services, summary):
    count = {rule: dict.fromkeys(["miss", "permit", "refuse", "reject"], 0)
             for rule in ("standalone", "two", "open", "used")}
    used = USE.get(names[0], FULL) if len(names) == 1 else FULL
    goals = set()
    for k, s in services.items():
        probe = probes[int(k)-1]
        success = all(not s[c]["bad"] for c in names)
        if success:
            goals.add(probe["truth"])
        accepts = [True, all(not (s[c]["bad"] & 3) for c in names), not probe["open"]["bad"],
                   not (probe["open"]["bad"] & used)]
        for table, accepted in zip(count.values(), accepts, strict=True):
            table[("permit" if success else "miss") if accepted else
                  ("refuse" if success else "reject")] += 1
    require(summary["filters"] == count and summary["attainable"] == len(goals), "filter counts")
    half = {k: v["prefixes"][1] for k, v in summary["policies"].items()}
    eligible = [r for r in RULES[3:] if half[r] > max(half["full"], half["stream"])
                and summary["policies"][r]["available"] == len(goals)]
    require(eligible == summary["preferred"], "preference")


def main():
    config = load("experiments/m56.json")
    doc = load("results/M56.json")
    report = doc["result"]
    data = load("results/M56-contracts.json.gz", doc["raw_sha256"]["M56-contracts.json.gz"])
    templates = load("experiments/m56_programs.json.gz", report["grammar"])
    standalone = load("experiments/m56_standalone.json.gz", report["standalone"])
    supplement = load("benchmarks/M56-wiring.json")
    extra = load("benchmarks/M56-wiring.json.gz", supplement["raw_sha256"])
    forecast = load("experiments/m56_predictions.json.gz", supplement["prediction"])
    for engine in config["engines"]:
        probes = standalone[engine]
        services = data[engine]["services"]
        check_edges(engine, templates["order"], probes, services, forecast[engine],
                    extra[engine]["cases"], supplement["engines"][engine])
        for task, names in config["requests"].items():
            logs = data[engine]["logs"][task]
            result = report["engines"][engine]["requests"][task]
            for rule in RULES:
                run = logs[rule]
                check_run(names, rule, probes, services, run, result["policies"][rule])
                check_limits(run, logs["full"]["work"], templates["goals"])
            check_filters(names, probes, services, result)
        print("M56 prices, prefixes and lower bounds OK", engine)


if __name__ == "__main__":
    main()
