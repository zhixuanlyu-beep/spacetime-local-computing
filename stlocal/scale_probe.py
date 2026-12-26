"""Run a two-pulse M29 graph at a chosen scale, including pressure cases."""
import argparse
from collections import Counter
import json

from .m29 import relation
from .scale import SETTINGS, continuation, entrance, maps, optics, prepare
from .scale_law import law, prediction


def query(k, *, center=1, radius=None, setting="connected", quarter=0,
          seam=False, gray=False, load=False):
    if (type(k) is not int or not 1 <= k <= 12 or setting not in SETTINGS
            or type(center) is not int or center not in range(4)
            or type(quarter) is not int or quarter not in range(4)):
        raise ValueError("bad scale, carrier, setting or phase")
    if radius is None:
        radius = 8*k+4
    if type(radius) is not int or not 3 <= radius <= 128 or load and radius <= 8*k+2:
        raise ValueError("insufficient or unsupported radius")
    world = prepare(k, radius, center, (0, 2, 2) if gray else (), seam, load)
    result = {"k": k, "radius": radius, "m": center, "setting": setting, "q": quarter,
              "quarter_prediction": law(k, center, setting, quarter)}
    try:
        first = entrance(world, k, setting != "cut_matter")
    except ValueError as exc:
        return {**result, "entrance_failure": str(exc)}
    result.update({"initial_active": first.end.active, "first_ticks": first.ticks(setting),
                   "first_events": len(first.order)})
    alternatives = []
    paths = []
    for port in (0, 1):
        signal = port if setting != "cut_feedback" else 0
        row = {"port": port, "signal": signal}
        alternatives.append(row)
        try:
            path = continuation(first, k, signal)
        except ValueError as exc:
            row["failure"] = str(exc)
            continue
        paths.append(path)
        one, two = prediction(k, first.end.active, path.end.active)
        counts = Counter(first.order)+Counter(path.order)
        expanded = one+two
        aligned = Counter()
        for x, n in expanded.items():
            aligned[world.address(x)] += n
        row.update({"second_active": path.end.active, "second_ticks": path.ticks(setting),
                    "second_events": len(path.order), "total": counts.total(),
                    "predicted_total": expanded.total(), "ordinary_checks": relation(first, path, k),
                    "periodic_total_by_site": counts == aligned,
                    "extra": sorted((counts-expanded).items()), "missing": sorted((expanded-counts).items())})
    result["branches"] = alternatives
    if len(paths) == 2:
        direct, inverse = maps(first, tuple(paths), setting)
        joint = optics(direct, inverse, quarter)[0]
        result.update({"joint_quarters_00_01_10_11": joint,
                       "second_active_quarters": sum(z for i, z in enumerate(joint) if direct.active[i//2])})
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("k", type=int)
    parser.add_argument("--center", type=int, choices=range(4), default=1)
    parser.add_argument("--radius", type=int)
    parser.add_argument("--setting", choices=SETTINGS, default="connected")
    parser.add_argument("--quarter", type=int, choices=range(4), default=0)
    for key in ("seam", "gray", "load"):
        parser.add_argument("--"+key, action="store_true")
    try:
        print(json.dumps(query(**vars(parser.parse_args())), indent=2))
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
