"""M60. Compile a common list of site addresses on finite input supports.

Only this compiler sees quotas or alternative inputs. Each emitted address
acts by the physical two-way involution, with no test of a quota or lane.
"""
from .stream_law import predict


def pulse(ring, state, x):
    """Apply the transposition of sources and images, identity elsewhere."""
    up = ring.move(state, x)
    if up is not None:
        return up, 1
    down = ring.move(state, x, True)
    return (state, 0) if down is None else (down, -1)


class Fronts:
    """Local cut cache indexed by the numbers already issued at each station."""
    def __init__(self, ring, start):
        self.ring = ring
        self.goal = predict(ring, start).quotas
        self.goal_id = 1
        start_id = (0,)*ring.n
        self.keys = {start_id: 0, self.goal: self.goal_id}
        self.records = [(start_id, start), None]
        self.edges = [None, None]

    def outgoing(self, node):
        if (found := self.edges[node]) is not None:
            return found
        k, state = self.records[node]
        allowed, forbidden = 0, 0
        targets = [node]*self.ring.n
        for x in range(self.ring.n):
            dst, sign = pulse(self.ring, state, x)
            if sign < 0 or (sign and k[x] == self.goal[x]):
                forbidden |= 1 << x
            elif sign:
                key = (*k[:x], k[x]+1, *k[x+1:])
                j = self.keys.setdefault(key, len(self.records))
                if j == len(self.records):
                    self.records.append((key, dst))
                    self.edges.append(None)
                elif self.records[j] is None:
                    self.records[j] = key, dst
                elif self.records[j][1] != dst:
                    raise ArithmeticError("the cut depends on the issuer")
                targets[x] = j
                allowed |= 1 << x
        found = allowed, forbidden, targets
        self.edges[node] = found
        return found


class Limit(Exception):
    pass


def compile_common(branches, limit=250000):
    """Deterministic DFS in an acyclic product. Failure excludes forward-only words
    on just this support. It does not exclude backtracking pulse sequences.
    """
    n = branches[0].ring.n
    if not all(b.ring.n == n for b in branches):
        raise ValueError("a common graph is required")
    done = tuple(b.goal_id for b in branches)
    seen, chosen = set(), []

    def visit(key):
        if key in seen:
            return False
        if len(seen) >= limit:
            raise Limit
        seen.add(key)
        if key == done:
            return True
        # Bucket by number of simultaneously active terms. Each site is a
        # bit. Taking the least significant bit first breaks ties by address.
        moves = [0]*(len(branches)+1)
        children, refuse = [], 0
        for i, branch in enumerate(branches):
            f, r, dest = branch.outgoing(key[i])
            refuse |= r
            children.append(dest)
            for j in range(i+1, 1, -1):
                moves[j] |= f & moves[j-1]
            moves[1] |= f
        for bucket in reversed(moves[1:]):
            legal = bucket & ~refuse
            refuse |= bucket
            while legal:
                bit = legal & -legal
                legal -= bit
                x = bit.bit_length()-1
                child = tuple(dest[x] for dest in children)
                chosen.append(x)
                if visit(child):
                    return True
                chosen.pop()
        return False

    try:
        status = "found" if visit((0,)*len(branches)) else "exhausted"
    except Limit:
        status = "capped"
    return dict(status=status, nodes=len(seen), sites=chosen if status == "found" else [])


def panel(ring, word, cfg, limit=250000):
    bases = {b: Fronts(ring, ring.entrance(word, b, tuple(cfg["delays"]))) for b in cfg["combined"]}
    return {key: compile_common([bases[b] for b in cfg[key]], limit)
            for key in ("combined", "basis", "blocked")}
