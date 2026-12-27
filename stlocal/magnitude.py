"""M48 supplement. Compile distinct signed magnitudes without new queries."""
from fractions import Fraction

from .rail_recode import variants
from .signed_circuit import units

METHODS = ("binary", "one_hot")


def expand(basis, method):
    """Translate a signed orbit to an array of independently permutable sign pairs.

    This is a finite-state layout. 'rows' labels its slots by the original
    coordinate and the weight in gcd units, not by rational linear forms.
    The represented input remains the initial value under signed permutations.
    """
    if method not in METHODS:
        raise ValueError("unknown magnitude encoding")
    weights, widths = units(basis)
    initial = [Fraction(*x) for x in basis["initial"]]
    if len(initial) != len(weights):
        raise ValueError("wrong dimension")
    values, choices = [], {}
    for j, v in enumerate(initial):
        x = v/weights[j]
        if x.denominator != 1 or abs(x) >= (1 << widths[j]):
            raise ValueError("value outside signed encoding")
        values.append(int(x))
    for block in basis["blocks"]:
        indices = block["indices"]
        levels = sorted({abs(values[j]) for j in indices if values[j]})
        if not levels:
            raise ValueError("empty orbit")
        if method == "binary":
            levels = [1 << k for k in range(block["bits"])]
        for j in indices:
            choices[j] = levels

    slots = [(j, n) for j in range(len(values)) for n in choices[j]]
    where = {v: j for j, v in enumerate(slots)}
    blocks, first = [], []
    for block in basis["blocks"]:
        group = block["indices"]
        for n in choices[group[0]]:
            weight = weights[group[0]]*n
            blocks.append({"indices": [where[j, n] for j in group], "bits": 1,
                           "unit": [weight.numerator, weight.denominator]})
    for j, n in slots:
        x = values[j]
        bit = bool(abs(x) & n) if method == "binary" else abs(x) == n
        v = (1 if x > 0 else -1)*weights[j]*n if bit else Fraction(0)
        first.append([v.numerator, v.denominator])
    for j, value in enumerate(initial):
        if sum(Fraction(*first[where[j, n]]) for n in choices[j]) != value:
            raise ArithmeticError("lost initial magnitude")
    moves = []
    for action in basis["moves"]:
        if sorted(s for s, _ in action) != list(range(len(values))):
            raise ValueError("invalid action")
        adjusted = []
        for j, n in slots:
            source, sign = action[j]
            if (sign not in (1, -1) or choices[j] != choices[source]
                    or weights[j] != weights[source]):
                raise ValueError("incompatible slots")
            adjusted.append((where[source, n], sign))
        moves.append(adjusted)
    pieces = [(label, where[j, n], sign)
              for label, j, sign in basis["pieces"] for n in choices[j]]
    return {"moves": moves, "blocks": blocks, "initial": first, "rows": slots,
            "pieces": pieces, "bins": basis["bins"]}


def build(basis, method, denominator, limits, roles):
    layout = expand(basis, method)
    return variants(layout, denominator, "reachable", limits, roles)["same"]
