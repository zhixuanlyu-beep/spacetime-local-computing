"""Second campaign. Earlier protocols and their exact evidence stay unchanged."""
from hashlib import sha256

from .evidence import parse
from .protocol import ROOT

IDS = {
    "M9": "b3b3c030db03584681ae7e0205027a7e21863949084064e314e4883d1e2b3d86",
}


def spec(stage):
    data = (ROOT / "experiments" / f"{stage.lower()}.json").read_bytes()
    if sha256(data).hexdigest() != IDS[stage]:
        raise ValueError(f"changed preregistration: {stage}")
    obj = parse(data)
    if obj["stage"] != stage:
        raise ValueError("mismatched preregistration")
    return obj
