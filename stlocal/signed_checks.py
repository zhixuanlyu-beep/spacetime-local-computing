"""Check signed-predictor identities and the rail embedding of all reachable states."""
from fractions import Fraction

import numpy as np

from .predictive_proof import determinant
from .signed_basis import Q, walsh
from .signed_circuit import units


def validate(model, basis):
    """Symbolic identities over the rationals, before any circuit simulation."""
    rows = [Q(row, d) for d, row in basis["rows"]]
    if len(rows) == basis["rank"] and not determinant([r.a for r in rows]):
        raise ValueError("singular row basis")
    if len(rows) < basis["rank"] or len(rows) != len(basis["initial"]):
        raise ValueError("insufficient rows")
    for matrix, perm in zip(model["moves"], basis["moves"], strict=True):
        action = Q.from_forms(matrix)
        if sorted(s for s, _ in perm) != list(range(len(rows))):
            raise ValueError("not a permutation")
        for row, (j, sign) in zip(rows, perm, strict=True):
            if sign not in (-1, 1) or row @ action != Q(rows[j].a*sign, rows[j].d):
                raise ValueError("intertwining failed")
    for row, value in zip(rows, basis["initial"], strict=True):
        raw = sum(x*y for x, y in zip(row.a, model["initial"], strict=True))
        if Fraction(raw, row.d*model["scale"]) != Fraction(*value):
            raise ValueError("initial value")
    parts = [[Fraction(0)]*basis["rank"] for _ in range(basis["bins"])]
    for k, i, sign in basis["pieces"]:
        row = rows[i]
        for j, x in enumerate(row.a):
            parts[k][j] += Fraction(sign*x, row.d)
    for signs, (d, expected) in zip(walsh(basis["bins"]), model["output"], strict=True):
        for j, value in enumerate(expected):
            actual = sum(f*a[j] for f, a in zip(signs, parts, strict=True))
            if actual/basis["bins"] != Fraction(value, d):
                raise ValueError("inverse Walsh reconstruction")


def embedding(model, basis, numeric):
    coordinates, values, targets = numeric
    weights, widths = units(basis)
    columns = []
    for j, (den, coeff) in enumerate(basis["rows"]):
        unit = weights[j]
        denom = den*model["scale"]*unit.numerator
        factor = unit.denominator
        bound = model["scale"]*sum(map(abs, coeff))*factor
        dtype = np.int64 if max(bound, denom, factor) < (1 << 62) else object
        signed = (coordinates @ np.array(coeff, dtype=dtype))*factor
        if np.any(signed % denom):
            raise ValueError("fractional slot")
        multiple = signed//denom
        if np.any(abs(multiple) >= (1 << widths[j])):
            raise ValueError("rail overflow")
        for sign in (1, -1):
            magnitude = np.maximum(sign*multiple, 0).astype(np.int64)
            columns.extend((magnitude >> i) & 1 for i in range(widths[j]))
    return np.column_stack(columns), values, targets
