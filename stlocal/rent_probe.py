"""M36 static threshold and repricing of two fixed layouts. No new forecasting."""
import argparse
from fractions import Fraction
import gzip
from hashlib import sha256
import json

from .evidence import canonical, check, parse, path_for
from .hindsight import PATH
from .store_rent import REPORT


def gap(service, target, rate):
    return service["base"]-target+(rate-1)*service["events"].get("retain", 0)


def query(cohort, capacity, rate, book="learned"):
    if (not isinstance(rate, Fraction) or rate < 0 or capacity not in ("31", "62", "124", "unlimited")
            or cohort not in ("formula", "routed", "uniform") or book not in ("learned", "no_book")):
        raise ValueError("expected a registered workload and non-negative rational rent")
    cost = parse(REPORT.read_bytes())
    original = parse(PATH.read_bytes())
    check(sha256(canonical(original)).hexdigest(), cost["prior"])
    key = cohort+"/"+book
    panel, row = original["panels"][key], cost["panels"][key][capacity]
    case = row["threshold"]
    target, unit = panel["whole"][0]-panel["prefix"], Fraction(*case["rate"])
    check(gap(case["physical"], target, unit) == 0, True)
    result = {"cohort": cohort, "book": book, "capacity": capacity, "rate": str(rate),
              "cold_prefix": panel["prefix"], "whole_total": panel["whole"][0],
              "minimum_gap_at_unit_price": (row["unit_gap"] if capacity == "unlimited" else
                                            panel["scenarios"]["all"][capacity]["gap"]),
              "break_even": str(unit), "break_even_decimal": float(unit),
              "best_static_comparison": ("tie" if rate == unit else "cheaper" if rate < unit else "dearer"),
              "frozen_threshold_layout_gap": str(gap(case["physical"], target, rate)),
              "threshold_sites": case["physical"]["sites"],
              "threshold_invocations": case["physical"]["calls"],
              "threshold_residents": len(case["keep"])}
    if capacity != "unlimited":
        raw = gzip.decompress((path_for("M36").parent/"M36-groups.json.gz").read_bytes())
        check(sha256(raw).hexdigest(), original["main_raw"])
        group = parse(raw)[cohort]["sets"]["unseen"]["groups/"+book]
        selected = group["policies"][capacity]["adaptive"]
        service = group["runs"][selected["run"]]["service"]
        check(service["base"]-target-service["events"]["retain"], row["frozen_zero_gap"])
        result["frozen_history_layout_gap"] = str(gap(service, target, rate))
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cohort", choices=("formula", "routed", "uniform"))
    parser.add_argument("capacity", choices=("31", "62", "124", "unlimited"))
    parser.add_argument("rate", help="integer, decimal or fraction, e.g. 1/2")
    parser.add_argument("--book", choices=("learned", "no_book"), default="learned")
    args = vars(parser.parse_args(argv))
    try:
        args["rate"] = Fraction(args["rate"])
        print(json.dumps(query(**args), indent=2))
    except (ValueError, ZeroDivisionError) as e:
        parser.error(str(e))


if __name__ == "__main__":
    main()
