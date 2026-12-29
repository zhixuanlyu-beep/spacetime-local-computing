"""End-to-end M52 pulses and after-the-fact observation of the record."""
from itertools import product

from .chamber import Ring
from .chamber_field import Setting
from .coherent_pulse import weight
from .issuer_checks import front, kind
from .local_issuer import Issuer
from .record_fronts import extremes
from .record_station import apply, coherent, effect, incident, probability, readings


def seeds(s, t, exhaustive):
    size = s+t-2
    if exhaustive:
        return range(1 << size)
    mask = (1 << size)-1
    even = sum(1 << i for i in range(0, size, 2))
    return (0, mask, even, mask ^ even)


def geometries(cfg):
    for label in ("exhaustive", "additional"):
        for s, t in cfg[label]:
            ring = Ring(s, t)
            for seed in seeds(s, t, label == "exhaustive"):
                for x in ring.swaps:
                    yield f"{s}/{t}/{seed}/{x}", ring, seed, x


def prepare(ring, seed, x, cfg):
    board = Issuer(ring, cfg["b"])
    routes = extremes(board, ring.entrance(seed), x, cfg["visits"], cfg["b"])
    return board, routes


def test_route(board, b, x, route, mode, mix, columns):
    """Execute a whole route. No physical transition sees a stop or a rank."""
    packets = columns
    base = weight(packets[0])
    power, j, rows = 0, 0, []
    for i, event in enumerate(route.events, 1):
        updated = [apply(board.ring, state, kind(event), b, mode, x, mix) for state in packets]
        packets = [p for p, _ in updated]
        degrees = {k for _, k in updated}
        if len(degrees) != 1:
            raise ArithmeticError("unequal normalization on the same issued front")
        power += degrees.pop()
        if i == route.stops[j]:
            for packet in packets:
                front(board, b, route.tokens[j], packet)
                if any(sum(s.material) != 1 for s in packet):
                    raise ArithmeticError("lost one-particle sector")
            if len(packets) == 2:
                rows.append(effect(*packets, base << power))
            else:
                if weight(packets[0]) != base << power:
                    raise ArithmeticError("input norm did not survive")
                rows.append(probability(packets[0]))
            j += 1
    for event in route.undo:
        packets = [apply(board.ring, packet, kind(event), b, mode, x, mix, True)[0]
                   for packet in packets]
    if packets != columns or j != len(route.stops):
        raise ArithmeticError("inexact recovery of input, charge, direction or record")
    return rows


def trial(board, b, seed, x, routes, clock, q, *, explicit=False):
    ring, mode = board.ring, Setting(q)
    columns = [incident(ring, seed, clock, i) for i in (0, 1)]
    rows = {}
    for mix, name in ((True, "scatter"), (False, "swap")):
        low, high = [test_route(board, b, x, route, mode, mix, columns) for route in routes]
        if low != high:
            raise ArithmeticError("remote progress changed the record effect")
        if not mix and any(r[2] or r[3] for r in low):
            raise ArithmeticError("SWAP unexpectedly erased which-input information")
        rows[name] = low
    values = [readings(r) for r in rows["scatter"]]
    rows["readings"] = values
    if explicit:
        for tag, phi in product((False, True), range(4)):
            packet = coherent(ring, seed, clock, phi, tag)
            direct = test_route(board, b, x, routes[int(tag)], mode, True, [packet])
            expected = [v["mixed"] if tag else v["pure"][phi] for v in values]
            if direct != expected:
                raise ArithmeticError("a direct preparation disagreed with the two columns")
    rows["explicit"] = explicit
    return rows
