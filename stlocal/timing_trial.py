"""M67 extra clock audit and all shifted loadings."""
import argparse
from collections import Counter
import gzip
from hashlib import sha256
import json

from .evidence import canonical, check, parse
from .protocol import ROOT
from .reader_bank import Bank, assemble, library, tape_shift
from .reader_dynamics import run
from .reader_timing import COUNTERS, assess

REGISTRATION = "d76081ef5848e61412c4fa7a0132519d75e4ffb559213831bf4bbc620175a652"


def timing_tests(bank):
    controls = {kind: assess(kind, bank) for kind in COUNTERS}
    base = controls["individual"]
    for kind, trial in controls.items():
        check(trial["signals"], base["signals"])
    check(base["bill"]["forward"], bank.costs()["steps"])
    check(base["bill"]["ports"], bank.costs()["data_port_uses"])
    return controls


def offsets(bank, data):
    tape = bank.table
    outcomes, totals = {}, []
    for phase in range(24):
        station = Bank(3, tape, bank.lanes)
        counts = Counter()
        for u in range(4):
            for a in (0, 1):
                records, total = run(station, u, a, 0, 48, verify=not phase)
                if phase < 2:
                    key = ("early" if phase else "shared")+f"/{u}/{a}/0"
                    check(records, data[key])
                misses = [item["m"] for item in records if item.get("action") is False]
                wrong = [item["m"] for item in records if not item["exact"]]
                final = records[-1]
                outcomes[f"{phase}/{u}/{a}"] = {"misses": misses, "wrong": wrong,
                                               "end": final["exact"], "final_z": final["z"]}
                counts.update(requested=total["calls"], passed=total["exact_actions"],
                              runs=1, mistakes=int(bool(misses)), exact_end=int(final["exact"]),
                              same_z=int(final["z"] == [0, 1]),
                              recovered=int(bool(misses) and final["exact"]))
        totals.append(dict(counts))
        tape = tape_shift(tape)
    check(tape, bank.table)
    for u in range(4):
        for a in (0, 1):
            check(run(bank, u, a, 1, 48)[0], data[f"shared/{u}/{a}/1"])
    return outcomes, totals


def build():
    registration = (ROOT/"experiments/m67_timing.json").read_bytes()
    check(sha256(registration).hexdigest(), REGISTRATION)
    raw = gzip.decompress((ROOT/"results/M67-station.json.gz").read_bytes())
    cfg = parse(registration)
    check(sha256(raw).hexdigest(), cfg["primary"])
    data = parse(raw)
    bank = assemble(3, {x["scope"][0]+1: x["tree"] for x in library()["whole"]})
    check(bank.lanes, data["banks"]["shared"]["paths"])
    clocks = timing_tests(bank)
    trials, costs = offsets(bank, data["logical"])
    checks = {"aligned": 16, "orbits": len(clocks), "phases": 24,
              "offsets_with_errors": sum(int(bool(x["mistakes"])) for x in costs[1:]),
              "end_hides_error": sum(x["recovered"] for x in costs)}
    summary = {"registration": REGISTRATION, "primary": cfg["primary"], "checks": checks,
               "implementations": {k: {s: t[s] for s in ("bill", "other")} for k, t in clocks.items()},
               "shifts": costs}
    return summary, {"clocks": clocks, "shifts": trials}


SUMMARY = ROOT/"benchmarks/M67-timing.json"
RAW = ROOT/"benchmarks/M67-timing.json.gz"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    summary, data = build()
    content = canonical(data)
    summary["sha256"] = sha256(content).hexdigest()
    if args.write:
        SUMMARY.write_text(json.dumps(summary, indent=2, sort_keys=True)+"\n", encoding="utf-8")
        RAW.write_bytes(gzip.compress(content, mtime=0))
    else:
        check(parse(SUMMARY.read_bytes()), summary)
        if content != gzip.decompress(RAW.read_bytes()):
            raise ValueError("M67-timing records changed")
    print("M67-timing verified", summary["checks"])


if __name__ == "__main__":
    main()
