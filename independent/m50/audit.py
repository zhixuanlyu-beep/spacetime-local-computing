"""Independent M50 audit. Uses only Python's standard library and published inputs."""
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from stlocal.online_billing import check_inputs, invoice, tasks


def read(name):
    return json.loads((HERE / (name + ".json")).read_bytes())


CFG = read("protocol")


def check(ok, msg):
    if not ok:
        raise ValueError(str(msg))


def load():
    data = gzip.decompress((ROOT / CFG["input"]).read_bytes())
    pre = (ROOT / CFG["prefix"]).read_bytes()
    for raw, key in [(data, "uncompressed_sha256"), (pre, "prefix_sha256")]:
        check(hashlib.sha256(raw).hexdigest() == CFG[key], key)
    return json.loads(data), json.loads(pre)


def main():
    archive, prefix = load()
    total, more = Counter(), Counter()
    for cohort in CFG["cohorts"]:
        raw = archive[cohort]
        check_inputs(raw)
        panels = {w: read(cohort + "-" + w) for w in CFG["workloads"]}
        extra = read("extra-"+cohort)
        for w, items in panels.items():
            items.extend(extra[w])
        for w in ("shuffled", "revisit"):
            panels[w] = extra[w]
        for name in CFG["layouts"]:
            stock, tables = tasks(raw, prefix["prefix"][cohort], name)
            memo = {}
            fronts = {}
            for w, group in panels.items():
                observed = set()
                for row in group:
                    if row["name"] != name:
                        continue
                    result = invoice(name, row["cap"], row["rule"], row["ban"], w, stock, tables, memo)
                    check(result == row, (name, w, row["rule"], row["cap"],
                                          {k: (result[k], row.get(k)) for k in result if result[k] != row.get(k)}))
                    key = (row["cap"], row["rule"], row["ban"])
                    check(key not in observed, "duplicate run")
                    observed.add(key)
                    check(fronts.setdefault(key, row["front"]) == row["front"], "prefix")
                    counts = more if row["rule"] == "gap" or w not in CFG["workloads"] else total
                    counts["runs"] += 1
                    counts["calls"] += row["calls"]
                    counts["hits"] += row["hits"]
                    counts["gates"] += row["execution"]
                check(len(observed) == len(fronts), "missing run")
        print("verified", cohort, flush=True)
    expected = read("results")["totals"]
    check(all(total[k] == expected[k] for k in total) and total["runs"] == 1998, total)
    expected2 = read("extra-results")["extra"]
    check(all(more[k] == expected2[k] for k in more) and more["runs"] == 2052, more)
    print(dict(total), dict(more))


if __name__ == "__main__":
    main()
