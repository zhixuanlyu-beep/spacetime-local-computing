"""M46 exact experiments with coherent switches and moving particles."""
from hashlib import sha256

from .chamber import Ring
from .chamber_field import Setting, accumulate, apply, joint, predicted, prepare
from .chamber_law import material_law, predicted_trajectory
from .coherent_pulse import record, step, weight
from .evidence import canonical
from .packet import phase
from .pulse_order import SHARED, inverse_order, precedence, priority


def superpose(clock, angle=0, common=0):
    return {v+2*g: phase(x, y, common+angle*g)
            for v, (x, y) in prepare(clock).items() for g in (0, 1)}


def read(packet):
    """Numerators at p+2g after H on g. The idle record is not read."""
    out = [0]*4
    for field in packet.values():
        projected = {}
        for k, (x, y) in field.items():
            for j in (0, 1):
                sign = 1-2*(j & (k >> 1))
                accumulate(projected, (k & ~2)+2*j, sign*x, sign*y)
        out = [a+b for a, b in zip(out, joint(projected), strict=True)]
    if sum(out) != 2*weight(packet):
        raise ArithmeticError("detector norm")
    return out


def small_run(q, angle, policy, high=False):
    """The copy event is tied to W of selector 1, not to a host timestamp."""
    if policy not in ("off", "keep", "erase"):
        raise ValueError("unknown record setting")
    ring = Ring(2, 2)
    first = ring.entrance(0, (0,))
    mode = Setting(q)
    initial = {first: superpose("k1", angle)}
    before = precedence(ring, first, 0)
    path, _ = priority(before, high)
    undo, _ = priority(inverse_order(before, set(path)), not high)
    copy = ring.a.middle, 0, 1
    erase = ring.a.center, 1, SHARED
    packet = initial
    for back, route in enumerate((path, undo)):
        for event in route:
            marked = policy != "off" and event == copy
            cleared = policy == "erase" and event == erase
            if marked and back or cleared and not back:
                packet = record(packet)
            x, _, sel = event
            packet, _ = step(ring, packet, (x, sel), 0, mode, expect=1-2*back, unscale=back)
            if marked and not back or cleared and back:
                packet = record(packet)
        if not back:
            end = packet
    if packet != initial or set(end) != {first} or weight(end) != 4*weight(initial):
        raise ArithmeticError("small ring did not reverse")
    return end, read(end)


def fringes():
    traces = {}
    for q in range(4):
        rows = {key: [] for key in ("off", "keep", "erase")}
        for angle in range(4):
            for key in rows:
                end, values = small_run(q, angle, key)
                if (end, values) != small_run(q, angle, key, high=True):
                    raise ArithmeticError("order-dependent phase")
                if key == "off":
                    plain = end
                if key == "erase" and end != plain:
                    raise ArithmeticError("incomplete erasure")
                rows[key].append(values)
        if len(set(map(tuple, rows["keep"]))) != 1:
            raise ArithmeticError("persistent which-branch record still interfered")
        traces[str(q)] = rows
    return traces


def labels_to_bits(labels, i):
    return tuple(int(x == i) for x in labels)


def tagged_state(ring, seed, clock):
    start = ring.entrance(seed)
    law = material_law(ring, start)
    sources = (law["source"], (law["source"]+1) % len(start.material))
    if sources[0] == sources[1]:
        raise ValueError("two different particle positions needed")
    packet = {ring.entrance(seed, labels_to_bits(start.material, i)): superpose(clock, common=j)
              for j, i in enumerate(sources)}
    return start, law, sources, packet


def exterior(state):
    return state.black, state.chords, state.half


def run(ring, seed, b, clock, q, pairs, routes, front_check=None):
    """Forward, independent formula for every return, then a different inverse."""
    start, law, sources, initial = tagged_state(ring, seed, clock)
    labels = start.material
    schedule, undo, resources = routes
    expected, _ = predicted_trajectory(law, labels, pairs)
    mode = Setting(q)
    columns = [predicted(mode, u) for u in (0, 1)]
    fields = list(initial.values())
    packet, total = initial, weight(initial)
    arrivals, phases = [], []
    conditional = actual_waits = different_halves = 0
    for index, (x, k, selector) in enumerate(schedule):
        if x in ring.swaps:
            i = ring.swaps[x]
            temp = list(labels)
            temp[i], temp[i+1] = temp[i+1], temp[i]
            labels = tuple(temp)
        if x == ring.a.fast and k % 3 == 0:
            arrivals.append(labels[-1])
        if selector != SHARED:
            conditional += 1
            actual_waits += len({v & 2 for f in packet.values() for v in f}) == 2
        packet, degree = step(ring, packet, (x, selector), b, mode, expect=1)
        if front_check is not None:
            front_check(index, packet)
        total <<= degree
        different_halves += len({s.half & 1 for s in packet}) == 2
        if x != ring.a.center or k % 2 == 0:
            continue
        if (weight(packet) != total or len({exterior(s) for s in packet}) != 1
                or len(packet) != 2 or len(arrivals) != len(phases)+1):
            raise ArithmeticError("return norm, opening count or geometry")
        actual = {s.material: f for s, f in packet.items()}
        for j, i in enumerate(sources):
            fields[j] = apply(columns[expected[len(phases)] == i], fields[j])
            if fields[j] != actual.get(labels_to_bits(labels, i)):
                raise ArithmeticError("changed amplitude or relative phase")
        phases.append(sha256(canonical(fields)).hexdigest())
    if tuple(arrivals) != expected or len(phases) != pairs:
        raise ArithmeticError("wrong source law")
    end = next(iter(packet))
    last = [*exterior(end), labels]
    for x, _, selector in undo:
        packet, _ = step(ring, packet, (x, selector), b, mode, expect=-1, unscale=True)
    if packet != initial:
        raise ArithmeticError("field, graph or particle was not restored")
    return {"path": sha256(canonical([schedule, undo])).hexdigest(),
            "work": len(schedule), "conditional": conditional, "actual_waits": actual_waits,
            "different_halves": different_halves, "other_inverse": schedule[::-1] != undo,
            "outside": exterior(start) != exterior(end), "end": last, "issuer": resources,
            "arrivals": arrivals, "returns": phases}
