"""M65. A compact transcript for every learned readout and held-out check."""
from collections import Counter

from .access_fringe import fringes
from .access_law import interval
from .edition import spec
from .evidence import check
from .m64 import lessons
from .readout_gates import plan
from .readout_search import certificate, correct, parity


def readouts(raw, result):
    cfg = spec("M64")
    learned = lessons(cfg, None)
    trials = {}
    scopes = list(cfg["access"])
    counts, costs = Counter(), Counter()
    fringe, totals = fringes(cfg, learned, raw["source"], cuts=())
    for key, task in learned["tasks"].items():
        r, u, m = map(int, key.split("/"))
        matched = raw["source"]["train"][f"{r}/{u}"]
        pair = [entry["reads"][m-1]["vector"] for entry in matched]
        next_d = [entry["reads"][m]["p2"] for entry in matched]
        invisible = m % interval(r, u) == 0
        check(next_d, [0, 2] if invisible else [1, 1])
        check(task["next"], next_d)
        selection = {}
        for scope in scopes:
            records = task["lessons"][scope]
            cert = certificate(pair, r, scope, m)
            check(cert, records["certificate"])
            if scope == "local":
                check(invisible, cert["access"] == "identical")
            row = {}
            for n, choice in records["runs"].items():
                word = choice["answer"]
                ok = correct(pair, word)
                check(ok, choice["certified"])
                counts["decisions"] += 1
                prediction = None
                if word:
                    predicted = [parity(state, word[0]) for state in pair]
                    prediction = [2-p if word[1] else p for p in predicted]
                    if n == "exact":
                        check(ok, True)
                        program = plan(*word)
                        check(raw["programs"][word[0]+"/"+str(word[1])], program)
                        costs[scope] += len(program["gates"])
                row[n] = [word, ok, choice["preparations"], choice["permits"], choice["probe_gates"],
                          prediction]
            row["access"] = cert["access"]
            selection[scope] = row
        samples = [entry["reads"][m-1]["p2"] for entry in matched]
        trials[key] = {"next": next_d, "current": samples, "select": selection,
                       "fringe": [v for v in fringe[key]["trials"] if v["offset"]]}
        counts.update(cuts=1, hidden=int(invisible))
    for method in scopes:
        check(costs[method], result["results"]["train"]["access"][method]["gates"])
    for name, layout in cfg["layouts"].items():
        for key, record in raw["scores"][name].items():
            r, k, m = map(int, key.split("/"))
            u = k*int(layout[-1][-1])
            base = trials[f"{r}/{u}/{m}"]
            check(record["u"], u)
            pair = raw["source"][name][f"{r}/{k}"]
            check([v["reads"][m-1]["p2"] for v in pair], base["current"])
            check([v["reads"][m]["p2"] for v in pair], base["next"])
            check([v["reads"][24]["p2"] for v in pair], [0, 2])
            states = [v["reads"][m-1]["vector"] for v in pair]
            for method, saved in record["models"].items():
                program = base["select"][method]
                check(saved["certificate"][0], program["access"])
                check(saved["correct"], program["exact"][1])
                for n in ("exact", "4", "8", "16"):
                    word, verdict, _, _, _, forecast = program[n]
                    check(correct(states, word), verdict)
                    if word:
                        probs = [parity(v, word[0]) for v in states]
                        check([2-p if word[1] else p for p in probs], forecast)
                    counts["predictions"] += 1
                if name != "train" and method == "local":
                    counts.update(held_out=1, delivered=int(saved["correct"] is True))
    return (dict(tasks=trials, layouts=cfg["layouts"], scopes=scopes, programs=raw["programs"]),
            dict(counts=dict(counts), fringe=totals, costs=dict(costs)))
