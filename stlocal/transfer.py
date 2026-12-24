"""Same observation boundary and frozen shortlist on four-variable held-out problems."""
from hashlib import sha256
from math import comb

from .components import load_library
from .edition import spec
from .evidence import canonical, check, parse, path_for
from .factors import Problem, planes, reversible, verify_planes
from .interaction import Circuit, LABELS
from .logic import bit_rows, bits_of
from .net import Cutoff


def train():
    cfg = spec("M9")
    raw = path_for("M4").read_bytes()
    if sha256(raw).hexdigest() != cfg["M4_sha256"]:
        raise ValueError("training archive changed")
    return parse(raw)["result"]["chains"]


def calibrate():
    """Compare each archived worst case, not only the two global minima."""
    samples = programs = paired = 0
    for size, archive in train().items():
        n = int(size)
        problem = Problem(n, tuple((i, i + 1) for i in range(n - 1)))
        domain = [(x, problem.truth(x)) for x in bit_rows(problem.width)]
        cached = {}
        for (order, flags), row in zip(problem.transforms(), archive["paired_transforms"], strict=True):
            check([order, flags], [row["order"], row["flags"]])
            ops = problem.program(order, flags)
            check([sum(op[0] == k for op in ops) for k in ("and", "or")], row["ops"])
            if ops not in cached:
                worst = []
                for rep in "SP":
                    circuit = Circuit(problem.width, ops, rep, retain=False)
                    high = 0
                    for x, y in domain:
                        result = circuit.run(x)
                        if result.outputs != (y,):
                            raise ValueError("IC truth mismatch")
                        high = max(high, result.interactions)
                        samples += 1
                    worst.append(high)
                    programs += 1
                cached[ops] = worst
            check(cached[ops], row["ic_worst_SP"])
            paired += 1
    return {"paired_transforms": paired, "encodings": 2, "unique_programs": programs,
            "unique_reductions": samples}


def ranking(scores, selected):
    """Exact expectation and probability for a size-three uniform random baseline."""
    n, k = len(scores), len(selected)
    if k != 3 or len(set(selected)) != k or not all(0 <= i < n for i in selected):
        raise ValueError("expected three distinct indices")
    ordered = sorted(scores)
    total = comb(n, k)
    expectation = sum(x * comb(n - i - 1, k - 1) for i, x in enumerate(ordered))
    best = ordered[0]
    wins = [j for j, score in enumerate(scores) if score == best]
    picked = min(scores[i] for i in selected)
    return {"minimum": best, "minimizers": wins, "direct": scores[0],
            "shortlist_scores": [scores[i] for i in selected], "shortlist_best": picked,
            "shortlist_total_work_bound": sum(scores[i] for i in selected),
            "regret": picked - best, "uniform_triples": total,
            "uniform_mean_min": round(expectation / total, 9),
            "uniform_optimum_probability": round(1 - comb(n - len(wins), k) / total, 9)}


def ic_sample(width, ops, rep, inputs, limit):
    circuit = Circuit(width, ops, rep, retain=True)
    rows = []
    for src, target, value in inputs:
        try:
            result = circuit.run(src + (target,), limit=limit["interactions"],
                                 live_limit=limit["live"])
        except Cutoff as err:
            return {"status": "incomplete", "reason": str(err), "prefix": len(rows)}, rows
        if result.outputs != src + (value ^ target,):
            raise ValueError("source retention, target or cleanup mismatch")
        rows.append(result.vector())
    return {"status": "complete", "initial": rows[0][0], "work": max(r[1] for r in rows),
            "total_work": sum(r[1] for r in rows), "peak": max(r[2] for r in rows),
            "allocated": max(r[3] for r in rows), "final": circuit.outputs,
            "max_eraser_interactions": max(sum(r[4:7]) for r in rows)}, rows


def evaluate(problem, config, library):
    transforms = list(problem.transforms())
    check(len(transforms), config["orders"])
    picks = [transforms.index((tuple(t["order"]), tuple(t["flags"]))) for t in config["picks"]]
    domain = [problem.truth(bits) for bits in bit_rows(problem.width)]
    truth = int("".join(map(str, reversed(domain))), 2)
    sources = planes(problem.width)
    inputs = [(bits_of(i, problem.width), y, domain[i]) for i in config["inputs"]
              for y in config["target_bits"]]
    compiled, programs, ledger, records = {}, [], [], {}
    for index, (order, flags) in enumerate(transforms):
        ops = problem.program(order, flags)
        if ops not in compiled:
            pid = len(compiled)
            compiled[ops] = pid
            values = {"reversible": verify_planes(reversible(problem.width, ops, library), sources, truth)}
            records[str(pid)] = {"ops": ops}
            for rep in "SP":
                key = f"IC-{rep}"
                values[key], rows = ic_sample(problem.width, ops, rep, inputs, config["ic_limit"])
                records[str(pid)][key] = rows
            programs.append(values)
        ledger.append({"index": index, "order": order, "flags": flags, "program": compiled[ops]})
    scores = {}
    for engine in config["engines"]:
        rows = [programs[t["program"]][engine] for t in ledger]
        missing = [i for i, r in enumerate(rows) if "work" not in r]
        if missing:
            scores[engine] = {"status": "incomplete", "missing": missing}
            continue
        metrics = ranking([r["work"] for r in rows], picks)
        if engine == "reversible":
            metrics["shortlist_sample_work"] = sum(rows[i]["work"] for i in picks) * len(inputs)
        else:
            metrics["shortlist_sample_work"] = sum(rows[i]["total_work"] for i in picks)
        scores[engine] = {"status": "complete", **metrics}
    return ({"inputs_with_targets": len(inputs), "truth_sha256": sha256(bytes(domain)).hexdigest(),
             "truth_ones": sum(domain), "selected_indices": picks, "programs": programs,
             "unique_programs": len(programs), "raw": ledger, "scores": scores,
             "unique_ic_runs": sum(len(v[k]) for v in records.values() for k in ("IC-S", "IC-P")),
             "reversible_cases_unique": len(programs) * len(domain) * 2}, records)


def experiment():
    cfg = spec("M9")["transfer"]
    calibration = calibrate()
    library = load_library()
    reports, raw = {}, {}
    for shape, edges in cfg["layouts"].items():
        problem = Problem(4, tuple(map(tuple, edges)))
        reports[shape], raw[shape] = evaluate(problem, cfg, library)
    return ({"calibration": calibration, "cases": reports,
             "columns": ["initial", "work", "peak", "allocated", *LABELS]}, canonical(raw))
