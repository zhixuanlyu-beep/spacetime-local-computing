"""M56 candidate stream. The selection loop has only metered, row-restricted access."""
from collections import Counter

ALL = (1 << 32)-1
LOW = (1 << 16)-1


def demanded(names):
    # Incoming address x0 is the high bit; row ID is twice the address plus y.
    if tuple(names) == ("left",):
        return LOW
    if tuple(names) == ("right",):
        return ALL ^ LOW
    return ALL


def singletons(mask):
    while mask:
        bit = mask & -mask
        yield bit
        mask ^= bit


def index(bit):
    return bit.bit_length()-1


class Meter:
    """The complete physical audit is a lookup oracle, never a free filter."""

    def __init__(self, probes, services, names):
        self._probes = probes
        self._services = services
        if not names or len(set(names)) != len(names) or "open" in names:
            raise ValueError("invalid demand")
        self.names = names
        self.log = []
        self.total = 0

    def _charge(self, phase, name, mask, amount, failed):
        self.record["charges"].append([phase, name, mask, amount, failed])
        self.total += amount

    def probe(self, position):
        if self.log and "result" not in self.record:
            raise ValueError("previous candidate has not finished")
        if position != len(self.log)+1 or position > len(self._probes):
            raise ValueError("nonsequential standalone probe")
        self.pos = position
        self.seen = Counter()
        entry = self._probes[position-1]
        self.record = {"id": position, "truth": entry["truth"], "charges": []}
        self.log.append(self.record)
        self._charge("probe", "", ALL, entry["work"], None)
        return entry["truth"]

    def query(self, phase, name, mask):
        if not self.log or "result" in self.record:
            raise ValueError("no active candidate")
        if type(mask) is not int or not 0 < mask <= ALL or self.seen[name] & mask:
            raise ValueError("empty, out of range or duplicate group")
        if self.record["truth"] is None:
            raise ValueError("invalid standalone core")
        if phase == "open" and name == "open":
            report = self._probes[self.pos-1]["open"]
        elif phase in ("screen", "validate") and name in self.names:
            report = self._services[str(self.pos)][name]
        else:
            raise ValueError("unauthorized continuation")
        self.seen[name] |= mask
        failed = report["bad"] & mask
        cost = sum(report["cost"][index(x)] for x in singletons(mask))
        self._charge(phase, name, mask, cost, failed)
        return failed

    def finish(self, result, added=None):
        if not self.log or "result" in self.record:
            raise ValueError("no active candidate")
        if result == "deliver" and (self.record["truth"] is None
                                    or any(self.seen[name] != ALL for name in self.names)
                                    or any(line[-1] for line in self.record["charges"])):
            raise ArithmeticError("cannot deliver an unverified service")
        self.record.update(result=result, end=self.total)
        if added is not None:
            self.record["learn"] = added


def attempt(meter, names, policy, memory):
    if policy in ("open", "used"):
        mask = ALL if policy == "open" else demanded(names)
        if meter.query("open", "open", mask):
            return "reject", None
    if policy in ("two", "learn"):
        for name in names:
            if meter.query("screen", name, memory[name]):
                return "reject", None
    for name in names:
        rest = ALL ^ memory[name] if policy in ("two", "learn") else ALL
        groups = singletons(rest) if policy == "stream" else ([rest] if rest else [])
        for mask in groups:
            failed = meter.query("validate", name, mask)
            if failed:
                if policy == "learn":
                    bit = failed & -failed
                    memory[name] |= bit
                    return "failed", [name, index(bit)]
                return "failed", None
    return "deliver", None


def search(meter, count, names, policy):
    if policy not in ("first", "full", "stream", "two", "learn", "open", "used"):
        raise ValueError("unknown decision rule")
    memory = {name: 3 for name in names}
    found, tried = {}, set()
    for pos in range(1, count+1):
        truth = meter.probe(pos)
        if truth is None:
            meter.finish("invalid")
        elif truth in found or (policy == "first" and truth in tried):
            meter.finish("skip")
        else:
            tried.add(truth)
            result, update = attempt(meter, names, policy, memory)
            meter.finish(result, update)
            if result == "deliver":
                found[truth] = pos
    return found, memory


def coverage(log, goals, cap):
    """No credit for a candidate if the validation group runs out of budget."""
    delivered, halt = {}, None
    spent = 0
    for row in log:
        for phase, name, mask, price, _ in row["charges"]:
            if spent+price > cap:
                halt = [row["id"], phase, name, mask, cap-spent, price]
                spent = cap
                break
            spent += price
        if halt is not None:
            break
        if spent != row["end"]:
            raise ArithmeticError("inconsistent stream bill")
        if row["result"] == "deliver":
            delivered[row["truth"]] = row["id"]
    return {"cap": cap, "spent": spent, "halt": halt, "delivered": sorted(delivered),
            "missed": sorted(set(goals)-set(delivered))}


def confusion(probes, services, names):
    """Offline diagnostic over all candidates. The online policy never calls it."""
    counts = {p: Counter() for p in ("standalone", "two", "open", "used")}
    attainable = set()
    for i, row in enumerate(probes, 1):
        if row["truth"] is None:
            continue
        bad = 0
        for name in names:
            bad |= services[str(i)][name]["bad"]
        if not bad:
            attainable.add(row["truth"])
        decisions = {"standalone": True, "two": not (bad & 3), "open": not row["open"]["bad"],
                     "used": not (row["open"]["bad"] & demanded(names))}
        for key, accept in decisions.items():
            status = ("miss" if bad else "permit") if accept else ("reject" if bad else "refuse")
            counts[key][status] += 1
    return ({k: {event: c[event] for event in ("permit", "reject", "miss", "refuse")}
             for k, c in counts.items()}, sorted(attainable))


def summarize(probes, services, cfg, request, goals):
    names = cfg["requests"][request]
    excluded = [k for k in cfg["contexts"] if k not in names]
    if any(row["truth"] is not None and row["truth"] not in goals for row in probes):
        raise ArithmeticError("unexpected standalone behavior outside target set")
    raw = {}
    for policy in cfg["strategies"]:
        meter = Meter(probes, services, names)
        delivered, memory = search(meter, len(probes), names, policy)
        raw[policy] = {"manifest": {str(t): {"id": i, "allowed": names, "excluded": excluded}
                                    for t, i in delivered.items()},
                       "rows": meter.log, "work": meter.total,
                       "memory": memory if policy in ("two", "learn") else {}}
    costs = raw["full"]["work"]
    diagnoses, attainable = confusion(probes, services, names)
    stats = {}
    for policy, doc in raw.items():
        doc["prefixes"] = [coverage(doc["rows"], goals, costs*j//4) for j in (1, 2, 3, 4)]
        rejected, missed, retried, prior = 0, 0, 0, set()
        phases, outcomes = Counter(), Counter()
        for row in doc["rows"]:
            action = row["result"]
            outcomes[action] += 1
            for phase, _, _, price, _ in row["charges"]:
                phases[phase] += price
            if action in ("skip", "invalid"):
                continue
            if row["truth"] in prior:
                retried += 1
            prior.add(row["truth"])
            actual = all(not services[str(row["id"])][n]["bad"] for n in names)
            if action == "deliver" and not actual:
                raise ArithmeticError("invalid scope")
            rejected += int(action == "reject" and actual)
            missed += int(action == "failed" and policy in ("first", "two", "learn", "open", "used"))
        if sum(phases.values()) != doc["work"]:
            raise ArithmeticError("unpaid event")
        stats[policy] = {"work": doc["work"], "phases": dict(phases),
                         "decisions": dict(outcomes), "retries": retried,
                         "false_refusals": rejected, "escaped": missed,
                         "available": len(doc["manifest"]),
                         "prefixes": [len(r["delivered"]) for r in doc["prefixes"]],
                         "retained": sum(v.bit_count() for v in doc["memory"].values())}
    if any(sorted(map(int, raw[p]["manifest"])) != attainable for p in ("full", "two", "learn", "stream")):
        raise ArithmeticError("lost attainable target despite exhaustive retry")
    reference = max(stats[p]["prefixes"][1] for p in ("full", "stream"))
    better = [key for key in ("two", "learn", "open", "used")
              if stats[key]["available"] == len(attainable) and stats[key]["prefixes"][1] > reference]
    return {"attainable": len(attainable), "filters": diagnoses,
            "policies": stats, "preferred": better}, raw
