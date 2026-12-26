"""Exploratory CPU timing for the registered M22 service. No regeneration claim."""
import gzip
from hashlib import sha256
import json
from pathlib import Path
import platform
from statistics import median
import sys
from time import get_clock_info, perf_counter_ns

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from stlocal.components import load_library
from stlocal.edition import spec
from stlocal.evidence import check, parse, path_for
from stlocal.logic import bit_rows
from stlocal.paired import decode, expected, load_batch, prepare


def jobs(engines):
    source = path_for("M22")
    key = "M22-paired.json.gz"
    raw = gzip.decompress(source.with_name(key).read_bytes())
    check(sha256(raw).hexdigest(), parse(source.read_bytes())["raw_sha256"][key])
    library = load_library()
    tasks = {e: [] for e in engines}
    for width, group in parse(raw).items():
        n = int(width)
        # Canonical file order is shared by every backend and repetition.
        for batch in group["batches"].values():
            context = batch["context"]
            rows = tuple(bit_rows(n+1+int(bool(context))))
            want = tuple(expected(n, batch["truth"], row, context) for row in rows)
            for e in engines:
                circuit = prepare(n, batch["program"], rows, e, library, context)
                tasks[e].append((circuit, rows, want))
    return tasks, sha256(raw).hexdigest()


def trial(engine, tasks, limits):
    work = limits["native_work"]
    space = limits["native_space"]
    start = perf_counter_ns()
    for device, rows, want in tasks:
        if engine == "reversible":
            final, _, _ = device.run(load_batch(device, rows), "fifo", limit=work)
            outputs = decode(device, final)
        else:
            outputs = tuple(device.run(row, policy="fifo", limit=work, live_limit=space).outputs
                            for row in rows)
        if outputs != want:
            raise ValueError("incorrect readout")
    return perf_counter_ns() - start


def measure():
    limits = spec("M22")["limits"]
    engines = limits["engines"]
    tasks, content = jobs(engines)
    for engine in engines:
        trial(engine, tasks[engine], limits)
    elapsed = {e: [] for e in engines}
    orders = []
    for r in range(9):
        k = r % len(engines)
        orders.append(engines[k:] + engines[:k])
        for e in orders[-1]:
            elapsed[e].append(trial(e, tasks[e], limits))
    first = tasks[engines[0]]
    return {"python": platform.python_implementation() + " " + platform.python_version(),
            "machine": platform.machine(), "system": platform.system(),
            "clock": get_clock_info("perf_counter").implementation,
            "protocol": "M22", "source_sha256": content, "batches": len(first),
            "rows": sum(len(rows) for _, rows, _ in first), "warmups": 1, "orders": orders,
            "ns": {e: {"raw": v, "median": median(v), "min": min(v), "max": max(v)}
                   for e, v in elapsed.items()}}


if __name__ == "__main__":
    print(json.dumps(measure(), indent=2))
