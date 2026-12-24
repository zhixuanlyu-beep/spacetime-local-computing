"""Recreate the M9 preregistration without access to any size-four measurements."""
import json
from hashlib import sha256
from pathlib import Path
from random import Random

ROOT = Path(__file__).resolve().parents[1]


def specifications():
    raw = (ROOT / "results/M4.json").read_bytes()
    data = json.loads(raw)["result"]
    first = data["chains"]["3"]
    pairs = first["paired_transforms"]
    # Exactly one choice per distinct training order. The first flag word breaks ties.
    seen = set()
    picks = []
    for i in sorted(set(first["best_indices"]) & set(first["ic_best_indices"])):
        order = tuple(pairs[i]["order"])
        if order not in seen:
            seen.add(order)
            picks.append({"train_index": i, "order": [3, *order],
                          "flags": [1, *pairs[i]["flags"]]})
    if len(picks) != 3:
        raise ValueError("unexpected training tie set")
    ic = json.loads((ROOT / "experiments/ic-summary.json").read_bytes())
    limits = {k: c[1] for k, c in ic["m4"]["by_task"].items()}
    seeds = [0, *Random(9017).sample(range(1, 8192), 31)]
    inputs = sorted(seeds + [16383 - i for i in seeds])
    return {
        "stage": "M9", "version": 1, "M4_sha256": sha256(raw).hexdigest(),
        "previous": "5c8046302fc9d986ea672f9fab64eff9a9865182",
        "discovery": {"candidate_caps": limits, "repetitions": 128, "seed": 90217,
                      "orders": ["fixed", "uniform", "short_first"],
                      "probe_caps": ["candidate_cap * contract_size", "candidate_cap"],
                      "trace": "u32le rank and u8 first-failed-probe (zero means pass)"},
        "transfer": {
            "training_sizes": [2, 3], "orders": 385, "inputs": inputs, "target_bits": [0, 1],
            "layouts": {"chain": [[0, 1], [1, 2], [2, 3]], "fork": [[0, 1], [0, 2], [0, 3]]},
            "lift": "common M4 minima, first flags per n=3 order, prepend variable 3 materialized",
            "picks": picks, "reference": "uniform 3 distinct raw transforms without replacement",
            "engines": ["reversible", "IC-S", "IC-P"],
            "boundary": "all 14 sources once plus XOR into a supplied bit, no other outputs",
            "ic_limit": {"interactions": 2000000, "live": 250000},
            "coverage": "No optimum claimed for incomplete rows or outside the frozen sample"
        },
        "junction": {"matrix": {"coupled": [2, 1], "disconnected": [2, 1],
                                "equal": [1, 1], "reflected": [1, 2], "no_buffer": [2, 1]},
                     "initial": [0, 1], "particle": [0, 1], "clock": ["zero", "eigen", "partial"],
                     "basis": 16, "tolerance": 1e-12, "schedules": "all forward x all inverse",
                     "limits": {"states": 4096, "transitions": 32768}}
    }


def render():
    return (json.dumps(specifications(), sort_keys=True, indent=2) + "\n").encode()


if __name__ == "__main__":
    target = ROOT / "experiments/m9.json"
    if target.exists():
        if target.read_bytes() != render():
            raise ValueError("preregistration changed")
    else:
        target.write_bytes(render())
    print(sha256(render()).hexdigest())
