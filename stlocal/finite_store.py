"""M57 online state. The only information retained by the policy is in the packed words.

A caller can collect bills and trace lines, but no decision depends on their contents.
All indices passed to the controller are functions of current content, never catalog IDs.
"""
from hashlib import sha256

TAG = (1 << 64) - 1
WORD = (1 << 128) - 1
VALID = 1 << 64


def field(x, width):
    if type(x) is not int or not 0 <= x < 1 << width:
        raise ValueError(f"field does not fit {width} bits")
    return x


def label(raw):
    return int.from_bytes(sha256(raw).digest()[:8], "big")


def pack(truth, ends, macros):
    """Cache exactly the boundaries and substitutions, never a pointer to a plan."""
    if not 0 < ends < 1 << 63 or len(macros) > 10:
        return None
    value = VALID | field(truth, 64) | (ends << 65) | (len(macros) << 128)
    for i, entry in enumerate(macros):
        start, end, key, a, b, c = entry
        if end <= start or len({a, b, c}) != 3:
            raise ValueError("bad substitution")
        record = field(start, 6) | (field(end-start, 2) << 6) | (field(key, 8) << 8)
        for j, wire in enumerate((a, b, c)):
            record |= field(wire, 7) << (16+j*7)
        value |= record << (132+i*37)
    return tuple((value >> shift) & WORD for shift in range(0, 512, 128))


def unpack(words):
    head, w1, w2, w3 = words
    data = field(w1, 128) | (field(w2, 128) << 128) | (field(w3, 128) << 256)
    truth, ends = head & TAG, head >> 65
    n = data & 15
    data >>= 4
    records = []
    for _ in range(n):
        begin = data & 63
        wires = [(data >> (16+7*j)) & 127 for j in range(3)]
        records.append((begin, begin+((data >> 6) & 3), (data >> 8) & 255, *wires))
        data >>= 37
    if pack(truth, ends, records) != tuple(words):
        raise ValueError("noncanonical layout")
    return truth, ends, tuple(records)


class Layout:
    def __init__(self, count):
        if count < 0 or count & (count-1):
            raise ValueError("layout slots must be zero or a power of two")
        self.words = [0]*(4*count)
        self.count = count
        self.reads = self.writes = self.replaced = self.overflow = self.hits = 0

    def lookup(self, truth, index):
        if self.count:
            j = (index & (self.count-1))*4
            head = self.words[j]
            self.reads += 1
            if head & VALID and head & TAG == truth:
                self.hits += 1
                self.reads += 3
                return unpack((head, *self.words[j+1:j+4])), True
            return None, bool(head)
        return None, False

    def insert(self, index, words, occupied):
        if not self.count:
            return
        if words is None:
            self.overflow += 1
            return
        j = (index & (self.count-1))*4
        self.replaced += int(occupied)
        self.words[j:j+4] = words
        self.writes += 4


def resident(tag, size, last, deadline):
    """Tag bits 0..63, size 64..70, last 71..86 and deadline 87..102."""
    return (field(tag, 64) | (field(size, 7) << 64) | (field(last, 16) << 71)
            | (field(deadline, 16) << 87))


def fields(word):
    return word & TAG, (word >> 64) & 127, (word >> 71) & 65535, word >> 87


class Store:
    """One scan per invocation, a fresh scan for each additional LRU victim."""

    def __init__(self, cap, rule, banks, uses_layout):
        slots, history, layouts = banks
        if (not 1 <= slots <= 32 or not 1 <= cap <= 127 or not 0 < history
                or history & (history-1) or rule not in ("cold", "gap", "one", "lru")):
            raise ValueError("invalid bank limits or rule")
        self.cap = cap
        self.rule = rule
        self.control = 0
        slots = 1 if rule == "one" else slots
        self.tags = [0]*(slots if rule != "cold" else 0)
        self.history = [0]*(history if rule == "gap" else 0)
        self.layouts = Layout(layouts if uses_layout else 0)
        self.words = int(rule != "cold")+len(self.tags)+len(self.history)+len(self.layouts.words)
        # Output counters only. The controller never branches on them.
        self.control_io = self.tag_reads = self.tag_writes = self.past_io = 0
        self.hits = self.checks = self.updates = self.expired = self.victims = self.admit = 0
        self.rent = self.probes = self.collisions = self.lookback = 0
        self.full_tags = self.full_sites = self.expiry_checks = 0
        self.peak = self.live = self.occupancy = 0

    def begin(self):
        if self.rule != "cold":
            self.control_io += 2
            self.control = (self.control & ~(65535 << 16)) | ((self.control & 65535) << 16)

    def oldest(self, mask):
        best = 65536
        where = 0
        while mask:
            bit = mask & -mask
            item = self.tags[bit.bit_length()-1]
            self.tag_reads += 1
            last = (item >> 71) & 65535
            if last < best:
                best, where, size = last, bit, (item >> 64) & 127
            mask -= bit
        if not where:
            raise ValueError("cannot evict from empty bank")
        return where, size

    def visit(self, tag, size, price, allowed=True, trace=None):
        """One invocation. Only the program, static rule and packed words are visible."""
        if self.rule == "cold":
            self.peak = max(self.peak, size)
            if trace is not None:
                trace.update(hit=False, admit=False, sites=0)
            return False
        header = self.control
        now = (header & 65535)+1
        if now > 65535:
            raise OverflowError("invocation counter exhausted")
        start = (header >> 16) & 65535
        active = pending = header >> 32
        self.control_io += 2
        tags = self.tags
        eligible = allowed and size <= self.cap
        gap = self.rule == "gap"
        oldest = 65536
        hit = used = selected = prior = until = 0
        victim = width = 0
        self.checks += 1
        self.updates += int(eligible)
        self.tag_reads += active.bit_count()
        if gap:
            self.expiry_checks += active.bit_count()
        while pending:
            bit = pending & -pending
            pending -= bit
            i = bit.bit_length()-1
            entry = tags[i]
            if gap and (entry >> 87) < now:
                if trace is not None:
                    trace.setdefault("expired", []).append(entry & TAG)
                tags[i] = 0
                self.tag_writes += 1
                self.expired += 1
                active -= bit
                continue
            length = (entry >> 64) & 127
            last = (entry >> 71) & 65535
            used += length
            if eligible and entry & TAG == tag:
                if hit or length != size:
                    raise ValueError("ambiguous resident")
                hit, prior, until = bit, last, entry >> 87
            if last < oldest:
                victim, width, oldest = bit, length, last
        self.rent += active.bit_count()
        self.probes += int(bool(active))
        take = eligible and not hit
        if gap and eligible:
            self.lookback += 1
            j = tag & (len(self.history)-1)
            past = self.history[j]
            self.past_io += 2
            self.history[j] = tag | (now << 64)
            if past and past & TAG != tag:
                self.collisions += 1
            elif not hit:
                prior = past >> 64
            if prior and prior <= start:
                distance = now-prior
                until = now+min(price-3, distance*2)
                take = take and distance+3 < price
                if take:
                    self.full_tags += int(active.bit_count() == len(tags))
                    self.full_sites += int(used+size > self.cap)
                    take = active.bit_count() < len(tags) and used+size <= self.cap
            else:
                take = False
        if hit:
            self.hits += 1
            selected = hit
        elif take:
            count = 0
            while active and (self.rule == "one" or used+size > self.cap
                              or active.bit_count() == len(tags)):
                if gap:
                    raise ValueError("gap forced eviction")
                if count:
                    victim, width = self.oldest(active)
                i = victim.bit_length()-1
                if trace is not None:
                    trace.setdefault("victims", []).append(tags[i] & TAG)
                tags[i] = 0
                self.tag_writes += 1
                self.victims += 1
                count += 1
                active -= victim
                used -= width
            selected = (active+1) & ~active
            active |= selected
            self.admit += 1
        if selected:
            tags[selected.bit_length()-1] = resident(tag, size, now, until)
            self.tag_writes += 1
        occupied = used+(size if take else 0)
        if occupied > self.cap or active >= (1 << len(tags)):
            raise ArithmeticError("resident overflow")
        self.occupancy = max(self.occupancy, active.bit_count())
        self.live = max(self.live, occupied)
        self.peak = max(self.peak, used+(0 if hit else size))
        self.control = now | (start << 16) | (active << 32)
        if trace is not None:
            trace.update(hit=bool(hit), admit=bool(take), sites=occupied, prior=prior,
                         active=active, deadline=until if selected and gap else None)
        return bool(hit)

    def snapshot(self):
        return ([self.control] if self.tags else []) + self.tags + self.history + self.layouts.words

    def close(self):
        remaining = (self.control >> 32).bit_count()
        if self.admit != self.expired+self.victims+remaining:
            raise ArithmeticError("incomplete retirement")
        self.control = 0
        for bank in (self.tags, self.history, self.layouts.words):
            for i in range(len(bank)):
                bank[i] = 0
        return remaining

    def operations(self, closed):
        table = self.layouts
        return dict(initial=self.words, final=self.words if closed else 0,
                    control=self.control_io, tags_read=self.tag_reads, tags_write=self.tag_writes,
                    history=self.past_io, layout_read=table.reads, layout_write=table.writes)

    def decisions(self):
        return dict(invocations=self.checks, updates=self.updates, victims=self.victims,
                    history=self.lookback, expiry=self.expiry_checks)
