"""Cross-check the rate, common pulses and internal records of M59-M61."""
from collections import Counter

from .evidence import check
from .observer_permits import Permits
from .observer_wave import marginal
from .stream_ring import StreamRing


def circular(ring, root, bits):
    toward, away = "", ""
    for i, b in zip(ring.fast[:-1], bits, strict=True):
        if root.black & (1 << i):
            away = b+away
        else:
            toward += b
    return away+"000"+toward+"000", toward+"000"+away+"000"


def path(ring, start, run, high):
    now, reads = start, []
    a = ring.regions[0]
    totals = [0]*ring.n
    log = []

    def record(x):
        log.append([x, now.black, *now.chords, *now.queues, now.cells, totals[a.fast], totals[a.center]])
        check(list(now.read()), [totals[a.fast] % 4, totals[a.center] % 4])

    record(-1)
    for step, site in enumerate(run["path"], 1):
        choices = ring.choices(now)
        check((max if high else min)(choices), site)
        previous, now = now, choices[site]
        if ring.move(now, site, back=True) != previous:
            raise ArithmeticError("wrong local inverse")
        totals[site] += 1
        if site == a.center:
            reads.append([step, totals[a.fast], *now.read(), int(previous.chords[0] == 1), now.queues[0]])
        record(site)
    check([now, totals, reads, len(log)-1], [run["stop"], run["counts"], run["read"], run["events"]])
    for site in run["undo"]:
        now = ring.move(now, site, back=True)
    if now != start:
        raise ArithmeticError("inverse frontier")
    return {"log": log, "stops": [0]+[row[0] for row in reads]}


def stream(raw, summary):
    cases, turns, audit = {}, {}, Counter()
    for layout, item in raw["turns"].items():
        s, t = map(int, layout.split("/"))
        ring = StreamRing(s, t)
        for w, bits, observed, _ in item["rows"]:
            root = ring.entrance(w, bits)
            first, second = circular(ring, root, bits)
            counts = [(word+word[0]).count("01") for word in (first, second)]
            check(counts, [observed, observed])
            audit["turns"] += 1
            if layout == "2/4":
                turns[w, bits] = [first, second]
    check(audit["turns"], summary["returns"])
    for mode, examples in raw["comparisons"].items():
        ring = StreamRing(2, 4, mode == "rise")
        for bits, example in examples.items():
            root = ring.entrance(0, bits)
            check(example["inputs"], turns[0, bits])
            rows = [path(ring, root, run, i) for i, run in enumerate(example["runs"])]
            readings = [[r["log"][k][-2] for k in r["stops"]] for r in rows]
            check(readings[0], readings[1])
            check(readings[0][-1], summary["witnesses"][mode][bits]["fast"])
            for row in rows:
                audit.update(paths=1, events=len(row["log"])-1, readings=len(row["stops"])-1)
            cases[f"{mode}/{bits}"] = {"series": rows, "samples": example["inputs"],
                                       "rate": [example["quotas"][8], example["quotas"][0]]}
    return cases, dict(audit), turns


def actions(w, group, turns):
    """Replay actual ordinary pulses and certify the two distinct movement masks."""
    actual = group["devices"]["normal"]
    ring = StreamRing(2, 4)
    script = actual["program"]["actions"]
    lanes = []
    for arm in actual["arms"]:
        bits = arm["original"]
        start = state = ring.entrance(w, bits)
        samples = turns[w, bits]
        openings = [[i+1 for i, b in enumerate(s) if b == "1" and s[i-1] == "0"] for s in samples]
        check(openings, arm["openings"])
        counts, moved = [0]*ring.n, []
        for kind, site, _ in script:
            if kind != "act":
                raise ArithmeticError("nonlocal operation in ordinary pass")
            new = ring.move(state, site)
            moved.append(int(new is not None))
            if new is not None:
                counts[site] += 1
                state = new
            elif ring.move(state, site, back=True) is not None:
                raise ArithmeticError("reverse pulse in forward pass")
        check([counts, moved, state[:-1]], [arm["counts"], arm["signs"], start[:-1]])
        check(counts, [9 if i in ring.fast else 9-len(openings[0]) for i in range(ring.n)])
        lanes.append("".join(map(str, moved)))
    return {"sites": [s[1] for s in script], "moved": lanes,
            "open": [a["openings"] for a in actual["arms"]]}


def pulse(cases, summary, turns):
    panel = {}
    counts = Counter()
    for address, group in cases.items():
        data = actions(int(address), group, turns)
        samples = data["response"] = {}
        first = group["devices"]
        data["center"] = {task: [arm["counts"][0] for arm in first[task]["arms"]]
                          for task in ("normal", "blind")}
        for entry, observations in group["experiments"].items():
            hand, phase = entry.split("/")
            k = 0 if hand == "z" else int(hand[1])
            case = samples[entry] = {}
            for control in ("normal", "clock", "mixer", "tag", "undo", "mixed"):
                pair = []
                for base in ("normal", "blind"):
                    name = control if base == "normal" else "blind"+("_"+control if control != "normal" else "")
                    row = observations[name]
                    u, v = data["center"][base]
                    shift = 0 if control == "clock" else v-u
                    hidden = (hand == "z" and shift % 4) or control in ("tag", "mixed", "mixer")
                    plus = 1 if hidden else 1+(1, 0, -1, 0)[(int(phase)+k*shift) % 4]
                    hands, at = [0]*4, [[0]*9 for _ in range(2)]
                    for j, p in enumerate((plus, 2-plus)):
                        hands[data["center"]["normal"][j] % 4] += p
                        for side, openings in enumerate(data["open"][j]):
                            for point in openings:
                                at[side][point-1] += p
                    check(row, {"left": plus, "read": hands, "openings": at})
                    pair.append(plus)
                    counts["runs"] += 1
                case[control] = pair
            if any(x[0] != x[1] for k0, x in case.items() if k0 not in ("normal", "undo")):
                raise ArithmeticError("ablation failed")
            check(case["normal"], case["undo"])
            one, two = observations["normal"], observations["blind"]
            counts.update(paired=1, left=int(one["left"] != two["left"]),
                          openings=int(one["openings"] != two["openings"]), read=int(one["read"] != two["read"]),
                          clock=int(one != observations["clock"]), tag=int(one != observations["tag"]))
        panel[address] = data
    check(dict(counts), summary["effects"])
    return panel, dict(counts)

def observe(table, summary, cfg, source):
    """Relate M61's priority cuts to M64 without comparing unrelated host clocks."""
    lookup = {tuple(p): (name, prefix) for name, (*p, prefix) in cfg["layouts"].items()}
    counts = Counter()
    devices = {}
    panel = []
    for group, trials in table["tables"].items():
        check(len(trials), summary["groups"][group])
        for trial in trials:
            layout = tuple(trial["layout"])
            if layout not in devices:
                devices[layout] = Permits(*layout)
            ctrl = devices[layout]
            r, position, hand = (trial[s] for s in ("capacity", "position", "hand"))
            m = len(trial["joint"])
            t = layout[1]
            if position == "absent":
                check(m, 0)
            elif position == "dense":
                check(trial["fires"], list(range(1, m+1)))
            else:
                k = (position-(t-2)-1) % (t+5)+1
                check(trial["fires"], [k+i*(t+5) for i in range(m)])
            check(trial["active"], [m]*3)
            check(trial["cost"], [m*(2+int(r > 0)), m*max(r-1, 0)])
            work = [row["work"] for row in trial["runs"]]
            counts.update(pairs=1, reads=m, different_stops=int(trial["runs"][0]["stop"] != trial["runs"][1]["stop"]),
                          reordered=sum(v["reordered"] for v in trial["runs"]))
            name, bits = lookup[layout]
            match = None
            if r and position == t-2 and trial["prefix"] == bits and hand != "z":
                pair = source[name][f"{r}/{int(hand[1])}"]
                match = next((row for row in pair if row["j"] == trial["source"]), None)
            series = []
            for i, joint in enumerate(trial["joint"]):
                den, cells = joint
                check([sum(x for _, x, _ in cells), sum(y for _, _, y in cells)], [den, 0])
                weights = [marginal(joint, 1 << r), marginal(joint, 1) if r else None]
                a, b = [p[i] for p in work]
                lo, hi = ctrl.interval(trial["fires"][i])
                if not lo <= min(a, b) <= max(a, b) <= hi:
                    raise ArithmeticError("work outside the causal interval")
                counts.update(different_work=int(a != b), irrational=int(any(v[1] for v in weights if v)))
                if match:
                    check(match["reads"][i]["joint"], joint)
                    check(match["reads"][i]["work"][1], b)
                    counts["cross_reads"] += 1
                series.append([trial["fires"][i], a, b, lo, hi, *weights, joint])
            panel.append(dict(group=group, layout=layout, prefix=trial["prefix"], hand=hand, r=r,
                              phase=trial["source"], pos=position, cost=trial["cost"], series=series))
    check({k: counts[k] for k in summary["totals"]}, summary["totals"])
    check([[entry["work"][-1] for entry in pair] for pair in table["extremes"]], summary["work"])
    return panel, dict(counts)
