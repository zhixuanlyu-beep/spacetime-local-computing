"""Post-hoc M26 diagnosis. Change one output convention and keep its full bill."""
from collections import Counter
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from stlocal.billing import run
from stlocal.boolean import anf, checked_roles
from stlocal.components import Program, load_library
from stlocal.deployment import structural_cost
from stlocal.edition import spec
from stlocal.evidence import check, parse, path_for
from stlocal.forecast import Catalog
from stlocal.logic import Gate, bit_rows
from stlocal.packing import forecast
from stlocal.regions import replay
from stlocal.segmentation import Block
from tools.check_service import load_records

PROTOCOL = "fc38ab69d87cb716889abf1256e918d80c9bcf500bc193a7e1af8835f60ee8c4"
METHOD = "parts/learned"


def circuit(operations, sources, scratch, roles):
    word = tuple(operations)
    return Program(sources, scratch, 1, word, tuple(roles[g.kind] for g in word))


def normalized(core, roles):
    """Give the shared core an explicit fourth input, moving output 3 to 4."""
    if (core.inputs, core.scratch, core.outputs) != (3, 0, (3,)):
        raise ValueError("unexpected core layout")
    gates = [g.mapped((0, 1, 2, 4)) for g in core.gates]
    return circuit(gates+[Gate("CX", (3, 4))], 4, 0, roles)


def reconstruct(table, tape, recipes, catalog, enabled, roles):
    core = anf(3, 130, roles)
    blocks, polarity = [], None
    for k, ports, tag in tape:
        entry = recipes[k]
        word = tuple(map(Gate.parse, entry["word"]))
        p = circuit(word, entry["inputs"], entry["scratch"], roles)
        if tag == 130 and enabled:
            if polarity is not None or word not in (core.gates, core.gates+(Gate("X", (3,)),)):
                raise ValueError("unexpected function-130 occurrence")
            polarity = int(word != core.gates)
            p = normalized(core, roles)
        blocks.append(Block(p, tuple(ports[:-1]), tag))
    if polarity is not None:
        # Socket 6 is an external control. Every parent temporary shifts right.
        blocks = [replace(b, sources=tuple(k+int(k >= 6) for k in b.sources)
                          + ((6,) if b.macro == 130 else ())) for b in blocks]
    catalog.add(6+int(polarity is not None), int(table["table"], 16), blocks)
    return polarity


def evaluate(plan, values, y, recipes):
    frame = [*values]+[0]*(len(plan.forward)-1)+[y]
    for key, wires, _ in plan.sequence:
        p = recipes[key].program
        frame[wires[-1]] = replay(p.gates, tuple(frame[k] for k in wires[:-1]),
                                  p.scratch, frame[wires[-1]])
    check(frame[:-1], [*values]+[0]*(len(plan.forward)-1))
    return frame[-1]


def validate(catalog, polarity):
    rows = bad = wrong = 0
    for plan in catalog.plans:
        z = polarity[plan.truth]
        for x, bits in enumerate(bit_rows(6)):
            for target in (0, 1):
                expected = target ^ ((plan.truth >> x) & 1)
                inputs = bits+(() if z is None else (z,))
                check(evaluate(plan, inputs, target, catalog.recipes), expected)
                rows += 1
                if z is not None:
                    wrong += 1
                    bad += int(evaluate(plan, bits+(1-z,), target, catalog.recipes) != expected)
    return {"checked": rows, "wrong_polarity": wrong, "detected": bad}


def jobs(catalog, polarity, limits, prefix):
    work = catalog.stream(limits, prefix=prefix, unseen=not prefix)
    return [replace(j, bits=j.bits+(polarity[j.plan.truth],))
            if polarity[j.plan.truth] is not None else j for j in work]


def execute(jobs, recipes, cfg, keep, fee):
    out = run(jobs, recipes, cfg, keep)
    m, audit = out["measured"], out["audit"]
    if m["sites"] > 31:
        raise ValueError("exceeded 31-site limit")
    control = 2*sum(len(j.bits)-6 for j in jobs)
    return {"keep": keep, "work": audit["service"], "parent": audit["parent"],
            "control": control, "selection": fee, "gates": m["events"]["gates"],
            "paid": audit["billed"]+control+fee, "sites": m["sites"],
            "events": m["events"], "hits": m["hits"], "calls": m["calls"],
            "roles": audit["categories"], "macros": audit["macro_detail"],
            "outputs": audit["outputs_sha256"]}


def diagnosis(source, data, enabled, roles):
    limits = spec("M26")["limits"]
    cfg = {"methods": [METHOD], "limits": {**limits, "cell_span": {METHOD: 512}}}
    original = data["materials"][METHOD]
    catalog = Catalog(METHOD)
    polarity = {}
    rows = source["rows"]+data["unseen"]

    def add(start, end):
        for i in range(start, end):
            z = reconstruct(rows[i], original["tape"][i], original["recipes"], catalog, enabled, roles)
            polarity[catalog.plans[-1].truth] = z

    add(0, 8)
    chosen, = {k for p in catalog.plans for k, _, tag in p.forward if tag == 130}
    prefix = jobs(catalog, polarity, limits, True)
    prefix_result = execute(prefix, catalog.recipes, cfg, (), 0)
    demand = Counter(k for j in prefix for k, _ in j.operations())
    prediction = forecast(catalog.recipes, demand, 31, 4)
    kept = prediction["keep"]
    if not kept or chosen in kept:
        raise ValueError("decision already covers the diagnostic key")
    if not enabled:
        check(prediction, source["decisions"][METHOD]["policies"]["31"]["history"])
        check(prefix_result["paid"], data["prefix"][METHOD]["audit"]["billed"])
    add(8, 16)
    checks = validate(catalog, polarity)
    suffix = jobs(catalog, polarity, limits, False)
    future_key, = {k for p in catalog.plans[8:] for k, _, tag in p.forward if tag == 130}
    check(future_key == chosen, enabled)
    attempts = {}
    for label, keys in (("prediction", kept), ("force", tuple(sorted(kept+(chosen,))))):
        r = execute(suffix, catalog.recipes, cfg, keys, prediction["selector"])
        r["including_prefix"] = prefix_result["paid"]+r["paid"]
        attempts[label] = r
    if not enabled:
        known = data["sets"]["unseen"][METHOD]
        idx = known["policies"]["31"]["history"]["run"]
        check(attempts["prediction"]["work"], known["runs"][idx]["measured"]["work"])
    cost = structural_cost(catalog.recipes[chosen])
    projected = sum(demand.values())*4
    actual = sum(k == chosen for j in suffix for k, _ in j.operations())
    change = attempts["force"]["paid"]-attempts["prediction"]["paid"]
    check(change, attempts["force"]["calls"]-(actual-1)*cost)
    return {"prefix_key": chosen, "unseen_key": future_key,
            "prefix_install_retire": cost, "forecast_calls": projected,
            "forecast_uses": demand[chosen]*4, "actual_uses": actual,
            "strict_threshold": projected//cost+2, "rows": checks,
            "prefix": prefix_result, "suffix": attempts, "extra_to_force": change}


def report():
    registration = (ROOT/"experiments/m26_adapter.json").read_bytes()
    check(sha256(registration).hexdigest(), PROTOCOL)
    digest = parse(path_for("M26").read_bytes())["raw_sha256"]["M26-service.json.gz"]
    check(parse(registration)["prior_raw"], digest)
    source, data, _ = load_records()
    roles = checked_roles(load_library())
    result = {key: diagnosis(source["prefix"]["formula"], data["formula"], flag, roles)
              for key, flag in (("original", False), ("controlled", True))}
    check(result["original"]["prefix"]["outputs"], result["controlled"]["prefix"]["outputs"])
    check(len({r["outputs"] for branch in result.values() for r in branch["suffix"].values()}), 1)
    return {"protocol": PROTOCOL, "primary_raw": digest, **result}


if __name__ == "__main__":
    print(json.dumps(report(), sort_keys=True, indent=2))
