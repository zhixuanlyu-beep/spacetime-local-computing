"""Ask terminal-only questions, then test the frozen guess on the full reference."""
import argparse
import json

from .boolean import checked_roles
from .components import load_library
from .discovery_checks import carrier, classify, drive_case
from .edition import spec
from .inference import prediction
from .learn_terminal import config, instrument, normalized, report
from .m34 import settings
from .observer_checks import certify
from .observer_circuit import compile_device
from .observer_probe import tables


def probe(setting, view, depth, word=None, material=False):
    cfg = config()
    devices = {d.key: d for d in settings(spec("M34")["device"])}
    if setting not in devices or view not in spec("M37")["views"] or depth not in cfg["depths"]:
        raise ValueError("unknown setting, view or depth")
    if word is not None and (set(word)-set("01") or len(word) > cfg["limits"]["length"]):
        raise ValueError("expected a binary word up to the registered length")
    meter, clear = instrument(devices[setting])
    candidate = report(lambda w: normalized(meter(w), view), depth, cfg["limits"])
    clear()
    if candidate["failure"]:
        return {"limit": candidate["failure"]}
    # Beyond this line, the reference may grade but cannot change the conjecture.
    oracle = tables()
    result = classify(candidate, oracle[setting][view])
    if word is None:
        word = result.get("word", candidate["longest"])
    machine = candidate["machine"]
    data = {"setting": setting, "view": view, "depth": depth, "queries": candidate["queries"],
            "symbols": candidate["symbols"], "errors_on_queries": candidate["wrong_queries"],
            "states": len(machine), "permutation": candidate["permutation"],
            "exact": result["exact"], "shortest_miss": result.get("word"), "word": word,
            "learned_weights": prediction(machine, word),
            "actual_weights": prediction(oracle[setting][view], word)}
    if result["exact"]:
        roles = checked_roles(load_library())
        device = compile_device(machine, spec("M37")["views"][view][1], roles)
        check = certify(device, roles)
        data["compiled"] = {k: check[k] for k in ("gates", "wires", "depth", "temporary")}
    if material:
        grid, lanes = carrier(len(word))
        case = drive_case(grid, lanes, word, [(setting, view)], devices, oracle)
        data["ring"] = {"s": grid.s, "t": grid.t, "source_lanes": lanes,
                        "payload": hex(case["payload"]), "events": [
                            run["forward"] for run in case["priorities"]], "both_restored": True}
    return data


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("setting")
    ap.add_argument("view", choices=("joint", "p", "g"))
    ap.add_argument("depth", type=int, choices=range(6))
    ap.add_argument("--word")
    ap.add_argument("--material", action="store_true")
    try:
        print(json.dumps(probe(**vars(ap.parse_args(argv))), indent=2))
    except ValueError as exc:
        ap.error(str(exc))


if __name__ == "__main__":
    main()
