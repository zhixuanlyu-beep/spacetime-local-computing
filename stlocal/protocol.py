"""Pre-registered finite domains. Never adapt bounds to failed runs."""
from hashlib import sha256
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROTOCOL_ID = "97d4c7c1652592539dab3565909c3a3be988e36770fb2c703b05801bf86b8b31"


def protocol():
    raw = (ROOT / "experiments/protocol.json").read_bytes()
    if sha256(raw).hexdigest() != PROTOCOL_ID:
        raise ValueError("changed protocol: version the experiment before rerunning")
    return json.loads(raw)
