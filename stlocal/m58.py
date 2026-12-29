"""M58. Rebuild the seventh lab from released reports, primary archives and executable rules."""
from collections import Counter
import gzip
from hashlib import sha256

from . import observatory_choices as choices, observatory_physics as physics
from .edition import spec
from .evidence import canonical, check, parse
from .m19 import archive, checkpoint
from .m51 import history as previous
from .protocol import ROOT


def history(cfg):
    previous(spec("M51"))
    refs = cfg["checkpoints"]
    check(sorted(refs), [f"M{i}" for i in range(51, 58)])
    reports = {name: checkpoint(name, record) for name, record in refs.items()}
    counts = Counter()
    for path, pin in cfg["inventory"].items():
        source = path.split("/")[0]
        counts[source] += 1
        if source == "benchmarks":
            # Historical materials are verified by check_releases with a full clone.
            continue
        payload = (ROOT/path).read_bytes()
        if path.endswith(".gz"):
            payload = gzip.decompress(payload)
        check(sha256(payload).hexdigest(), pin["sha256"])
    return reports, counts


def artifacts():
    cfg = spec("M58")
    reports, counts = history(cfg)
    kit = cfg["reader"]
    book, evidence = {}, {}
    a, b = archive("M52-records.json.gz"), archive("M53-histories.json.gz")
    c = archive("M54-feedback.json.gz")["cases"]
    book["record"], evidence["record"] = physics.record(a, reports["M52"])
    book["history"], evidence["history"] = physics.history(b, a)
    book["feedback"], evidence["feedback"] = physics.feedback(c, b, kit)
    book["identify"], evidence["identify"] = choices.identify(archive("M55-questions.json.gz"))
    book["wiring"], evidence["wiring"] = choices.wiring(
        archive("M56-contracts.json.gz"), reports["M56"], kit)
    book["pricing"], evidence["pricing"] = choices.pricing(archive("M57-invoices.json.gz"), reports["M57"])
    coverage = {"checkpoints": 58, "inventory": counts, "writes": evidence["record"]["reads"],
                "history_equal": evidence["history"]["m52_equal"],
                "history_outcomes": evidence["history"]["effects"],
                "feedback_equal": evidence["feedback"]["m53_equal"],
                "first_pair_interventions": evidence["feedback"]["interventions"],
                "responses": len(book["identify"]["keys"])*len(book["identify"]["labels"]),
                "tested_prefixes": 4*len(evidence["wiring"]["prefixes"]),
                "dual_calls": evidence["wiring"]["dual_calls"],
                "bills": reports["M57"]["counts"]["runs"]}
    summary = {"coverage": coverage, "checkpoints": cfg["checkpoints"],
               "reader": kit["path"], "panels": cfg["panels"], "limits": cfg["boundaries"]}
    return summary, {"M58-observatory.json.gz": canonical({"book": book, "audit": evidence})}


def render_from_files(document, files):
    name = "M58-observatory.json.gz"
    check(sha256(files[name]).hexdigest(), document["raw_sha256"][name])
    book = parse(files[name])["book"]
    template = (ROOT/"stlocal/observatory.template.html").read_bytes()
    check(template.count(b"@@DATA@@"), 1)
    payload = canonical(book).replace(b"<", b"\\u003c")
    return {ROOT/spec("M58")["reader"]["path"]: template.replace(b"@@DATA@@", payload)}
