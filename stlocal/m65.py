"""M65. Reproducible evidence and a self-contained eighth report companion."""
from collections import Counter
import gzip
from hashlib import sha256

from .edition import spec
from .evidence import canonical, check, parse
from .m19 import archive, checkpoint
from .m58 import history as previous
from .protocol import ROOT
from .relay_decode import readouts
from .relay_records import observe, pulse, stream
from .relay_service import consumer, switching

ARCHIVE = "M65-relay.json.gz"


def history(cfg):
    previous(spec("M58"))
    entries = cfg["checkpoints"]
    check(sorted(entries), [f"M{i}" for i in range(58, 65)])
    reports = {name: checkpoint(name, row) for name, row in entries.items()}
    tally = Counter()
    for path, row in cfg["inventory"].items():
        folder = path.split("/")[0]
        tally[folder] += 1
        # Benchmarks are not inputs to a clean build. The offline historical
        # audit compares them with the release tags and their first commits.
        if folder != "benchmarks":
            raw = (ROOT/path).read_bytes()
            if path.endswith(".gz"):
                raw = gzip.decompress(raw)
            check(sha256(raw).hexdigest(), row["sha256"])
    return reports, dict(tally)


def artifacts():
    cfg = spec("M65")
    stages, tally = history(cfg)
    book, audit = {"start": cfg["reader"]["starter"]}, {}
    book["stream"], audit["stream"], turns = stream(archive("M59-streams.json.gz"), stages["M59"])
    book["pulse"], audit["pulse"] = pulse(archive("M60-common.json.gz"), stages["M60"], turns)
    observed = archive("M64-readout.json.gz")
    book["observer"], audit["observer"] = observe(archive("M61-observer.json.gz"), stages["M61"],
                                                  spec("M64"), observed["source"])
    book["consumer"], audit["consumer"] = consumer(archive("M62-demand.json.gz"), stages["M62"])
    book["switching"], audit["switching"] = switching(archive("M63-switching.json.gz"), stages["M63"])
    book["decoder"], audit["decoder"] = readouts(observed, stages["M64"])
    check(sorted(audit), sorted(cfg["panels"]))
    counts = {key: (row["counts"] if key == "decoder" else row["totals"] if key == "consumer" else row)
              for key, row in audit.items()}
    report = dict(stages=65, inventory=tally, checkpoints=cfg["checkpoints"], coverage=counts,
                  limitations=cfg["boundaries"], reader=cfg["reader"]["path"])
    return report, {ARCHIVE: canonical(dict(book=book, audit=audit))}


def render_from_files(document, files):
    check(sha256(files[ARCHIVE]).hexdigest(), document["raw_sha256"][ARCHIVE])
    book = parse(files[ARCHIVE])["book"]
    template = (ROOT/"stlocal/relay.template.html").read_bytes()
    check(template.count(b"@@DATA@@"), 1)
    payload = canonical(book).replace(b"<", b"\\u003c")
    return {ROOT/spec("M65")["reader"]["path"]: template.replace(b"@@DATA@@", payload)}
