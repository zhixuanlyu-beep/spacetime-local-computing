"""M47 optional local timing. Prices and replay do not depend on the machine."""
from argparse import ArgumentParser
import json
from pathlib import Path
import platform
from statistics import median
import sys
from time import perf_counter_ns, process_time_ns

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from stlocal.boolean import checked_roles
from stlocal.components import load_library
from stlocal.edition import spec
from stlocal.evidence import check
from stlocal.m39 import seal
from stlocal.m40 import exported
from stlocal.rail_compile import compile_readout
from stlocal.rail_polynomial import fit
from stlocal.rail_recode import variants
from stlocal.rail_study import PROTOCOL, RAW, binding
from stlocal.signed_circuit import compile_graph
from stlocal.signed_support import STYLES


def code_id(graph):
    return seal([graph.program.width, graph.program.scratch,
                 [g.as_list() for g in graph.program.gates]])


def time_all():
    import gzip

    binding()
    base = exported("M42", "M42-switches.json.gz")["cases"]
    trial = exported("M47", "M47-readout.json.gz")["cases"]
    supplement = json.loads(gzip.decompress(RAW.read_bytes()))["cases"]
    roles, limits = checked_roles(load_library()), spec("M47")["limits"]
    styles = ("original", *STYLES, "recode_simplex", "recode_reachable")
    times = {s: [] for s in styles}
    for i in range(3):
        for style in styles[i:]+styles[:i]:
            series = []
            for key, source in sorted(base.items()):
                basis, den = source["basis"], source["output_den"]
                fit.cache_clear()
                wall = perf_counter_ns()
                cpu = process_time_ns()
                if style == "original":
                    output = {"original": compile_graph(basis, den, den, roles)}
                elif style in STYLES:
                    output = {style: compile_readout(basis, den, style, limits, roles).graph}
                else:
                    name = style.removeprefix("recode_")
                    result = variants(basis, den, name, limits, roles)
                    output = {cap: chosen.graph for cap, chosen in result.items()}
                time = [perf_counter_ns()-wall, process_time_ns()-cpu]
                if style == "original":
                    want = {style: source["hardware"]["graph"]}
                elif style in STYLES:
                    want = {style: trial[key]["hardware"][style]["graph"]}
                else:
                    want = {k: supplement[key][name][k]["hardware"]["graph"] for k in result}
                check({k: code_id(g) for k, g in output.items()}, want)
                series.append(time)
                del output
                if style.startswith("recode_"):
                    del result
            totals = [sum(row[j] for row in series) for j in (0, 1)]
            times[style].append({"each": series, "total": totals})
            print(i+1, style, totals, flush=True)
    report = {s: [median(row["total"][j] for row in rows) for j in (0, 1)] for s, rows in times.items()}
    return {"protocol": PROTOCOL, "machine": platform.machine(), "python": platform.python_version(),
            "os": platform.system(), "cases": sorted(base), "units": ["wall_ns", "cpu_ns"],
            "samples": times, "median_per_batch": report,
            "scope": "Three passes in rotating order. Each compiler begins from the same signed data. "
                     "Interpolation cache cleared before each compilation. Recode returns both caps. "
                     "Loading, digest checks and grading excluded. Host load uncontrolled."}


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    config = parser.parse_args()
    measured = time_all()
    if config.output:
        config.output.write_text(json.dumps(measured, sort_keys=True, indent=2)+"\n", encoding="utf-8")
    print(measured["median_per_batch"])
