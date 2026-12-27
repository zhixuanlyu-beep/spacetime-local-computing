"""M43. Two local controllers on a mirror ring of oriented black edges.

The only memory added to the orientation rule at each chamber is a half bit.
The fast-to-center edge is either absent (-1), forward (0), or reversed (1).
The event guard never sees a visit count, schedule or global validity test.
"""
from dataclasses import dataclass

from .twin import Board


@dataclass(frozen=True, slots=True)
class Cut:
    black: int
    chords: tuple
    half: int
    material: tuple


class Ring:
    def __init__(self, s, t):
        self.board = board = Board(s, t, "mirror", 0)
        self.n = board.n
        self.regions = board.regions
        self.slow, self.fast = board.arcs
        self.switches = {x: (j, label) for j, r in enumerate(self.regions)
                         for x, label in ((r.fast, "F"), (r.middle, "W"), (r.center, "C"))}
        self.swaps = {x: k for k, x in enumerate(self.fast[1:-1])}
        self.rules = board.rules
        self.a = self.regions[0]
        self._audits = [Board(s, t, "mirror", mask) for mask in range(4)]

    def entrance(self, word, material=None):
        if material is None:
            material = tuple(range(self.board.t-1))
        if len(material) != self.board.t-1:
            raise ValueError("wrong number of edge labels")
        return Cut(self.board.seed(word), (-1, -1), 0, tuple(material))

    def code(self, state, side):
        r = self.regions[side]
        fw, wc, _ = r.internal
        digits = 2*((state.black >> fw) & 1)+((state.black >> wc) & 1)
        return digits if r.sigma == 1 else 3-digits

    def audit(self, state):
        """Optional independent host test. A failed test never filters actions."""
        if type(state.half) is not int or state.half not in range(4) or len(state.chords) != 2:
            raise ValueError("invalid chamber labels")
        if len(state.material) != self.board.t-1 or state.black & ~self.board.width:
            raise ValueError("invalid material or rim")
        mask, bits = 0, state.black
        for j, chord in enumerate(state.chords):
            if (self.code(state, j), chord) not in ((0, -1), (2, -1), (1, -1),
                                                   (2, 1), (1, 0), (3, 1)):
                raise ValueError("inconsistent local triangle")
            if chord >= 0:
                mask |= 1 << j
                bits |= chord << (self.n+j)
        if not self._audits[mask].valid(bits):
            raise ValueError("cycle in directed graph")
        return state

    def move(self, state, x, controls, back=False):
        """One local direction event or None. Controls are the fixed branch labels.

        Reads only the switch belonging to x. A control can change at C after
        closing the second visit. Its inverse must restore it before undoing C.
        """
        if type(x) is not int or x not in range(self.n):
            raise ValueError("site out of range")
        ones, zeros, flips = self.rules[x]
        if state.black & flips != (zeros if back else ones):
            return None
        chords, half, material = state.chords, state.half, state.material
        if x in self.switches:
            side, label = self.switches[x]
            code, chord = self.code(state, side), chords[side]
            slot = (half >> side & 1) ^ int(back and label == "C")
            ctrl = controls[side]
            if ctrl not in (0, 1):
                raise ValueError("expected a control bit")
            attached = ctrl ^ slot
            # Normalized digits are FW, WC in local fast-to-center direction.
            # On opening F, install an outward chord only when selected.
            if label == "F":
                if (code, chord) == ((2, 1 if attached else -1) if back else (0, -1)):
                    new = -1 if back or not attached else 1
                elif (code, chord) == ((3, 1) if back else (1, 0)):
                    new = 0 if back else 1
                else:
                    return None
            elif label == "W":
                if (code, chord) not in (((1, -1), (1, 0)) if back else ((2, -1), (2, 1))):
                    return None
                new = -1 if chord == -1 else 1-chord
            else:
                if back:
                    if (code, chord) != (0, -1):
                        return None
                    new = 1 if attached else -1
                else:
                    if (code, chord) != ((3, 1) if attached else (1, -1)):
                        return None
                    new = -1
                # C consumes the extra FW reversal exactly when removing a chord.
                if (back and attached) or (not back and chord == 1):
                    flips ^= 1 << self.regions[side].internal[0]
                half ^= 1 << side
            chords = (chords[0], new) if side else (new, chords[1])
        elif x in self.swaps:
            i = self.swaps[x]
            material = (*material[:i], material[i+1], material[i], *material[i+2:])
        return Cut(state.black ^ flips, chords, half, material)

    def sample(self, before, x):
        """Only the rightmost fast edge enters the first opening at A."""
        if x == self.a.fast and before.half & 1 == 0 and self.code(before, 0) == 0:
            return before.material[-1]
        return None

    def label(self, before, x):
        if x not in self.switches:
            return None
        side, role = self.switches[x]
        return side, (before.half >> side) & 1, role
