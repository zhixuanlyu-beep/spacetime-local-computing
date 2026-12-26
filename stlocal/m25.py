"""Audited third campaign. Derive all four interactive views from pinned reports."""
from collections import Counter
from hashlib import sha256
from statistics import mean

from .advantage import read, stress
from .ballot import Ballot
from .edition import spec
from .evidence import canonical, check, verify
from .horizon import expansion
from .logic import bit_rows
from .m19 import archive, checkpoint
from .paired import expected, planes, valid_source
from .protocol import ROOT


def prices(cfg):
    """Keep the minimizing placement for each charge boundary separately."""
    raw = read()
    check(spec("M20")["limits"]["gate_sites"], cfg["gate_sites"])
    series, counts = {}, []
    for price in cfg["pricing"]:
        trials = stress(raw, price)
        counts.append(sum(row["passes"] for row in trials.values()))
        for key, entry in trials.items():
            floors = []
            for boundary in ("all", "suffix"):
                records = [v[boundary] for v in entry["placements"]]
                worst = min(records, key=lambda r: r["saving"])
                check(worst["whole"][0]-worst["parts"], entry["worst_margin"][boundary])
                floors.append([worst["parts"], *worst["whole"]])
            check(entry["passes"], all(row[1] > row[0] for row in floors))
            series.setdefault(key, []).append(floors)
    return {"cost": cfg["pricing"], "series": series, "passed": counts}


def transfer(saved):
    rows = []
    for group, circuits in archive("M21-circuits.json.gz").items():
        totals = Counter()
        random = Counter()
        for circuit in circuits:
            study = circuit["studies"]["selected_order"]
            gates = {method: circuit["metrics"][result["index"]]["gates"]
                     for method, result in study["runs"].items()}
            sample = {key: n for key, n in gates.items() if key.isdigit()}
            check(len(sample), saved["books"]["expanded"]["random_sets"])
            random.update(sample)
            totals.update(gates)
            rows.append([group, circuit["width"], circuit["table"],
                         gates["no_book"], gates["learned"], gates["fixed"], mean(sample.values())])
        control = saved["cohorts"][group]["selected_order"]
        for key, cost in control["cost"].items():
            check(totals[key], cost["gates"])
        check([random[i] for i in sorted(random)], control["random_gates"])
    return {"cases": rows, "formula_payback": saved["cohorts"]["formula"]["selected_order"]["payback"]}


def service_row(n, t, item):
    """Compare physical readouts to the entire reference truth vector, not only x=0."""
    ctx = item["context"]
    cases = tuple(expected(n, t, x, ctx) for x in bit_rows(n+1+int(bool(ctx))))
    digest = sha256(canonical(cases)).hexdigest()
    costs = []
    for engine in ("IC-S", "IC-P", "reversible"):
        trial = item["engines"][engine]
        if trial["status"] != "complete":
            costs.append(None)
            continue
        check(trial["rows"], len(cases))
        for order in ("fifo", "lifo"):
            check(trial["orders"][order]["output_digest"], digest)
        run = trial["orders"]["fifo"]
        if engine == "reversible":
            check(run["gate_events"]+run["returns"], run["work"])
            costs.append([run["gate_events"], run["returns"], run["installed_gates"], run["clean_returns"]])
        else:
            check(run["work"], sum(run["rules"]))
            costs.append([run["work"], run["peak_cells"], run["loads"]])
    return costs


def registry(legacy, extras, report):
    table = {}
    for width, group in legacy.items():
        n = int(width)
        first = report["widths"][width]["discovery"]["first"]
        for ranks in first.values():
            check(ranks, first["IC-S"])
        rows = []
        for t, rank in enumerate(first["IC-S"]):
            if rank is not None:
                entry = group["candidates"][rank-1]
                check(entry["truth"], t)
                program, runs = entry["program"], group["batches"]
            elif n == 3 and str(t) in extras["witnesses"]:
                program, runs = extras["witnesses"][str(t)], extras["service"]
            else:
                rows.append(None)
                continue
            if not valid_source(n, program) or planes(n, program) != t:
                raise ValueError("unjustified application in the offline reader")
            services = []
            for label in ("alone", "and", "xor"):
                run = runs[f"{t}/{label}"]
                check(run["program"], program)
                check(run["context"], None if label == "alone" else label)
                services.append(service_row(n, t, run))
            rows.append({"program": program, "rank": rank, "service": services})
        table[width] = rows
    return table


def records(report):
    raw = archive("M23-cuts.json.gz")
    cases = raw["collisions"]
    cases.sort(key=lambda r: r["mask"])
    check([r["mask"] for r in cases], list(range(1024)))
    check(len({r["terminal_digest"] for r in cases}), 1)
    check(len({r["start_digest"] for r in cases}), report["collisions"]["largest_preimage"])
    check(len({r["code"] for r in cases}), len(cases))
    group = raw["prefixes"]
    check(len(group["rank_to_class"]), report["prefixes"]["restored"])
    check(group["terminal_classes"], [raw["witness"]["common_end"]])
    for expected_rank, (rank, end) in enumerate(group["rank_to_class"]):
        check([rank, end], [expected_rank, 0])
        left, right = divmod(rank, len(group["right"]))
        check(Ballot.expand(rank), group["left"][left][0] | (group["right"][right][0] << 14))
    return {"sources": report["collisions"]["independent_sources"],
            "pairs": [[r["code"], r["events"]] for r in cases],
            "left": group["left"], "right": group["right"], "counters": report["reference_bits"],
            "lines": report["bits"]["2"], "family": report["prefixes"]["family"],
            "retained": report["prefixes"]["rank_bits"]}


def optical(saved):
    raw = archive("M24-images.json.gz")
    graph = raw["primary"]
    samples = {}
    for row in graph["rows"]:
        if row["mask"]:
            continue
        bit = row["carrier"]
        for wire, block in zip((1, 0), row["blocks"], strict=True):
            branches = []
            for p in (0, 1):
                signal = p if wire else 0
                g = graph["graphs"][row["graph_ids"][signal]]
                sites = len(g["ring"]["cells"]) + sum(map(len, g["ring"]["lines"]))
                branches.append([g["active"], sites, row["paths"][1+signal]["ticks"]])
            for q in range(4):
                key = f"{bit}/{wire}/{q}"
                values = raw["layouts"][block]["quarters"][str(q)]
                stats = saved["M24"]["primary"]["representatives"][key]
                check(values["first_port"], stats["ports"])
                check(values["active"], stats["active"])
                for mode, vector in values["echo"].items():
                    check(vector["return"], stats["echo"][mode])
                samples[key] = {"first": row["paths"][0]["ticks"], "branches": branches,
                                "ports": values["first_port"], "active": values["active"],
                                "echo": values["echo"]}
    check(len(samples), 16)
    old = archive("M23-cuts.json.gz")
    requested = {(key, i) for key in ("arbitrary", "scale") for i, row in enumerate(old[key])
                 if row["status"] == "two_ports" and not row["supplement"]}
    if {(r["group"], r["index"]) for r in raw["incidents"]} != requested:
        raise ValueError("missing M23 incident")
    check(len(requested), len(raw["incidents"]))
    counts = Counter()
    for item in raw["incidents"]:
        check(item["trials"][-1]["status"], "complete")
        counts["expanded" if len(item["trials"]) > 1 else "original"] += 1
    return {"samples": samples, "two_ports": dict(counts),
            "record": saved["M24"]["primary"]["record_echo"],
            "size": saved["M24"]["primary"]["size_echo"]}


def artifacts():
    cfg = spec("M25")
    verify("M19")
    saved = {s: checkpoint(s, h) for s, h in cfg["checkpoints"].items()}
    previous = archive("M22-paired.json.gz")
    summary, extension = expansion(cfg["search"], previous["3"])
    data = {"sources": cfg["checkpoints"], "pricing": prices(cfg["synthesis"]),
            "transfer": transfer(saved["M21"]), "length": summary,
            "tables": registry(previous, extension, saved["M22"]),
            "cuts": records(saved["M23"]), "optics": optical(saved)}
    return data, {"M25-length.json.gz": canonical(extension)}


def render(document):
    template = (ROOT / "stlocal/atlas.template.html").read_bytes()
    token = b"@@DATA@@"
    if template.count(token) != 1:
        raise ValueError("expected exactly one offline evidence block")
    blob = canonical(document).replace(b"<", b"\\u003c")
    return {ROOT / "docs/atlas.html": template.replace(token, blob)}
