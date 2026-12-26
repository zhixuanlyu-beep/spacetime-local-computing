"""Deterministic report building and strict full reconstruction."""
import gzip
from hashlib import sha256
import json
from importlib import import_module
from math import isfinite
from pathlib import Path
from tempfile import NamedTemporaryFile

from .protocol import PROTOCOL_ID, ROOT, protocol

STAGES = ("M1", "M2", "M3", "M4", "M5", "M6", "M7", "M8", "M9", "M10", "M11", "M12", "M13", "M14", "M15", "M16", "M17", "M18", "M19", "M20", "M21", "M22", "M23", "M24", "M25", "M26", "M27", "M28", "M29", "M30", "M31")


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


def publications(stage, document):
    """Derived reading copies belong to the same verification as their measurements."""
    render = getattr(import_module(f"stlocal.{stage.lower()}"), "render", None)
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
    derived = publications(stage, document)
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
    for target, content in publications(stage, expected).items():
        if target.read_bytes() != content:
            raise ValueError(f"outdated publication: {target.name}")
