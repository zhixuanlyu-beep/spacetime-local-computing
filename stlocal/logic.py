"""Small, self-inverse permutations. Integers in T use port 0 as the high bit."""
from dataclasses import dataclass
from itertools import product


def bits_of(n: int, width: int) -> tuple[int, ...]:
    return tuple((n >> i) & 1 for i in reversed(range(width)))


def bit_rows(width: int):
    return product((0, 1), repeat=width)


def check_bits(bits: tuple[int, ...], width: int) -> None:
    if type(bits) is not tuple or len(bits) != width or any(
        type(b) is not int or b not in (0, 1) for b in bits
    ):
        raise ValueError(f"expected {width} binary integers")


@dataclass(frozen=True, slots=True)
class Gate:
    kind: str
    ports: tuple[int, ...]
    exchange: tuple[int, ...] = ()

    def __post_init__(self):
        arity = {"X": 1, "CX": 2, "CCX": 3, "T": 3}
        p = self.ports
        if (type(self.kind) is not str or type(p) is not tuple
                or len(p) != arity.get(self.kind)
                or any(type(i) is not int or i < 0 for i in p) or len(set(p)) != len(p)):
            raise ValueError("bad gate or repeated port")
        e = self.exchange
        if type(e) is not tuple or (self.kind != "T" and e):
            raise ValueError("only T takes a transposition")
        if self.kind == "T" and (len(e) != 2 or any(type(i) is not int for i in e)
                                 or not 0 <= e[0] < e[1] < 8):
            raise ValueError("T requires two increasing three-bit states")

    def apply(self, data: list[int]) -> None:
        """Read/write just the designated ports. All four operations are involutions."""
        p = self.ports
        if self.kind == "X":
            data[p[0]] ^= 1
        elif self.kind == "CX":
            data[p[1]] ^= data[p[0]]
        elif self.kind == "CCX":
            data[p[2]] ^= data[p[0]] & data[p[1]]
        else:
            a, b, c = p
            k = 4 * data[a] + 2 * data[b] + data[c]
            i, j = self.exchange
            if k in (i, j):
                data[a], data[b], data[c] = bits_of(i ^ j ^ k, 3)

    def mapped(self, lines: tuple[int, ...]):
        return Gate(self.kind, tuple(lines[i] for i in self.ports), self.exchange)

    def as_list(self):
        if self.kind == "T":
            return ["T", *self.ports, *self.exchange]
        return [self.kind, *self.ports]

    @classmethod
    def parse(cls, spec):
        if type(spec) is not list or not spec:
            raise ValueError("expected a gate list")
        if spec[0] == "T":
            return cls("T", tuple(spec[1:4]), tuple(spec[4:]))
        return cls(spec[0], tuple(spec[1:]))
