"""Rebuild all stages in isolation using only code, protocols and IC extract."""
import argparse
import gzip
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]


def payload(path):
    if path.suffix == ".gz":
        return gzip.decompress(path.read_bytes())
    if path.suffix == ".json":
        return json.dumps(json.loads(path.read_bytes()), sort_keys=True, allow_nan=False)
    return path.read_bytes()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args()
    if args.workers < 1:
        parser.error("workers must be positive")
    with TemporaryDirectory(prefix="stlocal-rebuild-", dir=ROOT) as directory:
        clean = Path(directory)
        for folder in ("stlocal", "experiments"):
            shutil.copytree(ROOT / folder, clean / folder, ignore=shutil.ignore_patterns("__pycache__"))
        (clean / "docs").mkdir()
        env = os.environ.copy()
        env.pop("PYTHONPATH", None)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        subprocess.run([sys.executable, "-m", "stlocal", "run", "--workers", str(args.workers)],
                       env=env, cwd=clean, check=True)
        produced = {p.name for p in (clean / "results").iterdir()}
        archived = {p.name for p in (ROOT / "results").iterdir() if not p.name.startswith(".")}
        if produced != archived:
            raise ValueError(f"result inventory differs: {sorted(produced ^ archived)}")
        files = [Path("results") / name for name in sorted(produced)]
        files.extend(Path("docs") / name
                     for name in ("report.html", "explorer.html", "atlas.html", "fieldbook.html",
                                  "laboratory.html", "conditions.html", "observatory.html", "relay.html"))
        for file in files:
            if payload(clean / file) != payload(ROOT / file):
                raise ValueError(f"rebuild differs: {file}")
        print(f"Isolated regeneration matches all {len(files)} files.")


if __name__ == "__main__":
    main()
