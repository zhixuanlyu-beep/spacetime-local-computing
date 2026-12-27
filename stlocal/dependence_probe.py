"""M41. Inspect a dependency witness and drive an independently certified model."""
import argparse
from fractions import Fraction
import json

from .edition import spec
from .m40 import PUBLIC, exported
from .m41 import archive
from .mode_batch import targets
from .predictive_probe import run


def probe(name, view, word, policy="repair128", gates=False):
    cfg = spec("M41")
    if policy not in cfg["policies"] or name not in dict(targets()) or view not in PUBLIC:
        raise ValueError("unknown setting, view or policy")
    key = name+"/"+view
    batch = archive()[key][policy]
    trial = batch["trial"]
    data = exported("M41", "M41-dependency.json.gz")["cases"][key]
    grade = data["grades"][policy]
    fixes = [{**item, "values": [str(Fraction(*v)) for v in item["values"]]}
             for item in batch["repairs"]]
    proposal = {"name": name, "view": view, "policy": policy, "queries": trial["queries"],
                "ranks": [h["rank"] for h in trial["history"]], "repairs": fixes,
                "proof": grade["result"], "minimum": data["minimal"]}
    if grade["result"] != "exact":
        if gates:
            raise ValueError("no certified graph for this trial")
        return {**proposal, "reason": grade.get("reason")}
    proposal["minor"] = grade["minor"]
    if policy == cfg["primary"]:
        cost = data["hardware"]
        proposal["deployment"] = {k: cost.get(k) for k in ("status", "gates", "wires")}
    if gates and (policy != cfg["primary"] or data["hardware"]["status"] != "compiled"):
        raise ValueError("gate execution requires a compiled primary trial")
    return {**proposal, **run(trial["model"], name, view, word, gates)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name", choices=tuple(dict(targets())))
    parser.add_argument("view", choices=PUBLIC)
    parser.add_argument("--policy", choices=spec("M41")["policies"], default="repair128")
    parser.add_argument("--word", default="1000")
    parser.add_argument("--gates", action="store_true")
    try:
        print(json.dumps(probe(**vars(parser.parse_args()))))
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
