"""M66. Calibrating a common observer without a free ordinal or sector."""
from collections import Counter, defaultdict
from functools import cache

from .edition import spec
from .evidence import canonical, check
from .hint_solver import color, cover
from .readout_search import material
from .shared_access import classify, groups, matrix, order, source, switch, test, vector

ARCHIVE = "M66-advice.json.gz"


def advice(rows, mat, ids, verify):
    edges = [sum(1 << j for j, v in enumerate(ids) if mat[u][v][0] or mat[v][u][0])
             for u in ids]
    graph = color(edges)
    words = cover([rows[i]["words"] for i in ids])
    for design in (graph, words):
        # Solver internally numbers the promised subset from zero.
        check(sorted(i for block in design["tags"] for i in block), list(range(len(ids))))
        design["clique"] = [ids[i] for i in design["clique"]]
        for k, part in enumerate(design["tags"]):
            block = design["tags"][k] = [ids[i] for i in part]
            if not block or any(mat[i][j][0] for i in block for j in block):
                raise ArithmeticError("a tag joins contradictory inputs")
            if design is words:
                for i in block:
                    verify(i, design["programs"][k])
        for i in design["clique"]:
            for j in design["clique"]:
                if i != j:
                    if design is words:
                        check(bool(rows[i]["words"] & rows[j]["words"]), False)
                    elif not (mat[i][j][0] or mat[j][i][0]):
                        raise ArithmeticError("invalid conflict witness")
    if graph["bounds"][0] > words["bounds"][1]:
        raise ArithmeticError("language beats measurement bound")
    return {"measurement": graph, "word": words}


def count_group(counts, key, data):
    meter = counts[key]
    meter["groups"] += 1
    meter[data["kind"]] += 1
    meter["joint"] += int(data["full"] is None)
    meter["local"] += int(data["local"] is None)
    meter["members"] += len(data["members"])


def campaign(r, cfg, training):
    rows, work, errors = source(r, cfg, training)
    mat, checks = matrix(rows, r, errors)
    work.update(checks)
    records, counts = defaultdict(list), defaultdict(Counter)
    costs = defaultdict(list)
    vectors = [[vector(col, r) for col in row["pair"]] for row in rows]

    @cache
    def verify(i, key, fixed=False):
        test(vectors[i], key, fixed)

    for name, members in groups(rows):
        raw = classify(rows, mat, members)
        count_group(counts, name, raw)
        if raw["word"]:
            for i in members:
                verify(i, raw["word"])
        trial = {"whole": raw}
        if name == "pair" and raw["kind"] == "measurement_only":
            a, b = members
            flag = switch(rows[a], rows[b])
            trial["switch"] = flag
            if flag:
                verify(a, flag, True)
                verify(b, (flag[0], 1-flag[1]), True)
                counts[name]["routed"] += 1
        if name not in ("pair", "known"):
            ready = [i for i in members if rows[i]["words"]]
            if ready:
                sub = classify(rows, mat, ready)
                count_group(counts, name+"_ready", sub)
                if sub["word"]:
                    for i in ready:
                        verify(i, sub["word"])
                trial["ready"] = sub
                if name in ("cut", "sector", "all"):
                    solution = trial["advice"] = advice(rows, mat, ready, verify)
                    costs[name].append({k: v["bounds"] for k, v in solution.items()})
            else:
                counts[name]["empty"] += 1
        records[name].append(trial)
    work["selected_columns"] = 2*verify.cache_info().currsize
    verify.cache_clear()
    if r >= 2 and counts["all_ready"]["local"]:
        errors.append(["unexpected_universal_reader", r])
    summary = {"checks": work, "predictions_failed": errors, "groups": counts}
    summary["advice"] = {name: {mode: [max(v[mode][k] for v in values) for k in range(2)]
                                  for mode in ("measurement", "word")} for name, values in costs.items()}
    summary["open_bounds"] = sum(lo != hi for values in costs.values() for obj in values
                                 for lo, hi in obj.values())
    contexts = [{"u": row["u"], "m": row["m"], "vectors": vectors[i],
                 "words": sorted(row["words"], key=order), "flags": sorted(row["flags"], key=order)}
                for i, row in enumerate(rows)]
    return summary, {"contexts": contexts, "opposite": mat, "groups": records}


def artifacts():
    cfg, calibration = spec("M66"), material(spec("M64"))
    trials, summary, work = {}, {}, Counter()
    for r in cfg["capacities"]:
        report, records = campaign(r, cfg, calibration)
        trials[str(r)] = records
        summary[str(r)] = report
        work.update(report["checks"])
    return {"capacities": summary, "checks": dict(work),
            "scope": "One copy at O. Availability assumed only for ready groups and tag costs. "
                     "No internal tag generator or synthesis of arbitrary measurements."}, {
        ARCHIVE: canonical(trials)}
