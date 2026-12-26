"""Finite observer costs. Preparation, assertions and statistics stay outside the rail."""
from collections import Counter
from dataclasses import asdict, replace
from fractions import Fraction

from .ballot import Ballot, FULL
from .cut_memory import Pattern
from .dilation import Boundary
from .dyadic import Capacity
from .edition import spec
from .evidence import canonical, check
from .m19 import archive, checkpoint
from .m23 import prelim
from .rail import (L, R, MODES, PAIRED, Machine, Trace, compile_route, edge_of,
                   opportunities, rank, seed, start, terminal)


def reference():
    checkpoint("M23", spec("M25")["checkpoints"]["M23"])
    data = archive("M23-cuts.json.gz")
    end = terminal()
    check([asdict(x) for x in (end.world, end.first, end.second)], data["witness"]["common_end"])
    return data


def origins(mode, data):
    """Independent archived preparations. Only the physical input enters the machine."""
    base = seed()
    if mode == "fixed":
        yield 0, base, 0, Counter()
    elif mode == "paired":
        for row in data["collisions"]:
            j = row["mask"]
            delta = Counter(x for i, x in enumerate(PAIRED.sources) if j >> i & 1)
            world = prelim(base, PAIRED, j)
            check(PAIRED.encode(world), row["code"])
            yield j, world, row["code"], delta
    else:
        arms = data["prefixes"]
        check([len(arms["left"]), len(arms["right"])], [1430, 14])
        for i, (lo, left) in enumerate(arms["left"]):
            partial = base
            for x in left:
                partial = partial.fire(x)
            for j, (hi, right) in enumerate(arms["right"]):
                world = partial
                for x in right:
                    world = world.fire(x)
                word, index = lo | hi << 14, 14*i+j
                check([FULL.encode(world), Ballot.expand(index), rank(word)], [word, word, index])
                yield index, world, index if mode == "ranked" else word, Counter(left+right)


class Views:
    """Refine the equivalence relation by a single shell, with exact equality."""
    def __init__(self, route):
        self.route = route
        self.levels = [{} for _ in range(1-L)]
        self.near = [{} for _ in range(1-L)]

    def add(self, index, world):
        g = world.ring
        signatures = {x: g.black[edge_of(x)] for x in self.route.sites}
        previous = full = 0
        for r, (sensors, physical) in enumerate(zip(self.levels, self.near, strict=True)):
            # No clock times or far labels enter the first projection. The
            # second also observes local names, payload, both incident arrows
            # and the entire two incident gray chains at each visible vertex.
            key = previous, signatures.get(-r), signatures.get(r)
            previous = self.intern(sensors, key, index)
            shell = tuple((g.cells[x], g.black[x-1], g.black[x], g.lines[x-1], g.lines[x])
                          for x in ((-r, r) if r else (0,)))
            full = self.intern(physical, (full, shell), index)

    @staticmethod
    def intern(groups, key, index):
        record = groups.setdefault(key, [len(groups), 0, []])
        record[1] += 1
        if record[1] <= 2:
            record[2].append(index)
        return record[0]

    @staticmethod
    def bounds(levels):
        rows = []
        for r, groups in enumerate(levels):
            _, largest, examples = max(groups.values(), key=lambda item: item[1])
            rows.append({"radius": r, "classes": len(groups), "largest": largest,
                         "bits": (largest-1).bit_length(), "witness": examples if largest > 1 else []})
        return rows

    def report(self):
        return {"sensors": self.bounds(self.levels), "incident": self.bounds(self.near)}


def echo(marks, width):
    """Projection back onto a uniform input after tracing the residual mark."""
    bins = Counter(marks)
    n = len(marks)
    probability = Fraction(sum(size**2 for size in bins.values()), n*n)
    small = marks[:32]
    pairs = sum(x == y for x in small for y in small)
    check(pairs, sum(v*v for v in Counter(small).values()))
    return {"width": width, "classes": len(bins), "echo": [probability.numerator, probability.denominator],
            "pair_sample": len(small), "equal_pairs": pairs}


def census(fired):
    return Counter(x for packet, x in fired)


def verify_trace(route, trace, offsets, expected):
    wanted = list(route.sites)
    if sorted(x for x, _ in trace.sensed) != sorted(wanted):
        raise Pattern("instrument missed a sensor")
    if trace.offsets != dict(offsets):
        raise Pattern("incorrect local offset")
    if census(trace.fired) != expected:
        raise Pattern("exterior preparation changed the physical firing budget")
    if trace.actions != len(route.instructions):
        raise Pattern("incomplete traversal")


def pair(world, code, offsets, first, other, expected):
    before = start(world)
    direct, inverse = Trace(), Trace()
    observer = Machine(first, before)
    end = observer.run(audit=direct)
    if end.register != code or replace(end, register=0) != terminal():
        raise Pattern("mismatched transmitted boundary")
    # The four mark choices are independent boundary interventions. None is
    # coupled back into the machine, so all share one physical inverse.
    marks = []
    for width in (min(1, first.width), first.width):
        marked = observer.mark(0, width)
        clean = observer.mark(marked, width)
        if clean:
            raise Pattern("uncopy failed")
        marks.extend((marked, clean))
    recovered = Machine(other, end, undo=True).run(True, audit=inverse)
    if recovered != before:
        raise Pattern("lost graph, field or blank record")
    verify_trace(first, direct, offsets, expected)
    verify_trace(other, inverse, offsets, expected)
    if Counter(direct.fired) != Counter(inverse.fired):
        raise Pattern("packet firing counts disagree across routes")
    return {"fired": [sum(i == j for i, _ in direct.fired) for j in (0, 1)],
            "data_ones": [direct.data_ones, inverse.data_ones],
            "hops": [direct.hops, inverse.hops], "marks": marks}


def snapshot(machine):
    t = machine.token
    return (machine.world, machine.a, machine.b, machine.word, machine.label,
            tuple(machine.delta.items()), (t.site, t.pc, t.bit, t.carry))


def prefixes(route, state, code):
    """Check each intermediate cut of a boundary example in both directions."""
    machine = Machine(route, state)
    history = []
    for pc in range(len(route.instructions)):
        history.append(snapshot(machine))
        machine.step()
        if pc+1 == route.capture and machine.code != code:
            raise Pattern("late record")
    end = machine.output()
    if end.register != code:
        raise Pattern("bad record")
    for previous in reversed(history):
        machine.step(True)
        if snapshot(machine) != previous:
            raise Pattern("dirty partial inverse")
    if machine.output(undo=True) != state:
        raise Pattern("lost prefix")
    return len(history)


def interrupted(route, state, *, link=None, disable=None):
    if disable:
        pc, site = next((p, x) for p, (x, op, _) in enumerate(route.instructions) if op == disable)
        forward = {**route.forward, site: route.forward[site].copy()}
        del forward[site][pc]
        route = replace(route, forward=forward)
    machine = Machine(route, state)
    try:
        machine.run(blocked=link)
    except Boundary:
        pc, site = machine.token.pc, machine.token.site
        if machine.run(True, blocked=link) != state:
            raise Pattern("broken link caused information loss")
        return {"blocked_pc": pc, "site": site, "recovered": True}
    raise Pattern("controller proceeded without a required resource")


def refuse(kind, action):
    try:
        action()
    except kind as error:
        return str(error)
    raise Pattern("failed to reject bad control")


def controls(mode, examples):
    a, b = compile_route(mode), compile_route(mode, True)
    left, right = examples[0], examples[-1]
    initial, code = left
    out = {"prefix_recoveries": [[prefixes(route, inp, value) for route in (a, b)]
                                  for inp, value in examples],
           "links": [interrupted(a, initial, link=x) for x in (-1, 0)],
           "step": interrupted(a, initial, disable="first")}
    machine = Machine(a, initial)
    machine.token.site = 1
    out["displaced"] = refuse(Boundary, machine.step)
    if a.width:
        out["sensor"] = interrupted(a, initial, disable="sense")
        out["capacity"] = refuse(Capacity, lambda: Machine(a, initial, capacity=a.width-1))
        measured = Machine(a, initial).run()
        redirected = replace(measured, register=right[1])
        result = Machine(b, redirected, undo=True).run(True)
        if result != right[0] or result == initial:
            raise Pattern("record did not navigate to the other origin")
        out["swap"] = [code, right[1]]
    if mode == "ranked":
        bad = replace(terminal(), register=Ballot.size)
        out["invalid"] = refuse(Pattern, lambda: Machine(a, bad, undo=True))
    return out


def trial(mode, data, decision):
    a, b = compile_route(mode), compile_route(mode, True)
    costs = [a.costs(), b.costs()]
    check(a.width, decision["record"])
    budget = Counter(x for branch in opportunities(False) for x in branch)
    check(budget, Counter(x for branch in opportunities(True) for x in branch))
    views, rows, errors, examples = Views(a), [], [], []
    marks = [[], [], [], []]
    n = decision["origins"]
    for j, world, code, offsets in origins(mode, data):
        views.add(j, world)
        if j in (0, n-1):
            examples.append((start(world), code))
        expected = budget.copy()
        expected.subtract(offsets)
        row = {"origin": j, "code": code, "prefix": sum(offsets.values()),
               "peak": max(offsets.values(), default=0)}
        cases = [("ab", a, b, costs)]
        if mode in ("fixed", "paired") or j % 257 == 0 or j == n-1:
            cases.append(("ba", b, a, costs[::-1]))
        for key, first, other, layouts in cases:
            try:
                result = pair(world, code, offsets, first, other, expected)
                check(result["hops"], [layout["hops"] for layout in layouts])
                if key == "ab":
                    for column, value in zip(marks, result["marks"], strict=True):
                        column.append(value)
                elif ("error" not in row["ab"] and
                      (result["marks"] != row["ab"]["marks"] or result["fired"] != row["ab"]["fired"])):
                    raise Pattern("opposite traversal changed the visible record")
                row[key] = result
            except ValueError as exc:
                failure = {"origin": j, "order": key, "error": str(exc)}
                row[key] = failure
                errors.append(failure)
        rows.append(row)
    check([len(rows), len({r["code"] for r in rows})], [n, n])
    good = [r for r in rows if "error" not in r["ab"]]
    clean = len(good) == n and not errors
    report = {"inputs": n, "operational": clean, "restored": len(good),
              "alternative": sum("ba" in r and "error" not in r["ba"] for r in rows),
              "peak_offset": max(r["peak"] for r in rows), "failures": errors,
              "views": views.report(), "routes": costs,
              "firings": sum(sum(r["ab"]["fired"]) for r in good),
              "data_ones": [sum(r["ab"]["data_ones"][k] for r in good) for k in (0, 1)]}
    if clean:
        report["controls"] = controls(mode, examples)
        labels = ("bit", "bit_uncopied", "all", "all_uncopied")
        report["environment"] = {name: echo(col, min(1, a.width) if i < 2 else a.width)
                                 for i, (name, col) in enumerate(zip(labels, marks, strict=True))}
        report["environment"]["blank"] = echo([0]*n, 0)
    return report, {"rows": rows, "programs": [a.instructions, b.instructions]}


def artifacts():
    config = spec("M28")
    check(config["geometry"], {"radius": seed().radius, "left": L, "right": R,
          "foreground": [0, 0, 1, 0], "gray": [0, 2, 2], "returns": 2, "quarter": 2, "connected": True})
    data = reference()
    report, raw = {}, {}
    for mode in MODES:
        report[mode], raw[mode] = trial(mode, data, config["modes"][mode])
    return report, {"M28-observer.json.gz": canonical(raw)}
