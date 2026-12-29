"""M60. Replay local involutions on the two occupied words and their hardware.

Auxiliary controls, when needed, move on a separate line by nearest-neighbour
swaps. A single transparent rail carries an inhibited bit all the way round
without presenting it to the chord detector. Both start and end blank.
"""
from typing import NamedTuple

from .common_pulses import pulse
from .stream_law import extension, predict
from .stream_ring import rotate

ADDRESS = 2   # the launcher's right neighbouring fast edge


class Rail(NamedTuple):
    queues: tuple[int, int] = (0, 0)
    cells: int = 0


def travel(ring, rail, x, sign):
    """The shadow rail follows the same transport as real matter, never the guard."""
    q, cells = rail
    if not sign:
        return rail
    j = ring.rim.swaps.get(x)
    if j is not None:
        if ((cells >> j) ^ (cells >> (j+1))) & 1:
            cells ^= 3 << j
    elif x in (ring.fast[0], ring.fast[-1]):
        side = int(x == ring.fast[0])
        port = ring.ends[side]
        old = q[side]
        u = (cells >> port) & 1
        if sign > 0:
            new, out = rotate(old, u)
        else:
            new, out = (old >> 1) | (u << 2), old & 1
        cells ^= (u ^ out) << port
        q = (q[0], new) if side else (new, q[1])
    return Rail(q, cells)


def transport(n, first, last):
    """Shorter of the two rim arcs. Address choices do not depend on control data."""
    delta = 1 if (last-first) % n <= (first-last) % n else -1
    while first != last:
        past, first = first, (first+delta) % n
        yield ("swap", past, first)


def script(ring, word, support, searches, inhibited):
    key = "blocked" if inhibited else "basis"
    bare = next((k for k in ("combined", key) if searches[k]["status"] == "found"), None)
    actions = []
    tap = ring.fast[ADDRESS]
    if bare is None:
        actions.append(("copy", tap))
    if inhibited:
        actions.append(("hide", tap))
    if bare is not None:
        actions.extend(("act", x, -1) for x in searches[bare]["sites"])
    else:
        # The extra access control is a physical bit, retained until the data
        # return. Never address a branch selected by a measurement.
        previous = tap
        for i, bits in enumerate(support):
            start = ring.entrance(word, bits)
            steps, _ = extension(ring, start, predict(ring, start))
            for x, _ in steps:
                actions.extend(transport(ring.n, previous, x))
                actions.append(("act", x, i))
                previous = x
        actions.extend(transport(ring.n, previous, tap))
    if inhibited:
        actions.append(("hide", tap))
    if bare is None:
        actions.append(("copy", tap))
    return dict(kind=bare or "assisted", actions=actions, rail_cells=(ring.t+5)*int(inhibited),
                access_cells=ring.n*int(bare is None),
                costs={name: sum(v[0] == name for v in actions)
                       for name in ("act", "copy", "swap", "hide")})


def execute(ring, start, program, *, inverse=False, frozen=False, audit=False):
    """Every opcode is its own inverse. A sign assertion never chooses what to do."""
    main = start
    shadow, control = Rail(), 0
    counts, openings, signs, local = [0]*ring.n, [[], []], [], [0, 0]
    actions = program["actions"]
    for command in reversed(actions) if inverse else actions:
        op, x, *args = command
        if op == "copy":
            control ^= ((main.cells >> ADDRESS) & 1) << x
            continue
        if op == "hide":
            swap = (main.cells ^ shadow.cells) & (1 << ADDRESS)
            main = main._replace(cells=main.cells ^ swap)
            shadow = shadow._replace(cells=shadow.cells ^ swap)
            continue
        if op == "swap":
            y, = args
            if (x-y) % ring.n not in (1, ring.n-1):
                raise ArithmeticError("nonlocal control")
            if (control >> x ^ control >> y) & 1:
                control ^= (1 << x) | (1 << y)
            continue
        if op != "act":
            raise ValueError("unknown instruction")
        selector, = args
        if selector != -1 and (control >> x) & 1 != selector:
            signs.append(0)
            continue
        end, sign = pulse(ring, main, x)
        if sign not in (0, -1 if inverse else 1):
            raise ArithmeticError(("unintended pulse direction", sign, x, main))
        if frozen and x == ring.regions[0].center:
            end = end._replace(hands=(end.hands & ~12) | (main.hands & 12))
        if program["rail_cells"]:
            shadow = travel(ring, shadow, x, sign)
        if audit:
            ring.audit(end)
        signs.append(sign)
        if sign:
            counts[x] += 1
            if x in (ring.fast[0], ring.fast[-1]):
                j = int(x == ring.fast[0])
                local[j] += 1
                if main.chords[j] < 0 and end.chords[j] == 1:
                    openings[j].append(local[j])
        main = end
    if shadow != Rail() or control:
        raise ArithmeticError("record retained at the mixer")
    return main, dict(counts=counts, openings=openings, signs=signs)


def shift(hands, delta, back=False):
    digits = 0
    for i in (0, 2, 4, 6):
        sign = -1 if back else 1
        digits |= (((hands >> i) + sign*(delta >> i)) & 3) << i
    return digits


def certify(ring, word, physical, driven, program, frozen=False, all_columns=False):
    """Validate the controlled shift against the physical action on basis states."""
    bases = []
    for original, active in zip(physical, driven, strict=True):
        start = ring.entrance(word, original)
        expected = ring.entrance(word, active)
        cycle = predict(ring, expected)
        end, log = execute(ring, start, program, frozen=frozen, audit=True)
        if tuple(log["counts"]) != cycle.quotas or start[:-1] != end[:-1]:
            raise ArithmeticError(("failed material return", original))
        expected_hands = (cycle.length % 4)+4*(cycle.visits % 4)
        expected_hands *= 17
        if frozen:
            expected_hands &= ~12
        positions = [[k+1 for k, u in enumerate(row) if u] for row in cycle.extra]
        if end.hands != expected_hands or log["openings"] != positions:
            raise ArithmeticError("hands or real attachments differ from prediction")
        for high in (False, True):
            other = expected
            for x, _ in extension(ring, expected, cycle, high)[0]:
                other = ring.move(other, x)
            if other[:-1] != expected[:-1] or other.hands & (~12 if frozen else 255) != end.hands:
                raise ArithmeticError("wrong endpoint under single-arm order")
        columns = 256 if all_columns else 1
        for h in range(columns):
            begin = start._replace(hands=h)
            after, audit = execute(ring, begin, program, frozen=frozen)
            past, reversed_log = execute(ring, after, program, inverse=True, frozen=frozen)
            if (past != begin or after != end._replace(hands=shift(h, end.hands))
                    or log != audit or reversed_log["signs"] != [-x for x in log["signs"][::-1]]):
                raise ArithmeticError("basis or inverse pulse failed")
        log.update(hand_delta=end.hands, columns=columns, original=original, active=active)
        bases.append(log)
    unequal = [i for i, (a, b) in enumerate(zip(*(v["signs"] for v in bases), strict=True), 1)
               if a != b]
    return dict(program=program, arms=bases, different_actions=unequal)
