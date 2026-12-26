"""Held-out circuits after two separately sealed training procedures."""
from collections import Counter
from dataclasses import asdict
from hashlib import sha256
from random import Random

from .boolean import anf, checked_roles, optimize
from .components import load_library
from .edition import spec
from .evidence import canonical, check, parse
from .m16 import observe
from .mining import fresh
from .order_mining import expand, original
from .protocol import ROOT
from .regions import compile_cover, cover, scan
from .synthesis import source_tables

ORDER_BOOK = "4ee2f3a8c050a8a0762d47eaaad0aea02b5771af1e179241b0a3f090425b9bbd"
STUDIES = ("primary", "expanded", "selected_order")


def libraries(roles):
    bank = original()
    raw = (ROOT/"experiments/m21_order_library.json").read_bytes()
    check(sha256(raw).hexdigest(), ORDER_BOOK)
    extra = parse(raw)
    check(expand(bank, roles), extra)
    return bank, extra


def formula(n, rng):
    """Random read-once trees over all variables. Synthesis sees only the table."""
    mask = (1 << (1 << n))-1
    cols = [sum(int(v) << (64*i) for i, v in enumerate(row)) for row in source_tables(n)]
    while len(cols) > 1:
        a = cols.pop(rng.randrange(len(cols)))
        b = cols.pop(rng.randrange(len(cols)))
        z = rng.randrange(6)
        base = (a & b, a | b, a ^ b)[z % 3]
        cols.append(base if z < 3 else base ^ mask)
    return cols[0]


def held_out(bank):
    seen = {(row["width"], int(row["canonical"], 16)) for row in bank["inputs"]}
    for group in spec("M21")["test"]:
        n, rng = group["width"], Random(group["seed"])
        generate = (lambda: rng.getrandbits(1 << n)) if group["kind"] == "uniform" else lambda: formula(n, rng)
        rows, draws = fresh(n, group["count"], seen, generate)
        yield group["name"], rows, draws


def measure(program, truth):
    """Single deployment with arbitrary repeated calls and eventual retirement."""
    observed = observe(truth, program)
    gates = len(program.gates)
    installation = 1 + 3*gates + 2*sum(len(g.ports) for g in program.gates) + 3*program.width
    marginal = 2*(program.inputs+1)+gates+program.width
    return {"gates": gates, "scratch": program.scratch, "depth": observed["depth"],
            "read": observed["first_read"], "trials": observed["trials"],
            "load_retire": installation, "per_call": marginal,
            "one": installation+marginal, "sixteen": installation+16*marginal}


def evaluate(n, truth, canonical_truth, roles, bank, extra):
    first, selected, effort = optimize(n, truth)
    programs, records, index = [], [], {}

    def certify(p):
        rep = (p.gates, p.scratch)
        if rep not in index:
            index[rep] = len(records)
            programs.append([g.as_list() for g in p.gates])
            records.append(measure(p, truth))
        return index[rep]

    algebra = certify(anf(n, truth, roles))
    groups = {}
    for name, graph, lib in (("primary", first, bank), ("expanded", first, extra),
                             ("selected_order", selected, extra)):
        regions, tally = scan(graph, roles)
        allowed = {k: tuple(v) for k, v in lib["books"].items()}
        allowed["unbounded"] = tuple(sorted({r.key for r in regions if r.saving > 0}))
        runs = {}
        made = {}
        for tag, keys in allowed.items():
            savings, chosen = cover(len(graph.nodes), regions, set(keys))
            if chosen not in made:
                made[chosen] = certify(compile_cover(graph, chosen, roles))
            ix = made[chosen]
            check(records[ix]["gates"]+savings, graph.rank()[0])
            runs[tag] = {"index": ix, "sites": [regions.index(r) for r in chosen]}
        groups[name] = {"order": graph.order, "nodes": len(graph.nodes), "tally": tally,
                        "candidates": [asdict(r) for r in regions], "runs": runs}
    check(groups["primary"]["runs"]["no_book"], groups["expanded"]["runs"]["no_book"])
    return {"width": n, "table": format(truth, "x"), "canonical": format(canonical_truth, "x"),
            "cost": effort, "anf": algebra, "programs": programs, "metrics": records, "studies": groups}


def training_effort(bank, reference):
    """A declared external search sensitivity proxy, never called a gate count."""
    cost = Counter({k: bank["effort"][k] for k in ("interval_visits", "node_visits", "emitted_gates")})
    cost["task_permutations"] = sum(v["permutations"] for v in reference["draws"].values())
    cost["interval_probes"] = sum(bank["tally"].values())
    cost["boundary_permutations"] = 6*sum(bank["tally"].get(k, 0) for k in ("useful", "no_saving"))
    cost["row_reads"] = bank["effort"].get("row_reads", sum(1 << r["width"] for r in reference["inputs"]))
    return dict(cost)


def payback(no_book, learned, fee):
    fixed = no_book["load_retire"]-learned["load_retire"]
    variable = no_book["per_call"]-learned["per_call"]
    if fixed+variable > fee:
        repeats = 1
    elif variable > 0:
        repeats = (fee-fixed)//variable+1
    else:
        repeats = None
    return {"external_proxy": fee, "fixed_gain": fixed, "gain_per_call": variable,
            "threshold_for_positive_net": repeats}


def compare(rows, study, effort):
    totals, wins, delta, tally = {}, Counter(), [], Counter()
    visits = 0
    for row in rows:
        region = row["studies"][study]
        tally.update(region["tally"])
        visits += sum(region["tally"].values())+7*len(region["candidates"])+region["nodes"]
        scores = row["metrics"]
        per = {k: scores[run["index"]] for k, run in region["runs"].items()}
        for k, values in per.items():
            totals.setdefault(k, Counter()).update(values)
        ref, learned = per["no_book"], per["learned"]
        actual = learned["gates"]
        wins["affected"] += int(actual < ref["gates"])
        wins["lower_service"] += int(learned["one"] < ref["one"])
        wins["higher_service"] += int(learned["one"] > ref["one"])
        wins["extra_scratch"] += int(learned["scratch"] > ref["scratch"])
        wins["depth_increased"] += int(learned["depth"] > ref["depth"])
        if actual < ref["gates"]:
            delta.append({"width": row["width"], "table": row["table"],
                          "before": ref["gates"], "after": actual})
    scores = {k: dict(totals[k]) for k in ("no_book", "learned", "fixed", "unbounded")}
    random = [totals[str(i)]["gates"] for i in range(21100, 21116)]
    trained = scores["learned"]
    criterion = (trained["gates"] < min(scores["no_book"]["gates"], scores["fixed"]["gates"])
                 and trained["gates"]*len(random) < sum(random))
    return {"tasks": len(rows), "cost": scores, "random_gates": random, "transfer": criterion,
            "tally": dict(tally), "changes": dict(wins), "examples": delta,
            "test_probes": visits,
            "payback": payback(scores["no_book"], trained, sum(effort.values())+visits)}


def stronger(rows):
    totals = Counter()
    for row in rows:
        def gates(k, book="no_book"):
            return row["metrics"][row["studies"][k]["runs"][book]["index"]]["gates"]
        basic = min(row["metrics"][row["anf"]]["gates"], gates("primary"), gates("selected_order"))
        totals["anf"] += row["metrics"][row["anf"]]["gates"]
        totals["selected"] += gates("selected_order")
        totals["best"] += basic
        for name in STUDIES:
            revised = min(basic, gates(name, "learned"))
            totals["best_with_"+name] += revised
            totals["improved_by_"+name] += int(revised < basic)
        totals["orders"] += row["cost"]["orders"]
        totals["row_reads"] += row["cost"]["row_reads"]
    return dict(totals)


def artifacts():
    roles = checked_roles(load_library())
    bank, extra = libraries(roles)
    efforts = {"primary": training_effort(bank, bank), "expanded": training_effort(extra, bank)}
    data, summary, combined, draws = {}, {}, [], {}

    def group(rows):
        return {name: compare(rows, name, efforts["primary" if name == "primary" else "expanded"])
                for name in STUDIES} | {"whole": stronger(rows)}

    for name, tables, stats in held_out(bank):
        draws[name] = stats
        data[name] = [evaluate(*t, roles, bank, extra) for t in tables]
        combined.extend(data[name])
        summary[name] = group(data[name])
    summary["all"] = group(combined)
    trials = sum(v["trials"] for r in combined for v in r["metrics"])
    return {"books": {name: {"pool": len(b["pool"]), "keys": b["books"]["learned"],
                             "random_sets": len({tuple(v) for k, v in b["books"].items() if k.isdigit()}),
                             "training": b["training_costs"]["learned"], "effort": efforts[name]}
                      for name, b in (("primary", bank), ("expanded", extra))},
            "draws": draws, "cohorts": summary, "tables": len(combined),
            "distinct_per_table": sum(len(r["metrics"]) for r in combined),
            "complete_trials": trials}, {"M21-circuits.json.gz": canonical(data)}
