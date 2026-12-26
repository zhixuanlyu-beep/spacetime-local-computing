"""Recompute M33's separate post-hoc two-track controls."""
import argparse
from collections import Counter
from hashlib import sha256
from itertools import product
import json
from math import lcm
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from stlocal.evidence import check, parse
from stlocal.m19 import archive
from stlocal.m32 import words
from stlocal.mirror_grid import Grid, cycle_lengths
from stlocal.period_law import cycles, lengths, order, paths, predict


def sweeping(board, start, path, directions, high):
    """Compare the two subpath lists with actual adjacent transpositions."""
    walk = list(range(len(path)+1))
    for x in board.path_order(start, path, high):
        k = x-path[0]
        walk[k], walk[k+1] = walk[k+1], walk[k]
    ab, ba = paths(len(path), directions)
    ring = ab+ba
    return all(walk[dst] == ring[j-1] for j, dst in enumerate(ring))


def samples(cfg):
    for key, record in archive("M33-material.json.gz").items():
        s, t, w, d = map(int, key.split("/"))
        yield "prior", Grid(s, t, d), w, tuple(record["map"])
    for size in range(7, 11):
        for s in range(2, size-1):
            for w, d in product(range(1 << (size-2)), (1, 2, 4, 8)):
                yield "other", Grid(s, size-s, d), w, None
    for s, t in cfg["large"]:
        for w, d in product(words(s+t-2), cfg["large_D"]):
            yield "large", Grid(s, t, d), w, None


def experiment():
    protocol = (ROOT/"experiments/m33_periods.json").read_bytes()
    cfg = parse(protocol)["extension"]
    totals, geometry, first, highest, hist = {}, {}, {}, {}, {}
    for group, grid, w, historical in samples(cfg):
        s, t, d, board = grid.s, grid.t, grid.d, grid.board
        expected = predict(grid, w)
        sizes = cycles(s, t, w, d)
        declared = order(s, t, w)
        seed = board.seed(w)
        row = Counter(inputs=1, bad_sweeps=0)
        for high in ((False,) if historical else (False, True)):
            if historical:
                mapping = historical
            else:
                schedule = board.construction(seed, high)
                final = seed
                for site in schedule:
                    final = board.apply(final, site)
                check(final, seed)
                mapping = grid.permutation(schedule)
                v, u = divmod(w, 1 << (s-1))
                for arc, direction in zip(board.arcs, (u, v), strict=True):
                    if not sweeping(board, seed, arc, direction, high):
                        row["bad_sweeps"] += 1
            actual = cycle_lengths(mapping)
            measured = lcm(*actual)
            row["orders"] += 1
            row["channel_images"] += len(mapping)
            row["map_disagreements"] += int(mapping != expected)
            row["wrong_channels"] += sum(a != b for a, b in zip(mapping, expected, strict=True))
            row["cycle_disagreements"] += int(actual != sizes)
            row["order_disagreements"] += int(measured != declared)
            row["weak_order_disagreements"] += int(measured != order(s, t, w, True))
            hist.setdefault(group, Counter())[str(measured)] += 1
            for metric in ("bad_sweeps", "map_disagreements", "cycle_disagreements",
                           "order_disagreements", "weak_order_disagreements"):
                if row[metric]:
                    first.setdefault(group+"/"+metric, [s, t, w, d, high, measured, declared])
            if group not in highest or highest[group][0] < measured:
                highest[group] = [measured, s, t, w, d, *lengths(s, t, w)]
        totals.setdefault(group, Counter()).update(row)
        geometry.setdefault(f"{group}/{s}/{t}", Counter()).update(row)
    return {"protocol": sha256(protocol).hexdigest(), "totals": totals,
            "geometry": geometry, "first": first, "maxima": highest, "histograms": hist}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="replace only the supplement")
    args = parser.parse_args()
    result = experiment()
    output = ROOT/"benchmarks/M33-periods.json"
    if args.write:
        output.write_text(json.dumps(result, sort_keys=True, indent=2)+"\n", encoding="utf-8")
    check(result, parse(output.read_bytes()))
    print(json.dumps(result["totals"], indent=2), result["maxima"])


if __name__ == "__main__":
    main()
