"""M64. Locked readout programs, causal observation, transfer and backaction."""
from collections import Counter
import gzip
from hashlib import sha256
import sys

from .edition import spec
from .evidence import canonical, check, parse
from .protocol import ROOT
from .readout_backaction import disturbance
from .readout_gates import execute, plan
from .readout_search import SHOTS, TRAIN, certificate, correct, fit, material, parity
from .readout_source import sample

WORDS = "d67faa73cbff60f147fb0ae28d774910cd5abd95790a7779e35736c9e704bccc"


def lessons(cfg, src, replay=False):
    data = gzip.decompress((ROOT/"experiments/m64_words.json.gz").read_bytes())
    check(sha256(data).hexdigest(), WORDS)
    if replay and canonical(fit(cfg, src)) != data:
        raise ArithmeticError("unreproducible circuit selection")
    return parse(data)


def classify(values):
    if values[0] == values[1]:
        return "uncertain" if values[0] == 1 else "constant"
    return "opposite" if set(values) == {0, 2} else "other"


def training(cfg, learned):
    totals = {}
    for model in cfg["access"]:
        totals[model] = {}
        for n in ["exact", *map(str, SHOTS)]:
            meter = Counter()
            for item in learned["tasks"].values():
                trial = item["lessons"][model]["runs"][n]
                meter.update({key: trial[key] for key in ("preparations", "permits", "probe_gates", "reads")})
                meter.update(programs=int(trial["answer"] is not None),
                             false=int(trial["certified"] is False), abstain=int(trial["answer"] is None))
            totals[model][n] = dict(meter)
    return totals


def score(model, frames, lesson, answer, r, m, next_values, mismatch, active):
    runs = lesson["runs"]
    cert = certificate(frames, r, model, m)
    kind = cert["access"]
    tally = Counter(tasks=1)
    tally[kind] += 1
    for shots in SHOTS:
        observed = correct(frames, runs[str(shots)]["answer"])
        suffix = {True: "ok", False: "wrong", None: "abstain"}[observed]
        tally[f"shot_{shots}_{suffix}"] += 1
    shifted = correct(frames, mismatch) if mismatch else None
    if shifted is not None:
        tally.update(mismatched=1, mismatch_ok=int(shifted))
    passes = correct(frames, answer)
    physical = {"certificate": [kind, cert["distance"], cert["overlap"]],
                "correct": passes, "shifted": shifted}
    if answer is None:
        tally["abstain"] += 1
        return physical, tally
    circuit = plan(*answer)
    tag = answer[0]+"/"+str(answer[1])
    active[tag] = circuit
    physical["program"] = tag
    physical["probabilities2"] = [parity(v, answer[0]) for v in frames]
    if not passes:
        tally["wrong"] += 1
        return physical, tally
    if kind != "orthogonal":
        raise ArithmeticError("apparent success without separation")
    calls = sum(execute(v, answer, a) for a, v in enumerate(frames))
    gates = len(circuit["gates"])
    different = circuit["orders"][0][0] != circuit["orders"][1][0]
    tally.update(delivered=1, execution_pairs=calls, gates=gates, inverse=gates,
                 gate_trials=calls*gates*2, wires=circuit["width"], depth=circuit["depth"],
                 basis=circuit["basis"], controls=circuit["controls"],
                 orientation=circuit["orientation"], successor=1, different=int(different))
    if classify(next_values) == "opposite":
        # A complemented next target would require a different orientation.
        if next_values == [2, 0]:
            complement = (answer[0], 1-answer[1])
            for a, v in enumerate(frames):
                execute(v, complement, 1-a)
        tally["next_opposite"] += 1
    return physical, tally


def evaluate(cfg, name, data, learned, catalog):
    counts = {m: Counter() for m in cfg["access"]}
    horizon, rows = Counter(), {}
    for case, pair in data.items():
        r, k = map(int, case.split("/"))
        u = k*int(cfg["layouts"][name][-1][-1])
        for m in range(1, cfg["target"]):
            task = learned["tasks"][f"{r}/{u}/{m}"]
            shifted = learned["tasks"][f"{r}/{(u+1)%4}/{m}"] if name == "longer" else None
            frames = [row["reads"][m-1]["vector"] for row in pair]
            next_values = [row["reads"][m]["p2"] for row in pair]
            horizon[classify(next_values)] += 1
            horizon["different_next"] += int(task["next"] != next_values)
            trial = {"u": u, "next": next_values, "models": {}}
            for model, lesson in task["lessons"].items():
                answer = lesson["runs"]["exact"]["answer"]
                alt = shifted["lessons"][model]["runs"]["exact"]["answer"] if shifted else None
                details, bill = score(model, frames, lesson, answer, r, m, next_values, alt, catalog)
                counts[model].update(bill)
                trial["models"][model] = details
            rows[f"{case}/{m}"] = trial
    return ({"horizon": dict(horizon), "access": {m: dict(c) for m, c in counts.items()}}, rows)


def artifacts():
    cfg = spec("M64")
    train = material(cfg, True)
    learned = lessons(cfg, train, True)
    source, archive, results, programs = {"train": train}, {}, {}, {}
    for name in cfg["layouts"]:
        if name != "train":
            source[name] = sample(cfg, name)
        results[name], archive[name] = evaluate(cfg, name, source[name], learned, programs)
        print("M64", name, len(archive[name]), file=sys.stderr, flush=True)
    source["quadrature"] = sample(cfg, "longer", 1)
    controls = disturbance(cfg, learned, source["longer"], source["quadrature"])
    effects, device = Counter(), Counter()
    for rows in controls.values():
        for case in rows:
            effects.update(comparisons=1, verified_words=len(case["checked"]),
                           changed=int(case["reference"] != case["retained"]),
                           unrestored=int(case["reference"] != case["erased"]))
    for family in source.values():
        for pair in family.values():
            for row in pair:
                device.update(preparations=1, states=len(row["reads"]), inverse_checks=2,
                              reordered=sum(row["reordered"]),
                              unequal_work=sum(w["work"][0] != w["work"][1] for w in row["reads"]))
    label = sum(v["reads"][-1]["work"][0] for pair in train.values() for v in pair)
    result = {"training_input": TRAIN, "frozen": WORDS, "programs": len(programs),
              "device": dict(device), "label_permits": label, "training": training(cfg, learned),
              "results": results, "quadrature": dict(effects)}
    data = {"source": source, "scores": archive, "programs": programs, "quadrature": controls}
    return result, {"M64-readout.json.gz": canonical(data)}
