"""Bounded transcription and falsification tests for time dilation."""
from collections import Counter
from dataclasses import replace
from functools import lru_cache
from itertools import chain, combinations, product

import networkx as nx

from .dilation import Boundary, Ring, Site, Unready, bits, validate_ports
from .dyadic import Atom, Capacity, Conflict, child, cross, cut, merge, payloads, shift
from .edition import spec
from .evidence import canonical, check


def figure(cfg):
    start, end = cfg["first"], cfg["last"]
    count = end - start + 1
    cells, rows, arrows = [None]*count, [()]*count, [0]*count
    for i in range(start, end+1):
        cells[i] = Site(Atom(i % count), int(i in cfg["fig4_source_black_right"]))
        arrows[i] = 1 if ((i < -1 and i % 2 == 0) or i == -1 or (i > 0 and i % 2)) else -1
        if i == end:
            arrows[i] = -1
    for i, data in cfg["fig4_source_gray_left"].items():
        rows[int(i)] = tuple(Site(Atom(count + j), 2 * b) for j, b in enumerate(data))
    return Ring(tuple(cells), tuple(arrows), 1, tuple(rows)).validate()


def photo(ring, cfg):
    low, high = cfg["window"]
    return {"black_" + side: [i for i in range(low, high+1) if ring.cells[i].bits & flag]
            for side, flag in (("left", 2), ("right", 1))} | {
        "gray_" + side: {str(i): [int(bool(v & flag)) for v in bits(ring.lines[i])]
                         for i in range(low, high) if any(v & flag for v in bits(ring.lines[i]))}
        for side, flag in (("left", 2), ("right", 1))}

def census(cfg):
    """Distinct rational positions are an oracle independent of regridding."""
    limit = cfg["output_max_edges"]
    pool = tuple(payloads(cfg["input_max_edges"]))

    @lru_cache(maxsize=None)
    def points(line, extent, start=0):
        step, r = divmod(extent, 1 + len(line))
        if r:
            raise ValueError("bad rational position")
        return tuple((start + i*step, b) for i, b in enumerate(line, 1) if b)

    def expect(a, m, b, c):
        mid = ((limit, m),) if m else ()
        check(points(a, limit) + mid + points(b, limit, limit), points(c, limit*2))

    for row in pool:
        expect(*cut(row), row)
    counts, overflow = Counter(), 0
    for a, m, b in product(pool, range(4), pool):
        merged = merge(a, m, b)
        expect(a, m, b, merged)
        for c in pool:
            out = cross(a, m, b, c, limit)
            if cross(*out, limit) != (a, m, b, c):
                raise ValueError("dyadic round trip failed")
            span = max(len(out[j]) for j in (0, 2, 3)) + 1
            counts[str(span)] += 1
            overflow += span > cfg["input_max_edges"]
    return {"grid_sizes": dict(counts), "payloads": len(pool), "products": sum(counts.values()),
            "exceed_input_limit": overflow, "max_output_edges": max(map(int, counts))}


def fixture(cfg, mode):
    """A single replay for inspection plus the six local input neighborhoods."""
    state = figure(cfg)
    references, events = {}, []
    for x in chain(*cfg["fronts"]):
        k = state.cone(x)
        references.setdefault(k, (state, x))
        state = state.step(x, mode).validate()
        events.append({"x": x, "cone": k, "bridge": state.bridge, "particles": photo(state, cfg)})
    check(photo(state, cfg), {k[12:]: v for k, v in cfg.items() if k.startswith("fig4_target_")})
    start = figure(cfg)
    lo, hi = cfg["window"]
    if any(state.black[i] != start.black[i] for i in range(lo, hi)) or state.bridge != start.bridge:
        raise ValueError("incorrect target orientations")
    return references, events, state


def schedules(cfg, mode, target):
    """Dynamic programming on cuts. Every incoming transition must agree."""
    quota = Counter(chain(*cfg["fronts"]))
    tasks = sorted(quota)
    states = {(0,) * len(tasks): (figure(cfg), 1)}
    cuts = edges = diamonds = shared = 0
    for _ in range(quota.total()):
        frontier = {}
        for key, (state, ways) in states.items():
            cuts += 1
            ready = []
            for j, x in enumerate(tasks):
                if key[j] == quota[x]:
                    continue
                try:
                    new = state.step(x, mode)
                except Unready:
                    continue
                edges += 1
                if new.step(x, mode, backward=True) != state:
                    raise ValueError("failed cut inverse")
                nxt = key[:j] + (key[j]+1,) + key[j+1:]
                other, count = frontier.get(nxt, (new, 0))
                if other != new:
                    raise ValueError("two schedules reached different cuts")
                frontier[nxt] = new, count + ways
                ready.append((x, new))
            if not ready:
                raise ValueError("prematurely blocked schedule")
            for (x, p), (y, q) in combinations(ready, 2):
                diamonds += 1
                shared += min(abs(x-y), len(state.cells) - abs(x-y)) == 2
                z = p.step(y, mode)
                if (z != q.step(x, mode) or z.step(x, mode, backward=True) != q
                        or z.step(y, mode, backward=True) != p):
                    raise ValueError("noncommuting simultaneous rewrites")
        states = frontier
    ((result, ways),) = states.values()
    if result != target:
        raise ValueError("figure replay disagrees with exhaustive cuts")
    return {"schedules": ways, "cuts": cuts+1, "transitions": edges,
            "diamonds": diamonds, "distance_two": shared}


def masked(base, x, key, mask, mid, edge, row):
    n = len(base.cells)
    u = (x - (2 if key == "2" else 1)) % n
    v = (x + 1) % n
    cells = [Site(Atom(i)) for i in range(n)]
    cells[u] = Site(cells[u].name, mask >> 3)
    cells[x] = Site(cells[x].name, (mask >> 1) & 3)
    cells[v] = Site(cells[v].name, (mask & 1) << 1)
    if key == "2":
        cells[-1] = Site(cells[-1].name, mid)
    rows = [()] * n
    rows[edge] = tuple(Site(Atom(n+j), b) for j, b in enumerate(row))
    return replace(base, cells=tuple(cells), lines=tuple(rows))


def halves(state, x, kind):
    u = x - (2 if kind == "2" else 1)
    return (state.cells[u].bits & 1, state.cells[x].bits >> 1,
            state.cells[x].bits & 1, state.cells[(x+1) % len(state.cells)].bits >> 1)


def cones(settings, fixtures, mode):
    cfg = settings["tests"]
    forms = settings["conventions"]
    pool = tuple(payloads(cfg["input_max_edges"]))
    report, records = {}, []
    for k in cfg["cones"]:
        base, x = fixtures[k]
        indices = {"2": (x-2, x-1, x), "3": (x-1, x, x+1),
                   "4": (x-1, x, x+1)}.get(k, (x-1, x))
        data = [(x, ())] + list(product(indices, pool[1:]))
        sigma = range(4) if k == "2" else [0]
        total = mismatch = 0
        witness = None
        for mask, mid, (edge, row) in product(range(16), sigma, data):
            src = masked(base, x, k, mask, mid, edge, row)
            out = src.step(x, mode).validate()
            origin = halves(src, x, k)
            expected = forms["literal_k4" if mode == "literal" and k == "4" else "ordinary"]
            check(halves(out, x, k), [origin[t] for t in expected])
            if out.step(x, mode, backward=True) != src:
                raise ValueError("not bijective")
            if src.renamed().step(x, mode) != out.renamed():
                raise ValueError("name dependent propagation")
            mirror = out.step(x, mode, backward=True, mirror=True)
            if mirror != src:
                mismatch += 1
                if witness is None:
                    witness = {"input": origin, "output": halves(out, x, k),
                               "mirror": halves(mirror, x, k), "mask": mask, "midpoint": mid,
                               "chain": row, "edge": edge, "x": x}
            total += 1
            records.append([k, mask, mid, edge, row, halves(out, x, k), mirror == src])
        report[k] = {"tested": total, "inverse_failures": 0, "renaming_failures": 0,
                     "transpose_failures": mismatch, "first": witness}
    return report, records


def exclusions(cfg, examples):
    start = figure(cfg)
    duplicate = Site(shift(child(start.cells[1].name, "l"), 2))
    redundant = (Site(Atom(100)), Site(Atom(101), 2), Site(Atom(102)))
    span, x = examples["1-span"]
    tests = {
        "names": (Conflict, lambda: replace(start, cells=(duplicate,) + start.cells[1:]).validate()),
        "dangling": (Boundary, lambda: validate_ports(start.sites(), tuple(start.edges())[1:])),
        "capacity": (Capacity, lambda: cross((1, 0, 0), 0, (), (), 4)),
        "unready": (Unready, lambda: start.step(0)),
        "noncanonical": (ValueError, lambda: replace(start, lines=(redundant,) + start.lines[1:]).validate()),
        "cycle": (ValueError, lambda: replace(start, black=(1,)*len(start.cells)).validate()),
        "wrong polarity": (Unready, lambda: replace(span, bridge=1).validate().step(x)),
    }
    reasons = {}
    for key, (error, action) in tests.items():
        try:
            action()
        except error as exc:
            if type(exc) is not error:
                raise
            reasons[key] = [error.__name__, str(exc)]
        else:
            raise ValueError(f"negative control accepted: {key}")
    return reasons


def ring_stress(n):
    """Post-hoc closure test. Enumerate arrows independently of the example cut."""
    cells = tuple(Site(Atom(i)) for i in range(n))
    counts = Counter()
    failures = []
    for signs in product((1, -1), repeat=n+1):
        g = Ring(cells, signs[:-1], signs[-1], ((),) * n)
        try:
            g.validate()
        except ValueError:
            continue
        counts["valid"] += 1
        advanced = False
        for x in range(n):
            try:
                h = g.step(x)
            except Unready:
                continue
            counts["recognized"] += 1
            advanced = True
            try:
                h.validate()
            except ValueError as exc:
                def graph(s):
                    return nx.DiGraph((u[0].root, v[0].root) for u, v in s.edges())

                if str(exc) != "directed cycle" or not nx.is_directed_acyclic_graph(graph(g)):
                    raise
                cycle = nx.find_cycle(graph(h))
                counts["cycle"] += 1
                failures.append({"x": x, "kind": g.cone(x), "input": signs,
                                 "output": h.black + (h.bridge,), "cycle_edges": sorted(cycle)})
        if not advanced:
            counts["unmatched"] += 1
    return {"n": n, **counts, "witnesses": failures}


def artifacts():
    settings = spec("M11")
    summary = {"gray": census(settings["tests"]), "transcriptions": {}}
    samples = {}
    cfg = settings["ring"]
    for mode in settings["conventions"]["models"]:
        examples, trace, terminal = fixture(cfg, mode)
        counts = schedules(cfg, mode, terminal)
        cases, rows = cones(settings, examples, mode)
        summary["transcriptions"][mode] = {
            "cuts": counts, "figure4": photo(terminal, cfg), "cones": cases,
            "whole_ring_cases": sum(q["tested"] for q in cases.values()),
            "transpose_failures": sum(q["transpose_failures"] for q in cases.values())}
        samples[mode] = {"fig4": trace, "local": rows}
    summary["excluded"] = exclusions(cfg, examples)
    check(sorted(summary["excluded"]), sorted(settings["tests"]["negative_controls"]))
    summary["posthoc_ring_closure"] = [ring_stress(i) for i in range(5, 9)]
    return summary, {"M11-disks.json.gz": canonical(samples)}
