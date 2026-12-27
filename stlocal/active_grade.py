"""Post-freeze grading, including failures, separate from all M38 query policies."""
from collections import Counter
from hashlib import sha256

from .evidence import canonical
from .inference import prediction
from .observer_circuit import representation
from .readout_machine import distinguish


def identity(view, table):
    """Canonical reachable numbering; compare behavior, not device names."""
    order, labels, rows = [0], {0: 0}, []
    for j in order:
        out, *successors = table[j]
        for k in successors:
            if k not in labels:
                labels[k] = len(order)
                order.append(k)
        rows.append([out, *(labels[k] for k in successors)])
    if len(order) != len(table):
        raise ValueError("unreachable reference state")
    return sha256(canonical([view, rows])).hexdigest()


def grade(candidate, table):
    if table is None:
        return {"result": "open"}
    if "limit" in candidate:
        return {"result": "limit", "reason": candidate["limit"]}
    machine = candidate["machine"]
    word = distinguish(machine, table)
    if word is None:
        if candidate["training_errors"] or not candidate["permutation"]:
            raise ArithmeticError("inconsistent all-word result")
        return {"result": "exact", "mapping": representation(machine, table)}
    return {"result": "wrong", "word": word, "expected": prediction(table, word),
            "predicted": prediction(machine, word)}


def metrics(group, policies):
    accounts = {}
    success = {}
    for tag in policies:
        total = Counter()
        good = set()
        for name, row in group.items():
            result = row["grades"][tag]["result"]
            trial = row["models"][tag]
            total["attempts"] += 1
            total[result] += 1
            total["budget_hits"] += int("limit" in trial)
            if result == "exact":
                good.add(name)
            total["permutation_misses"] += int(result == "wrong" and trial["permutation"])
            total["training_misses"] += int(bool(trial.get("training_errors")))
            total["collisions"] += len(trial["history"])
            total["longest"] = max(total["longest"], len(trial["longest"]))
            for label in ("queries", "requests", "symbols"):
                total[label] += trial[label]
        accounts[tag] = dict(total)
        success[tag] = good
    if not group:
        return {"count": 0, "passes": None, "methods": accounts}
    main, cost = success["adaptive3"], accounts["adaptive3"]
    fixed = accounts["fixed5"]
    delta = {k: {"gained": sorted(main-ids), "lost": sorted(ids-main)}
             for k, ids in success.items() if k != "adaptive3"}
    passes = (not cost.get("open", 0) and main >= success["fixed5"] and main > success["fixed3"]
              and cost["queries"] < fixed["queries"] and cost["symbols"] < fixed["symbols"])
    return {"count": len(group), "passes": passes, "methods": accounts, "changes": delta}


def summarize(entries, policies):
    prior = {v["behavior"] for v in entries.values() if v["cohort"] == "known" and v["behavior"]}
    panels, one_each = {}, {}
    for name, item in sorted(entries.items()):
        if item["cohort"] == "held" and item["behavior"] and item["behavior"] not in prior:
            one_each.setdefault(item["behavior"], name)
    for label in ("known", "held", "novel"):
        keys = ({k for k, v in entries.items() if v["cohort"] == label}
                if label != "novel" else set(one_each.values()))
        rows = {k: entries[k] for k in sorted(keys)}
        panels[label] = metrics(rows, policies)
        panels[label]["distinct"] = len({x["behavior"] for x in rows.values() if x["behavior"]})
        panels[label]["by_view"] = {
            view: metrics({k: v for k, v in rows.items() if v["view"] == view}, policies)
            for view in ("joint", "p", "g")}
    return panels, one_each
