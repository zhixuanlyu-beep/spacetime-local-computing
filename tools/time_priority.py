"""Optional single-host M35 timing. Timings never enter the report or selectors."""
import argparse
import gzip
from hashlib import sha256
import json
from pathlib import Path
import platform
import sys
from time import perf_counter_ns, process_time_ns

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from stlocal.edition import spec
from stlocal.evidence import canonical
from stlocal.logic import bit_rows
from stlocal.native_search import probe
from stlocal.ranking import candidates, digest, ordering, strategies


def timed(fun, *args):
    wall, cpu = perf_counter_ns(), process_time_ns()
    result = fun(*args)
    return result, [perf_counter_ns()-wall, process_time_ns()-cpu]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="write the timing summary to this path")
    parser.add_argument("--samples", type=Path, help="save raw width-four outcomes for independent checks")
    args = parser.parse_args()
    inputs = tuple(bit_rows(5))
    limits = spec("M27")["limits"]
    config = spec("M35")
    samples, summary = {}, {}
    for mode in config["modes"]:
        for engine in [*config["engines"], "reversible"]:
            items, setup = timed(candidates, 4, mode, engine)
            ids = list(range(1, len(items)+1))
            plans = {}
            for label in strategies(engine):
                seq, timing = timed(ordering, items, 4, mode, label)
                if sorted(seq) != ids:
                    raise ArithmeticError("order is not a permutation")
                plans[label] = timing
            rows, runtime = timed(lambda: [probe(4, tree, engine, mode, inputs, limits) for tree in items])
            key = mode+"/"+engine
            samples[key] = rows
            summary[key] = {"enumerate": setup, "order": plans, "probe": runtime, "size": len(rows),
                            "syntax": digest(items, engine), "outcomes": sha256(canonical(rows)).hexdigest()}
            print(key, len(rows), runtime, flush=True)
    data = {"width": 4, "machine": platform.machine(), "python": platform.python_version(),
            "system": platform.system(), "units": ["elapsed_ns", "process_ns"], "panels": summary,
            "scope": "One pass. Host load uncontrolled. Each probe is paid once in original order. "
                     "Construction, ranking and full probing timed separately. Service excluded."}
    if args.output:
        args.output.write_text(json.dumps(data, sort_keys=True, indent=2)+"\n", encoding="utf-8")
    if args.samples:
        args.samples.write_bytes(gzip.compress(canonical(samples), mtime=0))


if __name__ == "__main__":
    main()
