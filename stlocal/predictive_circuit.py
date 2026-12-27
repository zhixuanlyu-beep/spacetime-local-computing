"""M40. Reversible arithmetic for rational predictive coordinates.

Every form is evaluated modulo a power of two on a temporary register. The
validity domain consists of bounded, exactly divisible results on reachable
packets. The gate word is a bijection on every packet, but a scratch-clean
return on an arbitrary inconsistent packet is not part of the contract.
"""
from dataclasses import dataclass
from fractions import Fraction

from .boolean import update
from .components import Program
from .mode_circuit import add_bit, chunks
from .observer_circuit import low_bits
from .predictive import apply, form


def signed_digits(value, width):
    """Signed powers of two, ignoring multiples of 2**width."""
    x = value % (1 << width)
    for i in range(width):
        if not x:
            break
        if x & 1:
            sign = 2-(x % 4)
            if i+1 == width:
                sign = 1
            yield i, sign
            x -= sign
        x //= 2


def powers(den):
    if type(den) is not int or den < 1:
        raise ValueError("positive divisor required")
    return (den & -den).bit_length()-1


def scaled(forms, ratio):
    return tuple(form([ratio*Fraction(c, d) for c in row]) for d, row in forms)


def deposit_form(spec, src, dest, work, control=None):
    """XOR a form into dest under an optional positive control.

    For a denominator 2**t * odd, multiply by odd**(-1) mod 2**(m+t),
    then copy bits t..t+m-1. Exact divisibility is checked by the caller's
    all-word certificate. Reversing the entire sum erases every carry.
    """
    d, coefficients = spec
    t = powers(d)
    m = len(dest)
    width = m+t
    if len(coefficients) != len(src) or len(work) < 2*width-1 or not m:
        raise ValueError("bad form shape or workspace")
    pieces = tuple(i for group in src for i in group)+dest+work
    if control is not None:
        pieces += (control,)
    if len(set(pieces)) != len(pieces):
        raise ValueError("overlapping form registers")
    inv = pow(d >> t, -1, 1 << width)
    terms = [(line, offset, sign)
             for coefficient, line in zip(coefficients, src, strict=True)
             for offset, sign in signed_digits(coefficient*inv, width)]
    condition = () if control is None else (control,)
    if not terms:
        return ()
    if len(terms) == 1 and terms[0][2] == 1:
        line, offset, _ = terms[0]
        return tuple(update((*condition, line[k]), y) for i, y in enumerate(dest)
                     if 0 <= (k := i+t-offset) < len(line))
    total, carry = work[:width], work[width:]
    compute = []
    for line, offset, sign in terms:
        for j, x in enumerate(line[:width-offset]):
            piece = add_bit(x, total[j+offset:], carry)
            compute.extend(piece if sign > 0 else reversed(piece))
    copy = [update((*condition, x), y) for x, y in zip(total[t:], dest, strict=True)]
    return (*compute, *copy, *reversed(compute))


def guarded(forms, src, dest, work, negative):
    pair = []
    for a, b, output in zip(*forms, dest, strict=True):
        if a == b:
            pair.extend(deposit_form(a, src, output, work))
        else:
            pair.extend(deposit_form(a, src, output, work, negative))
            pair.extend(deposit_form(b, src, output, work, 0))
    return tuple(pair)


@dataclass(frozen=True)
class Predictor:
    model: dict
    program: Program
    denominator: int
    bits: int
    bank: tuple
    state: tuple
    public: tuple
    bill: dict

    @property
    def initial(self):
        return self.model["initial"]

    @property
    def scale(self):
        return self.model["scale"]

    def frame(self, drive, coordinates, accumulator):
        state = tuple(bit for value in coordinates for bit in low_bits(value, self.bits))
        return self.program.frame((drive,), state+low_bits(accumulator, len(self.public)))

    def read(self, coordinates):
        values = apply(self.model["output"], coordinates)
        return tuple(Fraction(v, self.model["scale"])*self.denominator for v in values)


def compile_predictor(model, denominator, roles):
    if type(denominator) is not int or denominator <= 0:
        raise ValueError("positive public denominator required")
    rank = len(model["initial"])
    if not rank or not model["output"] or len(model["moves"]) != 2 or len(model["inverse"]) != 2:
        raise ValueError("incomplete prediction")
    scale = model["scale"]
    bits, outbits = scale.bit_length(), denominator.bit_length()
    outputs = scaled(model["output"], Fraction(denominator, scale))
    maps = [*model["moves"], *model["inverse"]]
    peak = max([bits+powers(d) for matrix in maps for d, _ in matrix]
               + [outbits+powers(d) for d, _ in outputs])
    # Layout: drive, negative drive, sum/carries, second state, state, public.
    negative, size = 1, rank*bits
    work = tuple(range(2, 1+2*peak))
    scratch = 1+len(work)+size
    bank = chunks(tuple(range(1+scratch-size, 1+scratch)), bits)
    state = chunks(tuple(range(1+scratch, 1+scratch+size)), bits)
    public = tuple(range(1+scratch+size, 1+scratch+size+outbits*len(outputs)))
    observation = tuple(g for f, out in zip(outputs, chunks(public, outbits), strict=True)
                        for g in deposit_form(f, state, out, work))
    complement = (update((), negative), update((0,), negative))
    step = guarded(model["moves"], state, bank, work, negative)
    swap = tuple(g for x, y in zip(bank, state, strict=True)
                 for a, b in zip(x, y, strict=True)
                 for g in (update((a,), b), update((b,), a), update((a,), b)))
    clear = guarded(model["inverse"], state, bank, work, negative)
    gates = (*observation, *complement, *step, *swap, *clear, *reversed(complement), *observation)
    cost = {"update": len(step), "erase": len(clear), "copy_readout": 2*len(observation),
            "select": 2*len(complement), "swap": len(swap)}
    program = Program(1, scratch, size+len(public), gates, tuple(roles[g.kind] for g in gates))
    return Predictor(model, program, denominator, bits, bank, state, public, cost)
