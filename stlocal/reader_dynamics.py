"""M67 resident timing trials in the exact reduced coordinates of M61."""
from collections import Counter, defaultdict
from fractions import Fraction
from itertools import product

from .access_vectors import rotate
from .evidence import check
from .reader_bank import select
from .reader_packets import gate, norm, primitive, service


def ratio(num, denom):
    z = Fraction(num, denom)
    return [z.numerator, z.denominator]


def source(r, j, c, z):
    base = (c+2*z) << (r+2)
    return {base: (1, 0), base | (2 << r): rotate((1, 0), j)}


def mix(v, r, u):
    b = r+1
    for _ in range(u):
        v = gate(v, ("Sd", b))
    v = gate(v, ("H", b))
    return gate(v, ("CX", b, r))


def density(groups):
    """Partial trace over distinct background sectors, with a common denominator."""
    acc = defaultdict(lambda: [0, 0])
    for terms in groups.values():
        for i, (a, b) in terms:
            for j, (x, y) in terms:
                value = acc[i, j]
                value[0] += a*x+b*y
                value[1] += b*x-a*y
    return {k: v for k, v in acc.items() if any(v)}


def local(v, r):
    mask = (2 << r)-1
    grp = defaultdict(list)
    for k, amp in v.items():
        grp[k >> (r+1)].append((k & mask, amp))
    return density(grp), norm(v)


def distance(a, b):
    one, m = a
    two, n = b
    total = 0
    for key in one.keys() | two.keys():
        x, y = one.get(key, (0, 0))
        p, q = two.get(key, (0, 0))
        total += (x*n-p*m)**2+(y*n-q*m)**2
    return ratio(total, (m*n)**2)


def fidelity(v, ref, r):
    mask = (4 << r)-1
    sums = defaultdict(lambda: [0, 0])
    for k, (x, y) in v.items():
        a, b = ref.get(k & mask, (0, 0))
        z = sums[k >> (r+2)]
        z[0] += x*a+y*b
        z[1] += a*y-b*x
    return ratio(sum(x*x+y*y for x, y in sums.values()), norm(v)*norm(ref))


def readouts(v, r, width=None):
    total = norm(v)
    w = Counter()
    for i, (x, y) in v.items():
        if width:
            i &= (1 << width)-1
        for port, shift in (("d", r), ("c", r+2), ("z", r+3), ("dirty", r+4)):
            if (i >> shift if port == "dirty" else (i >> shift) & 1):
                w[port] += x*x+y*y
    return {name: ratio(w[name], total) for name in ("d", "c", "z", "dirty")}


def observe(r, v, ref, expected, displaced):
    result = readouts(v, r)
    result.update(fidelity=fidelity(v, ref, r), distance=distance(local(v, r), local(ref, r)))
    result["correct"] = (result["dirty"] == [0, 1] and
                         result["fidelity"] == ([1, 2] if displaced else [1, 1]) and
                         result["z"] == ([1, 2] if displaced else [expected, 1]))
    return result


def coherent(arms, r, a, offset, c, z, odd):
    """Both reference arms carry the same unreduced denominator at a visit."""
    result = {}
    for label, column in enumerate(arms):
        tag = (c | ((z ^ (odd & label)) << 1)) << (r+2)
        if not offset and a != label:
            continue
        sign = (1-2*(a ^ label))*offset
        for i, (x, y) in column.items():
            p, q = result.get(i | tag, (0, 0))
            result[i | tag] = p+x-sign*y, q+y+sign*x
    return primitive({i: z for i, z in result.items() if z != (0, 0)})


def run(bank, u, a, offset, length, c=1, z=0, *, verify=True, frames=False):
    r = bank.r
    j = (u+2*a+offset) % 4
    ref = source(r, j, 0, 0)
    current = source(r, j, c, z)
    arms = [source(r, u+2*i, 0, 0) for i in (0, 1)]
    tape, total, history = bank.table, Counter(), []
    for m in range(1, length+1):
        reference = mix(ref, r, u)
        arms = [mix(w, r, u) for w in arms]
        for g in bank.record:
            reference = gate(reference, g)
            arms = [gate(w, g) for w in arms]
        active = mix(current, r, u)
        out, nxt, fee = service(active, bank, tape)
        recovered, prior, undo = service(out, bank, nxt, True)
        if recovered != primitive(active) or prior != tape or fee != undo:
            raise ArithmeticError("reader or tape not reversible")
        total.update(fee)
        odd = total["calls"] & c
        obs = observe(r, out, reference, z ^ (a & odd), offset & odd)
        check(obs["c"], [c, 1])
        obs["exact"] = out == coherent(arms, r, a, offset, c, z, odd)
        if not offset and fee["calls"]:
            want = active
            for g in bank.record:
                want = gate(want, g)
            if a & c:
                want = gate(want, ("X", r+3))
            obs["action"] = out == primitive(want)
            total["exact_actions"] += int(obs["action"])
        total["exact_states"] += int(obs["exact"])
        if verify and not (obs["correct"] and obs["exact"]):
            raise ArithmeticError(("invalid matched read", m, u, a, offset))
        total["wrong_visits"] += int(not obs["correct"])
        total["unfaithful"] += int(obs["fidelity"] != [1, 1])
        total["dirty_visits"] += int(obs["dirty"][0] > 0)
        total["local_changes"] += int(obs["distance"][0] > 0)
        if fee["calls"]:
            total["accepted"] += int(obs["correct"])
        item = dict(obs, m=m, calls=total["calls"], fee=fee)
        if frames:
            item.update(local=local(out, r), tape=nxt)
        history.append(item)
        tape = nxt
        ref, current = [primitive(gate(q, ("CX", r+1, r))) for q in (reference, out)]
        arms = [gate(w, ("CX", r+1, r)) for w in arms]
        if any((i >> r) & 1 for i in current):
            raise ArithmeticError("readout failed to release D")
        if m % 24 == 0:
            check(tape, bank.table)
    return history, dict(total)


def trials(cfg, banks):
    records, counts = {}, defaultdict(Counter)
    for mode, u, a, offset in product(cfg["modes"], cfg["sectors"], cfg["labels"], cfg["quadratures"]):
        bank = select(banks, mode, u)
        history, total = run(bank, u, a, offset, cfg["visits"], cfg["c"], cfg["z"],
                             verify=mode not in ("early", "wrong"))
        records[f"{mode}/{u}/{a}/{offset}"] = history
        key = f"{mode}/{offset}"
        counts[key].update(total)
        counts[key].update(visits=len(history), trials=1)
    return records, dict(counts)
