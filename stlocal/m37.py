"""M37. A reversible classical port implementation of a limited observation."""
from collections import Counter
from hashlib import sha256
import gzip

from .boolean import checked_roles
from .components import load_library
from .edition import spec
from .evidence import canonical, check, parse
from .observer_checks import Machine, apply, certify, stream
from .observer_circuit import compile_device, representation
from .protocol import ROOT
from .readout_machine import make

TARGETS = ("k1/0/off/none", "k1/1/off/none", "z/1/keep/none")
VARIANTS = ("bfs/plain", "bfs/shared", "bfs/separate", "cycle/shared", "cycle/separate")


def archive(name, checksum):
    raw = gzip.decompress((ROOT / name).read_bytes())
    check(sha256(raw).hexdigest(), checksum)
    return parse(raw)


def controls(rows):
    words = {}
    for item in rows["inputs"].values():
        for trial in item["loads"].values():
            for run in trial["runs"]:
                reverse = tuple(u for label, u in run["back"] if label == 0)
                forward = tuple(u for label, u in run["local"] if label == 0)
                check(forward, tuple(map(int, trial["drive"])))
                check(reverse[::-1], forward)
                check(words.setdefault(trial["drive"], reverse), reverse)
    check(sorted(words), sorted(rows["optics"]))
    return words


def physical(cfg, observers, roles):
    data = archive("results/M34-pulses.json.gz", cfg["pulses_sha256"])
    reverse = controls(data)
    report = {}
    den = cfg["views"]["joint"][1]
    for name in TARGETS:
        machine = Machine(compile_device(observers["devices"][name]["joint"], den, roles))
        runs = {}
        for word, samples in data["optics"].items():
            weights = samples["devices"][name]["weights"]
            runs[word] = stream(machine, tuple(map(int, word)), reverse[word], weights, den)
        # Supply the opposite bit on the inverse of an actual first transition.
        s, r, _ = apply(machine, 0, machine.prepared, 1, False)
        a, b, _ = apply(machine, s, r, 0, True)
        report[name] = {"runs": runs, "initial": machine.prepared,
                        "wrong_drive": {"after": (a, b), "restored": (a, b) == (0, machine.prepared)}}
    return report


def synthesize(view, observers, denominator, roles):
    output = {}
    for names in observers["views"][view]["groups"]:
        first = names[0]
        table = observers["devices"][first][view]
        ids = {n: representation(table, observers["devices"][n][view]) for n in names}
        choices = {}
        for variant in VARIANTS:
            order, method = variant.split("/")
            device = compile_device(table, denominator, roles, order=order, method=method)
            proof = certify(device, roles)
            choices[variant] = {"checks": proof, "numbering": device.numbering,
                                "word": [g.as_list() for g in device.program.gates]}
        output[first] = {"settings": ids, "states": len(table), "circuits": choices}
    names = [key for item in output.values() for key in item["settings"]]
    check(sorted(names), sorted(observers["devices"]))
    return output


def compare(rows):
    sizes = {}
    for tag in VARIANTS:
        values = [item["circuits"][tag]["checks"] for item in rows.values()]
        sizes[tag] = {"gates": sum(v["gates"] for v in values),
                      "depth_sum": sum(v["depth"] for v in values),
                      "peak": {k: max(v[k] for v in values) for k in
                               ("gates", "wires", "depth", "cursor_bits", "temporary", "contacts")},
                      "dirty_round_trips": sum(v["dirty_round_trips"] for v in values),
                      "rows_per_order": sum(v["rows_per_order"] for v in values)}
    controls = {}
    for tag, baseline in (("bfs/shared", "bfs/plain"), ("bfs/shared", "bfs/separate"),
                          ("cycle/shared", "bfs/shared"), ("cycle/separate", "bfs/separate")):
        delta = {}
        for name, item in rows.items():
            a, b = (item["circuits"][k]["checks"] for k in (tag, baseline))
            check(a["wires"], b["wires"])
            delta[name] = a["gates"]-b["gates"]
        controls[tag+"-"+baseline] = {"smaller": sum(v < 0 for v in delta.values()),
                                    "larger": sum(v > 0 for v in delta.values()),
                                    "tied": sum(v == 0 for v in delta.values()),
                                    "gate_difference": delta}
    return {"classes": len(rows), "sizes": sizes, "comparisons": controls}


def artifacts():
    cfg = spec("M37")
    obs = make()
    check(sha256(canonical(obs)).hexdigest(), cfg["observers_sha256"])
    check(obs["unresolved"], [])
    roles = checked_roles(load_library())
    panels, report = {}, {}
    for view, (bins, den) in cfg["views"].items():
        for table in obs["devices"].values():
            check({len(row[0]) for row in table[view]} == {bins}, True)
        rows = synthesize(view, obs, den, roles)
        report[view] = compare(rows)
        panels[view] = rows
    experiments = physical(cfg, obs, roles)
    totals = {}
    for tag, value in experiments.items():
        runs = value["runs"]
        counts = Counter({"words": len(runs), "wrong_drive_restored": int(value["wrong_drive"]["restored"])})
        for case in runs.values():
            counts["cuts"] += len(case["cuts"])
            for k in ("gates", "returns", "reverse_events"):
                counts[k] += case[k]
        totals[tag] = dict(counts)
    comparisons = [p["comparisons"]["bfs/shared-bfs/plain"] for p in report.values()]
    decision = all(c["larger"] == 0 for c in comparisons) and any(c["smaller"] for c in comparisons)
    return {"views": report, "campaign": totals, "shared_gate_criterion": decision}, {
        "M37-circuits.json.gz": canonical({"roles": roles, "views": panels, "campaign": experiments})}
