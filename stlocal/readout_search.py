"""M64. Synthesize from labeled parity queries. State audits are outside the selector."""
from functools import lru_cache
import gzip
from hashlib import sha256
from itertools import product

from .evidence import canonical, check, parse
from .protocol import ROOT
from .readout_source import partial, sample

TRAIN = "79d5db64a114214eb60cac35b16a304bc42ac13ebf977aead0c423bcf51bbbac"
PRICES = {"I": 0, "Z": 1, "X": 3, "Y": 5}
SHOTS = (4, 8, 16)


def material(cfg, replay=False):
    raw = gzip.decompress((ROOT/"experiments/m64_train.json.gz").read_bytes())
    check(sha256(raw).hexdigest(), TRAIN)
    if replay and raw != canonical(sample(cfg, "train")):
        raise ArithmeticError("training observations changed")
    return parse(raw)


@lru_cache(None)
def candidates(r, access):
    if access not in ("memory_z", "memory", "local_z", "local", "full") or r not in (1, 2, 3):
        raise ValueError("unknown observation scope")
    prefix = "" if access == "full" else "II" if access.startswith("memory") else "I"
    letters = "IZ" if access.endswith("_z") else "IZXY"
    options = []
    for suffix in product(letters, repeat=r+2-len(prefix)):
        work = sum(PRICES[c] for c in suffix)
        if work:
            options.append((work, prefix+"".join(suffix)))
    # product order gives the registered tie-break, independent of ASCII order.
    return tuple(sorted(options, key=lambda item: item[0]))


@lru_cache(None)
def operator(word):
    if not word or any(c not in PRICES for c in word):
        raise ValueError("invalid Pauli word")
    swap = int("".join(str(int(c in "XY")) for c in word), 2)
    sign = int("".join(str(int(c in "YZ")) for c in word), 2)
    return swap, sign, word.count("Y") % 4


def parity(vector, word):
    """Return twice the probability of a one after the parity read."""
    swap, sign, y = operator(word)
    amps = {i: (a, b) for i, a, b in vector}
    scale = re = im = 0
    for i, (a, b) in amps.items():
        scale += a*a+b*b
        c, d = amps.get(i ^ swap, (0, 0))
        factor = 1-2*((i & sign).bit_count() % 2)
        re += factor*(a*c+b*d)
        im += factor*(b*c-a*d)
    value, imag = ((re, im), (-im, re), (-re, -im), (im, -re))[y]
    if not scale or imag or value not in (-scale, 0, scale):
        raise ArithmeticError("outside calibrated parity probabilities")
    return 1-value//scale


def frequency(pair, r, u, m, word, shots):
    """The sampling instrument only reveals two counts to the search."""
    result = []
    for a, vector in enumerate(pair):
        p = parity(vector, word)
        if not shots:
            result.append(p)
        elif p == 1:
            key = f"M64/1/{r}/{u}/{m}/{word}/{a}".encode("ascii")
            bits = int.from_bytes(sha256(key).digest(), "big")
            result.append((bits & ((1 << shots)-1)).bit_count())
        else:
            result.append(shots*(p//2))
    return result


def learn(options, query, shots, work):
    """No access here to a state, hidden labels of new instances or future records."""
    block = shots or 1
    total = 0
    responses = []
    answer = None
    for price, word in options:
        counts = query(word)
        responses.append(counts)
        total += price
        unit = shots or 2
        if counts == [0, unit] or counts == [unit, 0]:
            answer = [word, int(counts[0] != 0)]
            break
    queries = len(responses)*2*block
    return {"answer": answer, "queries": responses, "preparations": queries,
            "permits": queries*work, "probe_gates": 2*block*total, "reads": queries}


def reduced(vector, r, access):
    """Exact numerator of the available density matrix, dephased if access is classical."""
    mask = (1 << (r+(2 if access == "full" else int(access.startswith("local")))))-1
    groups = {}
    for i, a, b in vector:
        hidden = i if access.endswith("_z") else i & ~mask
        groups.setdefault(hidden, []).append([i & mask, a, b])
    return partial(groups)


def certificate(pair, r, access, m):
    matrix = [reduced(v, r, access) for v in pair]
    a, b = [{(i, j): (x, y) for i, j, x, y in data} for data in matrix]
    overlap = distance = 0
    for ij in a.keys() | b.keys():
        x, y = a.get(ij, (0, 0))
        z, w = b.get(ij, (0, 0))
        distance += (x-z)**2+(y-w)**2
        overlap += x*z+y*w
    if overlap < 0 or not all(sum(v for i, j, v, _ in mat if i == j) == 2 << m for mat in matrix):
        raise ArithmeticError("invalid partial trace")
    outcome = "identical" if not distance else "orthogonal" if not overlap else "partial"
    return {"access": outcome, "distance": distance, "overlap": overlap,
            "den": 2 << m, "matrix": matrix}


def correct(pair, answer):
    if answer is None:
        return None
    word, flip = answer
    return all(parity(v, word) == 2*(a ^ flip) for a, v in enumerate(pair))


def task(rows, r, u, m, access):
    frames = [row["reads"][m-1] for row in rows]
    pair = [frame["vector"] for frame in frames]
    if frames[0]["work"][0] != frames[1]["work"][0]:
        raise ArithmeticError("training cost reveals label")
    options = candidates(r, access)
    training = {}
    for n in (0, *SHOTS):
        key = str(n) if n else "exact"
        training[key] = learn(options, lambda w: frequency(pair, r, u, m, w, n), n, frames[0]["work"][0])
        training[key]["certified"] = correct(pair, training[key]["answer"])
    cert = certificate(pair, r, access, m)
    if training["exact"]["answer"] is not None and cert["access"] != "orthogonal":
        raise ArithmeticError("read an indistinguishable state")
    return {"runs": training, "certificate": cert}


def fit(cfg, src):
    tasks = {}
    for r, u, m in product(cfg["capacities"], cfg["frequencies"], range(1, cfg["target"])):
        data = src[f"{r}/{u}"]
        next_p = [row["reads"][m]["p2"] for row in data]
        lesson = {name: task(data, r, u, m, name) for name in cfg["access"]}
        tasks[f"{r}/{u}/{m}"] = {"next": next_p, "lessons": lesson}
    return {"tasks": tasks, "candidates": {f"{r}/{access}": candidates(r, access)
                                            for r in cfg["capacities"] for access in cfg["access"]}}
