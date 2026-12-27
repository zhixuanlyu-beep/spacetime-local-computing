"""Verify M38 without importing its search, simulator, compiler or grader."""
from argparse import ArgumentParser
from collections import Counter, deque
from functools import lru_cache
import gzip
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"tools"))
from check_observer_graphs import audit, load, require
from sector_model import Bound, combined

REGISTERED = "6a50fcdddb454a31d52dcb008e9eea7171de6cedef165618eb39579c2707e542"
OUT = ROOT/"benchmarks/M38-factor.json"
RAW = ROOT/"benchmarks/M38-factor.json.gz"


def dump(data):
    return json.dumps(data, separators=(",", ":"), sort_keys=True).encode()


def fingerprint(data):
    return sha256(dump(data)).hexdigest()


def prefixes(size):
    return [bin(i)[3:] for i in range(1, size+1)]


def endpoint(table, word):
    i = 0
    for c in word:
        i = table[i][2 if c == "1" else 1]
    return tuple(table[i][0])


def disprove(first, second):
    todo = deque([(0, 0, "")])
    seen = set()
    while todo:
        a, b, w = todo.popleft()
        if (a, b) in seen:
            continue
        seen.add((a, b))
        if tuple(first[a][0]) != tuple(second[b][0]):
            return w
        todo.extend((first[a][j], second[b][j], w+str(j-1)) for j in (1, 2))
    require(len(first) == len(second) == len(seen), "all-word correspondence")
    return None


def repeated(table):
    for bit in (0, 1):
        col = [row[bit+1] for row in table]
        for dest, value in enumerate(col):
            src = col.index(value)
            if src != dest:
                return bit, src, dest
    return None


def replay(sensor, trial, name, matched, limits, lower):
    n = matched if name == "matched" else 2**(int(name[-1])+1)-1
    contexts = prefixes(n)
    answers, requests, iteration = {}, 0, 0

    def call(w):
        nonlocal requests
        requests += 1
        if len(w) > limits["length"]:
            raise OverflowError("length")
        if w not in answers:
            if len(answers) == limits["queries"]:
                raise OverflowError("queries")
            answers[w] = sensor(w)
        return answers[w]

    reason, certificate = None, None
    try:
        while True:
            queue, assigned, signatures, access, rows = [""], {}, [], [], []
            def state(w):
                obs = tuple(call(w+z) for z in contexts)
                if obs not in assigned:
                    assigned[obs] = len(access)
                    access.append(w)
                    signatures.append(obs)
                    if len(access) > limits["states"]:
                        raise OverflowError("states")
                    queue.extend((w+"0", w+"1"))
                return assigned[obs]

            # Each processed word may append two more requests to the queue.
            indices = [state(w) for w in queue]
            for i in range(len(access)):
                rows.append([list(signatures[i][0]), indices[2*i+1], indices[2*i+2]])
            issue = repeated(rows)
            if not name.startswith("adaptive") or issue is None:
                require(rows == trial["machine"] and access == trial["access"], "hypothesis")
                require((issue is None) == trial["permutation"], "candidate bijection")
                break
            if iteration == limits["refinements"]:
                raise OverflowError("refinements")
            bit, left, right = issue
            z = next(s for j, s in enumerate(contexts) if signatures[left][j] != signatures[right][j])
            a, b = access[left], access[right]
            item = trial["history"][iteration]
            iteration += 1
            require([item[k] for k in ("a", "b", "u", "z", "states")] ==
                    [a, b, bit, z, len(rows)], "split order")
            for m in range(2, limits["repeat"]+1):
                tail = str(bit)*m+z
                if call(a+tail) != call(b+tail):
                    require(m == item["power"], "nonminimal collision split")
                    contexts = sorted(set(contexts) | {tail[j:] for j in range(1, m)},
                                      key=lambda x: (len(x), x))
                    break
            else:
                raise OverflowError("repeat")
    except OverflowError as exc:
        reason = str(exc)
        if reason == "states":
            require(len(assigned) == len(access) == limits["states"]+1, "lower bound")
            witness = {"prefixes": access, "suffixes": contexts, "count": len(assigned)}
            certificate = fingerprint(witness)
            lower[certificate] = witness
    require(iteration == len(trial["history"]) and contexts == trial["suffixes"], "recorded contexts")
    require(reason == trial.get("limit"), "wrong stop")
    require(trial["requests"] == requests and trial["queries"] == len(answers), "query accounting")
    require(fingerprint(list(answers.items())) == trial["transcript"], "raw endpoint transcript")
    require(sum(map(len, answers)) == trial["symbols"], "symbol charges")
    if not reason:
        errors = [w for w, out in answers.items() if endpoint(rows, w) != out]
        require(len(errors) == trial["training_errors"], "transcript inconsistencies")
    return certificate


def validate(data, primary, guesses, limits, bounds):
    costs, witness, result = Counter(), {}, {}
    known, fresh, programs = set(), set(), set()
    choices = ("fixed3", "fixed5", "adaptive0", "adaptive1", "adaptive3", "matched")
    for cohort in ("known", "held"):
        for dev, cases in guesses[cohort].items():
            for view, trials in cases.items():
                label = dev+"/"+view
                base = primary["assignments"][label]
                try:
                    sizes, table = combined(dev, view, bounds)
                except Bound as error:
                    result[label] = {"open": str(error), "cohort": cohort}
                    continue
                key = fingerprint([view, table])
                if base["behavior"] is not None:
                    require(key == base["behavior"], "behavior ID")
                    require(dump(table) == dump(primary["reference"][dev]["tables"][view]),
                            "every old state and transition")
                    costs["primary_matches"] += 1
                else:
                    costs["closed_after_limit"] += 1
                tags = [cohort]
                if cohort == "known":
                    known.add(key)
                elif key not in known and key not in fresh:
                    fresh.add(key)
                    tags.append("novel")
                outcomes = {}
                sensor = lru_cache(None)(lambda w: endpoint(table, w))
                matched = len(trials["adaptive3"]["suffixes"])
                for strategy in choices:
                    trial = trials[strategy]
                    certificate = replay(sensor, trial, strategy, matched, limits, witness)
                    if "limit" in trial:
                        verdict = {"result": "limit", "reason": trial["limit"], "witness": certificate}
                        if certificate:
                            costs["lower_bounds"] += 1
                            require(len(table) >= bounds["witnesses"], "small exact table exceeds cap")
                    else:
                        bad = disprove(trial["machine"], table)
                        verdict = {"result": "exact"} if bad is None else {"result": "wrong", "word": bad}
                    outcomes[strategy] = verdict
                    recorded = base["grades"][strategy]
                    if recorded["result"] != "open":
                        require(recorded["result"] == verdict["result"] and
                                recorded.get("word") == verdict.get("word"), "decision")
                    costs["learners"] += 1
                    costs["queries"] += trial["queries"]
                sensor.cache_clear()
                result[label] = {**sizes, "behavior": key, "cohort": cohort, "groups": tags,
                                 "judgments": outcomes}
                if "program" in base and base["program"] not in programs:
                    program = primary["programs"][base["program"]]
                    audit(program, trials["adaptive3"]["machine"], program["denominator"])
                    programs.add(base["program"])
            if cohort == "held":
                print(dev, "complete", flush=True)
    require(programs == set(primary["programs"]), "compiler inventory")
    costs["graphs"] = len(programs)
    summary = {}
    for cohort in ("known", "held", "novel"):
        chosen = [(name, value) for name, value in result.items() if cohort in value.get("groups", ())]
        stats = {}
        for tag in choices:
            st = Counter()
            for name, entry in chosen:
                d, view = name.rsplit("/", 1)
                run = guesses[entry["cohort"]][d][view][tag]
                outcome = entry["judgments"][tag]["result"]
                st[outcome] += 1
                st["queries"] += run["queries"]
                st["symbols"] += run["symbols"]
                st["permutation_misses"] += int(outcome == "wrong" and run["permutation"])
            stats[tag] = dict(st)
        def good(tag):
            return {name for name, v in chosen if v["judgments"][tag]["result"] == "exact"}
        ok = (good("adaptive3") > good("fixed3") and good("adaptive3") >= good("fixed5")
              and all(stats["adaptive3"][k] < stats["fixed5"][k] for k in ("queries", "symbols")))
        if cohort == "known":
            for tag in choices:
                for k, v in stats[tag].items():
                    require(data["groups"][cohort]["methods"][tag].get(k, 0) == v, "known metric")
        summary[cohort] = {"count": len(chosen), "strategies": stats, "passes": ok}
    return {"groups": summary, "checks": dict(costs),
            "open": [s for s, v in result.items() if "open" in v]}, {"results": result, "witnesses": witness}


def evaluate():
    cfg = json.loads((ROOT/"experiments/m38.json").read_bytes())
    source = (ROOT/"experiments/m38_factor.json").read_bytes()
    require(sha256(source).hexdigest() == REGISTERED, "supplement protocol")
    bounds = json.loads(source)["limits"]
    report = json.loads((ROOT/"results/M38.json").read_bytes())
    data = report["result"]
    guesses = load("experiments/m38_guesses.json.gz", data["frozen"])
    primary = load("results/M38-active.json.gz", report["raw_sha256"]["M38-active.json.gz"])
    summary, raw = validate(data, primary, guesses, cfg["limits"], bounds)
    summary.update(protocol=REGISTERED, details=fingerprint(raw))
    return summary, dump(raw)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    report, proofs = evaluate()
    if args.write:
        OUT.write_text(json.dumps(report, indent=2, sort_keys=True)+"\n", encoding="utf-8")
        RAW.write_bytes(gzip.compress(proofs, mtime=0))
    require(report == json.loads(OUT.read_bytes()), "summary")
    require(proofs == gzip.decompress(RAW.read_bytes()), "lower-bound certificates")
    print("M38 audit", report["checks"])


if __name__ == "__main__":
    main()
