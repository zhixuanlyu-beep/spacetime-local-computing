"""M70. Separate calibration, physical feasibility and continued service."""
from collections import Counter, defaultdict
from fractions import Fraction

from .edition import spec
from .evidence import canonical, check
from .mask_criterion import no_hand
from .sign_chain import coherent_program, physical
from .sign_learning import calibrate, rank_law
from .sign_material import SEAL, ordered, sealed
from .sign_ports import amplitude_audit, cases, support, transport
from .sign_search import accepted_outputs, decisions, summary

ARCHIVE = "M70-signs.json.gz"


def collection(cfg):
    instruments, groups, reports = {}, {}, {}
    kinds = ("prior", "new")
    counts = {stage: Counter() for stage in kinds}
    passive = {stage: defaultdict(Counter) for stage in kinds}
    distributions = {stage: Counter() for stage in kinds}
    expected = dict.fromkeys(kinds, Fraction(0))
    for stage, n, m in cases(cfg):
        group, stats = distributions[stage], counts[stage]
        code = f"{n}/{m}"
        info = support(n, m)
        pairs = info["pairs"]
        log = calibrate(cfg, n, m, pairs)
        tag = str(sum(1 << p for p in pairs))
        item = {"pairs": pairs, "fits": log["masks"]}
        check(groups.setdefault(tag, item), item)
        group[tag] += 1
        instruments[code] = {"stage": stage, "group": tag, "device": info,
                             "price": transport(n, m), "calibration": log}
        stats.update(total=1, shots=len(log["shots"]))
        expected[stage] += Fraction(*log["expected"])
        if info["unrestricted_conflict"] is not None:
            stats["unreachable"] += 1
        elif info["first_conflict"] is not None:
            stats["fold_loss"] += 1
        else:
            stats["eligible"] += 1
        for k, values in log["passive"].items():
            passive[stage][k].update(values)
    for stage in kinds:
        mean = expected[stage]
        reports[stage] = {"signals": dict(counts[stage]), "expected_shots": [mean.numerator,
                          mean.denominator], "distinct": len(distributions[stage]),
                          "passive": {k: dict(v) for k, v in passive[stage].items()}}
    return instruments, groups, distributions, reports


def boundary(cfg):
    checks = {}
    for n in cfg["apparatus"]["prior"]+cfg["apparatus"]["new"]:
        low, high, den = no_hand(n)
        if high >= den:
            raise ArithmeticError("missing clock control inconclusive")
        checks[str(n)] = {"missing_source": [0, 0, 1], "no_clock": [low, high, den],
                          "refused": 2}
    return checks


def test_ports(cfg, instruments, groups, measured):
    forms = ordered(cfg)
    results, schedules = Counter(), {}
    for key, task in instruments.items():
        n, m = map(int, key.split("/"))
        if n > 7:
            continue
        group = groups[task["group"]]
        acts = accepted_outputs(group, measured)
        if acts:
            i = group["controllers"]["reversible"]["primary"]["scan"]["accepted"]
            signs, trace = coherent_program(forms[i], acts["reversible"])
            acts["unmeasured"] = signs
            check(schedules.setdefault(str(i), trace), trace)
        results.update(amplitude_audit(n, m, task["device"], acts))
    return dict(results), schedules


def build(cfg, solo, measured, totals):
    instruments, groups, distributions, reports = collection(cfg)
    orders = decisions(cfg, groups, solo, measured)
    checked, schedules = test_ports(cfg, instruments, groups, measured)
    for stage, table in distributions.items():
        result = summary(cfg, groups, table)
        for engine in result.values():
            for p in engine.values():
                check(p["delivered"][-1], reports[stage]["signals"]["eligible"])
        reports[stage]["search"] = result
    laws = {str(r): {str(k): rank_law(r, k) for k in cfg["calibration"]["shots"]}
            for r in range(5)}
    refused = boundary(cfg)
    data = {"groups": groups, "instruments": instruments, "service": measured, "orders": orders,
            "checks": refused, "coherent": schedules, "rank": laws}
    return ({"cohorts": reports, "physical": totals, "independent": SEAL,
             "amplitudes": checked, "structural_refusals": 2*len(refused),
             "scope": ["Independent preparations. Exact coverage uses promised support size.",
                       "Both IC controllers consume measured inputs. Return uses a new net.",
                       "The gate option additionally signs an unmeasured amplitude and reverses.",
                       "Only (0,x,x) tested as a stream. Costs refer to distinct primitive units."]},
            {ARCHIVE: canonical(data)})


def artifacts():
    cfg = spec("M70")
    solo = sealed(cfg)
    measured, totals = physical(cfg, solo)
    return build(cfg, solo, measured, totals)
