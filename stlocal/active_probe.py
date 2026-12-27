"""Re-ask a single M38 learner's questions and inspect an optional state lower bound."""
import argparse
import gzip
from hashlib import sha256
import json

from .active import learn
from .active_batch import conditions, sensor
from .edition import spec
from .evidence import canonical, check, parse, path_for
from .learn_terminal import normalized
from .m38 import archive
from .protocol import ROOT


def diagnose(name, view, method="adaptive3", pair=None):
    cfg = spec("M38")
    devices = {key: (group, p) for group, key, p in conditions()}
    if name not in devices or view not in cfg["views"] or method not in cfg["policies"]:
        raise ValueError("unknown device, observation or policy")
    group, device = devices[name]
    measure, clear = sensor(device)

    def ask(w):
        return normalized(measure(w), view)

    size = None
    if method == "matched":
        size = len(learn(ask, cfg["limits"], "adaptive3")["suffixes"])
    trial = learn(ask, cfg["limits"], method, size)
    check(trial, archive()[group][name][view][method])
    dest = path_for("M38")
    data = gzip.decompress((dest.parent/"M38-active.json.gz").read_bytes())
    check(sha256(data).hexdigest(), parse(dest.read_bytes())["raw_sha256"]["M38-active.json.gz"])
    report = parse(data)
    key = name+"/"+view
    main = report["assignments"][key]
    factor = parse((ROOT/"benchmarks/M38-factor.json").read_bytes())
    evidence = gzip.decompress((ROOT/"benchmarks/M38-factor.json.gz").read_bytes())
    check(sha256(evidence).hexdigest(), factor["details"])
    audit = parse(evidence)
    checked = audit["results"][key]
    verdict = checked["judgments"][method]
    result = {"setting": name, "view": view, "method": method,
              "queries": trial["queries"], "symbols": trial["symbols"],
              "contexts": len(trial["suffixes"]), "splits": trial["history"],
              "candidate_states": len(trial["machine"]) if "machine" in trial else None,
              "stop": trial.get("limit", "complete"), "primary": main["grades"][method]["result"],
              "independent": verdict["result"], "exact_states": checked["states"],
              "minimal_full_suffix_depth": checked["depth"]}
    if method == "adaptive3" and main.get("program"):
        cert = report["programs"][main["program"]]["checks"]
        result["compiled"] = {k: cert[k] for k in ("gates", "depth", "wires")}
    if "word" in verdict:
        from .active import estimate
        result["miss"] = {"word": verdict["word"], "actual": ask(verdict["word"]),
                          "predicted": estimate(trial["machine"], verdict["word"])}
    if pair is not None:
        if not verdict.get("witness"):
            raise ValueError("no state-budget failure to inspect")
        cert = audit["witnesses"][verdict["witness"]]
        check(sha256(canonical(cert)).hexdigest(), verdict["witness"])
        if len(pair) != 2 or len(set(pair)) != 2 or any(
                type(x) is not int or not 0 <= x < len(cert["prefixes"]) for x in pair):
            raise ValueError("choose two different zero-based witness indices")
        a, b = [cert["prefixes"][i] for i in pair]
        for z in cert["suffixes"]:
            if ask(a+z) != ask(b+z):
                result["distinction"] = {"lower_bound": cert["count"], "prefixes": [a, b],
                                         "suffix": z, "answers": [ask(a+z), ask(b+z)]}
                break
        else:
            raise ArithmeticError("not distinguished")
    clear()
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    parser.add_argument("view", choices=("joint", "p", "g"))
    parser.add_argument("--method", choices=spec("M38")["policies"], default="adaptive3")
    parser.add_argument("--pair", type=int, nargs=2, metavar=("FIRST", "SECOND"))
    try:
        result = diagnose(**vars(parser.parse_args(argv)))
    except ValueError as error:
        parser.error(str(error))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
