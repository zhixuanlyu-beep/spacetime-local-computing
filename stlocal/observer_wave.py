"""M61 local packet operations over Z[sqrt(2),i] with a common squared scale.

A key is (physical cut without hands, A.C frequency, latch, observer bits).
The other three hands are fixed in the zero-frequency state. In particular
a position-zero A.C is evolved as four amplitudes, not a measured frequency.
"""
from math import gcd

from .common_pulses import pulse
from .return_hardware import Rail, travel
from .stream_ring import State

ONE = (1, 0, 0, 0)
ZERO = (0, 0, 0, 0)


def phase(z, k):
    a, b, c, d = z
    return (z, (-c, -d, a, b), (-a, -b, -c, -d), (c, d, -a, -b))[k % 4]


def norm(z):
    a, b, c, d = z
    return a*a+2*b*b+c*c+2*d*d, 2*(a*b+c*d)


def record(memory, latch, capacity, back=False):
    """XOR then move the first slot to the far end by adjacent transpositions."""
    if not capacity:
        return memory
    left = capacity-1
    if back:
        memory = (memory >> 1) | ((memory & 1) << left)
        return memory ^ (latch << left)
    memory ^= latch << left
    return ((memory << 1) & ((1 << capacity)-1)) | (memory >> left)


def read_joint(q, capacity, scale):
    """Exact distribution of latch and register. This readout never projects q."""
    weights = {}
    for (_, _, latch, memory), z in q.items():
        v = (latch << capacity) | memory
        a, b = weights.get(v, (0, 0))
        x, y = norm(z)
        weights[v] = a+x, b+y
    if sum(v[0] for v in weights.values()) != scale or sum(v[1] for v in weights.values()):
        raise ArithmeticError("observer norm")
    factor = gcd(scale, *(n for pair in weights.values() for n in pair))
    return [scale//factor, [[i, a//factor, b//factor] for i, (a, b) in sorted(weights.items())]]


def marginal(joint, mask, expected=None):
    if expected is None:
        expected = mask
    den, rows = joint
    p = sum(a for i, a, _ in rows if i & mask == expected)
    q = sum(b for i, _, b in rows if i & mask == expected)
    c = gcd(den, p, q)
    return [p//c, q//c, den//c]


def marker(t, placement):
    """Slot in B's initial circular word, or all/none. Delays are oldest first."""
    if placement == "absent":
        return Rail()
    if placement == "dense":
        return Rail((7, 7), (1 << (t-1))-1)
    if type(placement) is not int or not 0 <= placement < t+5:
        raise ValueError("invalid marker slot")
    if placement < t-1:
        return Rail(cells=1 << placement)
    j, i = divmod(placement-(t-1), 3)
    delays = [0, 0]
    delays[j] = 4 >> i
    return Rail(tuple(delays))


def prepare(ctrl, prefix, hand, source):
    if (len(prefix) != ctrl.ring.t-3 or set(prefix)-{"0", "1"} or source not in range(4)
            or hand not in ("k0", "k1", "k2", "k3", "z")):
        raise ValueError("invalid observer input")
    sectors = range(4) if hand == "z" else (int(hand[1]),)
    return {(ctrl.ring.entrance(ctrl.word, prefix+bits), k, 0, 0): phase(ONE, j*source)
            for k in sectors for j, bits in enumerate(("10", "01"))}


def mix(q, port, back):
    """M and its adjoint. A radical factor keeps 00 and 11 sectors unchanged."""
    result = {}
    for (cut, k, d, mem), z in q.items():
        right = (cut.cells >> port) & 1
        left = (cut.cells >> (port-1)) & 1
        if left == right:
            a, b, c, e = z
            result[cut, k, d ^ right, mem] = (2*b, a, 2*e, c)
            continue
        for out in (0, 1):
            dst = cut if out == right else cut._replace(cells=cut.cells ^ (3 << (port-1)))
            key = dst, k, d ^ (right if back else out), mem
            r = result.get(key, ZERO)
            sign = 1-2*right*out
            result[key] = tuple(x+sign*y for x, y in zip(r, z, strict=True))
    return {key: z for key, z in result.items() if z != ZERO}


class Apparatus:
    def __init__(self, ctrl):
        self.ctrl = ctrl
        self.port = ctrl.ring.t-2
        self.table = {}
        self.fast = frozenset(ctrl.ring.fast)

    def act(self, state, x):
        key = (state, x)
        if key not in self.table:
            dst, sign = pulse(self.ctrl.ring, state, x)
            # The hands are translated exactly as in M60, in their frequency basis.
            delta = (dst.hands >> 2) & 3
            graph = State(dst.black, dst.chords, dst.queues, dst.cells)
            self.table[key] = graph, sign, delta
        return self.table[key]

    def step(self, q, marks, x, capacity, back=False):
        """A permission has been offered at x. No count, schedule or phase test."""
        if x < self.ctrl.ring.n:
            direction = -1 if back else 1
            moving = x in self.fast
            result = {}
            for (cut, k, d, mem), z in q.items():
                dst, sign, delta = self.act(cut, x)
                # Assertions diagnose a failure of the matched-path invariant;
                # no forbidden term is ever silently dropped.
                if sign and sign != direction or moving and not sign:
                    raise ArithmeticError(("unexpected local action", x, sign, cut))
                result[dst, k, d, mem] = phase(z, k*delta) if delta else z
            if len(result) != len(q):
                raise ArithmeticError("merged orthogonal inputs")
            # Every permitted fast site acted, independently of the occupation.
            if moving:
                marks = travel(self.ctrl.ring, marks, x, direction)
            return result, marks, False
        if not marks.cells & (1 << self.port):
            return q, marks, False
        if x == self.ctrl.mixer:
            out = mix(q, self.port, back)
        elif x == self.ctrl.reader:
            out = {(cut, k, d, record(mem, d, capacity, back)): z
                   for (cut, k, d, mem), z in q.items()}
        elif x == self.ctrl.clear:
            out = {(cut, k, d ^ ((cut.cells >> self.port) & 1), mem): z
                   for (cut, k, d, mem), z in q.items()}
        else:
            raise ValueError("unknown observer site")
        if not back and x == self.ctrl.clear and any(d for _, _, d, _ in out):
            raise ArithmeticError("latch not free")
        return out, marks, True
