"""Post-registration M22 replay. Exercise LIFO on every discovery row, including duplicates."""
from collections import Counter
from hashlib import sha256
from itertools import combinations, product
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from stlocal.components import load_library
from stlocal.evidence import canonical, check
from stlocal.m19 import archive
from stlocal.paired import BooleanIC, reversible


def expressions(width):
    """Independent traversal that tracks whether every non-root node reaches the output."""
    def grow(prefix, leaves):
        if len(prefix) == k:
            if len(leaves) == 1:
                yield prefix
            return
        node = width+len(prefix)
        for op in ("and", "or", "xor", "nand"):
            for a, b in combinations(range(node), 2):
                yield from grow(prefix+((op, a, b),), (leaves - {a, b}) | {node})

    for k in (1, 2, 3):
        yield from grow((), set())


def scalar(expr, x):
    values = list(x)
    for op, i, j in expr:
        a, b = values[i], values[j]
        value = {"and": a and b, "or": a or b, "xor": a != b, "nand": not (a and b)}[op]
        values.append(int(value))
    return values[-1]


def main():
    lib = load_library()
    totals = Counter()
    for key, block in archive("M22-paired.json.gz").items():
        n = int(key)
        for expr, entry in zip(expressions(n), block["candidates"], strict=True):
            check(expr, entry["program"])
            expected = [(x, scalar(expr, x[:-1]) ^ x[-1]) for x in product((0, 1), repeat=n+1)]
            readout = sha256(canonical([(*x[:-1], y) for x, y in expected])).hexdigest()
            check(entry["truth"], sum(y << j for j, (_, y) in enumerate(expected[::2])))
            devices = {rep: BooleanIC(n, expr, rep) for rep in ("S", "P")}
            program = reversible(n, expr, lib)
            net = program.net()
            for e in ("IC-S", "IC-P", "reversible"):
                check(entry["engines"][e]["readout"], readout)
            for i, (row, y) in enumerate(expected):
                for rep, circuit in devices.items():
                    run = circuit.run(row, policy="lifo")
                    check(run.outputs, (*row[:-1], y))
                    check(run.interactions, entry["engines"]["IC-"+rep]["costs"][i][1])
                start = net.load(program.frame(row[:n], row[n:]))
                run = net.run(start, "lifo")
                check(run.final.bits, (*row[:-1], *(0,)*program.scratch, y))
                check(len(run.order), entry["engines"]["reversible"]["costs"][i][0])
                if net.run(run.final, "fifo", backward=True).final != start:
                    raise ValueError("wrong recovery")
                totals["rows_per_engine"] += 1
            totals["distinct_programs"] += 1
    check(dict(totals), {"rows_per_engine": 52448, "distinct_programs": 3520})
    print("LIFO discovery replay and FIFO gate inverse:", dict(totals))


if __name__ == "__main__":
    main()
