"""Verify selection, repair accounting and independently replay failed M49 IC cells."""
from collections import Counter
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/"tools"), str(ROOT)]
from check_cells import alternative
from check_native import match, matchings
from check_observer_graphs import load, require
from delivery_oracle import digest, tapes
from stlocal.delivery_chain import ChainIC

STREAMS = json.loads((ROOT/"experiments/m49_successor.json").read_text())["streams"]
ERRORS = {"G": "garbage or wrong cell accounting", "A": "missing or aliased output",
          "U": "undecodable IC output", "B": "residual bare cycle"}


@lru_cache(maxsize=256)
def expected(truth, label):
    data, _ = tapes(STREAMS if label == "service" else [[x] for x in range(16)], truth)
    return digest(data), data


def check_trial(mode, engine, core, data, totals):
    for label in ("validation", "service"):
        record = data[label]
        digest_ideal, pairs = expected(data["truth"], label)
        match(record["loads_per_order"], len(pairs))
        for trip in record["orders"].values():
            match(trip["outputs"] == digest_ideal, trip["witness"] is None)
            match(not (trip["wrong"] or trip["bad_return"] or trip["missing"]), trip["witness"] is None)
            match(trip["charges"]["forward_loads"], len(pairs))
            match(trip["charges"].get("reverse_loads", 0), len(pairs)-len(trip["missing"]))
        match(record["passed"], all(not item["witness"] for item in record["orders"].values()))
        # Check the first stored counterexample with a different matching algorithm.
        witness = record["orders"]["fifo"]["witness"]
        if witness is None:
            continue
        target, start = pairs[witness["index"]]
        match([witness["expected"], witness["input"]], [target, start])
        run, inverse = [ChainIC(4, core, engine[-1], mode, record["length"], v)
                        for v in (False, True)]
        end = alternative(run, start, 40000, 20000)
        back = alternative(inverse, end, 40000, 20000) if isinstance(end, list) else None
        out = ERRORS.get(end, end) if isinstance(end, str) else end
        recovered = ERRORS.get(back, back) if isinstance(back, str) else back
        match([out, recovered], [witness["output"], witness["recovered"]])
        require(out != target or recovered != start, "no failure")
        totals["replayed"] += 1


def main():
    src = (ROOT/"experiments/m49_tails.json").read_bytes()
    cfg = json.loads(src)
    prior = load("results/M35-orders.json.gz", cfg["M35_archive"])
    info = json.loads((ROOT/"benchmarks/M49-tails.json").read_bytes())
    match(info["protocol"], sha256(src).hexdigest())
    panels = load("benchmarks/M49-tails.json.gz", info["raw_sha256"])
    prefix = load("results/M49-delivery.json.gz", cfg["M49_archive"])["groups"]
    totals = Counter()
    for key, group in panels.items():
        _, mode, engine = key.split("/")
        old = prior["4/"+mode+"/"+engine]
        live = {str(i): t for i, t in enumerate(old["rows"], 1) if t[0] is not None}
        match(sorted(live), sorted(group))
        zero = 4+int(mode == "direct")
        cores = list(matchings(zero+2))
        counts = Counter()
        for ident, entry in group.items():
            totals["successful_alone"] += 1
            item = entry["original"]
            match(entry["probe"], live[ident])
            match(entry["old"], old["services"].get(ident, {}).get("failed"))
            if ident in prefix[key]["tested"]:
                match(item, prefix[key]["tested"][ident])
            tree = cores[int(ident)-1]
            check_trial(mode, engine, tree, item, totals)
            a, b = item["validation"]["passed"], item["service"]["passed"]
            status = ("single" if a else "no_single")+("_stream" if b else "_no_stream")
            counts[status] += 1
            if entry["old"] is not None:
                counts[("old_failed_" if entry["old"] else "old_passed_")+status] += 1
            match("adapter" in entry, not (a and b))
            if a and b:
                continue
            adapter = entry["adapter"]
            menu = [1, 0, zero+1, zero]
            wrapped = [1, 1, tree, menu if engine == "IC-S" else [1, 0, menu, None]]
            match(wrapped, adapter["tree"])
            repaired = adapter["result"]
            match(repaired["truth"], item["truth"])
            check_trial(mode, engine, wrapped, repaired, totals)
            iso = adapter["probe"][0] == item["truth"]
            ok = iso and repaired["validation"]["passed"] and repaired["service"]["passed"]
            match(ok, adapter["fixed"])
            counts["repaired"] += int(ok)
            counts["normalized_isolated"] += int(iso)
            totals.update(failures=1, fixed=int(ok))
        match(dict(counts), info["groups"][key]["counts"])
        print("verified", key, len(group), flush=True)
    print("M49 tails OK", dict(totals))


if __name__ == "__main__":
    main()
