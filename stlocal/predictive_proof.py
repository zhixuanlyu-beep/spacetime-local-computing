"""All-word certificates for rational, mixed-observation predictors (M40)."""
from fractions import Fraction
from hashlib import sha256

import numpy as np

from .evidence import canonical
from .predictive import on_grid


def determinant(rows):
    """Bareiss elimination with exact divisions, on the observed integer grid."""
    a = [list(map(int, row)) for row in rows]
    n = len(a)
    if not n or any(len(r) != n for r in a):
        raise ValueError("a nonempty square minor is required")
    sign, previous = 1, 1
    for i in range(n-1):
        pivot = next((j for j in range(i, n) if a[j][i]), None)
        if pivot is None:
            return 0
        if pivot != i:
            a[i], a[pivot] = a[pivot], a[i]
            sign = -sign
        for j in range(i+1, n):
            for k in range(i+1, n):
                value = a[i][i]*a[j][k] - a[j][i]*a[i][k]
                a[j][k], r = divmod(value, previous)
                if r:
                    raise ArithmeticError("inexact elimination")
        previous = a[i][i]
    return sign*a[-1][-1]


def advance(rows, word):
    state = 0
    for c in word:
        state = rows[state][int(c)+1]
    return state


def embedded(table, model):
    """The independently defined state image, obtained only from the reference."""
    grid = model["scale"]
    if not 0 < grid < 1 << 62:
        raise ValueError("grid outside verifier range")
    desired = np.array([on_grid(row[0], grid) for row in table], dtype=np.int64)
    targets = np.array([row[1:] for row in table], dtype=np.int64)
    sources = np.arange(len(table))
    columns = []
    for suffix, bin_id in model["probes"]:
        after = sources
        for bit in suffix:
            after = targets[after, int(bit)]
        columns.append(desired[after, bin_id])
    return np.column_stack(columns), desired, targets


def check_forms(data, forms, wanted):
    if len(forms) != wanted.shape[1] or any(len(row) != data.shape[1] for _, row in forms):
        raise ValueError("wrong linear map size")
    for j, (d, row) in enumerate(forms):
        if d <= 0:
            raise ValueError("nonpositive denominator")
        # Bound every signed product and partial sum before using machine
        # integers. Use arbitrary precision on larger certificates.
        peak = max(sum(map(abs, row))*int(data.max()), d*int(wanted[:, j].max()))
        dtype = np.int64 if max(peak, d, *map(abs, row)) < (1 << 63) else object
        result = data @ np.asarray(row, dtype=dtype)
        bad = np.flatnonzero(result != wanted[:, j].astype(dtype, copy=False)*d)
        if len(bad):
            i = int(bad[0])
            return {"state": i, "coordinate": j, "actual": [int(result[i]), d],
                    "expected": int(wanted[i, j])}
    return None


def certify_model(trial, table):
    if "limit" in trial:
        return {"result": "limit", "reason": trial["limit"]}, None
    model = trial["model"]
    try:
        states, readout, targets = embedded(table, model)
    except ValueError as exc:
        return {"result": "grid", "reason": str(exc)}, None
    if tuple(states[0]) != tuple(model["initial"]):
        return {"result": "wrong", "equation": "initial"}, None
    sources = [advance(table, p) for p in model["prefixes"]]
    det = determinant(states[sources])
    if not det:
        return {"result": "singular minor"}, None
    checks = [("readout", states, model["output"], readout)]
    for u in (0, 1):
        after = states[targets[:, u]]
        checks.extend(((f"move{u}", states, model["moves"][u], after),
                       (f"inverse{u}", after, model["inverse"][u], states)))
    for label, src, forms, dst in checks:
        fail = check_forms(src, forms, dst)
        if fail:
            return {"result": "wrong", "equation": label, "failure": fail}, None
    if trial["training_errors"]:
        raise ArithmeticError("false transcript success")
    rank = len(model["probes"])
    scaled = Fraction(det, model["scale"]**rank)
    proof = {"result": "exact", "rank": rank, "minor": [scaled.numerator, scaled.denominator],
             "minor_rows": sources, "scaled_minor": det, "equations": len(table)*(readout.shape[1]+4*rank),
             "coordinates": sha256(states.astype("<i8", copy=False).tobytes()).hexdigest(),
             "basis": sha256(canonical([model["prefixes"], model["probes"]])).hexdigest()}
    return proof, (states, readout, targets)
