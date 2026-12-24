"""M14 policy selection sees only the preregistered two-motif training streams."""
from collections import Counter
from hashlib import sha256
from pathlib import Path

from .components import load_library
from .edition import spec
from .evidence import canonical, check, parse
from .motifs import certify, recipes, workload
from .retention import serve

FROZEN = Path(__file__).resolve().parents[1] / "experiments" / "m14_policy.json"
SEAL = "4c6e2655228f5f5c29ef970d90c30ef2adb4f2c10166cd3337a6f4ce57f1e5d4"


def training(cfg, catalog, library):
    data = cfg["training"]
    streams = {name: workload(data["shape"], pattern, 1, data["jobs_per_stream"])
               for name, pattern in data["streams"].items()}
    counts = Counter(k for tasks in streams.values() for job in tasks for k, _ in job.operations())
    frozen = [min(range(i, 6, 2), key=lambda k: (-counts[k], k)) for i in (0, 1)]
    trials = []
    for period in data["periods"]:
        summary = {}
        for name, jobs in streams.items():
            m, _ = serve(jobs, catalog, library, "local", period, frozen)
            summary[name] = {k: m[k] for k in ("work", "hits", "cleanup_work", "calls", "gate_intervals")}
        trials.append({"period": period, "streams": summary,
                       "total": sum(a["work"] for a in summary.values())})
    winner = min(trials, key=lambda v: (v["total"], v["period"]))
    return {"selection": {"period": winner["period"], "frozen": frozen},
            "accesses": [counts[i] for i in range(6)], "trials": trials,
            "training_work": sum(r["total"] for r in trials),
            "catalog": [d.record() for d in catalog], "certification": certify(catalog)}


def selected():
    cfg = spec("M14")
    library = load_library()
    catalog = recipes(cfg, library)
    sealed = FROZEN.read_bytes()
    if sha256(sealed).hexdigest() != SEAL:
        raise ValueError("changed M14 training selection")
    check(parse(sealed), training(cfg, catalog, library))
    return cfg, library, catalog, parse(sealed), sha256(sealed).hexdigest()


if __name__ == "__main__":
    import json
    config = spec("M14")
    lib = load_library()
    report = training(config, recipes(config, lib), lib)
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
