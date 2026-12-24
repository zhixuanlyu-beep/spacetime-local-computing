"""Bind the synthesis to released experiments. No claim of equivalent search costs."""
import gzip
from hashlib import sha256
from itertools import product

from .baseline import SUMMARY
from .evidence import canonical, check, parse, path_for
from .protocol import PROTOCOL_ID, ROOT, protocol
from .sensitivity import sensitivity


def digest(value):
    return sha256(canonical(value)).hexdigest()


def checkpoint(stage, release, path):
    """Match the released JSON before reading any file names from it."""
    doc = parse(path.read_bytes())
    if (doc["stage"] != stage or doc["protocol"] != PROTOCOL_ID
            or release["sha256"] != digest(doc)):
        raise ValueError(f"changed checkpoint {stage}")
    for name, expected in doc.get("raw_sha256", {}).items():
        fingerprint = sha256()
        with gzip.open(path.parent / name, "rb") as stream:
            while block := stream.read(1 << 16):
                fingerprint.update(block)
        if fingerprint.hexdigest() != expected:
            raise ValueError(f"changed raw evidence {name}")
    return doc["result"]


def discovery(search, comparison, ic, cfg):
    catalog = search["catalog"]
    limits = ic["m4"]["by_task"]
    c = comparison["coverage"]
    table = {}
    for name, row in catalog.items():
        selected = row["selected"]
        verified, count = limits[name]
        table[name] = {
            "candidates": row["count"], "compatible": row["compatible"],
            "rank": selected["rank"] if selected else None,
            "word": selected["word"] if selected else None,
            "ic_verified": verified, "ic_candidates": count,
            "within_cap": bool(selected and selected["rank"] < count),
        }
    check(sorted(k for k, t in table.items() if t["within_cap"]), c["posthoc_ic_cap"]["covered"])
    check(sum(t["rank"] is not None for t in table.values()), c["here"])
    check(sum(bool(t["ic_verified"]) for t in table.values()), c["ic"])
    raw = gzip.decompress((ROOT / "results/M2-probes.bin.gz").read_bytes())
    order = sensitivity(search, limits, raw, cfg["discovery"]["gates"])
    check(order["fixed_prefix"], len(c["posthoc_ic_cap"]["covered"]))
    check(order["examined"], c["posthoc_ic_cap"]["examined"])
    return {"coverage": c, "tasks": table, "order_sensitivity": order,
            "weak": sum(t["weak"] for t in catalog.values()),
            "compatible": sum(t["compatible"] for t in catalog.values()),
            "selected_cases": sum(len(t["selected"]["cases"]) for t in catalog.values()
                                  if t["selected"])}


def reuse(data, cfg):
    """Collapse a schedule dimension only after checking all outputs and resource fields."""
    rows = data["streams"]
    lookup = {(r["task"], r["count"], r["strategy"], r["policy"]): r for r in rows}
    domain = product(cfg["transfer"], cfg["repetitions"], cfg["reuse"], cfg["schedules"])
    if len(lookup) != len(rows) or set(lookup) != set(domain):
        raise ValueError("missing or duplicate stream")
    traces = parse(gzip.decompress((ROOT / "results/M3-traces.json.gz").read_bytes()))
    table = {t: {} for t in cfg["transfer"]}
    reading = {t: {} for t in cfg["transfer"]}
    for task, n in product(cfg["transfer"], cfg["repetitions"]):
        methods = {}
        deadlines = {}
        program = data["programs"][task]
        example = lookup[task, n, "per_task", "fifo"]
        for method, policy in product(cfg["reuse"], cfg["schedules"]):
            row = lookup[task, n, method, policy]
            check(row["outputs"], example["outputs"])
            res = row["resources"].copy()
            runs = traces[row["trace_id"]]
            check(len(runs), res["graph_instances"])
            forward = sum(len(r["forward"]) for r in runs)
            backward = sum(len(r["backward"]) for r in runs)
            check(forward, res["gate_events"] + res["boundary_moves"])
            check(backward, forward)
            # Every _place is one component retrieval per assembly. One inverse
            # plus the two separate replays are evidence work, outside execution.
            res["component_lookups"] = res["assemblies"] * len(program["blocks"])
            res["validation_events"] = forward + 2 * backward
            res["input_bits"] = 3 * n
            res["output_bits"] = n * len(program["output_ports"])
            check(res["data_bits"], res["input_bits"] + res["output_bits"] + res["scratch_bits"])
            if method == "resident":
                ready = runs[0]["readout"]
                check(len(ready), n)
                deadlines[policy] = {"first": min(ready), "last": max(ready), "end": forward}
            check(res, methods.setdefault(method, res))
            for key in ("gate_events", "boundary_moves", "clean_returns"):
                check(res[key], example["resources"][key])
        table[task][str(n)] = methods
        reading[task][str(n)] = deadlines
    return {"transfer_cases": sum(x["cases"] for x in data["programs"].values()),
            "streams": len(rows), "by_task": table, "resident_readout": reading}


def rules(training, programs):
    check(digest(training["decision"]), training["decision_sha256"])
    transfer = {}
    for task, test in training["holdout"].items():
        if test["status"] != "passed":
            raise ValueError("this edition needs complete transfer evidence")
        ref = programs[task]
        check(test["fixed_gates"], len(ref["ops"]))
        check(test["cases"], ref["cases"])
        transfer[task] = {k: test[k] for k in ("gates", "fixed_gates", "expanded_no_fusion",
                                             "depth", "cases")}
        transfer[task]["fixed_depth"] = ref["depth"]
    return {"holdout": transfer, "pair": training["decision"]["pair"],
            "tied": len(training["ties"]), "tested": len(training["training"]),
            **{k: training[k] for k in ("fixed_length_sum", "best_length_sum",
                                       "expanded_no_fusion", "assignments")}}


def clock(geometry, quantum, cfg):
    layouts = geometry["layouts"]
    check(sorted(layouts), sorted(quantum["routed"]))
    merged = {}
    for key, row in layouts.items():
        reads = quantum["routed"][key]
        count = row["proof_per_case"]["orders"]
        check(reads["operators_checked_on_first_payload"], count)
        check(reads["checked_traces"], len(cfg["schedules"]) * row["cases"])
        check([reads["sample_events"].count(a) for a in "AB"], row["ticks"])
        merged[key] = {**row, **reads}
    return {"cases": sum(x["cases"] for x in merged.values()),
            "orders_per_direction": sum(x["cases"] * x["proof_per_case"]["orders"]
                                        for x in merged.values()),
            "traces": sum(x["checked_traces"] for x in merged.values()),
            "operators": sum(x["operators_checked_on_first_payload"] for x in merged.values()),
            "layouts": merged, "calibration": quantum["calibration"],
            "independent_orders": len(quantum["orders"]), "inverse": quantum["inverse"]}


def chains(paired, ic):
    summaries = {}
    for size, block in paired["chains"].items():
        rows = block["paired_transforms"]
        check(block["best_indices"], block["ic_best_indices"])
        summaries[size] = {k: block[k] for k in ("inputs", "gate_min", "ic_fifo_min",
                                                 "pairwise_ranking", "best_indices")}
        summaries[size].update({"transforms": len(rows), "direct_gates": rows[0]["gates"],
                                "ic_direct": min(rows[0]["ic_worst_SP"])})
    return {"sizes": summaries, "ic_records": ic["m7"]["audited"],
            "shared_and": len(paired["shared_and"]), "reuse": len(paired["reuse_observations"]),
            **{k: sum(r[k] for r in paired["chains"].values())
               for k in ("bit_plane_cases", "individual_cases")}}


def report():
    cfg = protocol()
    frozen = parse((ROOT / "experiments/checkpoints.json").read_bytes())
    check(frozen["M0"]["sha256"], PROTOCOL_ID)
    net, search, comp, paired, training, geo, q = [
        checkpoint(s, frozen[s], path_for(s)) for s in (f"M{i}" for i in range(1, 8))]
    ic = parse(SUMMARY.read_bytes())
    check(paired["ic_extract"], digest(ic))
    check(ic["source"], cfg["ic"])
    check(comp["source"], frozen["M2"]["sha256"])
    check(comp["library_size"], search["covered"])
    check(search["covered"], paired["coverage"]["here"])
    return {"checkpoints": frozen, "ic_extract": digest(ic),
            "kernel": {"cases": len(net["cases"]), "gates": len(net["gates"]),
                       "fifo_first_output": net["cases"][0]["traces"]["fifo"]["first_output"],
                       "orders_per_case": net["cases"][0]["per_direction"]["orders"]},
            "discovery": discovery(search, paired, ic, cfg), "reuse": reuse(comp, cfg),
            "chains": chains(paired, ic), "rules": rules(training, comp["programs"]),
            "clock": clock(geo, q, cfg)}


def render(document):
    """The offline HTML is regenerated and byte-checked along with results/M8.json."""
    template = (ROOT / "stlocal/report.template.html").read_bytes()
    marker = b"@@MEASUREMENTS@@"
    if template.count(marker) != 1:
        raise ValueError("expected one data slot")
    data = canonical(document).replace(b"<", b"\\u003c")
    return {ROOT / "docs/report.html": template.replace(marker, data)}
