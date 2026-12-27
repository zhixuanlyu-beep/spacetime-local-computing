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


def main():
    first = parse((ROOT/"experiments/checkpoints.json").read_bytes())
    second = spec("M19")["checkpoints"]
    third = spec("M25")["checkpoints"]
    fourth = spec("M31")["checkpoints"]
    cfg = spec("M44")
    fifth = cfg["checkpoints"]
    refs = first | second | third | fourth | fifth
    require(len(refs) == sum(map(len, (first, second, third, fourth, fifth))), "duplicated stage")
    require(set(refs) == {f"M{i}" for i in range(44)}, "missing M0–M43 record")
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
    print(f"Verified {len(refs)} tags, ancestry, reports, {raw_count} raw files, "
          f"{len(supplements)} supplements and {len(cfg['registrations'])} registered inputs.")


if __name__ == "__main__":
    main()
