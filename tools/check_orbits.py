"""Independent position-basis recurrence for M61. No imported simulator."""
from collections import Counter, defaultdict
import gzip
from hashlib import sha256
from itertools import product
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def check(ok, text):
    if not ok:
        raise ValueError(text)


def forward(column, delta):
    """Each term stores equal displacements of its two fast and two center hands."""
    after = defaultdict(int)
    for (branch, tape, fast, center), coefficient in column.items():
        # This loop never transforms the observer to the frequency basis.
        fast = (fast+9) % 4
        center = (center+8-delta*branch) % 4
        for result in (0, 1):
            slots = list(tape)
            if slots:
                slots[0] ^= result
                for i in range(len(slots)-1):
                    slots[i], slots[i+1] = slots[i+1], slots[i]
            key = result, tuple(slots), fast, center
            after[key] += -coefficient if branch and result else coefficient
    return {k: a for k, a in after.items() if a}


def physical(columns, hand, phase):
    output = defaultdict(complex)
    for source, column in enumerate(columns):
        for (b, t, f, c), a in column.items():
            power = phase*source+(int(hand[1])*c if hand != "z" else 0)
            output[b, t, c if hand == "z" else 0] += a*(1j**power)
    return {k: a for k, a in output.items() if a}


def check_columns(delta, size, bound):
    origin = [(b, t, 0, 0) for t in product((0, 1), repeat=size) for b in range(2)]
    columns = [{key: 1} for key in origin]
    back = []
    states = {(h, j): [] for h in ("k0", "k1", "k2", "k3", "z") for j in range(4)}
    for step in range(1, bound+1):
        columns = [forward(q, delta) for q in columns]
        check(all(sum(a*a for a in col.values()) == 1 << step for col in columns), "norm")
        if step % 2:
            # Gaussian integer numerators cannot equal an odd power of sqrt(2).
            continue
        unit = 1 << (step//2)
        if all(q == {index: unit} for q, index in zip(columns, origin, strict=True)):
            back.append(step)
        if size <= 3:
            for (h, j), hits in states.items():
                v = physical(columns[:2], h, j)
                if v == {(0, origin[0][1], 0): unit, (1, origin[1][1], 0): unit*(1j**j)}:
                    hits.append(step)
    check(back == [bound], ("not the least full period", delta, size, back))
    # Every column is a polynomial of simultaneous position shifts. Translate
    # the terminal equalities to each of the four-hand input positions.
    for ref, col in zip(origin, columns, strict=True):
        ((b, t, f, c), amplitude), = col.items()
        for start in product(range(4), repeat=4):
            translated = tuple((x+y) % 4 for x, y in zip(start, (f, c, f, c)))
            check((b, t, translated, amplitude) == (*ref[:2], start, 1 << (bound//2)), "return")
    return len(columns)*256, states


def audit():
    report = json.loads((ROOT/"benchmarks/M61-orbits.json").read_bytes())
    raw = gzip.decompress((ROOT/"benchmarks/M61-orbits.json.gz").read_bytes())
    check(sha256(raw).hexdigest() == report["sha256"], "orbit summary")
    data = json.loads(raw)
    first, cases, count = Counter(), {}, 0
    for cap, a, b in report["periods"]:
        if cap > 4:
            continue
        for d, limit in enumerate((a, b)):
            n, cases[d, cap] = check_columns(d, cap, limit)
            count += n
    for d, size, hand, j, bound, equal in data["runs"]:
        series = cases[d, size][hand, j]
        check(equal == series and equal[-1] == bound, "registered superposition")
        first[equal[0]] += 1
    check(list(map(list, sorted(first.items()))) == report["first"], "first repeats")
    print(f"M61 ordinary position columns OK. {count} columns, {sum(first.values())} initial superpositions.")


if __name__ == "__main__":
    audit()
