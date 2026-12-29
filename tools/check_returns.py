"""M53 supplement. Direct labeled transport on oriented paths, no field formula."""
from collections import Counter
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from stlocal.record_return import Returns


def itinerary(t, bits):
    parents = [set() for _ in range(t)]
    for j in range(t-1):
        if bits >> j & 1:
            parents[j].add(j+1)
        else:
            parents[j+1].add(j)
    todo = set(range(t))
    order = []
    while todo:
        x = max(v for v in todo if not parents[v] & todo)
        order.append(x)
        todo.remove(x)
    return order


def transport(route, n):
    """The permutation, and the preimage of the sampled position if F acts."""
    slots = list(range(n))
    sampled = None
    for x in route:
        if x == n:
            sampled = slots[-1]
        elif x:
            slots[x-1], slots[x] = slots[x], slots[x-1]
    out = [None]*n
    for j, x in enumerate(slots):
        out[x] = j
    return out, sampled


def direct(path, i):
    n, k = len(path)-1, path.index(i)
    before, after = path[:k], path[k+1:]
    start, opening = transport(before, n)
    cycle, focus = transport(after+before, n)

    def wait(x):
        for j in range(1, n+1):
            if x in (i-1, i):
                return j
            x = cycle[x]
        raise ArithmeticError("lost label")

    p, q = start[0], start[n-1]
    times = (wait(p), wait(q))
    delays = (wait(cycle[i-1]), wait(cycle[i]))
    marks = [1] if opening == n-1 else []
    seen = set()
    j = 1
    while (p, q) not in seen:
        seen.add((p, q))
        if p in (i-1, i) and q in (i-1, i):
            if (p, q) != (i-1, i):
                raise ArithmeticError("unexpected entrance sides")
            return times, delays, j, tuple(marks)
        # The only outcome compatible with the other (empty) input is zero.
        if p in (i-1, i):
            p = i
        if q in (i-1, i):
            q = i
        if q == focus:
            marks.append(j+int(n in before))
        p, q = cycle[p], cycle[q]
        j += 1
    return times, delays, None, None


def extension(lo, hi):
    counts = Counter()
    for t in range(lo, hi+1):
        for bits in range(1 << (t-1)):
            path = itinerary(t, bits)
            counts["words"] += 1
            for i in range(1, t-1):
                d = Returns.chain(t, bits, i)
                alive = d.meeting() is not None
                expected = ((d.a, d.b), (d.left, d.right), d.a if alive else None,
                            d.samples() if alive else None)
                got = direct(path, i)
                if got != expected:
                    raise ValueError((t, bits, i, got, expected))
                counts["sites"] += 1
                counts["common"] += alive
                counts["delayed"] += alive and d.meeting() > 0
                counts["longest"] = max(counts["longest"], d.meeting() or 0)
    return dict(counts)


def main():
    from stlocal.evidence import check, parse
    from stlocal.protocol import ROOT
    from stlocal.return_study import protocol, study
    check(study(), parse((ROOT/'benchmarks/M53-return.json').read_bytes()))
    limits = protocol()["extension"]
    print("M53 label transport OK", extension(limits["min_t"], limits["max_t"]))


if __name__ == "__main__":
    main()
