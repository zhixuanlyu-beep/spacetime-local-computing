"""Independent audit of M64. No project imports or numerical libraries.

1. Build one full marker pass algebraically from each circular word.
2. Compare the complete sparse amplitudes, including global phase.
3. Compute words by single-site Pauli actions and density matrices by outer
   products. Replay the selector, exact billing, every test and controls.
No pulse scheduler is reused here. The physical inverse is checked in M64.
"""
from collections import Counter, defaultdict
from functools import cache
from gzip import decompress
from hashlib import sha256
from itertools import product
import json
from math import gcd
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCOPES = ("memory_z", "local_z", "memory", "local", "full")
PRICE = dict(zip("IZXY", (0, 1, 3, 5)))
SHOTS = (0, 4, 8, 16)


def same(x, y, label):
    if x != y:
        raise ValueError((label, str(x)[:160], str(y)[:160]))


def load(file, sha=None):
    data = (ROOT/file).read_bytes()
    if file.endswith(".gz"):
        data = decompress(data)
    if sha:
        same(sha256(data).hexdigest(), sha, file)
    return json.loads(data)


def step(state, r, phase):
    # Complex numbers contain small integers only. There are 25 steps, no
    # normalization or products exceeding 2**52 in this independent audit.
    out = defaultdict(complex)
    for idx, amplitude in state.items():
        old = idx >> (r+1)
        memory = format(idx % 2**r, f"0{r}b")
        for new in (0, 1):
            reg = int(memory[1:]+str(int(memory[0]) ^ new), 2)
            out[(new*3 << r)+reg] += amplitude*phase[old]*(-1)**(new*old)
    return {i: z for i, z in out.items() if z}


def trace(rows, layout, k, r, a, off):
    s, t, _, prefix = layout
    j = (k*int(prefix[-1])+2*a+off) % 4
    same(rows["j"], j, "source")
    same(len(rows["reads"]), 25, "read count")
    phases = []
    for pair in ("10", "01"):
        loop = prefix+pair+"0"*6
        rises = (loop+loop[0]).count("01")
        phases.append(1j**((k*(len(loop)-rises)) % 4))
    state = {0: 1, 3 << r: 1j**j}
    for m, row in enumerate(rows["reads"], 1):
        state = step(state, r, phases)
        same(row["work"][0], m*(s+t+7)*(t+5)-1, "work")
        same(row["vector"], [[i, int(z.real), int(z.imag)] for i, z in sorted(state.items())],
             (prefix, k, r, a, m, "logical packet"))
        weights = {i % (2 << r): int((z*z.conjugate()).real) for i, z in state.items()}
        total = sum(weights.values())
        same(total, 2 << m, "squared norm")
        g = gcd(*weights.values())
        same(row["joint"], [total//g, [[i, w//g, 0] for i, w in sorted(weights.items())]], "joint")
        same(row["p2"]*total, 2*sum(w for i, w in weights.items() if i >= 1 << r), "D")
    same(rows["reads"][-1]["p2"], 1 if off else 2*a, "supervision")


def available(scope, r):
    return r+int(scope.startswith("local"))+2*int(scope == "full")


def projection(pair, scope, r, m):
    d = 2**available(scope, r)
    matrices, entries = [], []
    for state in pair:
        M = defaultdict(complex)
        for i, j in product(state, repeat=2):
            if i//d == j//d and (i == j or not scope.endswith("_z")):
                M[i % d, j % d] += state[i]*state[j].conjugate()
        matrices.append(M)
        entries.append([[i, j, int(z.real), int(z.imag)] for (i, j), z in sorted(M.items()) if z])
    left, right = matrices
    dist = inner = 0
    for ij in left.keys() | right.keys():
        x, y = left[ij], right[ij]
        dist += int(((x-y)*(x-y).conjugate()).real)
        inner += int((x*y.conjugate()).real)
    kind = "identical" if not dist else "orthogonal" if not inner else "partial"
    return {"matrix": entries, "access": kind, "overlap": inner, "distance": dist, "den": 2 << m}


@cache
def action(word, i):
    k, phase = 0, 1
    for letter, bit in zip(word, format(i, f"0{len(word)}b"), strict=True):
        k = 2*k+(int(bit) ^ int(letter in "XY"))
        if letter == "Y":
            phase *= 1j
        if letter in "ZY" and bit == "1":
            phase *= -1
    return k, phase


def p2(state, word):
    image = {}
    for i, z in state.items():
        k, phase = action(word, i)
        image[k] = phase*z
    if state == image:
        return 0
    if all(state.get(k) == -z for k, z in image.items()):
        return 2
    overlap = sum(image.get(k, 0)*z.conjugate() for k, z in state.items())
    same(overlap, 0, "expected a stabilizer")
    return 1


def valid(pair, answer):
    if answer is None:
        return None
    word, flip = answer
    return [p2(v, word) for v in pair] == [2*flip, 2-2*flip]


def vectors(rows, m):
    return [{i: complex(a, b) for i, a, b in row["reads"][m-1]["vector"]} for row in rows]


def options(scope, r):
    n = available(scope, r)
    alphabet = (0, 1) if scope.endswith("_z") else range(4)
    keys = []
    for seq in product(alphabet, repeat=n):
        if any(seq):
            word = "I"*(r+2-n)+"".join("IZXY"[i] for i in seq)
            keys.append((sum(PRICE[c] for c in word), seq, word))
    return [[price, w] for price, _, w in sorted(keys)]


def sample(prob, n, key):
    if not n:
        return prob
    if prob != 1:
        return n if prob else 0
    number = int(sha256(key.encode("ascii")).hexdigest(), 16)
    return sum((number >> q) % 2 for q in range(n))


def fit(key, rows, shelf, lesson, pair, r, m, totals):
    observations = {}
    work = rows[0]["reads"][m-1]["work"][0]
    for n in SHOTS:
        version = str(n) if n else "exact"
        registered = lesson["runs"][version]
        log, answer, costs = [], None, 0
        for cost, word in shelf:
            if word not in observations:
                observations[word] = [p2(state, word) for state in pair]
            cnt = [sample(p, n, f"M64/1/{key}/{word}/{a}") for a, p in enumerate(observations[word])]
            log.append(cnt)
            costs += cost
            if sorted(cnt) == [0, n or 2]:
                answer = [word, int(cnt[0] > 0)]
                break
        block = 2*(n or 1)
        preparations = block*len(log)
        correct = valid(pair, answer)
        bill = dict(preparations=preparations, permits=preparations*work, reads=preparations,
                    probe_gates=costs*block)
        same(registered, dict(answer=answer, queries=log, certified=correct, **bill), (key, n))
        totals[version].update(bill)
        totals[version].update(programs=int(answer is not None), false=int(correct is False),
                               abstain=int(answer is None))


def circuits(archive):
    for tag, c in archive.items():
        word, flip = tag.split("/")
        n = len(word)
        rotations, cx, inv = [], [], []
        for i, op in enumerate(word[::-1]):
            if op == "Y":
                rotations.append(["Sd", i])
                inv.append(["S", i])
            if op in "XY":
                rotations.append(["H", i])
                inv.append(["H", i])
            if op != "I":
                cx.append(["CX", i, n])
        expected = rotations+cx+inv[::-1]+[["X", n]]*int(flip)+[["CCX", n, n+1, n+2]]
        same(c["gates"], expected, tag)
        same((c["basis"], c["controls"], c["orientation"], c["successor"], c["width"], c["scale"]),
             (2*len(inv), len(cx), int(flip), 1, n+3, 2**sum(g[0]=="H" for g in inv)), "wires")
        times = [0]*(n+3)
        for _, *lines in expected:
            t = max(times[w] for w in lines)+1
            for w in lines:
                times[w] = t
        same(c["depth"], max(times), "depth")
        for forwards, backwards in c["orders"]:
            for path in (forwards, backwards[::-1]):
                same(sorted(path), list(range(len(expected))), "missing gate")
                for w in range(n+3):
                    order = [j for j in path if w in expected[j][1:]]
                    same(order, sorted(order), "causality")

def review():
    cfg = load("experiments/m64.json")
    doc = load("results/M64.json")
    summary = doc["result"]
    raw = load("results/M64-readout.json.gz", doc["raw_sha256"]["M64-readout.json.gz"])
    words = load("experiments/m64_words.json.gz", summary["frozen"])
    same(raw["source"]["train"], load("experiments/m64_train.json.gz", summary["training_input"]),
         "training set")
    circuits(raw["programs"])
    same(len(raw["programs"]), summary["programs"], "program count")
    same(set(raw["source"]), set(cfg["layouts"]) | {"quadrature"}, "layout count")
    training = {s: defaultdict(Counter) for s in SCOPES}
    counts = Counter()
    for r, scope in product(range(1, 4), SCOPES):
        same(words["candidates"][f"{r}/{scope}"], options(scope, r), "candidate language")
    for name, source in raw["source"].items():
        offset = int(name == "quadrature")
        layout = cfg["layouts"]["longer" if offset else name]
        bills = {s: Counter() for s in SCOPES}
        horizons = Counter()
        same(len(source), 12, "instrument settings")
        for r, k in product(range(1, 4), range(4)):
            rows = source[f"{r}/{k}"]
            u = k*int(layout[-1][-1])
            for a, row in enumerate(rows):
                trace(row, layout, k, r, a, offset)
                counts["vectors"] += 25
            for m in range(1, 25):
                key = f"{r}/{u}/{m}"
                task = words["tasks"][key]
                pair = vectors(rows, m)
                nxt = [row["reads"][m]["p2"] for row in rows]
                if offset:
                    # The two orthogonal prediction columns each have weight 1/2.
                    # The calibrated pulse run determines the probabilities in each.
                    seen = {s for s in SCOPES if task["lessons"][s]["runs"]["exact"]["answer"]}
                    for a, trial in enumerate(raw["quadrature"][key]):
                        same(set(trial["checked"]), seen, "tested scopes")
                        same(trial["reference"], nxt[a], "reference")
                        same(trial["erased"], nxt[a], "erasure")
                        same(2*trial["retained"], sum(task["next"]), "retention")
                        counts["disturbance"] += 1
                    continue
                score = raw["scores"][name][f"{r}/{k}/{m}"]
                same((score["u"], score["next"], task["next"]), (u, nxt, nxt), "horizon")
                if nxt not in ([1, 1], [0, 2]):
                    raise ValueError("unexpected next observable")
                horizons["opposite" if nxt == [0, 2] else "uncertain"] += 1
                horizons["different_next"] += 0
                for scope in SCOPES:
                    lesson = task["lessons"][scope]
                    detail = score["models"][scope]
                    cert = projection(pair, scope, r, m)
                    same(lesson["certificate"], cert, "reduced state")
                    same(detail["certificate"], [cert[c] for c in ("access", "distance", "overlap")],
                         "certificate")
                    counts["pairs"] += 1
                    if name == "train":
                        fit(key, rows, words["candidates"][f"{r}/{scope}"], lesson, pair, r, m,
                            training[scope])
                        counts["selections"] += len(SHOTS)
                    tally = bills[scope]
                    tally["tasks"] += 1
                    tally[cert["access"]] += 1
                    for n in SHOTS[1:]:
                        correct = valid(pair, lesson["runs"][str(n)]["answer"])
                        label = {True: "ok", False: "wrong", None: "abstain"}[correct]
                        tally[f"shot_{n}_{label}"] += 1
                    alternate = words["tasks"][f"{r}/{(u+1)%4}/{m}"]["lessons"][scope]
                    shifted = valid(pair, alternate["runs"]["exact"]["answer"]) if name == "longer" else None
                    same(detail["shifted"], shifted, "wrong frequency")
                    if shifted is not None:
                        tally.update(mismatched=1, mismatch_ok=int(shifted))
                    answer = lesson["runs"]["exact"]["answer"]
                    passed = valid(pair, answer)
                    same(detail["correct"], passed, "prediction")
                    same(passed is True, cert["access"] == "orthogonal", "separation")
                    if answer is None:
                        tally["abstain"] += 1
                        continue
                    word, flip = answer
                    same(detail["program"], f"{word}/{flip}", "fixed transfer")
                    same(detail["probabilities2"], [p2(v, word) for v in pair], "parity")
                    program = raw["programs"][detail["program"]]
                    size = len(program["gates"])
                    orders = program["orders"]
                    tally.update(delivered=1, gates=size, inverse=size, gate_trials=size*64,
                                 different=int(orders[0][0] != orders[1][0]), execution_pairs=32,
                                 wires=program["width"])
                    tally.update({c: program[c] for c in ("basis", "controls", "orientation", "successor", "depth")})
                    if nxt == [0, 2]:
                        tally["next_opposite"] += 1
        if not offset:
            same(dict(horizons), summary["results"][name]["horizon"], name)
            for s, bill in bills.items():
                same(dict(bill), summary["results"][name]["access"][s], (name, s))
    same({s: dict(v) for s, v in training.items()}, summary["training"], "training costs")
    labels = sum(row["reads"][-1]["work"][0] for rows in raw["source"]["train"].values() for row in rows)
    same(labels, summary["label_permits"], "supervision costs")
    print("M64 independent readout OK", dict(counts))


if __name__ == "__main__":
    review()
