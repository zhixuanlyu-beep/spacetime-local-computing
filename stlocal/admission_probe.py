"""Replay a slice of a live M63 policy. Hindsight prices are computed after service."""
from argparse import ArgumentParser
import json

from .burst_store import VARIANTS, serve
from .burst_trial import material as fresh
from .edition import spec
from .m63 import jobs, material
from .promise_bound import bound
from .switch_oracle import intervals, optimum
from .switch_store import MODES, POLICIES, available, execute


def probe(case, order, cap, scale, policy, start=64, length=4, follow=False):
    cfg = spec("M63")
    if cap not in cfg["gates"] or scale not in cfg["banks"] or not (0 <= start <= start+length <= 320):
        raise ValueError("unregistered capacity or invalid slice")
    corpus = fresh() if follow else material()
    bank = cfg["banks"][scale]
    if case not in corpus["cases"] or order not in corpus["cases"][case]["orders"]:
        raise ValueError("unknown request stream")
    allowed = (*available(bank), "switch", *VARIANTS) if follow else (*available(bank), *POLICIES)
    if policy not in allowed:
        raise ValueError("policy unavailable in this trial or bank")
    record = corpus["cases"][case]
    actions = [x.calls[0] for x in jobs(record, corpus["programs"])]
    sequence = record["orders"][order]
    stream = [actions[k] for k in sequence]
    trace = []
    if policy in VARIANTS:
        run = serve(iter(stream), cap, bank, policy)
        paid = bank[0]+2
        for i, action in enumerate(run["events"]):
            flag, counter, expired, victims, live, peak, price = action
            paid += price
            trace.append(dict(job=i, tag=f"{stream[i].tag:016x}", hit=bool(flag & 1),
                              admitted=bool(flag & 2), blocked=bool(flag & 4), permit=bool(flag & 8),
                              repeat=bool(flag & 16), fits=bool(flag & 32), left=counter,
                              expired=expired, victims=victims, live=live, peak=peak, charge=paid))
    else:
        run = execute(iter(stream), cap, bank, policy, trace=trace)
        for item in trace:
            del item["state"], item["bill"]
    output = {"case": case, "order": order, "follow_up": follow, "gates": cap, "bank": scale,
              "policy": policy, "events": trace[start:start+length], "counts": run["counts"],
              "bill": run["bill"], "total": run["charge"],
              "fixed": {p: execute(iter(stream), cap, bank, p)["charge"] for p in available(bank)}}
    if follow:
        plan = bound(actions, sequence, cap, bank[0])
        output["promise_minimum"] = plan["best"]
        output["promised_before_and_after"] = plan["path"][start:start+length+1]
    else:
        plan = optimum(intervals(stream, cap, bank), 4)
        output["segment_minimum"] = plan["best"]
        output["best_segments_end_exclusive"] = plan["plan"]
    return output


def main():
    cfg = spec("M63")
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("fold", choices=cfg["folds"])
    parser.add_argument("family", choices=cfg["families"])
    parser.add_argument("order", choices=(*cfg["orders"], "jitter"))
    parser.add_argument("gates", type=int, choices=cfg["gates"])
    parser.add_argument("bank", choices=cfg["banks"])
    parser.add_argument("--policy", choices=MODES+POLICIES+VARIANTS, default="switch")
    parser.add_argument("--start", type=int, default=64)
    parser.add_argument("--length", type=int, default=4)
    parser.add_argument("--follow-up", action="store_true")
    args = parser.parse_args()
    try:
        result = probe(args.fold+"/"+args.family, args.order, args.gates, args.bank,
                       args.policy, args.start, args.length, args.follow_up)
    except ValueError as error:
        parser.error(str(error))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
