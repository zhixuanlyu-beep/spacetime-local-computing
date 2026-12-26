"""Cumulative audit and five compact views of actual fourth-campaign evidence."""
from collections import Counter
from hashlib import sha256

from .edition import spec
from .evidence import canonical, check, parse, verify
from .m19 import archive, checkpoint
from .protocol import ROOT
from .rail_packing import report as packing
from .ring_counts import envelope, final_mask
from .scale import SOCKETS
from .scale_law import law
from .selectors import experiment


def fees(summary):
    bills = {}
    for family, cohort in summary["cohorts"].items():
        for change, group in cohort["outcomes"].items():
            for cap, panels in group["budgets"].items():
                for price, unit in panels["prices"].items():
                    for scope, row in unit.items():
                        key = "/".join((family, change, cap, price, scope))
                        costs = [row["learned"], row["same_gates"][0], row["whole"][0], row["other_parts"][0]]
                        check(row["passes"], row["macro_forward_hits"] > 0 and
                              costs[0] < min(costs[2], costs[3], row["ban"]))
                        bills[key] = costs + [row["macro_forward_hits"], row["passes"], row["ban"]]
    check(len(bills), 108)
    return bills


def ranks(data, indices, size):
    """Negative rank means an isolated witness that failed an enclosing context."""
    valid = set(indices["served"])
    missed = {int(k) for k in indices["rejected"]}
    first = [None]*size
    for j, row in enumerate(data, 1):
        if row[0] is not None and first[row[0]] is None:
            first[row[0]] = j
    if valid & missed or valid | missed != {t for t, row in enumerate(first) if row}:
        raise ValueError("lost a service outcome")
    return [(v or 0)*(-1 if t in missed else 1) for t, v in enumerate(first)]


def native(primary, newer, sample):
    archive27 = archive("M27-native.json.gz")
    groups = {}
    for key, group in primary["panels"].items():
        n = int(key[0])
        columns = []
        extra = newer["panels"][key]
        budgets = sorted(map(int, extra["IC-S"]["controls"]))
        for engine in ("reversible", "IC-S", "IC-P"):
            original = group[engine]
            results = archive27[key][engine]["rows"]
            column = ranks(results, original["service"], 1 << (1 << n))
            check([abs(x) or None for x in column], original["discovery"]["first"])
            for k, tally in original["budget"].items():
                check(sum(0 < q <= int(k) for q in column), tally["served"])
            columns.append(column)
        for engine in ("IC-S", "IC-P"):
            item = extra[engine]
            column = ranks(sample[key][engine]["rows"], item["service"], 1 << (1 << n))
            for k, tally in item["controls"].items():
                check(sum(0 < q <= int(k) for q in column), tally["served"])
            columns.append(column)
        groups[key] = {"budget": budgets, "single": extra["IC-S"]["one_selector_end"], "rank": columns}
    return groups


def observe(summary, plans):
    measured = archive("M28-observer.json.gz")
    raw, ranked = measured["raw"]["rows"], measured["ranked"]["rows"]
    left = [r["code"] & 16383 for r in raw[::14]]
    right = [r["code"] >> 14 for r in raw[:14]]
    check([len(left), len(right)], [1430, 14])
    for i, (a, b) in enumerate(zip(raw, ranked, strict=True)):
        check([a["origin"], b["origin"], a["code"], b["code"], a["ab"]["fired"]],
              [i, i, left[i//14] + (right[i % 14] << 14), i, b["ab"]["fired"]])
    check(summary["raw"]["views"], summary["ranked"]["views"])
    return {"left": left, "right": right, "views": summary["ranked"]["views"],
            "plans": plans["layouts"],
            "costs": {k: summary[k]["routes"][0] for k in ("raw", "ranked")},
            "echo": {k: {name: item["echo"] for name, item in summary[k]["environment"].items()}
                     for k in ("raw", "ranked")}}


def clock():
    raw = archive("M29-scales.json.gz")
    controls = {}
    for row in raw["primary"]:
        k, m = row["k"], row["m"]
        if row["gray"] or row["radius"] != 8*k+4 or row["seam"] or row["load"]:
            continue
        for setting, record in row["settings"].items():
            track = row["graphs"][str(record["graph"])]
            block = raw["blocks"][record["block"]]
            a, b = SOCKETS.get(setting, (-2, 1))
            paths = list(track["paths"])
            if setting == "cut_feedback":
                paths[2] = paths[1]
            ticks = []
            for path in paths:
                events = raw["trajectories"][path]["forward"]
                ticks.append([events.count(a), events.count(b)])
            for q, joint in enumerate(block["joint"]):
                check(joint, law(k, m, setting, q))
            controls[f"{k}/{m}/{setting}"] = {"ticks": ticks, "active": block["active"],
                                               "joint": block["joint"]}
    check(len(controls), 240)
    return controls


def ring():
    raw = archive("M30-rings.json.gz")["exhaustive"]
    programs, audit = {}, []
    for row in raw:
        r, word = row["r"], row["word"]
        levels = row["targets"]
        panel = programs.setdefault(str(r), [])
        code = 8*word+4*levels[0]+2*levels[1]+levels[2]
        check(len(panel), code)
        outcome = row["measured"]
        steps = []
        h = 0
        counts = Counter()
        for b, segment in enumerate(outcome["returns"], 1):
            on = levels[b-1]
            h += on
            check(segment["on"], on)
            wanted = envelope(r, word, b, h)
            check(segment["status"], "cycle" if wanted is None else "ok")
            if wanted is not None:
                counts.update(segment["order"])
                if counts != wanted or segment["word"] != final_mask(r, word, wanted):
                    raise ValueError("site or orientation mismatch")
            steps.append([b, h, segment["word"], segment["status"], segment["rejected"],
                          len(segment["order"]), len(segment["alternate"])])
        pair = []
        for priority, name in enumerate(("order", "alternate")):
            sections = []
            for section in outcome["returns"]:
                events = "".join(chr(65+x+r) for x in section[name])
                if section["status"] != "ok":
                    events += "!"+chr(65+section["rejected"][priority]+r)
                sections.append(events)
            pair.append(".".join(sections))
        panel.append(pair)
        audit.append([r, code, steps])
    check(len(audit), 2688)
    return programs, audit


def build_reader(sources, typed, rows, plans):
    programs, checks = ring()
    tables = native(sources["M27"], typed, rows)
    reader = {"ring": programs, "clock": clock(), "observer": observe(sources["M28"], plans),
              "native": tables, "fees": fees(sources["M26"])}
    audit = {"ring": checks, "native": {}}
    for key, panel in tables.items():
        audit["native"][key] = {str(cap): [sum(0 < num <= cap for num in ranks)
                                          for ranks in panel["rank"]] for cap in panel["budget"]}
    return reader, audit


def artifacts():
    cfg = spec("M31")
    verify("M25")
    sources = {key: checkpoint(key, ref) for key, ref in cfg["checkpoints"].items()}
    typed, evidence = experiment()
    plans = packing()
    for file, payload in (("M27-selectors.json", canonical(typed)), ("M27-selectors.json.gz", evidence),
                          ("M28-packing.json", canonical(plans))):
        check(sha256(payload).hexdigest(), cfg["supplements"][file])
    reader, evidence = build_reader(sources, typed, parse(evidence), plans)
    result = {"checkpoints": cfg["checkpoints"], "supplements": cfg["supplements"],
              "book": reader, "coverage": {"rings": sum(map(len, reader["ring"].values())),
                  "clocks": len(reader["clock"])*4, "origins": len(reader["observer"]["left"])*14,
                  "deployment": len(reader["fees"]), "native": len(reader["native"])}}
    return result, {"M31-audit.json.gz": canonical(evidence)}


def render(document):
    template = (ROOT/"stlocal/fieldbook.template.html").read_bytes()
    token = b"@@DATA@@"
    if template.count(token) != 1:
        raise ValueError("reader requires a single data insertion")
    data = canonical(document["result"]["book"]).replace(b"<", b"\\u003c")
    return {ROOT/"docs/fieldbook.html": template.replace(token, data)}
