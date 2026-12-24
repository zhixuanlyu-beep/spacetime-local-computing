"""A six-event diamond with an output that can stabilize before retirement."""
from .logic import Gate, bit_rows
from .net import Net, Cut
from .protocol import protocol


def example():
    return Net(4, (Gate("X", (0,)), Gate("CX", (1, 2)), Gate("X", (3,)),
                   Gate("CCX", (0, 2, 3)), Gate("CX", (3, 1)), Gate("X", (2,))))


def reference(data):
    a, b, c, d = data
    p = c ^ b
    t = (1 - d) ^ ((1 - a) & p)
    return 1 - a, b ^ t, 1 - p, t


def report():
    net = example()
    rows = []
    policies = protocol()["schedules"]
    for data in bit_rows(net.width):
        start = net.load(data)
        end = Cut(reference(data), net.ends)
        forward = net.explore(start, end)
        reverse = net.explore(end, start, backward=True)
        if forward != reverse:
            raise ValueError("different reachability counts")
        traces = {}
        for policy, inverse in zip(policies, policies[1:] + policies[:1]):
            run = net.run(start, policy, outputs=(0,))
            # Only the current graph and a choice of enabled reverse moves are supplied.
            back = net.run(run.final, inverse, backward=True)
            if (run.final != end or back.final != start
                    or net.replay(start, run.order) != end
                    or net.replay(end, back.order, backward=True) != start):
                raise ValueError("inconsistent trace")
            traces[policy] = {"order": run.order, "first_output": run.readable,
                              "inverse_policy": inverse, "inverse_order": back.order}
        rows.append({"inputs": data, "outputs": end.bits, "per_direction": forward,
                     "traces": traces})
    return {"gates": [g.as_list() for g in net.gates], "paths": net.paths,
            "depth": net.depth, "cases": rows}
