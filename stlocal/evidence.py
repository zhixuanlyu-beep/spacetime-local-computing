"""Deterministic report building and strict full reconstruction."""
import gzip
from hashlib import sha256
import json
from importlib import import_module
from math import isfinite
from pathlib import Path
from tempfile import NamedTemporaryFile

from .protocol import PROTOCOL_ID, ROOT, protocol

STAGES = tuple(f"M{i}" for i in range(1, 67))


def canonical(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, allow_nan=False,
                      separators=(",", ":")).encode("utf-8")


def parse(raw):
    def strict(pairs):
        obj = {}
        for key, v in pairs:
            if key in obj:
                raise ValueError("duplicate evidence key")
            obj[key] = v
        return obj

    def invalid(value):
        raise ValueError(f"non-finite number: {value}")

    def finite(value):
        result = float(value)
        if not isfinite(result):
            invalid(value)
        return result

    return json.loads(raw, object_pairs_hook=strict, parse_constant=invalid, parse_float=finite)


def check(actual, expected):
    if canonical(actual) != canonical(expected):
        raise ValueError("evidence does not match the independent reconstruction")


def build(stage):
    if stage not in STAGES:
        raise ValueError("unknown stage")
    protocol()
    from .edition import IDS, spec
    if stage in IDS:
        spec(stage)
    module = import_module(f"stlocal.{stage.lower()}")
    if hasattr(module, "artifacts"):
        result, files = module.artifacts()
    else:
        result, files = module.report(), {}
    doc = {"stage": stage, "protocol": IDS.get(stage, PROTOCOL_ID), "format": 1, "result": result}
    if files:
        doc["raw_sha256"] = {name: sha256(content).hexdigest() for name, content in files.items()}
    return doc, files


def path_for(stage):
    return ROOT / "results" / f"{stage}.json"


def publications(stage, document, files=None):
    """Derived reading copies belong to the same verification as their measurements."""
    module = import_module(f"stlocal.{stage.lower()}")
    if hasattr(module, "render_from_files"):
        if files is None:
            files = {name: gzip.decompress((ROOT/"results"/name).read_bytes())
                     for name in document["raw_sha256"]}
        return module.render_from_files(document, files)
    render = getattr(module, "render", None)
    return render(document) if render else {}


def _replace(path, data):
    with NamedTemporaryFile(dir=path.parent, suffix=".tmp", delete=False) as out:
        tmp = Path(out.name)
        out.write(data)
    try:
        if tmp.read_bytes() != data:
            raise OSError("write did not round-trip")
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def write(stage):
    document, files = build(stage)
    path = path_for(stage)
    path.parent.mkdir(exist_ok=True)
    data = (json.dumps(document, allow_nan=False, ensure_ascii=False,
                       sort_keys=True, indent=2) + "\n").encode()
    check(parse(data), document)
    derived = publications(stage, document, files)
    for name, raw in files.items():
        _replace(path.parent / name, gzip.compress(raw, mtime=0))
    for target, content in derived.items():
        _replace(target, content)
    _replace(path, data)
    return path


def verify(stage, path=None):
    path = path or path_for(stage)
    actual = parse(path.read_bytes())
    expected, files = build(stage)
    check(actual, expected)
    for name, raw in files.items():
        with gzip.open(path.parent / name) as stream:
            if stream.read(len(raw) + 1) != raw:
                raise ValueError(f"incorrect evidence bytes: {name}")
    for target, content in publications(stage, expected, files).items():
        if target.read_bytes() != content:
            raise ValueError(f"outdated publication: {target.name}")
