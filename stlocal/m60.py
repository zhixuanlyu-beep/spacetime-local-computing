"""M60. Every address sequence is compiled before the source phase is introduced."""
from collections import Counter

from .common_pulses import panel
from .edition import spec
from .evidence import canonical
from .return_field import inspect
from .return_hardware import certify, script
from .stream_ring import StreamRing

MODES = ("normal", "clock", "mixer", "tag", "undo", "mixed")


def apparatus(cfg, word, full=False, limit=250000):
    p = cfg["panel"]
    ring = StreamRing(p["s"], p["t"])
    searches = panel(ring, word, p, limit)
    devices = {}
    for key, name, frozen in (("basis", "normal", False), ("blocked", "blind", False),
                              ("basis", "clock", True), ("blocked", "blind_clock", True)):
        program = script(ring, word, p[key], searches, key == "blocked")
        devices[name] = certify(ring, word, p["basis"], p[key], program, frozen, full)
    return dict(searches=searches, devices=devices)


def conditions(devices, phase, hand):
    rows = {}
    for blind in (False, True):
        # Isolate a first-turn modification. Always use the original device
        # on the second turn, after the adjacent two-position mixer.
        for mode in MODES:
            label = "blind" if blind and mode == "normal" else ("blind_" if blind else "")+mode
            rows[label] = inspect(devices, phase, hand, mode, blind)
    for key in ("clock", "mixer", "mixed", "tag"):
        if rows[key] != rows["blind_"+key]:
            raise ArithmeticError(("intervention survived control", key))
    if rows["normal"] != rows["undo"] or rows["blind"] != rows["blind_undo"]:
        raise ArithmeticError("uncopy did not restore coherence")
    return rows


def artifacts():
    cfg = spec("M60")
    raw, kinds, searches, effect = {}, Counter(), Counter(), Counter()
    p = cfg["panel"]
    for word in range(1 << (p["s"]+p["t"]-2)):
        data = raw[str(word)] = apparatus(cfg, word, word == p["primary_word"])
        for name, result in data["searches"].items():
            searches[name+"/"+result["status"]] += 1
        devices = data["devices"]
        kinds[devices["normal"]["program"]["kind"]+"/"+devices["blind"]["program"]["kind"]] += 1
        rows = data["experiments"] = {}
        for hand in cfg["hands"]:
            for phase in cfg["phases"]:
                cases = rows[f"{hand}/{phase}"] = conditions(devices, phase, hand)
                a, b = cases["normal"], cases["blind"]
                effect["paired"] += 1
                effect["runs"] += len(cases)
                for name in ("left", "read", "openings"):
                    effect[name] += a[name] != b[name]
                effect["clock"] += a != cases["clock"]
                effect["tag"] += a != cases["tag"]
    key = str(p["primary_word"])
    example = raw[key]
    branches = example["devices"]["normal"]
    primary = dict(events=[sum(v["signs"]) for v in branches["arms"]],
                   instructions=branches["program"]["costs"], different=branches["different_actions"],
                   openings=[r["openings"] for r in branches["arms"]],
                   twice_probabilities=example["experiments"]["k1/1"])
    summary = dict(searches=dict(searches), issuers=dict(kinds), primary=primary,
                   effects=dict(effect), limits=cfg["pass"])
    return summary, {"M60-common.json.gz": canonical(raw)}
