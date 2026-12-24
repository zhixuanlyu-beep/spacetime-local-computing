"""Deterministic report building and strict full reconstruction."""
import json
from importlib import import_module
from pathlib import Path
from tempfile import NamedTemporaryFile

from .protocol import PROTOCOL_ID, ROOT, protocol

STAGES = ("M1",)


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

    return json.loads(raw, object_pairs_hook=strict, parse_constant=invalid)


def check(actual, expected):
    if canonical(actual) != canonical(expected):
        raise ValueError("evidence does not match the independent reconstruction")


def build(stage):
    if stage not in STAGES:
        raise ValueError("unknown stage")
    protocol()
    module = import_module(f"stlocal.{stage.lower()}")
    return {"stage": stage, "protocol": PROTOCOL_ID, "format": 1, "result": module.report()}


def path_for(stage):
    return ROOT / "results" / f"{stage}.json"


def write(stage):
    document = build(stage)
    path = path_for(stage)
    path.parent.mkdir(exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, suffix=".tmp", delete=False) as out:
        tmp = Path(out.name)
        out.write((json.dumps(document, allow_nan=False, ensure_ascii=False,
                              sort_keys=True, indent=2) + "\n").encode())
    try:
        check(parse(tmp.read_bytes()), document)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)
    return path


def verify(stage, path=None):
    actual = parse((path or path_for(stage)).read_bytes())
    check(actual, build(stage))
