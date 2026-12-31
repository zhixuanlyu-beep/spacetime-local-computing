"""M68. Attach a new physical pointer to actual A.C actions of an M61 ring."""
from collections import Counter
from itertools import product

from .count_wave import phase, start, step
from .evidence import check
from .observer_permits import Permits
from .observer_wave import Apparatus, marker, prepare


def totals(layout):
    _, fast, _, prefix = layout
    counts = []
    for suffix in ("10", "01"):
        padded = "000"+prefix+suffix+"000"
        counts.append(fast+5-padded.count("01"))
    check(counts[0]-counts[1], int(prefix[-1]))
    return counts


def pulse(device, q, marks, vertex, size, back=False):
    if vertex != device.ctrl.ring.regions[0].center:
        out, marks, hit = device.step(q, marks, vertex, 0, back)
        return out, marks, hit, 0
    result = {}
    active = 0
    for (cut, k, d, y), z in q.items():
        nxt, sign, delta = device.act(cut, vertex)
        if sign and sign != (-1 if back else 1) or sign % 4 != delta:
            raise ArithmeticError("invalid clock direction")
        # The new hand is updated at exactly the same local pulse as the
        # original frequency hand. Neither has a port to a distant site.
        pos = (y+sign) % size
        active += int(sign != 0)
        a, b = phase(z[0], z[2], k*sign)
        if z[1] or z[3]:
            raise ArithmeticError("unexpected radical phase")
        result[nxt, k, d, pos] = a, 0, b, 0
    if len(q) != len(result):
        raise ArithmeticError("lost a physical basis state")
    return result, marks, False, active


def order(ctrl, steps, high, back=False):
    """Choose a linear extension of a prescribed finite comparison surface."""
    remaining, flags, sequence = [steps]*ctrl.size, 0, []
    for _ in range(steps*ctrl.size):
        v = next(i for i in ctrl.vertices[high] if remaining[i] and ctrl.enabled(flags, i, back))
        remaining[v] -= 1
        flags ^= ctrl.flip[v]
        sequence.append(v)
    if flags or any(remaining):
        raise ArithmeticError("missed comparison boundary")
    return sequence


def expected(device, layout, size, k, n, wave):
    center, _ = totals(layout)
    ctrl, out = device.ctrl, {}
    for b, suffix in enumerate(("10", "01")):
        cut = ctrl.ring.entrance(ctrl.word, layout[-1]+suffix)
        for x, row in enumerate(wave):
            a, c = phase(*row[2*b:2*b+2], k*n*center)
            if a or c:
                out[cut, k, 0, (n*center-x) % size] = a, 0, c, 0
    return out


def execute(device, layout, size, k, j, count, schedule):
    ctrl = device.ctrl
    initial = q = prepare(ctrl, layout[-1], f"k{k}", j)
    origin = marks = marker(layout[1], device.port)
    wave, traces = start(j, size), []
    costs = Counter()
    center = ctrl.ring.regions[0].center
    for n in range(1, count+1):
        peak = 0
        active = []
        triggers = []
        for i, v in enumerate(schedule[0]):
            q, marks, hit, moved = pulse(device, q, marks, v, size)
            peak = max(peak, len(q))
            if v == center:
                # Basis-support counts, explicitly not probabilities or a
                # single branch's total number of firings.
                active.append([moved, len(q)])
                costs["center_opportunities"] += 1
                costs["mixed_pulses"] += int(0 < moved < len(q))
            if hit:
                triggers.append([v, i+1])
        if marks != origin or [v for v, _ in triggers] != list(ctrl.names):
            raise ArithmeticError("unmatched marker")
        wave = step(wave, k, int(layout[-1][-1]))
        if q != expected(device, layout, size, k, n, wave):
            raise ArithmeticError(("physical mismatch", layout, size, k, j, n))
        traces.append({"peak": peak, "center": active, "marks": triggers,
                       "hand": sorted([cut.cells >> device.port & 1, y, value[0], value[2]]
                                      for (cut, _, _, y), value in q.items())})
        costs.update(returns=1, permissions=len(schedule[0]))
    for _ in range(count):
        for v in schedule[1]:
            q, marks, _, _ = pulse(device, q, marks, v, size, True)
    if marks != origin or q != {s: tuple(x << count for x in v) for s, v in initial.items()}:
        raise ArithmeticError("unrestored physical state")
    costs.update(orders=1, changed=int(schedule[1] != schedule[0][::-1]))
    return traces, costs


def trials(cfg, layouts):
    tally, results, peak = Counter(), [], 0
    for index, layout in enumerate(layouts):
        ctrl = Permits(*layout[:3])
        device = Apparatus(ctrl)
        l = layout[1]+5
        schedules = [(order(ctrl, l, high), order(ctrl, l, not high, True)) for high in (False, True)]
        if schedules[0][0] == schedules[1][0]:
            raise ArithmeticError("unchanged forward order")
        workload = (product(cfg["sizes"], product(range(4), repeat=2)) if not index else
                    product([4, 128], [(0, 0), (1, 1), (1, 2), (3, 0)]))
        runs = {}
        for size, (k, j) in workload:
            pair = []
            for schedule in schedules:
                trace, work = execute(device, layout, size, k, j, cfg["visits"], schedule)
                peak = max(peak, max(v["peak"] for v in trace))
                tally.update(work)
                pair.append(trace)
            check([x["hand"] for x in pair[0]], [x["hand"] for x in pair[1]])
            runs[f"{size}/{k}/{j}"] = pair
        results.append({"layout": layout, "center": totals(layout), "schedules": schedules, "runs": runs})
    return results, dict(tally, peak_support=peak)


def increment(w):
    """Ripple carry: 2- and 3-port gates, clean carry slots from w upward."""
    if w < 1:
        raise ValueError("positive width required")
    if w == 1:
        return [(0,)]
    high = (0, 1) if w == 2 else (0, 1, 2)
    prefix, tails = [], []
    for top in range(3, w):
        carry = w+top-3
        prep = (*high[:2], carry)
        prefix.append(prep)
        tails[:0] = [(carry, top-1), prep]
        high = (carry, top-1, top)
    return prefix+[high]+tails+([(0, 1)] if w > 2 else [])+[(0,)]


def apply(n, program):
    for gate in program:
        if all(n & (1 << b) for b in gate[:-1]):
            n ^= 1 << gate[-1]
    return n


def counters():
    bills = {}
    for w in range(1, 15):
        prog = increment(w)
        size = 1 << w
        for x in range(size):
            y = apply(x, prog)
            if y != (x+1) % size or apply(y, reversed(prog)) != x:
                raise ArithmeticError(("bad carry", w, x))
        bills[str(size)] = {"program": prog, "scratch": max(w-3, 0), "gates": len(prog)}
    return bills
