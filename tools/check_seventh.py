"""Offline Git-free evidence bridge for the seventh report, independent of the panel builders."""
from collections import Counter
from fractions import Fraction as Q
import gzip
from hashlib import sha256
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def require(valid, detail):
    if not valid:
        raise ValueError(f"seventh report mismatch: {detail}")


def raw(name):
    b = (ROOT/name).read_bytes()
    return gzip.decompress(b) if name.endswith(".gz") else b


def data(name):
    return json.loads(raw(name))


def point(m, k):
    a, b, x, y, d = m
    return Q(a+b+2*(x, -y, -x, y)[k], 2*d)


def audit():
    ledger = data("experiments/m58.json")["inventory"]
    for name, pin in ledger.items():
        require(sha256(raw(name)).hexdigest() == pin["sha256"], name)
    root = data("results/M58.json")
    part = "M58-observatory.json.gz"
    payload = raw("results/"+part)
    require(sha256(payload).hexdigest() == root["raw_sha256"][part], "payload")
    obj = json.loads(payload)
    lab = obj["book"]
    html = (ROOT/"docs/observatory.html").read_text()
    embedded = html.split('<script id="materials" type="application/json">', 1)[1].split("</script>", 1)[0]
    require(json.loads(embedded) == lab, "published panels")
    first = data("benchmarks/M52-first.json")
    responsive = sum(len({point(stages[0][0], k) for k in range(4)}) > 1
                     for _, _, views in lab["record"].values() for stages in views.values())
    require(responsive == first["responses"]["zero"] == 88, "first signal")
    histories = sum(len(item[5]) for _, views, _ in lab["history"].values()
                    for rows in views.values() for item in rows)
    require(histories == data("benchmarks/M53-return.json")["counts"]["nonzero"] == 13080,
            "history supports")
    cuts = data("benchmarks/M54-splice.json")["cuts"]
    require(cuts["base"]["left"]["changed_probability"] == 265, "intervention counts")
    for instruction in data("experiments/m58_observations.json")["trials"]:
        item = lab["feedback"]["pins"][instruction["key"]]
        pairs = item["shifted"]["base"]
        def read(j):
            return [str(point(v[1][j-1][0], instruction["phase"])) for v in pairs]
        first_change = next(j for j in range(1, 16) if len(set(read(j))) > 1)
        require(first_change == instruction["first_change"] and read(8) == instruction["at_eight"]
                and read(first_change) == instruction["at_change"], instruction["key"])
    topic = lab["identify"]
    signatures = list(zip(*topic["table"].values(), strict=True))
    require(len(signatures) == 120 and len(set(signatures)) == 96, "question classes")
    cover = data("benchmarks/M55-cover.json.gz")
    require([cover["preparations"], cover["visits"]] == [29, 270], "fixed interrogation")
    policies = data("benchmarks/M55-adaptive.json.gz")["policies"]
    frontier = sorted((p["questions"], p["visits"]) for p in policies)
    require(frontier == [(9, 58), (10, 43), (11, 42)], "adaptive frontier")
    shots = data("benchmarks/M55-shots.json")
    for n, minimum in zip((9, 10, 11), (912, 921, 927), strict=True):
        case = shots["policies"][str(n)]
        require(case["minimum"]["n"] == minimum and case["excluded"] == minimum-1
                and 100*case["minimum"]["lower"] >= 99*shots["unit"], "sample thresholds")
    require(100*shots["policies"]["9"]["next"]["upper"] < 99*shots["unit"], "rounding reversal")
    svc = data("benchmarks/M56-wiring.json.gz")
    original = data("results/M56-contracts.json.gz")
    billed = 0
    for pos, item in lab["wiring"]["samples"].items():
        for engine, rec in item["cases"].items():
            for consumer in ("left", "right"):
                for v, measurement in zip(rec[consumer], (original[engine]["services"][pos][consumer],
                                                          svc[engine]["cases"][pos][consumer]), strict=True):
                    require(v == [measurement["bad"], measurement["trials"]], "wiring")
                    billed += sum(map(len, v[1]))
    require(billed == 7680, "independent wiring calls")
    rates = data("benchmarks/M57-price.json.gz")
    spec = lab["pricing"]
    totals = Counter()
    for block, tables in spec["grid"].items():
        known = rates["games"][block]
        for name, rows in tables.items():
            for label, row in zip(spec["labels"], rows, strict=True):
                if label.startswith("shortest:"):
                    margin = row[0]+row[1]-min(x+y for x, y, *_ in rows)
                    j = known["actions"].index(label.split(":")[1])
                    k = known["futures"].index(name)
                    require(margin == known["regret"][j][k], "regret")
            totals[spec["labels"][min(range(len(rows)), key=lambda i: sum(rows[i][:2]))]] += 1
        require(obj["audit"]["pricing"]["guarantees"][block]["minimum"] ==
                known["deterministic"], "precommitment")
    require(totals == {"shortest:one": 45, "shortest:lru": 43, "shortest:gap": 43,
                       "shortest:cold": 31}, "pricing counts")
    return dict(files=len(ledger), histories=histories, calls=billed, classes=len(set(signatures)),
                conditions=sum(totals.values()))


if __name__ == "__main__":
    print("M58 supplementary alignment", audit())
