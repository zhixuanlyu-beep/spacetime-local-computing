"""Physical M55 oracle. A single coherent entrance, no access to the design table."""
from fractions import Fraction
from functools import lru_cache

from .chamber import Ring
from .chamber_field import Setting
from .coherent_pulse import weight
from .issuer_checks import front, kind
from .local_issuer import Issuer
from .packet import phase
from .record_fronts import extremes
from .record_station import apply, coherent, probability


@lru_cache(maxsize=32)
def plan(n):
    board = Issuer(Ring(2, 4), 0)
    low, _ = extremes(board, board.ring.entrance(0), 7, n)
    return board, low


def socket(packet, marker, launch, kick, back=False):
    """Two distinct blank local flags. No measurement of the flags is allowed."""
    out = {}
    for state, field in packet.items():
        left, right = state.material[1:]
        mask = {"none": 0, "L": left << 6, "R": right << 7}
        toggle = mask[marker] ^ mask[launch]
        angle = (-1 if back else 1)*right*kick
        out[state] = {v ^ toggle: phase(x, y, angle) for v, (x, y) in field.items()}
    return out


def oracle(label, query):
    """Reprepare, run to the terminal observation, and test the unmeasured inverse."""
    cut, clock, q, phi, marker = label.split("/")
    launch, word = query.split(":")
    if ({launch, marker}-{"none", "L", "R"} or not word or set(word)-{"0", "1"}
            or phi not in ("0", "1", "2", "3")):
        raise ValueError("invalid input experiment")
    board, path = plan(len(word))
    ring = board.ring
    mode = Setting(int(q), cut="none" if cut == "base" else cut)
    start = coherent(ring, 0, clock, int(phi))
    packet, norm = start, weight(start)
    visit = 0
    for event in path.events:
        if event[0] == 7:
            if visit == 0 and {s.material for s in packet} != {(0, 1, 0), (0, 0, 1)}:
                raise ArithmeticError("wrong entrance for the two marker sockets")
            packet = socket(packet, marker if not visit else "none", launch if not visit else "none",
                            int(word[visit]))
            visit += 1
        packet, power = apply(ring, packet, kind(event), 0, mode, 7, True)
        norm <<= power
    front(board, 0, path.tokens[-1], packet, forced=0 if cut == "shape" else None)
    if weight(packet) != norm or visit != len(word) or any(sum(s.material) != 1 for s in packet):
        raise ArithmeticError("bad terminal preparation")
    answer = str(Fraction(*probability(packet)))
    for event in path.undo:
        packet = apply(ring, packet, kind(event), 0, mode, 7, True, True)[0]
        if event[0] == 7:
            visit -= 1
            packet = socket(packet, marker if not visit else "none", launch if not visit else "none",
                            int(word[visit]), True)
    if packet != start or visit:
        raise ArithmeticError("failed to recover hidden preparation")
    return answer
