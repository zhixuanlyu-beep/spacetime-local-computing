"""M51. Synthesize the sixth campaign from released inputs, without Git or a network."""
from collections import Counter
import gzip
from hashlib import sha256

from . import condition_costs as costs, condition_fields as fields
from .edition import spec
from .evidence import canonical, check, parse, path_for
from .m8 import checkpoint as early
from .m19 import archive, checkpoint
from .m49 import archive as first_programs
from .protocol import PROTOCOL_ID, ROOT


def history(cfg):
    checkpoints = parse((ROOT/"experiments/checkpoints.json").read_bytes())
    for generation in ("M19", "M25", "M31", "M44", "M51"):
        batch = (cfg if generation == "M51" else spec(generation))["checkpoints"]
        check(sorted(checkpoints.keys() & batch.keys()), [])
        checkpoints.update(batch)
    check(sorted(checkpoints), sorted(f"M{i}" for i in range(51)))
    check(checkpoints["M0"]["sha256"], PROTOCOL_ID)
    for i in range(1, 8):
        stage = f"M{i}"
        early(stage, checkpoints[stage], path_for(stage))
    retained = {}
    for n in range(8, 51):
        stage = f"M{n}"
        row = checkpoint(stage, checkpoints[stage])
        if n >= 45:
            retained[stage] = row
    counts = Counter()
    for path, detail in cfg["inventory"].items():
        scope = path.split("/")[0]
        counts[scope] += 1
        if scope in ("results", "experiments"):
            raw = (ROOT/path).read_bytes()
            data = gzip.decompress(raw) if path.endswith(".gz") else raw
            check(sha256(data).hexdigest(), detail["sha256"])
    return retained, counts


def artifacts():
    cfg = spec("M51")
    reader = cfg["reader"]
    reports, counts = history(cfg)
    book, audit = {}, {}
    book["matter"], audit["matter"] = fields.matter(archive("M45-mixers.json.gz"), reports["M45"])
    book["waiting"], audit["waiting"] = fields.waiting(archive("M46-pulses.json.gz"), reports["M46"])
    book["hardware"], audit["hardware"] = costs.hardware(
        archive("M47-readout.json.gz"), archive("M42-switches.json.gz"), reports["M47"])
    book["terminal"], audit["terminal"] = fields.terminal(
        archive("M48-transfer.json.gz"), reports["M48"], reader)
    book["delivery"], audit["delivery"] = costs.delivery(
        archive("M49-delivery.json.gz"), first_programs(), reports["M49"], reader)
    book["residency"], audit["residency"] = costs.retention(reports["M50"], reader)
    summary = {
        "inventory": counts,
        "checkpoints": 51,
        "material_cuts": sum(r[0] for g in audit["matter"].values() for r in g.values()),
        "joint_cuts": audit["waiting"]["ideals"],
        "gate_tables": len(book["hardware"]["tables"]),
        "short_endpoints": sum(map(len, audit["terminal"].values())),
        "prefix_comparisons": sum(map(len, audit["delivery"].values())),
        "receipts": sum(map(len, book["residency"]["grid"].values())),
        "priced_conditions": sum(map(len, audit["residency"].values())),
        "whole_calls": sum(map(len, book["residency"]["traces"].values())),
    }
    evidence = {"coverage": summary, "book": book, "checkpoints": cfg["checkpoints"]}
    return evidence, {"M51-conditions.json.gz": canonical(audit)}


def render(document):
    template = (ROOT/"stlocal/conditions.template.html").read_bytes()
    token = b"@@DATA@@"
    check(template.count(token), 1)
    data = canonical(document["result"]["book"]).replace(b"<", b"\\u003c")
    return {ROOT/spec("M51")["reader"]["path"]: template.replace(token, data)}
