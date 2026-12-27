"""M43. Compensated two-visit schedules and coherent physical feedback."""
from collections import Counter
from fractions import Fraction
from hashlib import sha256
from itertools import product

from .chamber_field import (Setting, certify, control, first_chord, joint, material_operator, norm,
                            operator, predicted, prepare, settings)
from .chamber_law import predicted_trajectory
from .chamber_runs import experiment
from .chamber_stream import EXPERIMENT, audit
from .edition import spec
from .evidence import canonical, check


def maps(cfg, words):
    operators = {}
    for mode in settings(cfg):
        cases = []
        for u in (0, 1):
            forward = operator(words, mode, u)
            reverse = operator(words, mode, u, True)
            check(forward, predicted(mode, u))
            certify(forward, reverse)
            cases.append((forward, reverse))
        operators[mode.key] = cases
    for q, cut in product(cfg["q"], cfg["cuts"]):
        check(operators[Setting(q, "off", cut).key], operators[Setting(q, "erase", cut).key])
    return operators


def particle(law, load):
    n = len(law["permutation"])
    if load == "empty":
        return 0
    if load == "full":
        return (1 << n)-1
    if load not in ("first", "other") or n < 2:
        raise ValueError("the two single-particle placements require two exterior edges")
    return 1 << ((law["source"]+int(load == "other")) % n)


def probability(num, den):
    f = Fraction(num, den)
    return f.numerator, f.denominator


def trajectory(law, modes, ops, count, initial):
    """All states, including material components, return from the actual last cut."""
    state = initial
    history = []
    expected_norm = sum(norm(v) for v in initial.values())
    for _ in range(count):
        chords, pulses, weights = 0, 0, [0]*4
        for bits, field in state.items():
            u = (bits >> law["source"]) & 1
            pulses += u*norm(field)
            for i, w in enumerate(joint(field)):
                selector = control(i >> 1, u, modes.cut)
                chords += first_chord(selector, modes.cut)*w
        state = material_operator(state, ops, law)
        for value in state.values():
            for j, w in enumerate(joint(value)):
                weights[j] += w
        if sum(weights) != expected_norm*4:
            raise ArithmeticError("state norm")
        history.append((probability(pulses, expected_norm), probability(chords, expected_norm),
                        [probability(x, expected_norm*4) for x in weights]))
        expected_norm *= 4
    endpoint = sha256(canonical(state)).hexdigest()
    for _ in range(count):
        state = material_operator(state, ops, law, inverse=True)
    if state != initial:
        raise ArithmeticError("inverse material/field failed")
    return {"values": history, "endpoint": endpoint}


def coherent(law, mode, ops, count):
    a, b = particle(law, "first"), particle(law, "other")
    # (|first> + i|other>)/sqrt(2), with k1 and empty path/marker.
    base = prepare("k1")
    start = {a: base, b: {k: (-y, x) for k, (x, y) in base.items()}}
    return trajectory(law, mode, ops, count, start)


def contrasts(runs, key, cfg):
    """First outgoing path and the next actual first-chord selection."""
    result = {}

    def values(q=1, marker="off", cut="none", load="first"):
        history = runs[f"{key}/{load}/k1/{q}/{marker}/{cut}"]["values"]
        weights = history[0][2]
        path = Fraction(*weights[1])+Fraction(*weights[3])
        return path, Fraction(*history[1][1])

    for cut in cfg["cuts"]:
        a, x = values(cut=cut)
        b, _ = values(cut=cut, load="other")
        _, y = values(q=3, cut=cut)
        result[cut] = {"matter_changed_path": a != b, "analyzer_changed_next_chord": x != y,
                       "path": [probability(z, 1) for z in (a, b)],
                       "next": [probability(z, 1) for z in (x, y)]}
    for load in ("first", "other"):
        prior = values(load=load)
        if values(marker="erase", load=load) != prior:
            raise ArithmeticError("erased marker did not restore response")
        if values(marker="keep", load=load)[0] != Fraction(1, 2):
            raise ArithmeticError("first marking did not remove the fringe")
    return result


def campaign(cfg, geometry, ops):
    count = cfg["samples"]["pairs"]
    modes = list(settings(cfg))
    histories, scores, branch = {}, {}, {}
    for key, case in geometry.items():
        if case["cohort"] != "larger":
            continue
        law = case["law"]
        for load, clock in product(cfg["samples"]["material"], cfg["samples"]["clocks"]):
            bits = particle(law, load)
            labels = tuple(bits >> i & 1 for i in range(len(law["permutation"])))
            samples, _ = predicted_trajectory(law, labels, count)
            for mode in modes:
                record = trajectory(law, mode, ops[mode.key], count, {bits: prepare(clock)})
                check([k[0] for k in record["values"]], [(u, 1) for u in samples])
                histories[f"{key}/{load}/{clock}/{mode.key}"] = record
        scores[key] = contrasts(histories, key, cfg)
        for mode in modes:
            branch[key+"/"+mode.key] = coherent(law, mode, ops[mode.key], count)
    stats = {cut: {name: sum(r[cut][name] for r in scores.values())
                   for name in ("matter_changed_path", "analyzer_changed_next_chord")}
             for cut in cfg["cuts"]}
    n = len(scores)
    passed = (stats["none"] == {"matter_changed_path": n, "analyzer_changed_next_chord": n}
              and all(stats[k]["matter_changed_path"] == 0 for k in ("matter", "shape", "clock", "straight"))
              and stats["feedback"]["analyzer_changed_next_chord"] == 0)
    summary = {"operators": 2*len(ops), "columns_per_direction": 64*len(ops),
               "material_runs": len(histories), "superpositions": len(branch),
               "pair_returns": count*(len(histories)+len(branch)),
               "settings": n, "contrasts": stats, "pass": passed}
    return summary, histories, scores, branch


def artifacts():
    cfg = spec("M43")
    geometry, words, counts = experiment(cfg)
    ops = maps(cfg, words)
    field, histories, scores, coherent_cases = campaign(cfg, geometry, ops)
    streaming, live = audit(cfg, ops)
    report = {"geometry": counts, "field": field, "stream": streaming, "stream_protocol": EXPERIMENT,
              "codes": words, "periods": sorted(Counter(v["law"]["period"] for v in geometry.values()).items())}
    raw = {"geometry": geometry, "operators": ops, "histories": histories,
           "contrasts": scores, "coherent": coherent_cases, "stream": live}
    return report, {"M43-chambers.json.gz": canonical(raw)}
