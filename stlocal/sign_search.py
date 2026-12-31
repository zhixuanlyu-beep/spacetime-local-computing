"""M70. Try real controllers on a complete transcript and a specified continuation."""
from collections import Counter
from random import Random

from .evidence import check
from .sign_material import ordered


def selection(rows):
    return sum(3 << (2*x) for x in {w//2 for w in rows})


def audit_row(engine, form, solo, services, pairs, fits):
    """Bill a standalone probe even when its truth disagrees. No charged open checks."""
    gate = engine == "reversible"
    agree = all([solo["truth"] >> (w//2) & 1 == w % 2 for w in pairs])
    check(agree, form.m in fits)
    bill = Counter(solo_work=solo["work"], solo_calls=64)
    bill["solo_gate_sites" if gate else "solo_IC_cells"] = solo["initial"]*(1 if gate else 64)
    if not agree:
        return {"match": False, "bill": dict(bill)}
    mask = selection(pairs)
    bad, outside = {}, {}
    for name, data in services.items():
        space = data["space"]
        bad[name] = data["bad"] & mask
        outside[name] = data["bad"] & ~mask
        if gate:
            bill["service_gate_sites"] += space["gate_sites"]
        for idx, group in enumerate(data["trials"]):
            if mask >> idx & 1:
                for _, back, fw, rev in group:
                    bill["service_calls"] += 1
                    bill["service_returns"] += int(back is not None)
                    bill["service_forward"] += fw
                    bill["service_reverse"] += rev
                    if not gate:
                        initial, undo = space["initial"]
                        bill["service_IC_cells"] += initial+undo*int(back is not None)
    return {"match": True, "bill": dict(bill), "bad": bad, "outside": outside,
            "usable": not any(bad.values())}


def candidates(forms, order, policy, fits):
    for i in order:
        f = forms[i]
        if ("typed" in policy and f.slot != "typed") or ("fit" in policy and f.m not in fits):
            continue
        yield i


def run(forms, audit, order, policy, fits, size):
    bill = Counter(tickets=0, retries=0, fit_probes=0, transcript_tests=0)
    if "fit" in policy:
        bill["fit_probes"] = 15*size
    first, accepted = None, None
    for i in candidates(forms, order, policy, fits):
        row = audit[i]
        bill.update(row["bill"])
        bill["transcript_tests"] += size
        bill["tickets"] += 1
        if row["match"]:
            if first is None:
                first = i
            if row["usable"]:
                accepted = i
                break
            bill["retries"] += 1
    if bool(fits) != (accepted is not None):
        raise ArithmeticError("incomplete material in unrestricted search")
    return {"first": first, "accepted": accepted, "bill": dict(bill)}


def shuffled(forms, policies, audit, orders, fits):
    """Count tickets only. Reuse the exact same previously measured rows."""
    attempts = {}
    for policy in policies:
        results = []
        for order in orders:
            steps, first, chosen = 0, None, None
            for i in candidates(forms, order, policy, fits):
                steps += 1
                if audit[i]["match"] and first is None:
                    first = i
                if audit[i].get("usable"):
                    chosen = i
                    break
            results.append([steps, first, chosen])
        attempts[policy] = results
    return attempts


def decisions(cfg, groups, solo, physical):
    forms = ordered(cfg)
    policies = cfg["search"]["policies"]
    orders = []
    for i in range(cfg["search"]["shuffles"]):
        positions = list(range(len(forms)))
        Random(7000+i).shuffle(positions)
        orders.append(positions)
    for data in groups.values():
        pairs, fits = data["pairs"], data["fits"]
        controllers = {}
        for engine, table in physical.items():
            report = [audit_row(engine, f, rec["solo"], t, pairs, fits)
                      for f, rec, t in zip(forms, solo["engines"][engine], table, strict=True)]
            primary = {p: run(forms, report, range(len(forms)), p, fits, len(pairs))
                       for p in policies}
            sample = shuffled(forms, policies, report, orders, fits)
            controllers[engine] = {"trials": report, "primary": primary, "shuffle": sample}
        data["controllers"] = controllers
    return orders


def summary(cfg, groups, distribution):
    costs = {}
    caps, count = cfg["search"]["tickets"], cfg["search"]["shuffles"]
    for engine in cfg["engines"]:
        reports = {}
        for p in cfg["search"]["policies"]:
            totals, ok, extra = Counter(), [0]*len(caps), [[0]*len(caps) for _ in range(count)]
            first, wrong = 0, [0]*count
            for key, n in distribution.items():
                group = groups[key]["controllers"][engine]
                result = group["primary"][p]
                for k, v in result["bill"].items():
                    totals[k] += v*n
                if result["accepted"] is None:
                    continue
                first += n*int(result["first"] != result["accepted"])
                for j, cap in enumerate(caps):
                    ok[j] += n*int(result["bill"]["tickets"] <= cap)
                for r, (cost, init, final) in enumerate(group["shuffle"][p]):
                    if final is None:
                        raise ArithmeticError("shuffle lost a certifiable program")
                    wrong[r] += n*int(init != final)
                    for j, cap in enumerate(caps):
                        extra[r][j] += n*int(cost <= cap)
            reports[p] = {"full_cost": dict(totals), "bad_first": first, "delivered": ok,
                          "shuffle_bad_first": [min(wrong), sum(wrong), max(wrong)],
                          "shuffle_delivered": [[min(col), sum(col), max(col)]
                                                for col in zip(*extra, strict=True)]}
        costs[engine] = reports
    return costs


def accepted_outputs(group, physical):
    """Sign bit on initially zero Y,Z from the real FIFO tap. Check LIFO too."""
    results = {}
    for engine, summary in group["controllers"].items():
        pick = summary["primary"]["scan"]["accepted"]
        if pick is None:
            continue
        tap = physical[engine][pick]["tap"]
        signs = {}
        for code in group["pairs"]:
            x, bit = divmod(code, 2)
            row = tap["trials"][2*x]
            for fw, back, _, _ in row[:2]:
                check([fw, back], [4*x+3*bit, 4*x])
            signs[x] = row[0][0] >> 1 & 1
        results[engine] = signs
    return results
