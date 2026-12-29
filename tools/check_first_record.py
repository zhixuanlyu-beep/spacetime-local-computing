"""Compare the M52 first-visit formula with propagated labels on all short paths."""
from collections import Counter
from math import gcd
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from stlocal.evidence import check, parse
from stlocal.first_record import experiment, law, protocol
from stlocal.protocol import ROOT


def arrivals(t, word):
    """Try one detector at a time. The other actors are ordinary swaps."""
    children = [[] for _ in range(t)]
    waiting = [0]*t
    for i in range(t-1):
        a, b = (i+1, i) if word & (1 << i) else (i, i+1)
        children[a].append(b)
        waiting[b] += 1
    ready = [i for i, n in enumerate(waiting) if not n]
    edges = [0]+[None]*(t-3)+[1]
    mark = None
    while ready:
        x = ready.pop()
        if x == t-1:
            mark = edges[-1]
        elif x > 0:
            yield x, edges[x-1], edges[x], mark
            # In the next experiment the station at x was a plain swap.
            edges[x-1], edges[x] = edges[x], edges[x-1]
        for y in children[x]:
            waiting[y] -= 1
            if not waiting[y]:
                ready.append(y)


def project(left, right, mark, switch):
    """1+i and 1-i on the two inputs to the left output.

    The omitted field action after the controlled bit flip is a common
    isometry, so only the two-component switch is needed for this Gram block.
    """
    g = {"zero": (1, 0), "plus": (1, 1), "minus": (1, -1)}[switch]
    cols = [(0j, 0j), (0j, 0j)]
    for arm, amp in ((left, 1+1j), (right, 1-1j)):
        if arm is not None:
            src = g[::-1] if mark == arm else g
            cols[arm] = (amp*src[0], amp*src[1])
    (a, b), (c, d) = cols
    z = a.conjugate()*c + b.conjugate()*d
    row = [int((a.conjugate()*a + b.conjugate()*b).real),
           int((c.conjugate()*c + d.conjugate()*d).real),
           int(z.real), int(z.imag), 4*(g[0]**2+g[1]**2)]
    f = gcd(*row)
    return [x//f for x in row]


def compare(lo, hi):
    counts = Counter()
    for t in range(lo, hi+1):
        responses = Counter()
        for word in range(1 << (t-1)):
            counts["words"] += 1
            seen, sensitive = set(), set()
            for i, a, b, mark in arrivals(t, word):
                seen.add(i)
                counts["sites"] += 1
                for switch in ("zero", "plus", "minus"):
                    row = project(a, b, mark, switch)
                    if law(t, word, i, switch) != row:
                        raise ValueError((t, word, i, switch, row))
                    if row[2] or row[3]:
                        responses[i, switch] += 1
                        sensitive.add(i)
                        counts[switch] += 1
            if len(sensitive) > 1 or seen != set(range(1, t-1)):
                raise ValueError(("wrong multiplicity", t, word))
        for i in range(1, t-1):
            if [responses[i, key] for key in ("zero", "plus", "minus")] != [2, 4, 4]:
                raise ValueError(("wrong orientation count", t, i))
    return dict(counts)


def main():
    cfg = protocol()["extension"]
    check(experiment(), parse((ROOT/"benchmarks/M52-first.json").read_bytes()))
    print("M52 first record and online inverse OK", compare(cfg["min_t"], cfg["max_t"]))


if __name__ == "__main__":
    main()
