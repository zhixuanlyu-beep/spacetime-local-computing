"""M50. Replay one policy, audit its bill and expose calls for selected jobs."""
import argparse
import gzip
from hashlib import sha256
import json

from .edition import IDS, spec
from .evidence import check, parse, path_for
from .m50 import EXTRA, conditions, inputs, label, options, price
from .online_billing import invoice, tasks


def receipts(p):
    doc = parse(path_for("M50").read_bytes())
    check(doc["protocol"], IDS["M50"])
    name = "M50-online.json.gz"
    raw = gzip.decompress((path_for("M50").parent/name).read_bytes())
    check(sha256(raw).hexdigest(), p["receipts_sha256"])
    check(doc["raw_sha256"][name], p["receipts_sha256"])
    return parse(raw)


def query(cohort, workload, capacity, *, name="shortest", rule="gap", ban="",
          rate=1, paid=True, job=73, length=1, primary=False):
    p = spec("M50")
    cfg = p["primary"]
    if (cohort not in cfg["cohorts"] or workload not in (*cfg["workloads"], *EXTRA)
            or type(capacity) is not int or capacity not in cfg["capacities"]
            or name not in cfg["layouts"] or (rule, ban) not in options(cfg, name)
            or type(rate) is not int or rate not in cfg["prices"]
            or type(job) is not int or type(length) is not int
            or job < 0 or length < 1 or job+length > 320
            or (primary and (workload in EXTRA or rule == "gap"))):
        raise ValueError("unsupported setting, ban or request range")
    data, prior = inputs(cfg)
    stock, tables = tasks(data[cohort], prior["prefix"][cohort], name)
    actions = []
    row = invoice(name, capacity, rule, ban, workload, stock, tables, {}, trace=actions)
    rows = [r for r in receipts(p)[cohort+"/"+workload] if r["cap"] == capacity
            and (not primary or r["rule"] != "gap")]
    check([r for r in rows if label(r) == label(row)], [row])
    comparison = conditions(rows, rate, paid)
    charges = dict(base=row["base"], layout=rate*row["layout"], policy=rate*row["policy"],
                   learning=row["learning"] if paid else 0)
    check(sum(charges.values()), price(row, rate, paid))
    return {"cohort": cohort, "workload": workload, "capacity": capacity,
            "comparison": "registered" if primary else "combined", "method": label(row),
            "rate": rate, "training_charged": paid, "charges": charges, "total": sum(charges.values()),
            "best_in_hindsight": {k: comparison[k] for k in ("whole", "group", "node", "best")},
            "learned_passes": comparison["passes"], "offline_base": row["bound"],
            "usage": {k: row[k] for k in ("calls", "loads", "hits", "admissions", "high", "peak",
                                           "rent", "probes", "execution", "returns", "fees", "suffix")},
            "trace": [a for a in actions[:-1] if job <= a["job"] < job+length], "close": actions[-1]}


def main():
    cfg = spec("M50")["primary"]
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("cohort", choices=cfg["cohorts"])
    ap.add_argument("workload", choices=(*cfg["workloads"], *EXTRA))
    ap.add_argument("capacity", type=int, choices=cfg["capacities"])
    ap.add_argument("--name", default="shortest", choices=cfg["layouts"])
    ap.add_argument("--rule", default="gap", choices=(*cfg["rules"], "gap"))
    ap.add_argument("--ban", default="", choices=("bundle", "macro"))
    ap.add_argument("--rate", type=int, default=1, choices=cfg["prices"])
    ap.add_argument("--ready", dest="paid", action="store_false", help="omit training and scans")
    ap.add_argument("--primary", action="store_true", help="registered comparisons only, excludes gap")
    ap.add_argument("--job", type=int, default=73, help="first request, numbered from zero")
    ap.add_argument("--length", type=int, default=1, help="number of consecutive requests to show")
    args = ap.parse_args()
    try:
        report = query(**vars(args))
    except ValueError as err:
        ap.error(str(err))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
