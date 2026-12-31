"""Optional offline audit of historical evidence against a full local Git clone."""
import gzip
from hashlib import sha256
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from stlocal.edition import spec
from stlocal.evidence import canonical, parse


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def released(stage, name):
    return git("show", f"refs/tags/{stage}:{name}")


def require(same, message):
    if not same:
        raise ValueError(message)


def added(stage, path):
    commits = git("log", "--format=%H", "--diff-filter=A", f"refs/tags/{stage}",
                  "--", path).decode().splitlines()
    require(len(commits) == 1, f"missing or repeated introduction: {path}")
    return commits[0]


def before(early, late):
    require(early != late, f"records introduced together: {early}")
    git("merge-base", "--is-ancestor", early, late)


def registrations(cfg):
    """Check committed file order. This cannot establish when a program was run."""
    history = {}
    for name, entry in cfg["registrations"].items():
        key, path = name[:3].upper(), "experiments/" + name
        start = added(key, path)
        require(start == entry["commit"], f"wrong introduction: {path}")
        history[name] = start
        for data in (git("show", f"{start}:{path}"), released(key, path), (ROOT/path).read_bytes()):
            payload = gzip.decompress(data) if name.endswith(".gz") else data
            require(sha256(payload).hexdigest() == entry["sha256"], f"changed registration: {name}")
    for n in range(32, 44):
        key = f"M{n}"
        protocol = history[f"m{n}.json"]
        record = added(key, f"results/{key}.json")
        before(f"refs/tags/M{n-1}", protocol)
        before(protocol, record)
        if n in (36, 38, 39, 40, 41):
            name = "m36_prefix.json" if n == 36 else f"m{n}_guesses.json.gz"
            before(protocol, history[name])
            before(history[name], record)
    name = "M37-guesses.json.gz"
    path = "benchmarks/" + name
    seal = added("M37", path)
    require(seal == cfg["frozen_discovery"], "wrong discovery introduction")
    payload = gzip.decompress(git("show", f"{seal}:{path}"))
    require(sha256(payload).hexdigest() == cfg["supplements"][name], "changed discovery guesses")
    before(added("M37", "results/M37.json"), history["m37_discovery.json"])
    before(history["m37_discovery.json"], seal)
    before(seal, added("M37", "benchmarks/M37-discovery.json"))


def sixth_history(cfg):
    """Audit both M49 branches. M50's first panel predates the M49 merge."""
    history = {}
    for name, record in cfg["inventory"].items():
        key = record["stage"]
        first = added(key, name)
        require(first == record["commit"], f"incorrect introduction: {name}")
        history[name] = first
        for data in (git("show", f"{first}:{name}"), released(key, name), (ROOT/name).read_bytes()):
            raw = gzip.decompress(data) if name.endswith(".gz") else data
            require(sha256(raw).hexdigest() == record["sha256"], f"different {name}")

    def chain(*sequence):
        commits = [history.get(k, k) for k in sequence]
        for a, b in zip(commits, commits[1:]):
            before(a, b)

    for n, stem in enumerate(("overlap", "local", "recode", "magnitudes"), 45):
        sequence = [f"refs/tags/M{n-1}", f"experiments/m{n}.json"]
        if n == 48:
            sequence.append("experiments/m48_candidates.json.gz")
        chain(*sequence, f"results/M{n}.json", f"experiments/m{n}_{stem}.json",
              f"benchmarks/M{n}-{stem}.json")
    chain("refs/tags/M48", "experiments/m49.json", "experiments/m49_first.json.gz",
          "experiments/m49_successor.json", "results/M49-delivery.json.gz", "results/M49.json")
    for label in ("tails", "frames"):
        chain("results/M49-delivery.json.gz", f"experiments/m49_{label}.json",
              f"benchmarks/M49-{label}.json", "experiments/m49_cross.json")
    a, b = "independent/m49/", "independent/m50/"
    # The transfer protocol disclosed partial successor observations. It was
    # committed before the final table but after the frozen open shapes.
    chain("refs/tags/M48", a+"protocol.json", a+"predictions.json", a+"transfer.json",
          a+"results.json", a+"transfer-results.json", a+"delivery.json", a+"first.json",
          a+"service.json", a+"delivery-results.json", "experiments/m49_cross.json",
          "benchmarks/M49-cross.json")
    chain(a+"delivery-results.json", b+"protocol.json", b+"results.json", b+"challenge.json",
          b+"extra-results.json", "experiments/m50.json", "results/M50.json")
    chain("refs/tags/M49", b+"extra-results.json")
    for cohort in ("formula", "routed", "uniform"):
        for w in ("repeat", "change", "blocks"):
            chain(b+"protocol.json", f"{b}{cohort}-{w}.json", b+"results.json")
        chain(b+"challenge.json", f"{b}extra-{cohort}.json", "experiments/m50.json")


def release_order(cfg):
    """Check raw bytes, first introductions and tags, then provide an order checker."""
    commits = {}
    for path, entry in cfg["inventory"].items():
        stage = entry["stage"]
        start = added(stage, path)
        require(start == entry["commit"], f"wrong introduction: {path}")
        commits[path] = start
        for buf in (git("show", f"{start}:{path}"), released(stage, path), (ROOT/path).read_bytes()):
            raw = gzip.decompress(buf) if path.endswith(".gz") else buf
            require(sha256(raw).hexdigest() == entry["sha256"], f"changed data: {path}")

    def order(*sequence):
        revisions = [commits.get(p, p) for p in sequence]
        for a, b in zip(revisions, revisions[1:]):
            before(a, b)

    return order


def seventh_history(cfg):
    order = release_order(cfg)
    for n, study in enumerate(("first", "return", "splice"), 52):
        order(f"refs/tags/M{n-1}", f"experiments/m{n}.json", f"results/M{n}.json",
              f"experiments/m{n}_{study}.json", f"benchmarks/M{n}-{study}.json")
    order("refs/tags/M54", "experiments/m55.json", "experiments/m55_questions.json.gz",
          "results/M55.json", "experiments/m55_margin.json", "benchmarks/M55-margin.json",
          "benchmarks/M55-panel-extra.json.gz", "experiments/m55_adaptive.json",
          "experiments/m55_shots.json", "benchmarks/M55-adaptive.json.gz",
          "benchmarks/M55-shots.json")
    order("refs/tags/M55", "experiments/m56.json", "experiments/m56_programs.json.gz",
          added("M56", "stlocal/scope_policy.py"), "experiments/m56_standalone.json.gz",
          "results/M56.json", "experiments/m56_wiring.json", "experiments/m56_predictions.json.gz",
          "benchmarks/M56-wiring.json")
    seal = parse(released("M57", "experiments/m57_seal.json"))
    for path, fingerprint in seal["files"].items():
        if path.startswith("stlocal/"):
            start = added("M57", path)
            order("experiments/m57.json", start, "experiments/m57_seal.json")
            require(sha256(git("show", f"{start}:{path}")).hexdigest() == fingerprint, path)
        for buf in (released("M57", path), (ROOT/path).read_bytes()):
            require(sha256(buf).hexdigest() == fingerprint, path)
    order("refs/tags/M56", "experiments/m57.json", "experiments/m57_seal.json",
          "experiments/m57_programs.json.gz", "results/M57.json", "experiments/m57_price.json",
          "benchmarks/M57-price.json")


def eighth_history(cfg):
    """Check M59–64 evidence and the two pre-draw controller seals."""
    order = release_order(cfg)
    order("refs/tags/M58", "experiments/m59.json", "results/M59.json")
    for n, extra in ((60, "align"), (61, "orbits")):
        order(f"refs/tags/M{n-1}", f"experiments/m{n}.json", f"results/M{n}.json",
              f"experiments/m{n}_{extra}.json", f"benchmarks/M{n}-{extra}.json.gz")
    order("refs/tags/M61", "experiments/m62.json", "experiments/m62_catalogue.json.gz",
          "experiments/m62_forecasts.json.gz", "results/M62.json", "experiments/m62_frames.json",
          "experiments/m62_tree_forecasts.json.gz", "benchmarks/M62-frames.json")
    order("refs/tags/M62", "experiments/m63.json", "experiments/m63_seal.json",
          "experiments/m63_programs.json.gz", "results/M63.json", "experiments/m63_burst.json",
          "experiments/m63_burst_seal.json", "experiments/m63_burst_programs.json.gz",
          "benchmarks/M63-burst.json")
    for kind in ("", "_burst"):
        filename = f"experiments/m63{kind}_seal.json"
        commit = added("M63", filename)
        seal = parse(released("M63", filename))
        for name, digest in seal["files"].items():
            for buf in (git("show", f"{commit}:{name}"), released("M63", name), (ROOT/name).read_bytes()):
                require(sha256(buf).hexdigest() == digest, f"controller seal mismatch: {name}")
    order("refs/tags/M63", "experiments/m64.json", "experiments/m64_train.json.gz",
          "experiments/m64_words.json.gz", "results/M64.json", "experiments/m64_access.json",
          "benchmarks/M64-access.json")


def main():
    first = parse((ROOT/"experiments/checkpoints.json").read_bytes())
    second = spec("M19")["checkpoints"]
    third = spec("M25")["checkpoints"]
    fourth = spec("M31")["checkpoints"]
    cfg = spec("M44")
    fifth = cfg["checkpoints"]
    sixth = spec("M51")
    seventh = spec("M58")
    eighth = spec("M65")
    sets = (first, second, third, fourth, fifth, sixth["checkpoints"], seventh["checkpoints"],
            eighth["checkpoints"])
    refs = {k: v for batch in sets for k, v in batch.items()}
    require(len(refs) == sum(map(len, sets)), "duplicated stage")
    require(set(refs) == {f"M{i}" for i in range(65)}, "missing M0–M64 record")
    raw_count = 0
    prior = None
    for i in range(len(refs)):
        key = f"M{i}"
        commit = git("rev-parse", "--verify", f"refs/tags/{key}^{{commit}}").decode().strip()
        require(refs[key]["commit"] == commit, f"tag moved: {key}")
        if prior:
            before(prior, commit)
        prior = commit
        name = "experiments/protocol.json" if i == 0 else f"results/{key}.json"
        raw = released(key, name)
        doc = parse(raw)
        data = canonical(doc) if i else raw
        require(refs[key]["sha256"] == sha256(data).hexdigest(), f"bad archived report: {key}")
        current = (ROOT/name).read_bytes()
        require((canonical(parse(current)) if i else current) == data, f"changed report: {name}")
        for file, expected in doc.get("raw_sha256", {}).items():
            old = gzip.decompress(released(key, "results/"+file))
            require(sha256(old).hexdigest() == expected, f"bad archived raw data: {file}")
            require(gzip.decompress((ROOT/"results"/file).read_bytes()) == old, f"changed data: {file}")
            raw_count += 1
        if i >= 8:
            require(released(key, "REPORT.md" if i == 8 else f"docs/{key}.md"), f"no page for {key}")
    supplements = spec("M31")["supplements"] | cfg["supplements"]
    for name, expected in supplements.items():
        path = f"benchmarks/{name}"
        key = name.split("-")[0]
        for blob in (released(key, path), (ROOT/path).read_bytes()):
            data = gzip.decompress(blob) if name.endswith(".gz") else canonical(parse(blob))
            require(sha256(data).hexdigest() == expected, f"altered diagnostic: {path}")
    registrations(cfg)
    sixth_history(sixth)
    seventh_history(seventh)
    eighth_history(eighth)
    print(f"Verified {len(refs)} tags, ancestry, reports, {raw_count} raw files, "
          f"{len(supplements)} supplements, {len(cfg['registrations'])} fifth-campaign inputs, "
          f"{len(sixth['inventory'])} sixth-campaign records, "
          f"{len(seventh['inventory'])} seventh-campaign records and "
          f"{len(eighth['inventory'])} eighth-campaign records.")


if __name__ == "__main__":
    main()
