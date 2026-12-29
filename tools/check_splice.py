"""Independent single-pair intervention and unforced/forced consistency audit."""
from collections import Counter
import gzip
from hashlib import sha256
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"tools"))
from check_feedback import predict


def numerator(row, phi):
    u, v, x, y, d = row
    return u+v+2*(x, -y, -x, y)[phi], 2*d


def compare(main, records, cfg, controls):
    g = cfg["geometry"]
    keys = {f"{r['s']}/{r['t']}/{w}/{x}" for r in g["rings"] for w in r["words"] for x in r["sites"]}
    prepares = {f"{clock}/{q}" for clock in g["clocks"] for q in g["q"]}
    if set(records) != keys:
        raise ValueError("incomplete intervention geometry")
    counts = Counter()
    for key, device in records.items():
        config = tuple(map(int, key.split("/")))
        if set(device) != prepares:
            raise ValueError("incomplete intervention preparation")
        for preparation, variants in device.items():
            clock, q = preparation.split("/")
            if set(variants) != set(controls):
                raise ValueError("incomplete intervention")
            for control, pair in variants.items():
                regular = main[key]["effects"][preparation][control]
                if len(pair) != 2:
                    raise ValueError("missing alternative")
                for pin, records_here in enumerate(pair):
                    got = predict(*config, clock, int(q), control, g["pairs"], pin)
                    if got != records_here:
                        raise ValueError(("different intervention effect", key, preparation, control, pin))
                    counts["runs"] += 1
                    counts["effects"] += sum(len(v) for series in got.values() for v in series)
                for phi in range(4):
                    a, b = numerator(regular["pairs"][0]["chord"], phi)
                    if a not in (0, b):
                        continue
                    # Fixing a deterministic branch to its actual value cannot
                    # change any later probability of the same preparation.
                    pin = int(a == b)
                    counts["deterministic_inputs"] += 1
                    for group in regular:
                        for x, y in zip(regular[group], pair[pin][group], strict=True):
                            for name, row in x.items():
                                r, s = numerator(row, phi)
                                u, v = numerator(y[name], phi)
                                if r*v != u*s:
                                    raise ValueError(("inconsistent intervention", key, name, phi))
                                counts["consistent"] += 1
    return dict(counts)


def main():
    cfg = json.loads((ROOT/"experiments/m54.json").read_bytes())
    controls = json.loads((ROOT/"experiments/m54_splice.json").read_bytes())["controls"]
    main = json.loads(gzip.decompress((ROOT/"results/M54-feedback.json.gz").read_bytes()))
    data = gzip.decompress((ROOT/"benchmarks/M54-splice.json.gz").read_bytes())
    report = json.loads((ROOT/"benchmarks/M54-splice.json").read_bytes())
    if sha256(data).hexdigest() != report["raw_sha256"]:
        raise ValueError("incorrect intervention archive")
    print("M54 independent intervention check OK", compare(main["cases"], json.loads(data), cfg, controls))


if __name__ == "__main__":
    main()
