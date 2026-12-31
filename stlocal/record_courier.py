"""M69. Explicit oldest-pair transfer and qubit recovery from a stopped rail.

A two-place carrier walks from M (0) to the old record and back. The
center word travels over a separate two-edge link with paid motion. Local
working bits occupy distinct lines. No reset, projection or route log.
"""
from collections import Counter

from .count_device import increment
from .record_access import HARD, PHASES
from .tag_rail import encounter, initial


def design(n, replace):
    if n < 2:
        raise ValueError("two distinct records required")
    width = (8*n).bit_length()
    sites = []

    def allocate(site, count=1):
        start = len(sites)
        sites.extend([site]*count)
        return list(range(start, start+count))

    rail = [allocate(i, 2) for i in range(n+1)]
    b, source, receipt = allocate(0, 3)
    carrier = [allocate(i, 2) for i in range(n+1)]
    pointer = [allocate(site, width) for site in (-2, -1, 0)]
    carry = allocate(0, width-2)
    body = []

    def hop(x, y):
        body.append(("walk", x, y, *carrier[x], *carrier[y]))

    def swap(x, y):
        body.append(("swap", x, y))

    for site in range(1, n+1):
        hop(site-1, site)
        if site == n-1:
            swap(rail[site][0], carrier[site][1])
        if site == n:
            swap(rail[site][0], carrier[site][0])
    for site in reversed(range(n)):
        hop(site+1, site)
    swap(source, carrier[0][0])
    swap(receipt, carrier[0][1])
    # A local request token crosses two links to the clock. The two
    # swap banks on those links are then traversed towards the caller.
    body.extend([("signal", 0, -1), ("signal", -1, -2)])
    for i in (0, 1):
        for x, y in zip(pointer[i], pointer[i+1], strict=True):
            swap(x, y)
        body.append(("signal", i-2, i-1))
    body.append(("CZ", source, receipt))
    # Increment (2*y+source) without its final X. This preserves source
    # and implements y <- y+source. All carry bits are uncomputed.
    ports = [source]+pointer[2]+carry
    for instruction in increment(width+1)[:-1]:
        body.append(("xor", *(ports[i] for i in instruction)))
    for i in (1, 0):
        for x, y in zip(pointer[i+1], pointer[i], strict=True):
            swap(x, y)
        body.append(("signal", i-1, i-2))
    body.extend([("signal", -2, -1), ("signal", -1, 0)])
    if replace:
        swap(receipt, carrier[0][1])
        for i in range(n-1):
            hop(i, i+1)
        swap(rail[n-1][0], carrier[n-1][1])
        for i in reversed(range(n-1)):
            hop(i+1, i)
    return {"distance": n, "width": width, "rail": rail, "sites": sites, "B": b,
            "source": source, "receipt": receipt, "clock": pointer[0], "carry": carry,
            "return_neighbor": replace, "program": body}


def exchange(state, a, b):
    if (state >> a ^ state >> b) & 1:
        return state ^ (1 << a | 1 << b)
    return state


def path(state, token, program, sites, *, back=False, blocked=None):
    flip, steps = 0, 0
    for op, *p in (reversed(program) if back else program):
        if op in ("walk", "signal"):
            base, end = (p[1], p[0]) if back else p[:2]
            if abs(end-base) != 1 or token != base:
                raise ArithmeticError("missing mobile control")
            if min(base, end) == blocked:
                break
            if op == "walk":
                state = exchange(exchange(state, p[2], p[4]), p[3], p[5])
            token = end
        elif op == "swap":
            i, j = p
            if token not in (sites[i], sites[j]) or abs(sites[i]-sites[j]) > 1:
                raise ArithmeticError("nonlocal swap")
            state = exchange(state, i, j)
        else:
            if any(token != sites[i] for i in p):
                raise ArithmeticError("nonlocal recovery")
            if op == "CZ":
                flip ^= (state >> p[0]) & (state >> p[1]) & 1
            elif op == "xor":
                if not 1 <= len(p) <= 3:
                    raise ArithmeticError("invalid controlled increment")
                if all(state >> i & 1 for i in p[:-1]):
                    state ^= 1 << p[-1]
            else:
                raise ValueError("bad local operation")
        steps += 1
    return state, token, flip, steps


def deposit(q, design):
    result = {}
    for (b, y, mask), value in q.items():
        word = mask | b << design["B"]
        for i, slot in enumerate(design["clock"]):
            word |= ((y >> i) & 1) << slot
        result[word] = value
    return result


def exercise(states, layout):
    program = layout["program"]
    n, sites = layout["distance"], layout["sites"]
    restored = layout["return_neighbor"]
    q, source, remainder = layout["rail"], layout["source"], layout["receipt"]
    used = sum(1 << x for x in layout["clock"])
    used |= (1 << layout["B"]) | (1 << source) | ((1 << (2*n+2))-1)
    if not restored:
        used |= 1 << remainder
    results = Counter()
    shared = None
    for j, packet in enumerate(states):
        history = deposit(packet, layout)
        final = {}
        for x, (a, b) in history.items():
            y, pos, f, steps = path(x, 0, program, sites)
            if (steps != len(program) or pos or y & ~used or y >> q[n][0] & 1 or
                    not restored and y >> q[n-1][0] & 1):
                raise ArithmeticError("dirty courier position")
            final[y] = (-a, -b) if f else (a, b)
            if path(y, pos, program, sites, back=True) != (x, 0, f, len(program)):
                raise ArithmeticError("wrong inverse phase or positions")
            blocked, stop, g, length = path(x, 0, program, sites, blocked=n-1)
            if stop != n-1 or length != n or path(blocked, stop, program[:length], sites, back=True) != (
                    x, 0, g, length):
                raise ArithmeticError("failure of rollback at a broken link")
            results.update(amplitudes=1, blocked=1)
        if len(final) != len(history):
            raise ArithmeticError("noninjective courier")
        first = {w: value for w, value in final.items() if not w >> source & 1}
        if shared is None:
            shared = first
        if shared != first or len(first)*2 != len(final):
            raise ArithmeticError("remaining state remembers the phase")
        re, im = PHASES[j]
        for w, (a, b) in first.items():
            if final[w | 1 << source] != (a*re-b*im, a*im+b*re):
                raise ArithmeticError("failed factorization")
        results["qubits"] += 1
    counts = Counter(g[0] for g in program)
    counts.update(instructions=len(program), inverse=len(program), wires=len(sites),
                  pointer_swaps=4*layout["width"], stop=n, mobile_bit_transfers=2*counts["walk"],
                  token_positions=n+3, program_positions=len(program)+1)
    return {"price": dict(counts), "checks": dict(results)}


def trials():
    records, total = {}, Counter()
    for n in range(2, 8):
        packets = []
        for j in range(4):
            q = initial(j)
            for _ in range(n):
                q = encounter(q, HARD, n)
            packets.append(q)
        for restored in (False, True):
            layout = design(n, restored)
            test = exercise(packets, layout)
            records[f"{n}/{int(restored)}"] = {**layout, **test}
            total.update(test["checks"])
    return records, dict(total)
