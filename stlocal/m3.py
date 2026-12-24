"""Component transfer and full repeated-execution costs."""
from collections import Counter
from dataclasses import replace
from itertools import cycle, islice

from .components import M2_ID, assemble, load_library, reference
from .evidence import canonical
from .logic import bit_rows
from .net import Cut
from .protocol import protocol
from .resident import Resident


def transfer(task, program, policies):
    net = program.net()
    rows = []
    for x in bit_rows(program.inputs):
        y = reference(task, x)
        for target in bit_rows(program.output_count):
            start = net.load(program.frame(x, target))
            expected = tuple(a ^ b for a, b in zip(target, y))
            end = Cut(program.frame(x, expected), net.ends)
            traces = {}
            for p in policies:
                fw = net.run(start, p, outputs=program.outputs)
                bw = net.run(fw.final, p, backward=True)
                if fw.final != end or bw.final != start:
                    raise ValueError("program postcondition")
                traces[p] = {"order": fw.order, "inverse": bw.order, "readable": fw.readable}
            proof = net.explore(start, end)
            if net.explore(end, start, backward=True) != proof:
                raise ValueError("different inverse state graph")
            rows.append({"x": x, "initial_target": target, "out": expected,
                         "reachability": proof, "schedules": traces})
    return rows


def run_stream(task, machine, xs, policy, inverse):
    start = machine.load(xs)
    final, fw, audit = machine.run(start, policy)
    back, bw, _ = machine.run(final, inverse, True)
    # No trace was used by the inverse. These extra replays are evidence checks.
    if (back != start or machine.replay(start, fw) != final
            or machine.replay(final, bw, True) != start):
        raise ValueError("failed native stream round trip")
    expected = list(start.data)
    for row, bits in enumerate(xs):
        for w, value in zip(machine.program.outputs, reference(task, bits)):
            expected[machine._address(w, row)] = value
    if tuple(expected) != final.data:
        raise ValueError("unaccounted stream data")
    return {"initial": start.data, "final": final.data, "outputs": machine.outputs(final),
            "forward": fw, "backward": bw, "inverse_policy": inverse, **audit}


def benchmark(task, library, strategy, count, policy, inverse):
    xs = tuple(islice(cycle(bit_rows(3)), count))
    if strategy == "resident":
        instances = [Resident(assemble(task, library), count)]
    elif strategy == "per_task":
        instances = [Resident(assemble(task, library), 1) for _ in xs]
    elif strategy == "library":
        recipe = assemble(task, library)
        # Instantiate fresh port graphs from one typed, immutable description.
        instances = [Resident(replace(recipe), 1) for _ in xs]
    else:
        raise ValueError("unknown strategy")
    runs = [run_stream(task, machine, xs if strategy == "resident" else (xs[j],),
                       policy, inverse) for j, machine in enumerate(instances)]
    resources = Counter()
    for machine in instances:
        resources.update(machine.resources())
    resources.update({"assemblies": count if strategy == "per_task" else 1,
                      "graph_instances": len(instances),
                      "clean_returns": sum(run["clean_returns"] for run in runs),
                      "depth": max(run["depth"] for run in runs)})
    return {"task": task, "strategy": strategy, "count": count, "policy": policy,
            "resources": dict(resources),
            "outputs": [v for run in runs for v in run["outputs"]]}, runs


def artifacts():
    config = protocol()
    library = load_library()
    programs, rows, traces = {}, [], {}
    policies = config["schedules"]
    for task in config["transfer"]:
        prog = assemble(task, library)
        checks = transfer(task, prog, policies)
        programs[task] = {"blocks": prog.witnesses, "ops": [g.as_list() for g in prog.gates],
                          "width": prog.width, "output_ports": prog.outputs,
                          "depth": prog.net().depth, "cases": len(checks),
                          "max_explored_states": max(c["reachability"]["states"] for c in checks),
                          "max_orders": max(c["reachability"]["orders"] for c in checks)}
        traces[task] = checks
        for count in config["repetitions"]:
            for policy, inverse in zip(policies, policies[1:] + policies[:1]):
                reference_rows = None
                for strategy in config["reuse"]:
                    row, streams = benchmark(task, library, strategy, count, policy, inverse)
                    if reference_rows is not None and row["outputs"] != reference_rows:
                        raise ValueError("incomparable outputs")
                    reference_rows = row["outputs"]
                    row["trace_id"] = f"{task}/{count}/{policy}/{strategy}"
                    traces[row["trace_id"]] = streams
                    rows.append(row)
    return {"source": M2_ID, "library_size": len(library), "programs": programs,
            "streams": rows}, {"M3-traces.json.gz": canonical(traces)}
