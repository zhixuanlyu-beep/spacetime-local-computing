"""M50. Rebuild full online invoices and separate primary from later claims."""
from collections import Counter
import gzip
from hashlib import sha256
import sys

from .edition import spec
from .evidence import canonical, check, parse
from .online_billing import check_inputs, invoice, tasks
from .protocol import ROOT

EXTRA = ("shuffled", "revisit")


def options(cfg, name):
    for rule in [*cfg["rules"], "gap"]:
        yield rule, ""
        if rule != "cold" and name.startswith(("groups/", "arrival/")):
            yield rule, "bundle"
            if name.endswith("/learned"):
                yield rule, "macro"


def inputs(cfg):
    raw = gzip.decompress((ROOT/cfg["input"]).read_bytes())
    prefix = (ROOT/cfg["prefix"]).read_bytes()
    check(sha256(raw).hexdigest(), cfg["uncompressed_sha256"])
    check(sha256(prefix).hexdigest(), cfg["prefix_sha256"])
    sources, prior = parse(raw), parse(prefix)
    check(sum(prior["training"].values()), 359978)
    return sources, prior


def generate(p):
    cfg = p["primary"]
    sources, prior = inputs(cfg)
    layouts, bills = {}, {}
    for cohort in cfg["cohorts"]:
        check_inputs(sources[cohort])
        layouts[cohort] = {}
        for name in cfg["layouts"]:
            stock, tables = tasks(sources[cohort], prior["prefix"][cohort], name)
            memo = {}
            for cap in cfg["capacities"]:
                for rule, ban in options(cfg, name):
                    before = set()
                    for w in (*cfg["workloads"], *EXTRA):
                        row = invoice(name, cap, rule, ban, w, stock, tables, memo)
                        before.add(row["front"])
                        bills.setdefault(f"{cohort}/{w}", []).append(row)
                    check(len(before), 1)
            check(max(stock.size.values()) <= cfg["temporary"], True)
            layouts[cohort][name] = len(stock.checked)
        print("M50 rebuilt", cohort, sum(layouts[cohort].values()), "layouts", file=sys.stderr)
    for rows in bills.values():
        rows.sort(key=lambda r: (r["name"], r["cap"], r["rule"], r["ban"]))
    check(sum(map(len, bills.values())), p["expected_rows"])
    check(sha256(canonical(bills)).hexdigest(), p["receipts_sha256"])
    return layouts, bills


def price(row, rate=1, paid=True):
    return row["base"] + rate*(row["layout"]+row["policy"]) + (row["learning"] if paid else 0)


def whole(row):
    return row["name"].startswith(("whole/", "shortest"))


def group(row):
    return row["name"].startswith(("groups/", "arrival/"))


def label(row):
    return ":".join(v for v in (row["name"], row["rule"], row["ban"]) if v)


def conditions(rows, rate, paid):
    scored = [(price(r, rate, paid), label(r), r) for r in rows]

    def best(test):
        return min((v, k) for v, k, r in scored if test(r))

    def control(r):
        return (r["rule"] == "cold" or not group(r) or bool(r["ban"])
                or r["name"].endswith("/no_book"))

    limit = best(control)
    productive, winners = [], []
    for v, k, r in scored:
        if control(r):
            continue
        if all(sum(r["suffix"][role][4::2]) for role in ("bundle", "macro")):
            productive.append(k)
            if v < limit[0]:
                winners.append(k)
    record = {"whole": best(whole), "group": best(group),
              "node": best(lambda r: r["name"].startswith("parts/")),
              "whole_cold": best(lambda r: whole(r) and r["rule"] == "cold"),
              "best": best(lambda r: True), "limit": limit, "productive": productive,
              "primary": "groups/learned:lease" in winners, "passes": winners}
    fixed = next((r for r in rows if label(r) == "shortest:gap"), None)
    if fixed is not None:
        # The whole-program layout has no planning fee. This compares
        # one fixed rule to the exact offline policy on the same programs.
        charge = price(fixed, rate, paid)
        record.update(fixed=charge, gap_to_best=charge-record["best"][0],
                      same_program_offline=fixed["bound"]["exact"],
                      gap_to_offline=charge-fixed["bound"]["exact"])
    return record


def summarize(bills, cfg):
    summary = {}
    for panel in ("registered", "combined"):
        for rate in cfg["prices"]:
            for paid in (False, True):
                results = {}
                for key, source in bills.items():
                    if panel == "registered" and key.split("/")[1] in EXTRA:
                        continue
                    for cap in cfg["capacities"]:
                        rows = [r for r in source if r["cap"] == cap and
                                (panel == "combined" or r["rule"] != "gap")]
                        r = conditions(rows, rate, paid)
                        results[key+"/"+str(cap)] = r
                counts = {"conditions": len(results),
                          "whole_best": sum(r["whole"][0] == r["best"][0] for r in results.values()),
                          "whole_beats_group": sum(r["whole"][0] < r["group"][0] for r in results.values()),
                          "primary": sum(r["primary"] for r in results.values()),
                          "eligible": sum(bool(r["productive"]) for r in results.values()),
                          "any_pass": sum(bool(r["passes"]) for r in results.values())}
                if panel == "combined":
                    counts.update(fixed_beats_group=sum(r["fixed"] < r["group"][0] for r in results.values()),
                                  max_regret=max(r["gap_to_best"] for r in results.values()),
                                  exceptions=sorted(k for k, r in results.items() if r["fixed"] >= r["group"][0]))
                name = f"{panel}/{rate}/"+("trained" if paid else "ready")
                summary[name] = {"counts": counts, **({"conditions": results} if rate == 1 else {})}
    return summary


def artifacts():
    p = spec("M50")
    layouts, bills = generate(p)
    totals = {"primary": Counter(), "stress": Counter()}
    for k, group_rows in bills.items():
        for row in group_rows:
            tag = "stress" if k.split("/")[1] in EXTRA or row["rule"] == "gap" else "primary"
            totals[tag].update(runs=1, requests=320, calls=row["calls"], hits=row["hits"],
                               installs=row["loads"], gates=row["execution"], returns=row["returns"])
    report = {"layouts": layouts, "tests_per_layout": 128, "counts": totals,
              "analysis": summarize(bills, p["primary"])}
    return report, {"M50-online.json.gz": canonical(bills)}
