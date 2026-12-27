"""Checks performed only after the M37 inference batch has been frozen."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
import gzip
from hashlib import sha256
import json

from .boolean import checked_roles
from .components import load_library
from .edition import spec
from .evidence import canonical, check, parse
from .inference import ambiguous, prediction, reversible
from .learn_terminal import OUT, REGISTRATION, config, normalized
from .m34 import settings
from .mirror_grid import Grid
from .observer_checks import certify
from .observer_circuit import compile_device, representation
from .observer_probe import tables
from .protocol import ROOT
from .pulse import forecast, replay, trace
from .readout_machine import distinguish

FROZEN = "04e23cbc93858e7efc413a1c43027deb277ce89a6fd9d25ee6ae51a97692dbdc"
DETAILS = ROOT/"benchmarks/M37-discovery.json.gz"
SUMMARY = ROOT/"benchmarks/M37-discovery.json"


def frozen():
    raw = gzip.decompress(OUT.read_bytes())
    check(sha256(raw).hexdigest(), FROZEN)
    doc = parse(raw)
    check(doc["registration"], REGISTRATION)
    return doc["cases"]


def classify(row, expected):
    if row["failure"]:
        return {"limit": row["failure"], "exact": False}
    candidate = row["machine"]
    bad = distinguish(candidate, expected)
    if bad is None:
        if not reversible(candidate) or row["wrong_queries"]:
            raise ValueError("inconsistent exact table")
        return {"exact": True, "map": representation(candidate, expected)}
    left = prediction(candidate, bad)
    right = prediction(expected, bad)
    if left == right:
        raise ValueError("false distinction")
    return {"exact": False, "word": bad, "learned": left, "expected": right}


def check_all(blocks, cfg):
    reference = tables()
    check(sorted(blocks), sorted(reference))
    rows, probes, counts, minima = {}, defaultdict(set), {}, {}
    roles = checked_roles(load_library())
    compiled, unavailable = {}, []
    width = 0
    for view, (_, denominator) in spec("M37")["views"].items():
        totals = {str(h): Counter() for h in cfg["depths"]}
        first = Counter()
        for name in sorted(reference):
            key = name+"/"+view
            evidence, success = {}, []
            for h, meter in totals.items():
                data = blocks[name][view][h]
                result = classify(data, reference[name][view])
                evidence[h] = result
                meter["runs"] += 1
                for label in ("queries", "symbols", "requests"):
                    meter[label] += data[label]
                word = data["longest"]
                width = max(width, len(word))
                meter["longest"] = max(meter["longest"], len(word))
                meter["states"] += len(data["machine"])
                if int(h) == cfg["primary_depth"]:
                    probes[word].add((name, view))
                if "limit" in result:
                    meter["limits"] += 1
                    continue
                exact = result["exact"]
                meter["exact"] += int(exact)
                meter["fits"] += int(not data["wrong_queries"])
                meter["wrong_invertible"] += int(data["permutation"] and not exact)
                if exact:
                    success.append(h)
                else:
                    bad = result["word"]
                    probes[bad].add((name, view))
                    width = max(width, len(bad))
                    meter["longest_miss"] = max(meter["longest_miss"], len(bad))
            chosen = success[-1] if success else None
            first[success[0] if success else "none"] += 1
            code = None
            if chosen is None:
                unavailable.append(key)
            else:
                learned = blocks[name][view][chosen]["machine"]
                code = sha256(canonical([view, learned])).hexdigest()
                if code not in compiled:
                    chip = compile_device(learned, denominator, roles)
                    cert = certify(chip, roles)
                    compiled[code] = {"from": key, "h": chosen, "checks": cert,
                                      "word": [g.as_list() for g in chip.program.gates]}
            rows[key] = {"chosen": chosen, "trials": evidence, "program": code}
        counts[view] = {k: dict(v) for k, v in totals.items()}
        minima[view] = dict(first)
    return ({"counts": counts, "minima": minima, "compiled": len(compiled),
             "unresolved": unavailable, "length": width}, {"results": rows, "compiled": compiled}, probes)


def carrier(width):
    if type(width) is not int or width < 1:
        raise ValueError("expected a nonempty drive")
    t = max(2, width-5)
    grid = Grid(2, t+(t % 2), 2)
    lanes = forecast(grid, 0, 0, width)[0]
    if len(set(lanes)) != width:
        raise ArithmeticError("source repeated before the word ended")
    return grid, lanes


def source(word, lanes):
    if len(word) > len(lanes) or set(word)-{"0", "1"}:
        raise ValueError("drive outside the programmed window")
    return sum(int(x) << i for x, i in zip(word, lanes[:len(word)], strict=True))


def drive_case(grid, lanes, word, relevant, instruments, truth):
    payload = source(word, lanes)
    expected = tuple(map(int, word))
    check(forecast(grid, 0, payload, len(word))[1], expected)
    record = []
    for priority in (False, True):
        run = trace(grid, 0, payload, priority, len(word), 4, 16384)
        if run["status"] != "ok" or not run["restored"]:
            raise ValueError("failed material attempt: "+str(run["status"]))
        check(tuple(u for label, u in run["local"] if label == 0), expected)
        check(tuple(u for label, u in run["back"] if label == 0), expected[::-1])
        for key, view in sorted(relevant):
            read = replay(run["local"], run["back"], instruments[key])
            check(read["restored"], True)
            check(normalized(read["weights"][-1], view), prediction(truth[key][view], word))
        record.append({"forward": len(run["order"]), "inverse": len(run["inverse"]),
                       "other": run["other_order"], "peak": run["peak"],
                       "at": run["returns"], "bits": run["counter_bits"],
                       "directions": sha256(canonical([run["order"], run["inverse"]])).hexdigest()})
    return {"payload": payload, "priorities": record, "observations": sorted(relevant)}


def physical(width, samples):
    grid, lanes = carrier(width)
    tests = {"0"*width, "1"*width, ("01"*width)[:width], ("10"*width)[:width]}
    tests.update("0"*j+"1"+"0"*(width-j-1) for j in range(width))
    words = sorted((tests | set(samples))-{""}, key=lambda s: (len(s), s))
    instruments = {dev.key: dev for dev in settings(spec("M34")["device"])}
    reference = tables()
    record, work, checks = {}, 0, 0
    peaks = Counter()
    for i, word in enumerate(words, 1):
        case = drive_case(grid, lanes, word, samples.get(word, ()), instruments, reference)
        record[word] = case
        for row in case["priorities"]:
            work += row["forward"]
            check(row["forward"], row["inverse"])
            checks += len(case["observations"])
            for k, v in row["peak"].items():
                peaks[k] = max(peaks[k], v)
        if not i % 20:
            print("M37 drive probes", i, len(words), flush=True)
    summary = {"s": grid.s, "t": grid.t, "stations": grid.n, "sources": lanes,
               "words": len(words), "trials": 2*len(words), "terminal_checks": checks,
               "forward": work, "backward": work, "peak": dict(peaks)}
    return summary, record


def evaluate():
    cfg = config()
    summary, raw, probes = check_all(frozen(), cfg)
    print("M37 minimum depths", summary["minima"], flush=True)
    width = summary["length"]
    summary["material"], raw["material"] = physical(width, probes)
    x, y = ambiguous(width)
    check(reversible(x) and reversible(y), True)
    check(distinguish(x, y), "0"*(width+1))
    summary["ambiguity_length"] = width+1
    summary["frozen"] = FROZEN
    raw = canonical(raw)
    summary["details"] = sha256(raw).hexdigest()
    return summary, raw


def main(argv=None):
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args(argv)
    report, details = evaluate()
    if args.write:
        SUMMARY.write_text(json.dumps(report, indent=2, sort_keys=True)+"\n", encoding="utf-8")
        DETAILS.write_bytes(gzip.compress(details, mtime=0))
    check(parse(SUMMARY.read_bytes()), report)
    check(sha256(gzip.decompress(DETAILS.read_bytes())).hexdigest(), report["details"])
    print("M37 universal and physical checks complete")


if __name__ == "__main__":
    main()
