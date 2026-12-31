"""Exact port evolution for the M67 read/use/return pipeline."""
from collections import Counter
from functools import cache

from .evidence import check
from .reader_bank import orders, compile_tree, tape_shift
from .readout_gates import fire


def gate(v, g, back=False):
    if g[0] != "SWAP":
        return fire(v, g, back)
    bits = (1 << g[1]) | (1 << g[2])
    return {(i ^ bits if (i & bits).bit_count() == 1 else i): z for i, z in v.items()}


def norm(v):
    return sum(x*x+y*y for x, y in v.values())


def primitive(v):
    """Remove common powers of two only. No global phase is dropped."""
    factors = 0
    for a, b in v.values():
        factors |= abs(a) | abs(b)
    if not factors:
        raise ArithmeticError("zero state")
    shift = (factors & -factors).bit_length()-1
    if shift:
        return {i: (a >> shift, b >> shift) for i, (a, b) in v.items()}
    return v


def apply(v, body, events, back):
    for pos in events:
        v = gate(v, body[pos], back)
    return v


def circuit_test(r, task, contexts):
    body = compile_tree(task["tree"], r)
    routes, depth, width = orders(body)
    scale = 1 << (sum(g[0] == "H" for g in body)//2)
    trials = 0
    for i in task["scope"]:
        for a, vector in enumerate(contexts[i]["vectors"]):
            for cz in range(4):
                change = cz ^ ((a & cz) << 1)
                before = {v | (cz << (r+2)): (x, y) for v, x, y in vector}
                wanted = {v | (change << (r+2)): (scale*x, scale*y) for v, x, y in vector}
                reverse = {v: (x*scale**2, y*scale**2) for v, (x, y) in before.items()}
                for path, back in routes:
                    out = apply(before, body, path, False)
                    if out != wanted or apply(out, body, back, True) != reverse:
                        raise ArithmeticError(("reader contract", r, i, a, cz))
                    trials += 1
    return {"gates": body, "depth": depth, "scratch": width-r-4,
            "contexts": task["scope"], "executions": trials,
            "reordered": routes[0][0] != routes[1][0], "orders": routes}


def certify(lib, reference):
    price, records = Counter(), {}
    for key, scopes in [*lib["certified"].items(), ("whole", lib["whole"])]:
        r = 3 if key == "whole" else int(key)
        trials = [circuit_test(r, case, reference[str(r)]["contexts"]) for case in scopes]
        for v in trials:
            price.update(readers=1, contexts=len(v["contexts"]), executions=v["executions"],
                         different_orders=int(v["reordered"]))
            price["max_depth"] = max(price["max_depth"], v["depth"])
            price["max_gates"] = max(price["max_gates"], len(v["gates"]))
            price["max_scratch"] = max(price["max_scratch"], v["scratch"])
        records[key] = trials
    return records, dict(price)


@cache
def costs(bank):
    return bank.costs()


def service(v, bank, tape, back=False):
    """A marked O operation, including the actual D-to-R update.

    The serial control edge goes between adjacent instruction sites. A tape
    line is a data wire: even its inactive passes contribute to the count.
    """
    old = norm(v)
    if back:
        tape = tape_shift(tape, True)
    else:
        for g in bank.record:
            v = gate(v, g)
    on = idle = h = 0
    for g, live in bank.dispatch(tape, back):
        if live:
            v = gate(v, g, back)
            h += g[0] == "H"
            on += 1
        else:
            idle += 1
    fired = sum(line & 1 for line in tape)
    if back:
        for g in reversed(bank.record):
            v = gate(v, g, True)
    else:
        tape = tape_shift(tape)
    fee = costs(bank)
    if fired > 1 or on+idle != fee["gated"] or norm(v) != old << h:
        raise ArithmeticError("inconsistent marked operation")
    return primitive(v), tape, {"calls": fired, "on": on, "idle": idle, "rotation": fee["rotation"],
                                "record": fee["record"], "steps": fee["steps"]}


def check_body(bank, schedule):
    """Static shape verifier: only neighbor swaps on the tape, fixed gate ports."""
    expected = costs(bank)
    check(expected["record"], bank.r)
    check(expected["rotation"], 23*len(bank.table))
    tape = bank.table
    for i in range(24):
        open_lanes = [j for j, lane in enumerate(tape) if lane & 1]
        check(len(open_lanes), int(i+1 in schedule))
        after = tape_shift(tape)
        check(tape_shift(after, True), tape)
        tape = after
    check(tape, bank.table)
