"""M63. A single packed selector and one paid M57 bank at a time."""
from collections import Counter
from typing import NamedTuple

from .finite_store import Store, TAG, field

WINDOW = 16
CHANGE = 3
MODES = ("cold", "one", "gap", "lru")
POLICIES = ("switch", "wait", "many")
UNSET = 4


def available(bank, adaptive=False):
    r, h, words = bank
    if not (1 <= r <= 32 and h >= 0 and not h & (h-1) and words >= 0):
        raise ValueError("bad physical bank")
    room = words-int(adaptive)
    return tuple(p for p, ok in zip(MODES, (True, room >= 2, h > 0 and room >= 1+r+h, room >= 1+r))
                 if ok)


class Selector(NamedTuple):
    previous: int
    valid: int
    position: int
    eligible: int
    repeated: int
    active: int
    next_mode: int
    last: int

    def pack(self):
        if (not self.valid and self.previous or not self.position >= self.eligible >= self.repeated
                or self.last > UNSET):
            raise ValueError("inconsistent selector word")
        return (field(self.previous, 64) | field(self.valid, 1) << 64 |
                field(self.position, 4) << 65 | field(self.eligible, 5) << 69 |
                field(self.repeated, 5) << 74 | field(self.active, 2) << 79 |
                field(self.next_mode, 2) << 81 | field(self.last, 3) << 83)

    @classmethod
    def read(cls, word):
        value = cls(word & TAG, (word >> 64) & 1, (word >> 65) & 15, (word >> 69) & 31,
                    (word >> 74) & 31, (word >> 79) & 3, (word >> 81) & 3, (word >> 83) & 7)
        if value.pack() != word:
            raise ValueError("noncanonical selector")
        return value


def initial(allowed):
    k = MODES.index("gap") if "gap" in allowed else 0
    return Selector(0, 0, 0, 0, 0, k, k, UNSET).pack()


def observe(word, call, cap, allowed, policy):
    """Only the previous completed window can change the current serving rule."""
    state = Selector.read(word)
    current = state.next_mode
    if MODES[state.active] not in allowed or MODES[current] not in allowed or policy not in POLICIES:
        raise ValueError("unavailable controller")
    fit = int(call.size <= cap)
    pos = state.position+1
    n = state.eligible+fit
    repeat = state.repeated+int(fit and state.valid and call.tag == state.previous)
    last, following = state.last, current
    if pos == WINDOW:
        if not n:
            option = "cold"
        elif 4*repeat >= n:
            option = "lru" if policy == "many" else "one"
        else:
            option = "gap"
        suggestion = MODES.index(option) if option in allowed else 0
        if policy != "wait" or suggestion == last:
            following = suggestion
        last = suggestion
        pos = n = repeat = 0
    new = Selector(call.tag if fit else 0, fit, pos, n, repeat, current, following, last)
    return MODES[current], state.active != current, new.pack()


class Segment:
    """A fresh instance has no predecessor. Counters are output-only."""
    def __init__(self, mode, cap, bank):
        if mode not in available(bank):
            raise ValueError("cannot provision this mode")
        r, h, _ = bank
        self.store = Store(cap, mode, (r, max(1, h), 0), False)
        self.setup = self.served = self.calls = 0

    def serve(self, call):
        self.store.begin()
        hit = self.store.visit(call.tag, call.size, call.load)
        self.setup += 0 if hit else call.load
        self.served += call.service
        self.calls += 1
        return hit

    def price(self):
        """Exact price if retired at this cut. No state is passed to another branch."""
        s = self.store
        return (self.setup+self.served+s.rent+s.probes+2*s.admit+
                sum(s.decisions().values())+sum(s.operations(True).values()))

    def invoice(self, closed):
        s = self.store
        return Counter(build=self.setup, serve=self.served, rent=s.rent, probe=s.probes,
                       tags=2*s.admit, **{"fee_"+k: v for k, v in s.decisions().items()},
                       **s.operations(closed))

    def retire(self):
        s = self.store
        counts = Counter(calls=self.calls, hits=s.hits, admissions=s.admit, expired=s.expired,
                         blocked_gates=s.full_sites, blocked_slots=s.full_tags,
                         replaced_history=s.collisions, retired=s.close())
        if any(s.snapshot()) or self.price() != sum(self.invoice(True).values()):
            raise ArithmeticError("incomplete retirement or charge")
        return counts


TRAFFIC = ("initial", "final", "control", "tags_read", "tags_write", "history", "selector_io")


def cost(bill, rate=1):
    return sum(bill.values())+(rate-1)*sum(bill.get(k, 0) for k in TRAFFIC)


def execute(stream, cap, bank, rule, *, trace=None):
    """One pass. The stream can be an iterator with no length and no rewind."""
    adaptive = rule in POLICIES
    if not adaptive and rule not in available(bank):
        raise ValueError("unknown or unaffordable policy")
    monitored = adaptive and bank[2] > 0
    modes = available(bank, monitored)
    selector = initial(modes) if monitored else None
    mode = MODES[Selector.read(selector).active] if monitored else "cold" if adaptive else rule
    cache = Segment(mode, cap, bank)
    book, events = Counter(selector_io=int(monitored)), Counter(switches=0, flushed=0)
    maximum = {"words": 0, "live": 0, "peak_gates": 0}
    timeline = []
    jobs = 0

    def limits():
        s = cache.store
        maximum["words"] = max(maximum["words"], s.words+int(monitored))
        maximum["live"] = max(maximum["live"], s.live)
        maximum["peak_gates"] = max(maximum["peak_gates"], s.peak)
        if maximum["words"] > bank[2] or maximum["live"] > cap or maximum["peak_gates"] > cap+512:
            raise ArithmeticError("service exceeded its physical budget")

    def close():
        limits()
        counts = cache.retire()
        events.update(counts)
        book.update(cache.invoice(True))
        return counts["retired"]

    def snapshot():
        values = ([selector] if monitored else [])+cache.store.snapshot()
        return [f"{v:032x}" for v in values]

    for call in stream:
        jobs += 1
        changed = False
        if monitored:
            mode, changed, selector = observe(selector, call, cap, modes, rule)
            book.update(selector_io=2, statistic=3)
            if not (jobs % WINDOW):
                book["threshold"] += 1+int(rule == "wait")
            if changed:
                removed = close()
                events.update(switches=1, flushed=removed)
                book["reconfigure"] += CHANGE
                cache = Segment(mode, cap, bank)
        hit = cache.serve(call)
        if trace is not None or not jobs % WINDOW:
            due = book+cache.invoice(False)
            tally = dict(mode=mode, hits=events["hits"]+cache.store.hits,
                         switches=events["switches"], bill=dict(due), state=snapshot())
            if trace is not None:
                trace.append(dict(job=jobs-1, tag=f"{call.tag:016x}", hit=hit, changed=changed,
                                  charge=cost(due), **tally))
            if not jobs % WINDOW:
                timeline.append(tally)
    close()
    if monitored:
        selector = 0
        book["selector_io"] += 1
    if events["calls"] != jobs or events["hits"] > jobs or selector not in (None, 0):
        raise ArithmeticError("bad service tally")
    return {"windows": timeline, "bill": dict(book), "charge": cost(book),
            "counts": dict(events), "peak": maximum}
