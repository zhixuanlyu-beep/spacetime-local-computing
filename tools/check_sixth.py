"""Check the complete M51 inventory and align the independent panels, no Git needed."""
from collections import Counter
import gzip
from hashlib import sha256
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from stlocal.edition import spec
from stlocal.evidence import canonical, check, parse, path_for


def read(name):
    data = (ROOT/name).read_bytes()
    return gzip.decompress(data) if name.endswith(".gz") else data


def inventory(cfg):
    counts = Counter()
    for name, row in cfg["inventory"].items():
        key = row["stage"]
        if sha256(read(name)).hexdigest() != row["sha256"]:
            raise ValueError(f"unexpected M51 inventory content: {name}")
        counts[key] += 1
    return counts


def independent():
    """Compare each instrument's totals, including the two different cost conventions."""
    def report(name):
        return parse(read("benchmarks/"+name+".json"))

    def js(n, name):
        return parse(read(f"independent/m{n}/{name}.json"))

    overlap = report("M45-overlap")
    check([len(overlap["tables"]), overlap["sample_checks"]], [72, 82944])
    issuer = report("M46-local")["larger"]
    check([issuer[k] for k in ("runs", "other_inverse", "different_work")], [320, 320, 80])
    recoded = report("M47-recode")["groups"]["all"]["reachable"]["same"]
    price = sum(recoded["parts"].values())
    check(price, recoded["comparison"]["cache"]["candidate"]["gates"])
    magnitude = report("M48-magnitudes")["groups"]["finite"]["binary24"]["deployed"]
    check([magnitude["count"], magnitude["wins"], magnitude["candidate"]["gates"]], [48, 48, 17118])

    tails = report("M49-tails")["groups"]
    pair = report("M49-cross")
    physical = js(49, "results")
    failures, n = 0, 0
    for key, item in physical.items():
        check(sorted(item["singleFails"]), sorted(item["streamFails"]))
        failed = len(item["streamFails"])
        entry = pair["interfaces"][key]
        check([entry["checked"], entry["failed"]], [item["candidates"], failed])
        check(tails["raw/"+key]["counts"]["single_stream"], item["candidates"]-failed)
        n += item["candidates"]
        failures += failed
    check([n, failures], [2740, 295])
    selectors = {(r["compiler"], r["lane_cost"]): r["delivered"]
                 for r in pair["selector_prices"] if r["rule"] == "variables"}
    check([selectors["scratch", True], selectors["direct", False]], [137, 141])

    p = spec("M50")
    check(js(50, "protocol"), p["primary"])
    check(js(50, "challenge"), p["stress"])
    raw = {}
    for c in p["primary"]["cohorts"]:
        extra = js(50, "extra-"+c)
        for w, supplement in extra.items():
            rows = (js(50, c+"-"+w) if w in p["primary"]["workloads"] else []) + supplement
            raw[f"{c}/{w}"] = sorted(rows, key=lambda r: (r["name"], r["cap"], r["rule"], r["ban"]))
    check(sha256(canonical(raw)).hexdigest(), p["receipts_sha256"])
    check(raw, parse(read("results/M50-online.json.gz")))
    return {"M47_later_gates": price, "M49_failures": failures,
            "M50_matching_bills": sum(map(len, raw.values()))}


def main():
    cfg = spec("M51")
    counts = inventory(cfg)
    result = independent()
    summary = parse(path_for("M51").read_bytes())["result"]["coverage"]
    check(sum(counts.values()), sum(summary["inventory"].values()))
    check(result["M50_matching_bills"], summary["receipts"])
    print("M51 supplements and independent panels verified", dict(counts), result)


if __name__ == "__main__":
    main()
