"""M29 supplementary fixed-cut interchange audit. No global scheduler claim."""
from collections import Counter, defaultdict
from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
from itertools import combinations
import json
from math import factorial, prod

from .cut_unitary import motion
from .evidence import check, parse
from .m19 import archive
from .protocol import ROOT
from .scale import SOCKETS, prepare

ID = "41b96b1bc8580a851bce2bbe3f133f68d817538ee089ef94177409502346725a"
OUTPUT = ROOT/"benchmarks/M29-orders.json"


@dataclass(frozen=True)
class SiteRule:
    components: frozenset
    guard: dict


@lru_cache(maxsize=32768)
def rule(radius, active, x):
    """Mathematical components read or changed by a successful site firing.

    Unmodified neighbor lanes are independent. A copied unmodified name or
    carrier lane in a Python tuple is not a control input to its other lane.
    Gray intervals are indivisible here. The socket is private to that site.
    """
    if radius < 3 or abs(x) > radius:
        raise ValueError("bad local position")
    def pos(i):
        return (i+radius) % (2*radius+1)-radius
    middle = active and x == 0
    u, v = pos(x-(2 if middle else 1)), pos(x+1)
    left = pos(x-1)
    guard = {("b", left): -1, ("b", x): 1}
    cells = {("name", x), ("left", x), ("right", x), ("right", u), ("left", v),
             ("gray", u), ("gray", x), ("socket", x)}
    if active and x in (-2, -1, 0):
        guard["d", 0] = 1 if x == -2 else -1
    if middle:
        guard["b", -2] = -1
        cells.update({("name", -1), ("left", -1), ("right", -1), ("gray", -1)})
    if active and x == -2:
        # Even though the uniform rule uses the same transport for forms 3
        # and 4, their discriminator is conservatively included.
        cells.add(("b", -1))
    return SiteRule(frozenset(cells.union(guard)), guard)


def conflicts(radius, active):
    rules = [rule(radius, active, x) for x in range(-radius, radius+1)]
    result = Counter()
    for a, b in combinations(rules, 2):
        if a.components.isdisjoint(b.components):
            result["disjoint"] += 1
        elif any(b.guard.get(edge) == -sign for edge, sign in a.guard.items()):
            result["incompatible"] += 1
        else:
            raise ValueError(f"ambiguous pair {radius} {active} {a} {b}")
    return dict(result)


def precedences(radius, active, order):
    """A node is the local j-th firing at x. Physical labels never use host time."""
    occurrence, past, relation = Counter(), {}, {}
    for x in order:
        occurrence[x] += 1
        label = x, occurrence[x]
        resources = rule(radius, active, x).components
        relation[label] = frozenset(past[r] for r in resources if r in past)
        for r in resources:
            past[r] = label
    return relation


def ideals(dag):
    """Exact linear extension count only for small calibration cuts."""
    index = {label: 1 << j for j, label in enumerate(dag)}
    requires = [(index[v], sum(index[a] for a in edges)) for v, edges in dag.items()]
    edges = 0
    @lru_cache(maxsize=None)
    def count(mask):
        nonlocal edges
        if mask == (1 << len(index))-1:
            return 1
        ways = 0
        for bit, needed in requires:
            if not mask & bit and mask & needed == needed:
                edges += 1
                ways += count(mask | bit)
        return ways
    n = count(0)
    return {"orders": n, "cuts": count.cache_info().currsize, "edges": edges}


def calibrated():
    samples = parse((ROOT/"results/M18.json").read_bytes())["result"]["orders"]
    out = {}
    for key, row in samples.items():
        exact = ideals(precedences(20, key.startswith("1/"), row["example"]))
        check(exact, {name: row[name] for name in exact})
        out[key] = exact
    return out


def certificate(r, active, path, k):
    dag = precedences(r, active, path["forward"])
    if dag != precedences(r, active, path["alternate"]):
        raise ValueError("different event dependencies")
    sinks = set(dag).difference(*(q for q in dag.values()))
    if sinks != {(0, k)}:
        raise ValueError("not just prerequisites of the last return")
    forbidden = {("b", r-1), ("b", r-2)}
    heights, layers = {}, defaultdict(list)
    for label, previous in dag.items():
        x, j = label
        if not forbidden.isdisjoint(rule(r, active, x).components):
            raise ValueError("exterior cycle barrier touched")
        h = heights[label] = 1+max((heights[p] for p in previous), default=0)
        layers[h].append(x)
    widths = [len(sites) for _, sites in sorted(layers.items())]
    bound = prod(factorial(n) for n in widths)
    for ascending in (True, False):
        third = [x for h in sorted(layers) for x in sorted(layers[h], reverse=not ascending)]
        if third != path["forward"] and third != path["alternate"]:
            break
    if precedences(r, active, third) != dag:
        raise ValueError("layer order changed the dependency relation")
    if third in (path["forward"], path["alternate"]):
        raise ValueError("no independent layer traversal")
    facts = {"events": len(dag), "edges": sum(map(len, dag.values())), "depth": len(widths),
             "peak": max(widths), "layer_widths": widths, "extension_lower_bound": str(bound),
             "increasing": ascending}
    return facts, third


def replay(world, order):
    r = world.radius
    if world.ring.black[r-1] == world.ring.black[r-2]:
        raise ValueError("no opposed exterior arrows")
    for x in order:
        next_world = world.fire(x)
        if next_world.fire(x, back=True) != world:
            raise ValueError("layer traversal lost a local inverse")
        world = next_world
    return world.validate()


def compare(world, path, order):
    result = replay(world, order)
    ref = world
    for x in path["forward"]:
        ref = ref.fire(x)
    if ref != result:
        raise ValueError("third graph differs")
    for a, b in ((-2, 1), *SOCKETS.values()):
        def perm(trace):
            return motion(tuple(-2 if x == a else 1 for x in trace if x in (a, b)))
        if perm(order) != perm(path["forward"]):
            raise ValueError("clock slot mismatch")
    return result


def report():
    check(sha256((ROOT/"experiments/m29_orders.json").read_bytes()).hexdigest(), ID)
    raw = archive("M29-scales.json.gz")
    radii = sorted({row["radius"] for row in raw["primary"]})
    checks = {f"{r}/{int(t)}": conflicts(r, t) for r in radii for t in (False, True)}
    facts, routes = {}, {}
    visits = 0
    for row in raw["primary"]:
        if not row["ok"]:
            raise ValueError("not all inputs successful; restrict before further analysis")
        k, r = row["k"], row["radius"]
        base = prepare(k, r, row["m"], tuple(row["gray"]), row["seam"], row["load"])
        for tree in row["graphs"].values():
            entry = base.toggle(int(tree["active"]))
            for leg, index in enumerate(tree["paths"]):
                world = entry if not leg else middle.toggle(leg-1)
                path = raw["trajectories"][index]
                key = f"{r}/{int(world.active)}/{index}"
                if key not in facts:
                    facts[key], routes[key] = certificate(r, world.active, path, k)
                end = compare(world, path, routes[key])
                visits += 1
                if not leg:
                    middle = end
    return {"registration": ID, "calibration": calibrated(), "guards": checks, "dags": facts,
            "segments": visits, "pairs": sum(sum(g.values()) for g in checks.values())}


if __name__ == "__main__":
    evidence = report()
    check(evidence, parse(OUTPUT.read_bytes()))
    print(f"{evidence['pairs']} site pairs, {len(evidence['dags'])} DAGs, {evidence['segments']} traversals")
