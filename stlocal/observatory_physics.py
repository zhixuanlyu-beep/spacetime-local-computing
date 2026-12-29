"""M58. Match the same physical measurements across three independently archived studies."""
from fractions import Fraction
from hashlib import sha256

from .chamber import Ring
from .evidence import check, parse
from .protocol import ROOT
from .pulse_order import SHARED
from .feedback_run import linear, plans, trial
from .record_effects import I, ZERO, prefixes, total


def sources(effect):
    u, v, x, y, d = effect
    if d <= 0:
        raise ArithmeticError("bad effect denominator")
    return tuple(Fraction(u+v+2*t, 2*d) for t in (x, -y, -x, y, 0))


def record(cases, result):
    panel, audit = {}, {}
    reads = work = changes = 0
    for name, case in cases.items():
        lo, hi = (r["work_at_read"] for r in case["frontiers"])
        if any(b <= a for a, b in zip(lo, hi, strict=True)):
            raise ArithmeticError("not genuinely different cuts")
        check(len(lo), 9)
        work += len(lo)
        entries = {}
        for setting, data in case["effects"].items():
            for effect, saved, swap in zip(data["scatter"], data["readings"], data["swap"], strict=True):
                p = sources(effect)
                check([Fraction(*r) == z for r, z in zip(saved["pure"]+[saved["mixed"]], p,
                                                        strict=True)], [True]*5)
                if any(v < 0 or v > 1 for v in p) or p[0]+p[2] != p[1]+p[3] or p[0]+p[2] != 2*p[4]:
                    raise ArithmeticError("inconsistent phase or mixture")
                if len(set(sources(swap))) != 1:
                    raise ArithmeticError("passive swap response")
                reads += 1
                changes += int(len(set(p)) > 1)
            entries[setting] = [data["scatter"], data["swap"]]
        panel[name] = [lo, hi, entries]
        audit[name] = [b-a for a, b in zip(lo, hi, strict=True)]
    check([reads, work, changes], [result["counts"][k] for k in
                                  ("observations", "frontier_pairs", "phase_sensitive")])
    return panel, {"reads": reads, "pairs": work, "responses": changes, "extra": audit}


def history(cases, early):
    panel, support = {}, {}
    links = changed = outcomes = 0
    for name, case in cases.items():
        low, high = (row["memory"] for row in case["routes"])
        for field in ("data_bits", "vacancy_bits", "hops_each_way", "peak_full", "D_free", "end_flags"):
            check(low[field], high[field])
        shifts = []
        for schedule in (low, high):
            counts, used = [], 0
            for route in schedule["before"]:
                used += len(route)
                counts.append(used)
            check(used+len(schedule["final"]), schedule["hops_each_way"])
            shifts.append(counts)
        if not low["D_free"]:
            raise ArithmeticError("record line still occupied")
        memory = [low[k] for k in ("data_bits", "vacancy_bits", "hops_each_way", "peak_full")]
        entries = {}
        for prep, modes in case["effects"].items():
            prefixes(modes["fresh"])
            rows = []
            for j, (parity, fresh, echo) in enumerate(zip(modes["xor"], modes["fresh"],
                                                         modes["echo"], strict=True)):
                check(parity["parity"], early[name]["effects"][prep]["scatter"][j])
                check(echo["parity"], ZERO)
                histories = {int(k): v for k, v in fresh["histories"].items()}
                check(total(histories.values()), I)
                left = total(v for k, v in histories.items() if k & 1)
                odd = total(v for k, v in histories.items() if k.bit_count() % 2)
                check([left, odd], [fresh["left"], fresh["parity"]])
                changed += int(sources(parity["left"]) != sources(left))
                links += 1
                outcomes += len(histories)
                rows.append([parity["left"], left, echo["left"], parity["parity"], odd,
                             sorted(histories.items())])
            entries[prep] = rows
            support[name+"/"+prep] = [len(row[-1]) for row in rows]
        panel[name] = [memory, entries, shifts]
    check([links, changed], [768, 375])
    return panel, {"m52_equal": links, "changed": changed, "effects": outcomes, "support": support}


def compact(response):
    pairs, readings = [], []
    for row in response["pairs"]:
        check(linear((1, row["F1"]), (1, row["F2"])), linear((3, I)))
        check(row["C"], linear((2, I)))
        check(row["F1"], linear((1, I), (1, row["chord"])))
        pairs.append([row[k] for k in ("u", "g_in", "chord", "port", "g_out")])
    for point in response["detector"]:
        readings.append([point["left"], point["parity"]])
    check([len(pairs), len(readings)], [5, 15])
    return [pairs, readings]


def feedback(cases, stored, cfg):
    links = changes = pairs = 0
    grid = {}
    for name, case in cases.items():
        grid[name] = {}
        for prep, data in case["effects"].items():
            previous = stored[name]["effects"][prep]["xor"]
            check(data["base"]["detector"][:len(previous)], previous)
            links += len(previous)
            grid[name][prep] = {mode: compact(r) for mode, r in data.items()}
            pairs += 5*len(data)
            changes += sum(len(set(sources(row["chord"]))) > 1 for row in data["base"]["pairs"])
    check([links, changes], [512, 125])
    inputs = (ROOT/"experiments/m58_observations.json").read_bytes()
    check(sha256(inputs).hexdigest(), "4f15f9136c244d291489f1b7cff14e531ab382b5e01e4ab71f8730ecc82c67d4")
    experiments = parse(inputs)["trials"]
    check([experiments[0]["key"], experiments[0]["setting"]], cfg["switch_setting"])
    interventions, verified = {}, {}
    for illustration in experiments:
        location, setting = illustration["key"], illustration["setting"]
        s, t, seed, site = map(int, location.split("/"))
        clock, q = setting.split("/")
        ring = Ring(s, t)
        check(ring.n, illustration["sites"])
        board, schedules = plans(ring, seed, 5)
        shifted, witness = {}, {}
        for action in cfg["switch_modes"]:
            row = [trial(board, schedules, seed, site, clock, int(q), action, pin)
                   for pin in (None, 0, 1)]
            check(row[0], cases[location]["effects"][setting][action])
            shifted[action] = list(map(compact, row[1:]))
            for pin in (0, 1):
                check(row[1+pin]["pairs"][0]["chord"], I if pin else ZERO)
            phase = illustration["phase"]
            series = [[str(sources(v["left"])[phase]) for v in r["detector"]] for r in row[1:]]
            a, b = series
            differences = [i+1 for i in range(15) if a[i] != b[i]]
            witness[action] = {"differences": differences, "left": series}
            if action == "base":
                j = illustration["first_change"]
                check(differences[0], j)
                check([a[7], b[7]], illustration["at_eight"])
                check([a[j-1], b[j-1]], illustration["at_change"])
        events = list(enumerate(schedules[0].events, 1))
        opened = [i for i, (x, _, p) in events if x == ring.a.fast and p == SHARED]
        writes = [i for i, (x, _, _) in events if x == site]
        check([len(opened), len(writes)], [5, 15])
        interventions[location] = dict(prep=setting, shifted=shifted, writes=writes, opened=opened,
                                       phase=phase, first=illustration["first_change"], n=ring.n)
        verified[location] = witness
    return {"grid": grid, "pins": interventions}, {
        "m53_equal": links, "responsive": changes, "pairs": pairs,
        "interventions": 2*len(verified)*len(cfg["switch_modes"]), "traces": verified}
