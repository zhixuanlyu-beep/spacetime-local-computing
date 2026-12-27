"""Time M49 from native enumeration through all first programs and receipts."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import platform
import sys
from time import perf_counter_ns, process_time_ns

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from stlocal.delivery_capture import measure
from stlocal.delivery_domain import generate, groups, material, placement, sequence
from stlocal.delivery_trials import successor, evaluate_batch, vectors
from stlocal.edition import spec
from stlocal.evidence import check, path_for
from stlocal.logic import bit_rows
from stlocal.m40 import exported
from stlocal.m49 import archive


def now():
    return (perf_counter_ns(), process_time_ns())


def elapsed(start):
    wall, cpu = now()
    return [wall-start[0], cpu-start[1]]


def run(group, name, cfg):
    """A fresh search. No recorded reads, prices or successful IDs are inputs."""
    vectors.cache_clear()
    n = cfg["n"]
    engine = group.split("/")[-1]
    trials = tuple(bit_rows(n+1))
    limits = spec("M27")["limits"]
    single, stream = [[j] for j in range(16)], successor(cfg)["streams"]
    stamps = {k: [0, 0] for k in ("enumerate", "sort", "probe", "validation", "service")}

    def call(label, func, *args):
        t = now()
        result = func(*args)
        wall, cpu = elapsed(t)
        stamps[label][0] += wall
        stamps[label][1] += cpu
        return result

    start = now()
    items = call("enumerate", generate, n, group)
    ids = call("sort", sequence, n, group, items, name)
    observed, tested, seen, progress = {}, {}, set(), {}
    for j, i in enumerate(ids[:max(cfg["budgets"])], 1):
        program = call("probe", material, n, group, items[i-1])
        row = call("probe", measure, n, group, program, trials, limits)
        observed[str(i)] = {"core": placement(program, engine), "observation": row}
        truth = row[0]
        if truth is not None and truth not in seen:
            seen.add(truth)
            check_one = call("validation", evaluate_batch, group, program, truth, single, cfg["limits"])
            several = (call("service", evaluate_batch, group, program, truth, stream, cfg["limits"])
                       if check_one["passed"] else None)
            tested[str(i)] = {"truth": truth, "validation": check_one, "service": several}
        if j in cfg["budgets"]:
            progress[str(j)] = {"total": elapsed(start), "times": {k: v.copy() for k, v in stamps.items()},
                                 "count": len(seen)}
    return progress, observed, tested


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    cfg = spec("M49")
    rows, checks = {}, {}
    for group in groups(cfg):
        for order in cfg["orders"]:
            label = group+"/"+order
            timeline, observed, tested = run(group, order, cfg)
            rows[label] = timeline
            checks[label] = observed, tested
            print(label, timeline[str(max(cfg["budgets"]))]["total"], flush=True)

    # Only after the entire timed campaign load the expected programs and results.
    captured = archive()
    known = exported("M49", "M49-delivery.json.gz")["groups"]
    for label, (observed, tested) in checks.items():
        group, method = label.rsplit("/", 1)
        plan = captured[group]["orders"][method]
        check(observed, {str(i): captured[group]["rows"][str(i)] for i in plan["ids"]})
        check(tested, {str(i): known[group]["tested"][str(i)] for _, i in plan["first"].values()})
        for rank, data in rows[label].items():
            point = known[group]["comparison"]["points"][method][rank]
            check(data["count"], point["counts"][0])
            data["complete"] = point["counts"][-1]
            data["charges"] = {k: {f: v for f, v in point["costs"][k].items()
                                   if f in ("work", "forward", "reverse", "material", "peak",
                                            "forward_peak", "reverse_peak")}
                                for k in ("probe", "validation", "service")}
    data = {"units": ["elapsed_ns", "process_ns"], "python": platform.python_version(),
            "system": platform.system(), "machine": platform.machine(),
            "result_sha256": sha256(path_for("M49").read_bytes()).hexdigest(), "panels": rows,
            "scope": "One process, one fresh search per group and order. Cumulative times at 64, "
                     "256 and 512 include generation, validation, all streams and inverses. "
                     "Total also includes bookkeeping. Excludes imports, final archive comparison "
                     "and file I/O. No load control or host speed inference."}
    args.output.write_text(json.dumps(data, indent=2, sort_keys=True)+"\n", encoding="utf-8")


if __name__ == "__main__":
    main()
