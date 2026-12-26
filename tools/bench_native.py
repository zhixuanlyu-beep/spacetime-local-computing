"""One host observation; not a deterministic checkpoint or a cross-engine speed test."""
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
from stlocal.evidence import canonical, check, parse, path_for
from stlocal.m27 import campaign


def main():
    marks, samples = {}, {}

    def sample(panel, engine, edge):
        now = perf_counter_ns(), process_time_ns()
        key = panel+"/"+engine
        if edge != "start":
            previous = marks[key]
            samples.setdefault(key, {})[edge] = {
                "elapsed_ns": now[0]-previous[0], "process_ns": now[1]-previous[1]}
        marks[key] = now
        print(key, edge, file=sys.stderr, flush=True)

    summary, raw = campaign(spec("M27"), sample)
    saved = parse(path_for("M27").read_bytes())
    check(summary, saved["result"])
    archive = gzip.decompress((ROOT/"results/M27-native.json.gz").read_bytes())
    check(sha256(archive).hexdigest(), saved["raw_sha256"]["M27-native.json.gz"])
    if canonical(raw) != archive:
        raise ValueError("timed populations differ from released ones")
    print(json.dumps({"scope": "one sequential run, includes construction and in-loop audits",
                      "protocol": saved["protocol"], "raw_sha256": saved["raw_sha256"],
                      "python": platform.python_version(), "runtime": platform.python_implementation(),
                      "machine": platform.machine(), "system": platform.system(),
                      "observed": samples}, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
