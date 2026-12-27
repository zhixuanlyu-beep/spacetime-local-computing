"""Terminal acquisition for M39. Neither product traversal nor a reference here."""
from dataclasses import replace
from hashlib import sha256
import sys

from .active_batch import conditions, run_sensor
from .edition import spec
from .evidence import canonical
from .protocol import ROOT


def targets():
    for domain, name, pair in conditions():
        if domain == "held" and pair[0].clock == "z":
            yield name, pair


def preparation(pair, mode):
    return tuple(replace(device, clock=mode) for device in pair)


def blind():
    cfg = spec("M39")
    if cfg["limits"] != {**spec("M38")["limits"], "tuples": 65536}:
        raise ValueError("query budgets differ")
    config = {**cfg, "policies": [cfg["policy"]]}
    trials = {}
    for name, pair in targets():
        record = {}
        for mode in cfg["modes"]:
            readings = run_sensor(preparation(pair, mode), config)
            record[mode] = {scope: estimates[cfg["policy"]] for scope, estimates in readings.items()}
        trials[name] = record
        print("M39 observations", name, file=sys.stderr, flush=True)
    return trials


def write_once():
    import gzip

    raw = canonical(blind()) + b"\n"
    with (ROOT / "experiments/m39_guesses.json.gz").open("xb") as out:
        out.write(gzip.compress(raw, mtime=0))
    print("sha256", sha256(raw).hexdigest())


if __name__ == "__main__":
    write_once()
