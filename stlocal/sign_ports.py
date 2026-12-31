"""M70. Physical calibration ports, support, inverse and separately priced access."""
from collections import Counter
from hashlib import sha256

from .count_device import increment
from .evidence import check
from .mask_criterion import obstruction
from .record_access import PHASES, recover, stimulus


def bucket(i):
    """The three low bits in order of the return address modulo three."""
    if i < 1:
        raise ValueError("source cannot be read by the adapter")
    return 4 >> ((i-1) % 3)


def fold(outputs, residual):
    result = (residual & 1) << 3
    while outputs:
        bit = outputs & -outputs
        result ^= bucket(bit.bit_length()-1)
        outputs ^= bit
    return result


def columns(n, received):
    if not 4 <= n or not 0 <= received < (1 << n) or received & 3 != 1:
        raise ValueError("expected received first and missing second record")
    visible = received | 1 << n
    result = {}
    for k in range(1, n):
        if not received >> k & 1:
            # b0 does not feed its hidden neighbor into the fold.
            x = fold((5 << (k-1)) & (visible ^ 1), 1)
            result[k] = 2*x+int(k == 1)
    return result


def support(n, received):
    """Map each reachable calibration pair to one hidden preimage for auditing."""
    outcomes = {0: 0}
    for i, v in columns(n, received).items():
        for key, e in tuple(outcomes.items()):
            outcomes.setdefault(key ^ v, e | 1 << i)
    failed = 1 in outcomes
    pair, _ = obstruction(n, received)
    if pair and not failed:
        raise ArithmeticError("compression solved an impossible observation")
    short = [0, outcomes[1]] if failed else None
    return {"pairs": sorted(outcomes), "first_conflict": short, "unrestricted_conflict": pair}


def transport(n, mask):
    """Explicit budget for independent trips, not an optimization of routing."""
    w = (8*n).bit_length()
    visible = mask | 1 << n
    k = mask.bit_count()
    adj = (visible & (visible >> 1)).bit_count()
    trips = [n-i for i in range(n) if mask & 1 << i]
    return {
        "preparation": {"rail_bits": 2*n+2, "rail_swaps": n*(2*n+1), "couplings": n,
                        "mixers": n, "center_range": [7*n, 8*n], "clock_width": w},
        "delivery": {"distances": trips, "carrier_hops": 2*sum(trips), "load_and_park": 2*k,
                     "carrier_cells": n+1, "parked_bits": k, "pointer_swaps": 4*w,
                     "signals": 8, "extra_word_bits": 2*w},
        "adapter": {"CZ": adj, "H": k, "carry": w-2, "increment_gates": k*(len(increment(w+1))-1),
                    "fold_CX": k+1, "fold_bits": 4},
        "calibration_measurements": 5, "classical_measurements": 4, "phase_controls": 1,
    }


def masks(cfg, n):
    a = cfg["apparatus"]
    numbers = range(1 << (n-2))
    if n in a["new"]:
        def key(t):
            return sha256(f"M70/mask/{n}/{t}".encode("ascii")).digest()
        numbers = sorted(numbers, key=key)[:a["per_new"]]
    return [1 | k << 2 for k in numbers]


def cases(cfg):
    for group in ("prior", "new"):
        for n in cfg["apparatus"][group]:
            for mask in masks(cfg, n):
                yield group, n, mask


def projection(state, n, mask):
    """Preserve the unseen quantum registers, compute the four wires, do not read t."""
    visible = (mask | 1 << n) ^ 1
    post = recover(state, n, mask, {})
    return {(bits, y, fold(bits & visible, y)): v for (bits, y), v in post.items()}


def calibrate(q):
    """Measure x and the source in the X basis on a + calibration shot."""
    mass = Counter()
    for (bits, y, x), (a, b) in q.items():
        if bits & 1:
            continue
        u, v = q.get((bits | 1, y, x), (0, 0))
        for t, s in enumerate((1, -1)):
            mass[2*x+t] += (a+s*u)**2+(b+s*v)**2
    return +mass


def correct(q, signs, phase):
    """Use only the controller output. Coherence covers every environmental branch."""
    real, imag = PHASES[phase]
    base = {}
    for (bits, y, x), (a, b) in q.items():
        if bits & 1:
            continue
        u, v = q[bits | 1, y, x]
        s = 1-2*signs[x]
        if (s*u, s*v) != (a*real-b*imag, b*real+a*imag):
            raise ArithmeticError("phase not recovered")
        base[bits, y, x] = a, b
    if len(q) != 2*len(base):
        raise ArithmeticError("unbalanced output")
    return base


def amplitude_audit(n, mask, data, acts):
    """Use all four quadratures, including signs from the accepted physical outputs."""
    witness = None
    counts = Counter()
    for j in range(4):
        q = projection(stimulus(n, j), n, mask)
        if not j:
            got = calibrate(q)
            check(sorted(got), data["pairs"])
            check(len(set(got.values())), 1)
            counts["calibrations"] += 1
        for engine, signs in acts.items():
            reference = correct(q, signs, j)
            if witness is None:
                witness = reference
            if witness != reference:
                raise ArithmeticError("environment retained a source phase")
            counts[engine] += 1
        counts["projections"] += 1
    return counts
