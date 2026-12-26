"""Preregistered autonomous carrier and phase experiment (M34)."""
from collections import Counter
from math import gcd

from .edition import spec
from .evidence import canonical, check
from .mirror_grid import Grid
from .packet import Device, OPEN
from .period_law import lengths
from .pulse import forecast, payload, replay, trace
from .spectral import permanent, prediction


def settings(cfg):
    for q in cfg["q"]:
        for clock in cfg["clocks"]:
            for marker in cfg["markers"]:
                yield Device(clock, q, marker)
        for cut in cfg["cuts"]:
            yield Device("k1", q, "off", cut)


def first(a, b):
    return next((i for i, (x, y) in enumerate(zip(a, b, strict=True), 1) if x != y), None)


def marginal(rows, wire):
    return tuple(row[wire]+row[3] for row in rows)


def signal(table, q=1, cut="none", wire=1, clock="k1", marker="off"):
    return marginal(table[Device(clock, q, marker, cut).key]["weights"], wire)


def test_word(drives, runs, devices, count):
    """Complete optical word under both actual graph schedules."""
    rows = {}
    for dev in devices:
        weights, terminal = prediction(drives, dev.clock, dev.q, dev.marker, dev.cut)
        samples = [replay(run["local"], run["back"], dev) for run in runs]
        if (any(x != samples[0] for x in samples[1:]) or len(weights) != count
                or (samples[0]["weights"], samples[0]["terminal"]) != (weights, terminal)):
            raise ArithmeticError(f"analyzer order or spectral mismatch at {drives}, {dev.key}")
        rows[dev.key] = samples[0]
    return rows


def observations(optical, cfg):
    table, records = optical["devices"], optical["permanent"]
    tests = {}
    for clock in cfg["clocks"]:
        for marker in cfg["markers"]:
            readings = [signal(table, q=q, clock=clock, marker=marker) for q in cfg["q"]]
            ranges = [max(row)-min(row) for row in zip(*readings, strict=True)]
            expected = 0 if clock == "z" or marker == "keep" else 16
            check(ranges[0], expected)
            tests[clock+"/"+marker] = ranges
        for q in cfg["q"]:
            off, erase = (table[Device(clock, q, m).key] for m in ("off", "erase"))
            check((off["weights"], off["terminal"]), (erase["weights"], erase["terminal"]))
    on = table[Device("k1", 0).key]["weights"]
    return {"q_ranges": tests, "first_record_split": first(on, records["0"]),
            "first_path_split": first(marginal(on, 1), marginal(records["0"], 1)),
            "first_matching_split": first(marginal(on, 2), marginal(records["0"], 2))}


def measure_input(grid, word, load, sample, cfg, optics, devices):
    count = sample["returns"]
    data = payload(grid, word, load)
    source, drives = forecast(grid, word, data, count)
    b = lengths(grid.s, grid.t, word)[1]
    if load != "mixed":
        check(drives, [int(load == "low" and n % (b//gcd(b, 2)) == 0) for n in range(count)])
    runs = [trace(grid, word, data, p == "maximum", count, 2*grid.d)
            for p in sample["schedulers"]]
    for run in runs:
        check(run["status"], "ok")
        check([u for label, u in run["local"] if label == OPEN], drives)
    key = "".join(map(str, drives))
    devices_row = test_word(drives, runs, devices, count)
    if key not in optics:
        record = {str(q): permanent(drives, q) for q in cfg["q"]}
        optics[key] = {"devices": devices_row, "permanent": record}
        optics[key]["observations"] = observations(optics[key], cfg)
    elif devices_row != optics[key]["devices"]:
        raise ArithmeticError("inconsistent results at equal local history")
    return {"input": data, "sources": source, "drive": key, "runs": runs}


def comparisons(loads, optics):
    low, high = (optics[loads[k]["drive"]]["devices"] for k in ("low", "high"))
    changes = {}
    for cut in ("none", "matter", "clock"):
        changes["p_"+cut] = first(signal(low, cut=cut), signal(high, cut=cut))
    for cut in ("none", "feedback"):
        changes["g_"+cut] = first(*(signal(low, q, cut, 2) for q in (1, 3)))
    return changes


def remote(rows, optics):
    pairs = []
    for s, t in ((3, 8), (3, 9), (6, 9)):
        lhs, rhs = (rows[f"{s}/{j}/0"]["loads"]["low"]["drive"] for j in (t, t+1))
        a, b = (optics[k]["devices"] for k in (lhs, rhs))
        pairs.append({"s": s, "t": [t, t+1], "drive": first(lhs, rhs),
                      "p": first(signal(a), signal(b)),
                      "g": first(signal(a, wire=2), signal(b, wire=2))})
    return pairs


def pressure(grid, sample):
    controls = []
    dev = Device("z", 0, "keep")
    for high in (False, True):
        for limit in (grid.d, 2*grid.d):
            branches = []
            for name in ("empty", "fast"):
                data = payload(grid, 0, name)
                run = trace(grid, 0, data, high, sample["returns"], limit)
                result = replay(run["local"], run["back"], dev)
                branches.append({"load": name, "input": data, "graph": run, "device": result})
            controls.append({"limit": limit, "high": high, "sectors": branches,
                             "completed_halves": sum(b["graph"]["status"] == "ok" for b in branches)})
    return controls


def summarize(rows, optics, panel):
    c, peak, changes = Counter(), Counter(), Counter()
    for row in rows.values():
        if row["panel"] != panel:
            continue
        c["entries"] += 1
        for key, n in row["first_change"].items():
            changes[key] += int(n is not None)
        for trial in row["loads"].values():
            c["inputs"] += 1
            optical = optics[trial["drive"]]
            obs = optical["observations"]
            c["first_joint_"+str(obs["first_record_split"])] += 1
            c["first_g_"+str(obs["first_matching_split"])] += 1
            c["first_p_"+str(obs["first_path_split"])] += 1
            c["keep_q_returns"] += int(any(obs["q_ranges"]["k1/keep"][1:]))
            c["z_q_returns"] += int(any(obs["q_ranges"]["z/off"][1:]))
            runs = trial["runs"]
            c["different_global_cuts"] += int(runs[0]["tagged"] != runs[1]["tagged"])
            for run in runs:
                c["graph_runs"] += 1
                c["different_inverse"] += int(run["other_order"])
                c["events"] += len(run["order"])
                c["drive_checks"] += len(run["returns"])
                peak["events"] = max(peak["events"], len(run["order"]))
                peak["counter_bits"] = max(peak["counter_bits"], run["counter_bits"])
                for key, n in run["peak"].items():
                    peak[key] = max(peak[key], n)
            for result in optical["devices"].values():
                c["device_runs"] += len(runs)
                c["port_checks"] += len(result["weights"])*len(runs)
                for key in ("peak_support", "readout_cnot", "gates", "link_controls", "packet_wire_hops"):
                    peak[key] = max(peak[key], result[key])
    return {"counts": dict(c), "peak": dict(peak), "response": dict(changes)}


def artifacts():
    cfg = spec("M34")
    sample, device = cfg["sample"], cfg["device"]
    rows, optics, controls = {}, {}, {}
    devices = list(settings(device))
    by_capacity = Counter()
    for panel in ("calibration", "holdout"):
        for s, t in sample[panel]:
            grid = Grid(s, t, sample["d"])
            for w in sample["words"]:
                word = 0 if w == "zero" else (1 << (s+t-2))-1
                loads = {load: measure_input(grid, word, load, sample, device, optics, devices)
                         for load in sample["loads"]}
                rows[f"{s}/{t}/{word}"] = {"panel": panel, "loads": loads,
                                            "first_change": comparisons(loads, optics)}
            cases = pressure(grid, sample)
            controls[f"{s}/{t}"] = cases
            for case in cases:
                key = f"capacity_{case['limit']}"
                by_capacity[key+"_mixtures"] += 1
                by_capacity[key+"_completed_halves"] += case["completed_halves"]
                for sector in case["sectors"]:
                    graph = sector["graph"]
                    by_capacity[key+"_"+graph["status"]] += 1
                    by_capacity[key+"_events"] += len(graph["order"])
    summary = {panel: summarize(rows, optics, panel) for panel in ("calibration", "holdout")}
    summary.update(remote=remote(rows, optics), pressure=dict(by_capacity),
                   settings=len(devices), distinct_drives=len(optics))
    return summary, {"M34-pulses.json.gz": canonical({"inputs": rows, "optics": optics, "pressure": controls})}
