"""M52 audit harness. Extremal cuts are chosen by the test, never by a station."""
from dataclasses import dataclass
from hashlib import sha256

from .chamber_law import quotas
from .evidence import canonical
from .issuer_checks import kind
from .local_issuer import Issuer
from .pulse_order import SHARED, inverse_order, precedence, priority


@dataclass
class Route:
    events: tuple
    stops: tuple
    undo: tuple
    tokens: tuple
    active: tuple

    def stats(self):
        return {"work_at_read": self.stops, "end": self.active[-1],
                "positions": [t.positions for t in self.tokens],
                "out_of_entrance": [s != self.active[0] for s in self.active[1:]],
                "different_inverse": self.undo != self.events[::-1],
                "digest": sha256(canonical([self.events, self.undo])).hexdigest()}


def cone(edges, seed):
    seen, pending = set(), [seed]
    while pending:
        v = pending.pop()
        if v not in seen:
            seen.add(v)
            pending.extend(edges[v])
    return seen


def witness(issuer, start, detector, before, cuts, high, padding):
    # Concatenate extensions of nested downsets. Unrelated events may run in
    # either order. The backwards priority is independent of this ordering.
    done, events, stops, snapshots = set(), [], [], []
    tokens = issuer.entrance(start)
    archive = [(tokens.rim, tokens.positions)]
    cap = quotas(issuer.ring)
    seen = 0
    for j, cut in enumerate(cuts, 1):
        if not done < cut:
            raise ArithmeticError("not a strictly advancing detector frontier")
        section = {v: before[v]-done for v in cut-done}
        path, _ = priority(section, high)
        for event in path:
            x, k, _ = event
            if k >= (padding-1)*cap[x] or not before[event] <= done:
                raise ArithmeticError("frontier touched padding or skipped a parent")
            pair = kind(event)
            nxt = issuer.move(tokens, pair)
            if nxt is None or issuer.move(nxt, pair, True) != tokens:
                raise ArithmeticError("forward local permit or inverse refused")
            tokens = nxt
            if x == detector:
                seen += 1
            done.add(event)
            events.append(event)
        if seen != j or done != cut:
            raise ArithmeticError("wrong detector occurrence")
        snapshots.append(tokens)
        archive.append((tokens.rim, tokens.positions))
        stops.append(len(events))
    backwards, _ = priority(inverse_order(before, done), not high)
    for event in backwards:
        tokens = issuer.move(tokens, kind(event), True)
        if tokens is None:
            raise ArithmeticError("inverse local permit refused")
    if tokens != issuer.entrance(start):
        raise ArithmeticError("token restoration failed")
    return Route(tuple(events), tuple(stops), tuple(backwards), tuple(snapshots), tuple(archive))


def extremes(issuer, start, detector, visits, b=0):
    """Min = past including event j. Max = complement of future including j+1."""
    ring = issuer.ring
    if detector not in ring.swaps or type(visits) is not int or visits <= 0:
        raise ValueError("expected an interior station and a positive horizon")
    padding = (visits+3)//3 + ring.n+1
    order = precedence(ring, start, b, padding)
    after = inverse_order(order, set(order))
    lo, hi = [], []
    for j in range(visits):
        earliest = cone(order, (detector, j, SHARED))
        latest = set(order)-cone(after, (detector, j+1, SHARED))
        if not earliest <= latest:
            raise ArithmeticError("detector events not ordered")
        lo.append(earliest)
        hi.append(latest)
    routes = [witness(issuer, start, detector, order, seq, high, padding)
              for seq, high in ((lo, False), (hi, True))]
    return routes
