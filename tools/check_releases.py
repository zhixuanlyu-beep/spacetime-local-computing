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


def main():
    first = parse((ROOT/"experiments/checkpoints.json").read_bytes())
    second = spec("M19")["checkpoints"]
    third = spec("M25")["checkpoints"]
    fourth = spec("M31")["checkpoints"]
    refs = first | second | third | fourth
    require(len(refs) == len(first)+len(second)+len(third)+len(fourth), "duplicated stage")
    require(set(refs) == {f"M{i}" for i in range(31)}, "missing M0–M30 record")
    raw_count = 0
    prior = None
    for i in range(len(refs)):
        key = f"M{i}"
        commit = git("rev-parse", "--verify", f"refs/tags/{key}^{{commit}}").decode().strip()
        require(refs[key]["commit"] == commit, f"tag moved: {key}")
        if prior:
            git("merge-base", "--is-ancestor", prior, commit)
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
    supplements = spec("M31")["supplements"]
    for name, expected in supplements.items():
        path = f"benchmarks/{name}"
        key = name.split("-")[0]
        for blob in (released(key, path), (ROOT/path).read_bytes()):
            data = gzip.decompress(blob) if name.endswith(".gz") else canonical(parse(blob))
            require(sha256(data).hexdigest() == expected, f"altered diagnostic: {path}")
    print(f"Verified {len(refs)} tags, ancestry, reports, {raw_count} raw files and {len(supplements)} supplements.")


if __name__ == "__main__":
    main()
