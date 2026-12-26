"""M35. Retain failed and unrecoverable continuations including their costs."""
from collections import Counter
from hashlib import sha256

from .evidence import canonical
from .logic import bit_rows
from .native import NativeIC, describe
from .native_search import ERRORS, POLICIES
from .native_service import gates
from .net import Cutoff


def wanted(n, truth, row, label):
    x = row[:n]
    address = sum(b << (n-1-j) for j, b in enumerate(x))
    target = row[n] ^ (truth >> address & 1)
    if label == "alone":
        return x+(target,)
    bit = {"and": x[0] & target, "xor": x[0] ^ target, "or_last": x[-1] | target}[label]
    return x+(target, row[-1] ^ bit)


def attempt(net, row, policy, limits, meter, action):
    trace, peak = [], {}
    try:
        value = net.run(row, limit=limits["service_work"], live_limit=limits["service_space"],
                        policy=policy, trace=trace, meter=peak)
    except Cutoff as error:
        return str(error)
    except ValueError as error:
        if str(error) not in ERRORS:
            raise
        return str(error)
    finally:
        meter[action] += len(trace)
        meter["peak"] = max(meter["peak"], peak["peak"])
        meter["loads"] += 1
    return value.outputs


def verify_batch(n, mode, engine, tree, truth, label, limits, policy):
    case = None if label == "alone" else label
    rows = tuple(bit_rows(n+1+int(bool(case))))
    other = "lifo" if policy == "fifo" else "fifo"
    costs = Counter()
    actual, bad, inverse_bad, missing = [], [], [], []
    if engine == "reversible":
        outputs, bill = gates(n, mode, tree, case, rows, policy, other, limits)
        # gates() independently requires the actual terminal batch to recover
        # the complete input, including every cursor and the work bit.
        actual = list(zip(outputs, rows, strict=True))
        costs.update(work=bill["work"], inverse=bill["inverse_work"], loads=bill["loads"],
                     peak=bill["space"], forward_size=bill["gates"], inverse_size=bill["gates"])
    else:
        f = NativeIC(n, tree, engine[-1], mode, case)
        r = NativeIC(n, tree, engine[-1], mode, case, True)
        costs.update(forward_size=len(f.kinds)-f.outputs, inverse_size=len(r.kinds)-r.outputs)
        for x in rows:
            out = attempt(f, x, policy, limits, costs, "work")
            back = (None if isinstance(out, str) else
                    attempt(r, out, other, limits, costs, "inverse"))
            actual.append((out, back))
    example = None
    for i, (x, (out, back)) in enumerate(zip(rows, actual, strict=True)):
        expected = wanted(n, truth, x, label)
        if out != expected:
            bad.append(i)
        if back is None:
            missing.append(i)
        elif back != x:
            inverse_bad.append(i)
        if example is None and (out != expected or back != x):
            example = [x, expected, out, back]
    return {"rows": len(rows), "forward_wrong": bad, "inverse_wrong": inverse_bad,
            "no_inverse": missing, "first_error": example, "cost": dict(costs),
            "data": sha256(canonical(actual)).hexdigest()}


def check_first(n, mode, engine, tree, truth, cfg, limits):
    tested, failed = {}, []
    for label in cfg["contexts"]:
        runs = [verify_batch(n, mode, engine, tree, truth, label, limits, p) for p in POLICIES]
        if runs[0]["data"] != runs[1]["data"] or any(r["first_error"] for r in runs):
            failed.append(label)
        tested[label] = runs
    return {"program": describe(tree, engine), "truth": truth, "failed": failed, "cases": tested}
