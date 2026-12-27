"""M40 acquisition from fresh z preparations, retaining only terminal guesses."""
import gzip
from hashlib import sha256
import sys

from .active_batch import sensor
from .edition import spec
from .evidence import canonical
from .learn_terminal import normalized
from .mode_batch import targets
from .predictive import learn
from .protocol import ROOT


def blind():
    cfg = spec("M40")
    records = {}
    for name, pair in targets():
        if any(d.clock != "z" for d in pair):
            raise ValueError("unavailable preparation")
        meter, clear = sensor(pair)
        for scope in ("joint", "p", "g"):
            trials = {str(depth): learn(lambda w: normalized(meter(w), scope), depth, cfg["limits"])
                      for depth in cfg["depths"]}
            records[name+"/"+scope] = trials
        clear()
        print("M40 observations", name, file=sys.stderr, flush=True)
    return records


if __name__ == "__main__":
    raw = canonical(blind()) + b"\n"
    with (ROOT / "experiments/m40_guesses.json.gz").open("xb") as out:
        out.write(gzip.compress(raw, mtime=0))
    print("sha256", sha256(raw).hexdigest())
