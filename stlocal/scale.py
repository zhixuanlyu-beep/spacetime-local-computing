"""M29 measured graph histories. No analytic event budget enters this module."""
from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from functools import lru_cache
from heapq import heapify, heappop, heappush

from .causal_clock import background
from .coherent import apply, norm2
from .cut_unitary import Layout, SOURCE, check_block, columns, motion
from .dilation import Site, Unready
from .dyadic import Atom, Capacity

CAP = 8192
COUNTER_BITS = 8
GRAY_LIMIT = 16
SOCKETS = {"equal_inner": (-1, 1), "equal_outer": (-2, 2)}
SETTINGS = ("connected", "cut_matter", "cut_clock", "cut_feedback", *SOCKETS)


def prepare(k, radius, center, gray=(), seam=False, load=False, prefix=()):
    """The inputs are prepared before the forward circuit has access to them."""
    world = background(radius, (0, 0, center, 0), gray, seam)
    if load:
        core = 8*k+2
        if radius <= core:
            raise ValueError("insufficient room for distant load")
        cells, lines = list(world.ring.cells), list(world.ring.lines)
        for j, site in enumerate((-core, core)):
            cells[site] = replace(cells[site], bits=3)
            lines[site] = tuple(Site(Atom(2000+10*j+i), b) for i, b in enumerate((0, 2, 2)))
        g = replace(world.ring, cells=tuple(cells), lines=tuple(lines))
        world = replace(world, ring=g).validate()
    for site in prefix:
        world = world.fire(site)
    return world.validate()


def chamber(world, halo):
    if halo > world.radius:
        raise ValueError("requested chamber exceeds ring")
    g = world.ring
    return (world.active, g.bridge, tuple(g.cells[x] for x in range(-halo, halo+1)),
            tuple((g.black[x], g.lines[x]) for x in range(-halo, halo)))


def incoming(world, x):
    """Compare exact per-site input words, omitting untouched neighbor lanes.

    Two distant rewrites can touch opposite halves of one neighboring cell.
    Neither unobserved half is a dependency. The center consumes the entire
    intervening site and its two adjacent gray lines when the bar is active.
    """
    g = world.ring
    kind = g.cone(x) if world.active else "ordinary"
    u = world.address(x-(2 if kind == "2" else 1))
    v = world.address(x+1)
    extra = (g.cells[-1], g.lines[-1], g.black[-1]) if kind == "2" else ()
    bridge = g.bridge if world.active and x in (-2, -1, 0) else None
    return (kind, g.cells[u].bits & 1, g.cells[x], g.cells[v].bits >> 1,
            g.black[u], g.black[x], bridge, g.lines[u], g.lines[x], extra)


def observe(world, k, right=False, cap=CAP):
    """Choose an enabled prerequisite, stopping only on a local center return."""
    events, counts, words = [], Counter(), defaultdict(list)
    for _ in range(cap):
        x = world.prerequisite(right)
        words[x].append(incoming(world, x))
        if counts[x]+1 >= 1 << COUNTER_BITS:
            raise Capacity("site counter overflow")
        world = world.fire(x, limit=GRAY_LIMIT)
        events.append(x)
        counts[x] += 1
        if world.radius <= 8 or x == 0:
            world.validate()
        if counts[0] == k:
            return world, tuple(events), counts, words
    raise Capacity("packet event limit")


def restore(world, counters):
    """Inverse using per-site counts and an enabled frontier. No forward log."""
    counts = Counter(counters)
    if any(type(i) is not int or world.address(i) != i or
           type(n) is not int or not 0 <= n < 1 << COUNTER_BITS for i, n in counts.items()):
        raise Capacity("invalid reverse counters")
    ready = [-i for i, n in counts.items() if n and world.enabled(i, True)]
    heapify(ready)
    present = set(ready)
    debt = counts.total()
    if debt > CAP:
        raise Capacity("inverse exceeds packet limit")
    undone = []
    while debt:
        if not ready:
            raise Unready("inverse frontier exhausted")
        key = heappop(ready)
        present.remove(key)
        x = -key
        if not counts[x] or not world.enabled(x, True):
            continue
        world = world.fire(x, back=True, limit=GRAY_LIMIT)
        counts[x] -= 1
        debt -= 1
        undone.append(x)
        if world.radius <= 8 or x == 0:
            world.validate()
        # Only these local guards can change on the single-bar ring.
        for j in range(x-2, x+3):
            y = world.address(j)
            if counts[y] and -y not in present and world.enabled(y, True):
                heappush(ready, -y)
                present.add(-y)
    return world.validate(), tuple(undone)


@dataclass(frozen=True)
class Segment:
    end: object
    order: tuple
    alternate: tuple
    backward: tuple

    def ticks(self, setting):
        a, b = SOCKETS.get(setting, (-2, 1))
        return self.order.count(a), self.order.count(b)

    def permutation(self, setting, back=False):
        if setting not in SETTINGS:
            raise ValueError("unknown intervention")
        if setting == "cut_clock":
            return motion((), back)
        a, b = SOCKETS.get(setting, (-2, 1))
        events = self.backward if back else self.order
        sockets = tuple(-2 if x == a else 1 for x in events if x == a or x == b)
        return motion(sockets, back)


def travel(initial, k):
    if type(k) is not int or not 1 <= k <= 12:
        raise ValueError("unregistered return count")
    initial.validate()
    end, order, count, words = observe(initial, k)
    other, alternate, again, inputs = observe(initial, k, True)
    if count != again:
        raise ValueError("priority changed event counts")
    if words != inputs:
        raise ValueError("priority changed a local history")
    if other != end:
        raise ValueError("priority changed the terminal")
    recovered, inverse = restore(end, count)
    if recovered != initial or Counter(inverse) != count:
        raise ValueError("an inverse failed")
    return Segment(end, order, alternate, inverse)


def entrance(world, k, arm=True):
    armed = world.particle() if arm else world.toggle(0)
    path = travel(armed, k)
    if (armed.particle() if arm else armed.toggle(0)) != world:
        raise ValueError("input switch did not close")
    return path


def continuation(first, k, signal):
    switched = first.end.toggle(signal)
    path = travel(switched, k)
    if switched.toggle(signal) != first.end:
        raise ValueError("port switch did not close")
    return path


def maps(first, branches, setting):
    """First path controls an actual second graph, including dark ports."""
    if setting == "cut_feedback":
        branches = branches[0], branches[0]
    flags = tuple(leg.end.active for leg in branches)
    return tuple(Layout(first.permutation(setting, back),
                        tuple(leg.permutation(setting, back) for leg in branches), flags)
                 for back in (False, True))


@lru_cache(maxsize=2048)
def optics(forward, inverse, quarter):
    """Exact Gaussian-integer propagation. Return joint probabilities in quarters."""
    audited = check_block(forward, inverse, quarter, False)
    state = apply(columns(forward, quarter), SOURCE)
    recovered = apply(columns(inverse, quarter, False, True), state)
    if norm2(state) != 256 or recovered != {k: 16*z for k, z in SOURCE.items()}:
        raise ValueError("optical state failed normalization or inverse")
    weights = [0]*4
    for (a, b, marker), z in state.items():
        if marker:
            raise ValueError("unrequested environment")
        weights[(a >> 3)*2 + (b >> 3)] += int(z.real)**2+int(z.imag)**2
    if sum(weights) != 256 or any(n % 64 for n in weights):
        raise ValueError("not representable in quarter units")
    return tuple(n//64 for n in weights), audited
