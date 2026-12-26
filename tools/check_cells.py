"""A second IC reducer for the first M27 witnesses and a systematic syntax sample.

Only the initial port graph is shared. We remove the active cells, take
connected components of the old and replacement matchings, and attach each
pair of surviving endpoints. There is no activation queue or in-place splice.
"""
import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from stlocal.native import NativeIC
from tools.check_native import inputs, match, matchings


def decode(net, used, links):
    if len(used) != net.outputs:
        return "G"
    word = []
    for i in range(net.outputs):
        q = links[3*i+1]
        if q not in used:
            return "A"
        if used[q] == 0:
            word.append(0)
        elif used[q] == 1 and links[q+1] == q+2:
            word.append(1)
        else:
            return "U"
    return word


def alternative(net, bits, limit=512, space=512):
    used = {3*i: k for i, k in enumerate(net.kinds) if k != -1}
    links = {j: p for j, p in enumerate(net.wires) if p >= 0}
    next_cell = len(net.wires)

    def join(a, b):
        links[a] = b
        links[b] = a

    def fresh(kind):
        nonlocal next_cell
        root = next_cell
        next_cell += 3
        used[root] = kind
        return root

    for i, (node, spare) in enumerate(net.inputs):
        if bits[i]:
            a, b = links[node+1], links[node+2]
            join(node+1, b)
            join(node+2, a)
            if spare is not None:
                used[spare] = 1
                join(spare+1, spare+2)

    for step in range(limit+1):
        # Highest-numbered current principal first, recomputed from scratch.
        x = max((k for k in used if links[k] in used), default=None)
        if x is None:
            return decode(net, used, links)
        if step == limit:
            return "T"
        y = links[x]
        if used[x] > used[y]:
            x, y = y, x
        a, b = used.pop(x), used.pop(y)
        del links[x], links[y]
        local = {}
        if a == b == 0:
            continue
        if a == b:
            for offset in (1, 2):
                other = 3-offset if a == 1 else offset
                local[x+offset] = y+other
                local[y+other] = x+offset
        elif a == 0:
            for slot in (1, 2):
                local[y+slot] = fresh(0)
        else:
            splitters = [fresh(2), fresh(2)]
            menus = [fresh(1), fresh(1)]
            for i in range(2):
                local[x+1+i] = splitters[i]
                local[y+1+i] = menus[i]
                for j in range(2):
                    join(splitters[i]+j+1, menus[j]+i+1)
            if len(used) > space:
                return "S"
        seam = set(local)
        while seam:
            todo = [seam.pop()]
            ends = []
            while todo:
                old = todo.pop()
                for q in (links.pop(old), local[old]):
                    if q not in local:
                        ends.append(q)
                    elif q in seam:
                        seam.remove(q)
                        todo.append(q)
            if not ends:
                return "B"
            match(len(ends), 2)
            join(*ends)


def run(n, mode, engine, records, stride=257):
    direct = mode == "direct"
    ranks = set()
    results = {}
    sample = 0
    different_rejections = 0
    for rank, (tree, item) in enumerate(zip(matchings(n+2+int(direct)), records["rows"], strict=True)):
        truth, status, _, fifo, lifo, *_ = item
        key = (truth, status)
        if key in ranks and rank % stride:
            continue
        ranks.add(key)
        net = NativeIC(n, tree, engine[-1], mode)
        sample += 1
        signals = []
        for row in range(2 << n):
            bits = [(row >> i) & 1 for i in range(n, -1, -1)]
            out = alternative(net, bits)
            if isinstance(out, list):
                char = str(out[-1]) if out[:-1] == bits[:-1] else "X"
            else:
                char = out
            signals.append(char)
            if char not in (fifo[row], lifo[row]):
                if set((fifo[row], lifo[row], char)) & set("01"):
                    raise ValueError(f"signal mismatch at {rank+1}/{row}")
                different_rejections += 1
        sequence = "".join(signals)
        if truth is not None:
            match(sequence, fifo)
            results[truth] = sequence
        elif set(sequence) <= set("01") and all(a != b for a, b in zip(sequence[::2], sequence[1::2])):
            raise ValueError("third order unexpectedly passes a rejected candidate")
    match(sorted(results), sorted(map(int, records["first"])))
    return sample, sample*(2 << n), different_rejections


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stride", type=int, default=257, help="1 checks every IC candidate")
    args = parser.parse_args()
    if args.stride < 1:
        parser.error("positive stride required")
    _, archive = inputs()
    for key in sorted(archive):
        width, mode = key.split("/")
        for engine in ("IC-S", "IC-P"):
            print(key, engine, run(int(width), mode, engine, archive[key][engine], args.stride), flush=True)


if __name__ == "__main__":
    main()
