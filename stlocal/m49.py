"""M49 frozen first solutions, downstream acceptance and paid delivery."""
from collections import Counter
import gzip
from hashlib import sha256
import sys

from .delivery_capture import FROZEN, blind
from .delivery_cost import KINDS, compare, concise, contrast
from .delivery_domain import groups, palette, symbols
from .delivery_trials import audit
from .edition import spec
from .evidence import canonical, check, parse
from .logic import bit_rows
from .selectors import expressions

SEAL = "4aaccf98d794e8a8ef91ad8aa3b5720731bf7abcacf4b81bec57d50414b1c1ce"


def archive():
    raw = gzip.decompress(FROZEN.read_bytes())
    check(sha256(raw).hexdigest(), SEAL)
    return parse(raw)


def semantic_check(panel, terms):
    """After selection, test the primary reads against a separate ITE interpretation."""
    for k, record in panel["rows"].items():
        expr = terms[int(k)-1]
        expected = "".join(str(x[-1] ^ symbols(4, expr, x[:-1])) for x in bit_rows(5))
        check(record["observation"][3:5], [expected, expected])


def outcomes(tested):
    totals = Counter()
    for certificate in tested.values():
        for key in ("validation", "service"):
            batch = certificate[key]
            if not batch:
                continue
            totals[key+"_attempts"] += 1
            totals[key+"_passed"] += int(batch["passed"])
            totals[key+"_wrong_order"] += batch["wrong_order"]
            for trial in batch["orders"].values():
                totals[key+"_checks"] += batch["loads_per_order"]
                for kind in ("wrong", "bad_return", "missing"):
                    totals[key+"_"+kind] += len(trial[kind])
                for k in ("forward", "reverse"):
                    totals[key+"_"+k] += trial["charges"].get(k, 0)
    return dict(totals)


def cross(groups_data, batch, cfg):
    pairs, compact = {}, {}
    shared = ["selectors/wrapped/"+e for e in cfg["engines"]]
    for method in cfg["orders"]:
        first = [batch[key]["orders"][method]["first"] for key in shared]
        for rank in cfg["budgets"]:
            observed = [groups_data[key]["comparison"]["points"][method][str(rank)] for key in shared]
            table = [{k: v for k, v in d.items() if v[0] <= rank} for d in first]
            label = method+"/"+str(rank)
            flags = {"same_first": all(x == table[0] for x in table),
                     "same_sets": {k: all(x["tables"][k] == observed[0]["tables"][k] for x in observed)
                                   for k in KINDS}}
            pairs[label], compact[label] = {}, {"shared": flags, "vs_raw": {}}
            for i, engine in enumerate(cfg["engines"]):
                raw = groups_data["raw/wrapped/"+engine]["comparison"]["points"]
                for order in cfg["orders"]:
                    name = engine+"/"+order
                    changes = contrast(raw[order][str(rank)]["tables"], observed[i]["tables"])
                    pairs[label][name] = changes
                    compact[label]["vs_raw"][name] = [len(changes["delivered"][k]) for k in ("gained", "lost")]
    return pairs, compact


def evaluate(batch, evaluator=audit):
    cfg = spec("M49")
    check(sorted(batch), sorted(groups(cfg)))
    data, summaries = {}, {}
    terms = tuple(expressions(cfg["n"]+2))
    for name, panel in sorted(batch.items()):
        if name.startswith("selectors/"):
            semantic_check(panel, terms)
        tested = evaluator(name, panel)
        comparison = compare(panel, tested, cfg)
        summary = {"domain": panel["size"], "probed": len(panel["rows"]), "first_ids": len(tested),
                   "totals": outcomes(tested), **concise(comparison)}
        summaries[name] = summary
        data[name] = {"tested": tested, "comparison": comparison}
        print("M49 checked", name, len(tested), flush=True, file=sys.stderr)
    changes, paired = cross(data, batch, cfg)
    universe = palette(cfg["n"])
    totals = Counter()
    for item in summaries.values():
        # Counts may be pooled. An IC interaction and a gate event have
        # no agreed conversion, so keep work within their own panels.
        totals.update({k: v for k, v in item["totals"].items()
                       if not k.endswith(("_forward", "_reverse"))})
        totals.update(programs=item["first_ids"], candidates=item["probed"])
    report = {"frozen": SEAL, "panels": summaries, "counts": dict(totals), "paired": paired,
              "semantic_only": {k: v for k, v in universe.items() if k != "truths"}}
    raw = canonical({"groups": data, "paired": changes, "semantic_only": universe})
    return report, {"M49-delivery.json.gz": raw}


def artifacts():
    batch = archive()
    check(blind(), batch)
    return evaluate(batch)
