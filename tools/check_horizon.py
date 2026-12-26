"""Optional, unquotiented verification of the M25 length distribution.

This file uses no project code. Enumerate even the dead syntax, and propagate
ancestry masks alongside the truth plane of each distinct source wire.
"""
from collections import Counter
from itertools import combinations
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def brute(width=3, maximum=4):
    if width not in (2, 3) or not 1 <= maximum <= 4:
        raise ValueError("scope is the registered small grammar")
    sources = (0xf0, 0xcc, 0xaa) if width == 3 else (0xc, 0xa)
    ones = (1 << (1 << width))-1
    lengths, generated, valid = {}, Counter(), Counter()

    def visit(wires, parents):
        k = len(wires)-width+1
        top = 1 << (k-1)
        for a, b in combinations(range(len(wires)), 2):
            x, y = wires[a], wires[b]
            used = parents[a] | parents[b] | top
            for v in (x & y, x | y, x ^ y, ones ^ (x & y)):
                generated[k] += 1
                if used == 2*top-1:
                    valid[k] += 1
                    lengths[v] = min(lengths.get(v, k), k)
                if k < maximum:
                    visit(wires+(v,), parents+(used,))

    visit(sources, (0,)*width)
    return lengths, generated, valid


def main():
    data = json.loads((ROOT / "results/M25.json").read_bytes())["result"]
    for n, depth in ((2, 3), (3, 4)):
        lengths, generated, live = brute(n, depth)
        saved = data["tables"][str(n)]
        if [lengths.get(i) for i in range(1 << (1 << n))] != [
                len(row["program"]) if row else None for row in saved]:
            raise ValueError("disagreement on a minimal length")
        print(n, "inputs. Generated", dict(generated), "live", dict(live),
              "shortest", dict(sorted(Counter(lengths.values()).items())))


if __name__ == "__main__":
    main()
