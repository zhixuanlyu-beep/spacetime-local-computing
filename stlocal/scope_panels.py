"""M56 post-study. Derive minimal screening sets and freeze the dual-wire prediction."""
from functools import lru_cache
import gzip
from hashlib import sha256

from .evidence import check, parse
from .protocol import ROOT
from .scope_boundary import RAW, FROZEN
from .scope_policy import index, singletons

PROTOCOL = "288289394c45a0f6ab2ba9e7ff9c81c5b64160a24ebc4c5ab5493a5c1cf1295d"
PREDICTION = ROOT/"experiments/m56_predictions.json.gz"


def primary():
    cfg = (ROOT/"experiments/m56_wiring.json").read_bytes()
    check(sha256(cfg).hexdigest(), PROTOCOL)
    report = (ROOT/"results/M56.json").read_bytes()
    check(sha256(report).hexdigest(), parse(cfg)["primary"])
    name = "M56-contracts.json.gz"
    physical = gzip.decompress((ROOT/"results"/name).read_bytes())
    check(sha256(physical).hexdigest(), parse(report)["raw_sha256"][name])
    probes = gzip.decompress(RAW.read_bytes())
    check(sha256(probes).hexdigest(), FROZEN)
    return parse(probes), parse(physical)


def panel(masks):
    """Every nonzero failed mask is an obligation. Branch on each possible test of one."""
    minimal = []
    for mask in sorted(set(masks)-{0}, key=lambda x: (x.bit_count(), x)):
        if not any(m & mask == m for m in minimal):
            minimal.append(mask)

    @lru_cache(None)
    def solve(rest):
        if not rest:
            return ()
        options = []
        for bit in singletons(rest[0]):
            need = tuple(v for v in rest if not v & bit)
            options.append(tuple(sorted((index(bit), *solve(need)))))
        return min(options, key=lambda xs: (len(xs), xs))

    solution = solve(tuple(minimal))
    selected = sum(1 << j for j in solution)
    if any(m and not (m & selected) for m in masks):
        raise ArithmeticError("uncovered counterexample")
    return {"rows": list(solution), "states": solve.cache_info().currsize, "mask": selected,
            "constraints": minimal, "size": len(solution)}


def predict(probes, physical):
    output = {}
    for engine, records in probes.items():
        services = physical[engine]["services"]
        tests = {name: panel([report[name]["bad"] for report in services.values()])
                 for name in ("tap", "left", "right", "choose")}
        failures = {str(i): entry["open"]["bad"] for i, entry in enumerate(records, 1)
                    if "open" in entry}
        output[engine] = {"primary": tests, "unrestricted": failures}
    return output
