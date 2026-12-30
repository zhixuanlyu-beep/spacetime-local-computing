"""M63 post hoc trial. One bank, expiring leases and paid request-level admission."""
from collections import Counter

from .finite_store import TAG, field, fields, resident

VARIANTS = ("burst", "protect", "replace")


def update(word, request, fit):
    previous, valid, left = word & TAG, (word >> 64) & 1, word >> 65
    if left not in range(5) or not valid and previous:
        raise ValueError("invalid burst selector")
    repeat = bool(fit and valid and previous == request)
    count = 4 if repeat else max(0, left-1)
    state = ((field(request, 64) | (1 << 64)) if fit else 0) | (count << 65)
    return state, repeat, count


class Bank:
    """Only control, statistic and packed resident words cross a call boundary."""
    def __init__(self, cap, bank, policy):
        slots, _, available = bank
        if (policy not in VARIANTS or not 1 <= cap <= 127 or
                not 1 <= slots <= 32 or slots+2 > available):
            raise ValueError("cannot allocate this bank")
        self.cap = cap
        self.policy = policy
        self.control = self.statistic = 0
        self.labels = [0]*slots

    def snapshot(self):
        return [f"{v:032x}" for v in (self.control, self.statistic, *self.labels)]

    def visit(self, call):
        now = field((self.control & 65535)+1, 16)
        mask = self.control >> 32
        fit = call.size <= self.cap
        self.statistic, adjacent, left = update(self.statistic, call.tag, fit)
        permit = self.policy == "replace" or (self.policy == "burst" and left > 0)
        bill = Counter(serve=call.service, control=4, selector_io=2, statistic=3,
                       invocations=1, updates=int(fit), expiry=mask.bit_count(),
                       tags_read=mask.bit_count())
        hit, used, expired, victims = None, 0, 0, 0
        oldest = None
        for j, word in enumerate(self.labels):
            if not mask >> j & 1:
                continue
            key, size, last, deadline = fields(word)
            if now > deadline:
                mask ^= 1 << j
                self.labels[j] = 0
                bill["tags_write"] += 1
                expired += 1
                continue
            used += size
            if key == call.tag:
                if size != call.size or hit is not None:
                    raise ArithmeticError("inconsistent label")
                hit = j
            if oldest is None or last < oldest[0]:
                oldest = (last, j, size)
        bill["rent"] += mask.bit_count()
        bill["probe"] += int(bool(mask))
        blocked = False
        slot = hit
        if hit is None:
            bill["build"] += call.load
            if fit:
                while used+call.size > self.cap or mask.bit_count() == len(self.labels):
                    if not permit:
                        blocked = True
                        break
                    if victims:
                        bill["tags_read"] += mask.bit_count()
                        oldest = min(((word >> 71) & 65535, i, (word >> 64) & 127)
                                     for i, word in enumerate(self.labels) if (mask >> i) & 1)
                    _, j, length = oldest
                    mask ^= 1 << j
                    used -= length
                    self.labels[j] = 0
                    bill["tags_write"] += 1
                    bill["victims"] += 1
                    victims += 1
                if not blocked:
                    free = (mask+1) & ~mask
                    slot = free.bit_length()-1
                    mask |= free
                    bill["tags"] += 2
        peak = used+(call.size if hit is None else 0)
        admitted = int(hit is None and slot is not None)
        if slot is not None:
            self.labels[slot] = resident(call.tag, call.size, now, now+32)
            bill["tags_write"] += 1
        live = used+admitted*call.size
        if live > self.cap or mask.bit_length() > len(self.labels) or peak > self.cap+512:
            raise ArithmeticError("capacity exceeded")
        self.control = now | ((now-1) << 16) | (mask << 32)
        # These fields are emitted to the observer. They are never read by the next decision.
        flags = (int(hit is not None) | admitted << 1 | int(blocked) << 2 |
                 int(permit) << 3 | int(adjacent) << 4 | int(fit) << 5)
        event = [flags, left, expired, victims, live, peak, sum(bill.values())]
        return bill, event

    def close(self):
        active = (self.control >> 32).bit_count()
        self.control = self.statistic = 0
        self.labels[:] = [0]*len(self.labels)
        return active


def serve(stream, cap, bank, policy):
    cache = Bank(cap, bank, policy)
    words = len(cache.labels)+2
    bill = Counter(initial=words)
    timeline, cuts = [], []
    totals = Counter()
    for call in stream:
        fees, row = cache.visit(call)
        bill.update(fees)
        flags, left, expired, victims, live, peak, _ = row
        totals.update(calls=1, hits=flags & 1, admissions=(flags >> 1) & 1,
                      blocked=(flags >> 2) & 1, permits=(flags >> 3) & 1, adjacent=(flags >> 4) & 1,
                      fits=flags >> 5, expired=expired, victims=victims)
        totals["live"] = max(live, totals["live"])
        totals["peak"] = max(peak, totals["peak"])
        timeline.append(row)
        if len(timeline) % 16 == 0:
            cuts.append([sum(bill.values()), cache.snapshot()])
    totals["retired"] = cache.close()
    bill["final"] = words
    if (totals["admissions"] != totals["expired"]+totals["victims"]+totals["retired"] or
            any(int(w, 16) for w in cache.snapshot()) or
            sum(bill.values()) != 2*words+sum(t[-1] for t in timeline)):
        raise ArithmeticError("incomplete bill")
    return {"bill": dict(bill), "charge": sum(bill.values()), "counts": dict(totals),
            "events": timeline, "cuts": cuts}
