"""M41. Four independent learning policies with mixed preparations only."""
import gzip
from hashlib import sha256
import sys

from .active_batch import sensor
from .dependence import fit
from .edition import spec
from .evidence import canonical
from .learn_terminal import normalized
from .mode_batch import targets
from .protocol import ROOT


def blind():
    cfg = spec("M41")
    trials = {}
    for name, pair in targets():
        if any(device.clock != "z" for device in pair):
            raise ValueError("unavailable preparation")
        meter, clear = sensor(pair)
        for view in ("joint", "p", "g"):
            trials[name+"/"+view] = {method: fit(lambda word: normalized(meter(word), view), cfg, method)
                                     for method in cfg["policies"]}
        clear()
        print("M41 observations", name, file=sys.stderr, flush=True)
    return trials


if __name__ == "__main__":
    raw = canonical(blind())+b"\n"
    with (ROOT/"experiments/m41_guesses.json.gz").open("xb") as out:
        out.write(gzip.compress(raw, mtime=0))
    print("sha256", sha256(raw).hexdigest())
