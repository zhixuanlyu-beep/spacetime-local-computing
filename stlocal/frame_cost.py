"""Symbolic work of typed M49 selectors, from local frame identities only."""
from itertools import product

from .evidence import check
from .logic import bit_rows


def core(tariff, term, x):
    """Charge one copy per use of each preserved x, including repeated leaves."""
    if type(term) is int:
        if term < len(x):
            return x[term], tariff["copy"][x[term]]
        return term-len(x), 0
    (a, p), (b, q), (c, r) = [core(tariff, part, x) for part in term]
    return (b if a else c), p+q+r+tariff["select"][4*a+2*b+c]


def local_charges(tariff, x, f):
    """One copy of an address, all dirty target assignments, excluding the core."""
    C, D, M = [tariff[key] for key in ("copy", "decode", "select")]
    decode_x = sum(D[b] for b in x)

    def xor(a, b):
        return C[b]+M[4*b+1]+M[4*a+2*(1-b)+b]

    probe = sum(decode_x+xor(y, f)+D[y ^ f] for y in (0, 1))
    forward = reverse = final = 0
    image = set()
    for y, z, w in product((0, 1), repeat=3):
        u = y ^ f
        a = u & x[1]
        v = z ^ a
        b = u if v else x[3]
        h = w ^ b
        image.add((u, v, h))
        controls = (decode_x+C[x[1]]+C[x[3]]+2*C[u]+C[v]
                    +M[4*u+2*x[1]]+M[4*v+2*u+x[3]])
        forward += controls+xor(y, f)+xor(z, a)+xor(w, b)
        reverse += controls+xor(u, f)+xor(v, a)+xor(h, b)
        final += D[u]+D[v]+D[h]
    # Input and output states each exhaust the eight triples for every x.
    check(len(image), 8)
    check(reverse, forward)
    return probe, forward, final


def oracle(tariff):
    addresses = tuple(bit_rows(4))
    base = [[local_charges(tariff, x, f) for f in (0, 1)] for x in addresses]

    def evaluate(term):
        price = work = truth = decoders = 0
        for i, x in enumerate(addresses):
            bit, actions = core(tariff, term, x)
            truth |= bit << i
            p, w, end = base[i][bit]
            price += p+2*actions
            work += w+8*actions
            decoders += end
        # Validation has one endpoint per address, streams only one per
        # four addresses. Both cover all addresses and all dirty states.
        return truth, price, work+decoders, work+decoders//4

    return evaluate


def check_prices(rows, batch, tested):
    for key, data in batch["rows"].items():
        t, price = rows[int(key)-1][:2]
        observed = data["observation"]
        check([observed[0], observed[5][0], observed[6][0]], [t, price, price])
    for key, case in tested.items():
        t, _, single, stream = rows[int(key)-1]
        check(t, case["truth"])
        for label, wanted in (("validation", single), ("service", stream)):
            check(case[label]["passed"], True)
            for order in ("fifo", "lifo"):
                actual = case[label]["orders"][order]["charges"]
                check([actual["forward"], actual["reverse"]], [wanted, wanted])


def census(rows, order, recorded):
    first, work, checks, streams, last = set(), 0, 0, 0, 0
    for rank, ident in enumerate(order, 1):
        table, price, v, s = rows[ident-1]
        work += 2*price
        if table not in first:
            first.add(table)
            checks += 4*v
            streams += 4*s
            last = rank
        if str(rank) in recorded:
            point = recorded[str(rank)]
            check(point["counts"], [len(first)]*3)
            check(point["total"], work+checks+streams)
    return {"distinct": len(first), "last": last, "probe": work,
            "validation": checks, "service": streams, "total": work+checks+streams}
