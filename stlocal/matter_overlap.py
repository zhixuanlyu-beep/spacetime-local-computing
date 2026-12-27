"""M45 retrospective. Exact paired-history overlap via joint Pauli orbits.

The unitary Fourier blocks below carry a factor of two. An action (x,z,t)
sends |a> to i**(t+2 parity(z&a)) |a xor x>. Phases are never quotiented.
"""
from argparse import ArgumentParser
from hashlib import sha256
from itertools import product
from math import gcd, lcm
import json

from .chamber_field import accumulate, apply, operator, prepare, settings
from .chamber_law import instructions
from .evidence import canonical, check, parse, path_for
from .m19 import archive
from .matter_mixer import overlap
from .packet import phase
from .protocol import ROOT

PROTOCOL = "dd9eeeae3ce61edc884a4c624691890c48bdfb61b9be5642e35473db550407b0"
SAVED = ROOT/"benchmarks/M45-overlap.json"
ROOTS = tuple(phase(1, 0, j) for j in range(4))
ZERO = (0, 0, 0, 0)
ALLOWED = {(-1, 0, 1), (1, 0, 1), (0, 0, 1), (1, 0, 2), (-1, 0, 2)}


def protocol():
    raw = (ROOT/"experiments/m45_overlap.json").read_bytes()
    check(sha256(raw).hexdigest(), PROTOCOL)
    cfg = parse(raw)
    check(sha256(path_for("M45").read_bytes()).hexdigest(), cfg["primary_sha256"])
    return cfg


def mode_columns(columns, k):
    """Validate clock translation covariance before taking the Fourier block."""
    matrix = []
    for source in range(8):
        pos = (source & 3)+16*(source >> 2)
        col = {}
        for target, x, y in columns[pos]:
            index = (target & 3)+4*(target >> 4)
            accumulate(col, index, *phase(x, y, k*((target >> 2) & 3)))
        for j in range(1, 4):
            shifted = sorted(((target & ~12) | ((target+4*j) & 12), x, y)
                             for target, x, y in columns[pos])
            check(shifted, columns[pos+4*j])
        matrix.append(col)
    return matrix


def act(pauli, basis):
    x, z, t = pauli
    return basis ^ x, (t+2*(z & basis).bit_count()) % 4


def conjugate(matrix, pauli):
    """Compute T† P T and recover its masks from the actual eight columns."""
    images = []
    for col in matrix:
        temp = {}
        for j, (x, y) in col.items():
            out, angle = act(pauli, j)
            temp[out] = phase(x, y, angle)
        image = {}
        for i, row in enumerate(matrix):
            for j, (a, b) in temp.items():
                x, y = row.get(j, (0, 0))
                accumulate(image, i, x*a+y*b, x*b-y*a)
        if len(image) != 1:
            raise ArithmeticError("not monomial")
        dest, (x, y) = image.popitem()
        if x % 4 or y % 4:
            raise ArithmeticError("not an integral phase")
        images.append((dest, ROOTS.index((x//4, y//4))))
    mask, turn = images[0]
    z = sum(j for j in (1, 2, 4) if images[j][1] != turn)
    result = (mask, z, turn)
    check([act(result, j) for j in range(8)], images)
    if ((mask & z).bit_count()+turn) % 2:
        raise ArithmeticError("expected an involution")
    return result


def cycle(matrix, seed, bound):
    orbit = []
    current = seed
    while current not in orbit:
        if len(orbit) >= bound:
            raise OverflowError("Pauli orbit bound")
        orbit.append(current)
        current = conjugate(matrix, current)
    check(current, seed)
    return orbit


def schedule(fields, mode, limits):
    first, second = fields
    shift = 0 if mode.cut == "matter" else 2
    tracks = []
    for k in range(4):
        m = mode_columns(first, k)
        check(mode_columns(second, k), [m[j ^ shift] for j in range(8)])
        tracks.append(cycle(m, (shift, 0, 0), limits["per_mode"]))
    period = lcm(*map(len, tracks))
    if period > limits["joint_period"]:
        raise OverflowError("joint period bound")
    return [tuple(track[j % len(track)] for track in tracks) for j in range(period)]


def update(state, gates):
    out = []
    for digit, op in zip(state, gates, strict=True):
        v, angle = act(op, digit >> 2)
        out.append((v << 2) | ((digit+angle) & 3))
    return tuple(out)


def value(a, b, clock):
    """Overlap in the interaction frame, averaged only for position-zero."""
    re = im = 0
    for k in ([1] if clock == "k1" else range(4)):
        if a[k] >> 2 == b[k] >> 2:
            x, y = ROOTS[(b[k]-a[k]) & 3]
            re += x
            im += y
    denominator = 1 if clock == "k1" else 4
    divisor = gcd(re, im, denominator)
    return re//divisor, im//divisor, denominator//divisor


def word_for(letters, period):
    word = ""
    for j in letters:
        word += "0"*((j-len(word)) % period)+"1"
    return word


def witness(clock, word, fields):
    a = b = prepare(clock)
    for digit in word:
        a = apply(fields[0], a)
        b = apply(fields[int(digit)], b)
    return overlap(a, b)


def prove(gates, fields, limits):
    """Every joint generator recurs. Zeros implement padding in this frame."""
    queue = [ZERO]
    words = {ZERO: ()}
    witnesses = {"k1": {}, "z": {}}
    for state in queue:
        for clock, found in witnesses.items():
            target = value(ZERO, state, clock)
            if target not in found:
                word = word_for(words[state], len(gates))
                if len(word) > limits["witness_word"]:
                    raise OverflowError("replay budget")
                check(witness(clock, word, fields), target)
                found[target] = word
        for i, block in enumerate(gates):
            nxt = update(state, block)
            if nxt not in words:
                if len(words) >= limits["joint_orbit"]:
                    raise OverflowError("orbit budget")
                words[nxt] = words[state]+(i,)
                queue.append(nxt)
    return {"period": len(gates), "gates": gates, "states": len(words),
            "orbit_sha256": sha256(canonical(sorted(words))).hexdigest(),
            "spectra": {k: [[v, w] for v, w in sorted(table.items())] for k, table in witnesses.items()}}


def spikes(gates):
    """Optional superset of periodic one-position drives, modulo the generator period."""
    period = len(gates)
    found = {"k1": {}, "z": {}}
    for stride, offset in product(range(period), (None, *range(period))):
        a = b = ZERO
        for n in range(4*period//gcd(stride, period)):
            a = update(a, gates[n*stride % period])
            for step in range(2):
                if step:
                    if offset is None:
                        break
                    b = update(b, gates[(n*stride+offset) % period])
                for clock, values in found.items():
                    values.setdefault(value(a, b, clock), [stride, offset, n, step])
        if a != ZERO or b != ZERO:
            raise ArithmeticError("joint schedule did not repeat")
    return {k: [[v, w] for v, w in sorted(table.items())] for k, table in found.items()}


def membership(cases, tables):
    checked = 0
    for case in cases.values():
        geo = case["geometry"]
        for name, trial in case["trials"].items():
            clock, control = name.split("/", 1)
            gates = tables[control]["gates"]
            arms = [ZERO, ZERO]
            for j, (frame, sample) in enumerate(zip(geo["frames"], trial["samples"], strict=True)):
                for t in (0, 1):
                    if geo["initial"][t] == frame["sample"]:
                        arms[t] = update(arms[t], gates[j % len(gates)])
                check(value(*arms, clock), sample[:3])
                checked += 1
    return checked


def all_allowed(spectra):
    return all(tuple(v) in ALLOWED and (k == "z" or v[2] == 1)
               for k, entries in spectra.items() for v, _ in entries)


def compare(gates, first, other, clock):
    """Stream any two equal-length words using only two labels and the cycle phase."""
    if clock not in ("k1", "z") or not gates:
        raise ValueError("choose a fixed M43 preparation and gate cycle")
    a = b = ZERO
    for j, (x, y) in enumerate(zip(first, other, strict=True)):
        if x not in ("0", "1") or y not in ("0", "1"):
            raise ValueError("binary input required")
        block = gates[j % len(gates)]
        if x == "1":
            a = update(a, block)
        if y == "1":
            b = update(b, block)
    return value(a, b, clock)


def analysis():
    cfg = protocol()
    bound = cfg["limits"]
    data = archive("M45-mixers.json.gz")
    check(sha256(canonical(data)).hexdigest(),
          parse(path_for("M45").read_bytes())["raw_sha256"]["M45-mixers.json.gz"])
    tables = {}
    for mode in settings({"q": range(4), "markers": ("off", "keep", "erase"),
                          "cuts": ("none", "matter", "shape", "clock", "feedback", "straight")}):
        words = [instructions(h) for h in range(2)]
        fields = [operator(words, mode, u) for u in (0, 1)]
        actions = schedule(fields, mode, bound)
        record = prove(actions, fields, bound)
        if not all_allowed(record["spectra"]):
            record["spikes"] = spikes(actions)
        tables[mode.key] = record
    return {"protocol": PROTOCOL, "tables": tables, "sample_checks": membership(data["cases"], tables),
            "arbitrary": all(all_allowed(r["spectra"]) for r in tables.values()),
            "spikes": all(all_allowed(r.get("spikes", r["spectra"])) for r in tables.values())}


def main():
    parser = ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--write", action="store_true", help="write the separate diagnostic")
    action.add_argument("--compare", nargs=3, metavar=("CLOCK/Q/MARK/CUT", "A", "B"))
    args = parser.parse_args()
    if args.compare:
        protocol()
        key, a, b = args.compare
        try:
            clock, name = key.split("/", 1)
            record = parse(SAVED.read_bytes())
            check(record["protocol"], PROTOCOL)
            cycle = record["tables"][name]["gates"]
            x, y, d = compare(cycle, a, b, clock)
        except (KeyError, ValueError) as exc:
            parser.error(f"choose a valid device and two equal-length words: {exc}")
        print(json.dumps({"device": key, "length": len(a), "cycle": len(cycle),
                          "real": x, "imaginary": y, "denominator": d}))
        return
    result = analysis()
    if args.write:
        SAVED.write_text(json.dumps(result, sort_keys=True, indent=2)+"\n", encoding="utf-8")
    else:
        check(result, parse(SAVED.read_bytes()))
    print("M45 overlap", {k: v for k, v in result.items() if k != "tables"})
    print("all controls", len(result["tables"]))


if __name__ == "__main__":
    main()
