"""Pin the second campaign and build a self-contained experimental reader."""
import gzip
from hashlib import sha256

from .causal_clock import background
from .dilation import bits
from .edition import spec
from .evidence import canonical, check, parse, path_for, verify
from .logic import Gate, bit_rows
from .m15 import manifest
from .m18 import chamber, experiment
from .protocol import ROOT


def checkpoint(stage, ref):
    path = path_for(stage)
    document = parse(path.read_bytes())
    check(document["stage"], stage)
    check(sha256(canonical(document)).hexdigest(), ref["sha256"])
    if stage != "M8":
        check(document["protocol"], sha256((ROOT / "experiments" / (stage.lower()+".json")).read_bytes()).hexdigest())
    for name, digest in document.get("raw_sha256", {}).items():
        check(sha256(gzip.decompress((path.parent / name).read_bytes())).hexdigest(), digest)
    return document["result"]


def archive(name):
    return parse(gzip.decompress((ROOT / "results" / name).read_bytes()))


def compilation(measurements):
    words = archive("M16-circuits.json.gz")
    names = manifest("sources")
    result = {}
    check(sorted(words), sorted(measurements["items"]))
    for key, item in measurements["items"].items():
        obj = {"n": item["width"], "table": item["truth"], "bank": item["bank"],
               "names": names.get(key, [key]), "m": {}}
        n = obj["n"]
        check(sorted(words[key]), sorted(item["methods"]))
        for method, row in item["methods"].items():
            ops = words[key][method]
            gates = [Gate.parse(op) for op in ops]
            check(len(ops), row["gates"])
            for j, inputs in enumerate(bit_rows(n)):
                for target in (0, 1):
                    state = [*inputs] + [0]*row["scratch"] + [target]
                    ref = state.copy()
                    for op in gates:
                        op.apply(state)
                    check(state[:-1], ref[:-1])
                    check(state[-1], target ^ ((int(obj["table"], 16) >> j) & 1))
                    for op in reversed(gates):
                        op.apply(state)
                    check(state, ref)
            obj["m"][method] = {"g": ops, "s": row["scratch"], "d": row["depth"],
                                 "r": row["first_read"]}
        result[key] = obj
    return result


def deployments(reports):
    raw = archive("M17-deployments.json.gz")
    result = {}

    def view(m):
        check(sum(m["events"].values()), m["work"])
        check(m["hits"] <= m["calls"], True)
        return [m[k] for k in ("work", "hits", "calls", "first", "last", "cleanup", "depth")] + [
            m["peak"]["gate_sites"]]

    for row in reports["series"]:
        group = f"{row['family']}/{row['jobs']}"
        cap = str(row["budget"])
        data = {}
        for method, info in row["methods"].items():
            family = raw[group][method]
            measurements = family[cap]
            scenarios = [view(m) for m, _ in measurements["local"]]
            check([m[0] for m in scenarios], info["work"])
            check([m[1] for m in scenarios], info["hits"])
            check(max(m[-1] for m in scenarios), info["peak_gates"])
            static, cold = view(measurements["oracle"][1]), view(family["cold"][0])
            check([static[0], cold[0]], [info["static_work"], info["cold_work"]])
            data[method] = scenarios + [static, cold]
        result[group+"/"+cap] = data
    return result


def scene(world, event, a, b, x):
    g = world.ring
    return [event, a, b, x, [g.cells[i].bits for i in (-2, -1, 0, 1)],
            [g.black[i] for i in (-2, -1, 0)], g.bridge if world.active else 0,
            [bits(g.lines[i]) for i in (-2, -1, 0)]]


def exposures():
    data = archive("M18-causal.json.gz")
    diagrams = {}
    for sample in data["witnesses"]:
        if sample["radius"] != 20 or sample["reversed_seam"] or not sample["input"].endswith("/3"):
            continue
        p, link, phase = int(sample["input"][0]), sample["connected"], sample["phase"]
        measurements = sample["measurements"]
        for order in ("left_first", "right_first"):
            start = background(20, (0, 0, p, 0), (0, 2, 2))
            observed, terminal, orders = experiment(start, phase, link, right=order == "right_first", guard=True)
            check(observed, measurements)
            check(orders, sample[order])
            world = start.particle()
            packets = []
            for k, events in enumerate(sample[order]):
                if k == 1:
                    world = world.toggle(measurements["first_port"] if link else 0)
                a = b = x = 0
                trace = [scene(world, None, a, b, x)]
                for e in events:
                    world = world.fire(e)
                    a += int(e == -2)
                    b += int(e == 1)
                    x += int(e == 0)
                    trace.append(scene(world, e, a, b, x))
                check([a, b], measurements["ticks"][k])
                check(x, 2)
                packets.append(trace)
            if terminal.world != world:
                raise ValueError("recorded traversal and causal replay disagree")
            check(chamber(world, 18), sample["window"])
            diagrams[f"{p}/{phase}/{int(link)}/{int(order == 'right_first')}"] = {
                "ports": [measurements["first_port"], measurements["second_port"]], "trace": packets}
    check(len(diagrams), 16)
    return diagrams


def records():
    result = {}
    for row in archive("M12-observer.json.gz"):
        if row["capacity"] == [1, 1]:
            end = row["trace"][-1]
            out = [end["visibility"], end["distance"]["observer"],
                   end["distance"]["environment"], end["distance"]["hidden"],
                   row["completed"], row["refusal"]]
            a, b = row["angle_pi"]
            result[f"{row['clock']}/{row['policy']}/{a}/{b}"] = out
    check(len(result), 180)
    return result


def report():
    cfg = spec("M19")
    verify("M8")
    saved = {s: checkpoint(s, h) for s, h in cfg["checkpoints"].items()}
    check(saved["M10"]["needs_coherence"], saved["M13"]["totals"]["continued"])
    check(saved["M10"]["completed"], saved["M13"]["totals"]["reproduced"])
    check(saved["M16"]["groups"]["all"]["methods"]["dictionary"]["solved"], saved["M15"]["accepted"])
    check(saved["M17"]["totals"]["pairs"], 15)
    check(saved["M18"]["census"]["connected_changed"], saved["M18"]["census"]["connected_pairs"])
    return {
        "sources": cfg["checkpoints"],
        "search": {k: {b: x[b]["mean_coverage"] for b in ("tight", "ample")}
                   for k, x in saved["M9"]["search"]["strategies"].items()},
        "transfer": {k: {engine: score["shortlist_scores"] for engine, score in c["scores"].items()}
                     for k, c in saved["M9"]["transfer"]["cases"].items()},
        "reversible": saved["M11"]["transcriptions"]["literal"],
        "continued": saved["M13"]["totals"],
        "graph_probe": saved["M13"]["graph_interference"],
        "controller": saved["M14"]["longest"],
        "observers": records(),
        "synthesis": compilation(saved["M16"]),
        "overview": {"trees": saved["M15"]["candidates"], "tasks": saved["M16"]["groups"]["all"]["tasks"],
                     "builds": saved["M17"]["totals"], "samples": saved["M18"]["census"]},
        "series": deployments(saved["M17"]),
        "optics": saved["M18"]["optics"], "schedules": saved["M18"]["orders"],
        "exposures": exposures(), "bad_tag": saved["M18"]["posthoc_nonzero_control"],
    }


def render(document):
    template = (ROOT / "stlocal/explorer.template.html").read_bytes()
    marker = b"@@DATA@@"
    if template.count(marker) != 1:
        raise ValueError("missing or repeated campaign data slot")
    payload = canonical(document).replace(b"<", b"\\u003c")
    return {ROOT / "docs/explorer.html": template.replace(marker, payload)}
