"""M70. Rebuild all calibration alphabets and eligibility without the learner."""
from collections import Counter
import gzip
from hashlib import sha256
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def need(condition, problem):
    if not condition:
        raise ValueError(problem)


def read(path, digest=None):
    content = (ROOT/path).read_bytes()
    if path.endswith(".gz"):
        content = gzip.decompress(content)
    if digest is not None:
        need(sha256(content).hexdigest() == digest, path)
    return json.loads(content)


def analyze(n, mask, taps):
    """For binary-linear observations, look for collisions with the all-zero word."""
    lost = (1 << n)-1-mask
    seen = (mask ^ 1) | 1 << n
    bins = [sum(1 << i for i in range(j, n+1, 3)) for j in (1, 2, 3)]
    a, b, c = bins
    x, y = (sum(1 << t for t in positions) for positions in (taps, (2, 4, 6)))
    possible, pairs = [True]*4, set()
    e = lost
    while True:
        bits = seen & ((e << 1) ^ (e >> 1))
        p, label = e.bit_count() % 2, (e >> 1) & 1
        code = (p*16+((bits & a).bit_count()%2)*8+((bits & b).bit_count()%2)*4+
                ((bits & c).bit_count()%2)*2+label)
        pairs.add(code)
        if label and not p:
            if code == 1:
                possible[0] = False
            if not bits & x:
                possible[1] = False
            if not bits & y:
                possible[2] = False
            if not bits:
                possible[3] = False
        if not e:
            return sorted(pairs), possible, 1 << lost.bit_count()
        e = (e-1) & lost


def audit():
    report = read("results/M70.json")
    name = "M70-signs.json.gz"
    primary = read("results/"+name, report["raw_sha256"][name])
    scan = read("benchmarks/M70-scan.json")
    tests = read("benchmarks/M70-scan.json.gz", scan["sha256"])
    lookup = read("experiments/m70_solo.json.gz", report["result"]["independent"])
    stats = Counter()
    for group, cases in tests["cases"].items():
        for key, device in cases.items():
            n, mask = map(int, key.split("/"))
            pairs, eligible, terms = analyze(n, mask, scan["selected"])
            need(eligible == device["ok"] and device["words"] == terms, (key, "observations"))
            stats.update(layouts=1, hidden_words=terms)
            if group == "holdout":
                continue
            data = primary["instruments"][key]
            shots = data["calibration"]["shots"]
            need(sorted(set(shots)) == pairs == data["device"]["pairs"], (key, "support"))
            need(shots[-1] not in shots[:-1], "extra calibration")
            profile = primary["groups"][data["group"]]
            need(profile["pairs"] == pairs and eligible[0] == bool(profile["fits"]), "domain")
            stats["shots"] += len(shots)
    for profile in primary["groups"].values():
        pairs = profile["pairs"]
        table = {v >> 1: v & 1 for v in pairs}
        for engine, programs in lookup["engines"].items():
            verdicts = []
            for src, actual in zip(programs, primary["service"][engine], strict=True):
                ok = all(src["solo"]["truth"] >> (w//2) & 1 == w % 2 for w in pairs)
                valid = ok and not any(row["bad"] >> (2*x) & 3 for x in table for row in actual.values())
                verdicts.append((ok, valid))
            logs = profile["controllers"][engine]
            need(verdicts == [(row["match"], row.get("usable", False))
                              for row in logs["trials"]], (engine, "service support"))
            for policy, solution in logs["primary"].items():
                for order, bill in zip([range(45)]+primary["orders"],
                                       [[solution["bill"]["tickets"], solution["first"],
                                         solution["accepted"]]]+logs["shuffle"][policy], strict=True):
                    allowed = [i for i in order if ("fit" not in policy or verdicts[i][0])
                               and ("typed" not in policy or lookup["order"][i][1] == "typed")]
                    initial, final = (next((i for i in allowed if verdicts[i][t]), None)
                                      for t in (0, 1))
                    cost = len(allowed) if final is None else allowed.index(final)+1
                    need(bill == [cost, initial, final], (engine, "incorrect trial price"))
                    stats["decisions"] += 1
    return dict(stats)


if __name__ == "__main__":
    print("M70 independent decisions", audit())
