"""A finite observer with a single token and explicitly routed control.

There is a static instruction store at each rail vertex. Forward and reverse
instructions are addressed by the incoming token. No program is built from a
measured trajectory. The two maximal templates are public calibration data.
"""
from collections import Counter
from dataclasses import dataclass, field
from functools import lru_cache

from .ballot import Ballot, FULL, walk
from .causal_clock import background, impulse
from .cut_memory import Audit, Observation, Pattern, Window, port, receive, send
from .dilation import Boundary
from .dyadic import Capacity
from .feedback import Wave

OPS = ("west", "east", "sense", "swap", "copy", "carry", "offset", "first", "second",
       "arm", "mix1", "phase", "switch", "mix2", "rank", "expand")
L, R = -16, 7
PAIRED = Window(2)
KNOWN = Window(2, "fixed")
MODES = {"fixed": KNOWN, "paired": PAIRED, "raw": FULL, "ranked": FULL}
HOP = {"west": -1, "east": 1}
INVERSE = {"west": "east", "east": "west"}


def seed():
    return background(20, (0, 0, 1, 0), (0, 2, 2))


@lru_cache(maxsize=1)
def terminal():
    """Calibrate on one known, unadvanced template, without any event log."""
    return send(seed(), KNOWN, 2, True)


@lru_cache(maxsize=2)
def opportunities(right):
    """Compile from the known final arrows and entry template before any trial."""
    traces = Audit([]), Audit([])
    if receive(terminal(), KNOWN, 2, True, right=right, audits=traces) != seed():
        raise Pattern("template not closed")
    return tuple(tuple(reversed(a.events)) for a in traces)


def site_of(edge):
    return edge if edge < 0 else edge+1


def edge_of(site):
    return site if site < 0 else site-1


def rank(word):
    if type(word) is not int or not 0 <= word < 1 << 20:
        raise Pattern("expected twenty direction bits")
    hi, lo = divmod(word, 1 << 14)
    return 14*walk(14, lo)+walk(6, hi, right=True)


@dataclass(frozen=True)
class Route:
    mode: str
    right: bool
    width: int
    sites: tuple
    offset_bits: int
    instructions: tuple
    capture: int
    armed: int
    forward: dict = field(repr=False, compare=False)
    reverse: dict = field(repr=False, compare=False)

    def costs(self):
        """One possible fixed layout. Program and work are different resources."""
        count = len(self.instructions)
        ops = Counter(op for _, op, _ in self.instructions)
        hops = ops["west"]+ops["east"]
        pc = count.bit_length()
        data = 0 if self.mode == "fixed" else 1 + (4 if self.mode in ("raw", "ranked") else 0)
        scratch = 20 if self.mode == "ranked" else 0
        counters = self.offset_bits*len(self.sites)
        # Each possible token location has a presence bit, a direction bit, the
        # instruction index and all payload lanes. Only one slot is occupied.
        buffers = (R-L+1)*(2+pc+data)
        # Each local table stores both directions as explicit addressed records.
        # Address PC, four opcode bits, five argument bits. Site is implicit.
        local_rom = 2*count*(pc+4+5)
        cleanup = self.armed-self.capture+int(self.mode == "ranked")
        bounds = (0, self.capture, self.armed, count-cleanup, count)
        segments = {}
        for name, begin, end in zip(("observe", "distribute", "graph", "clear"),
                                    bounds[:-1], bounds[1:], strict=True):
            moves = sum(op in HOP for _, op, _ in self.instructions[begin:end])
            segments[name] = {"actions": end-begin, "hops": moves}
        return {"retained": self.width, "scratch_record": scratch, "offsets": counters,
                "payload_width": data, "pc_width": pc, "rail_slots": buffers,
                "mutable_layout": self.width+scratch+counters+buffers,
                "hops": hops, "routed_data_slots": data*hops, "routed_control_slots": (1+pc)*hops,
                "compact_program_bits": 14*count, "local_dispatch_bits": local_rom,
                "codec_flat_rom_bits": (15*(1 << 20)+20*(1 << 15)) if scratch else 0,
                "actions": count, "ops": dict(ops), "record_ready": self.capture,
                "capture_hops": sum(op in HOP for _, op, _ in self.instructions[:self.capture]),
                "ready_for_graph": self.armed, "segments": segments}


@lru_cache(maxsize=8)
def compile_route(mode, right=False):
    if mode not in MODES or type(right) is not bool:
        raise ValueError("unknown rail")
    window = MODES[mode]
    width = 15 if mode == "ranked" else window.width
    points = tuple(site_of(e) for e in window.selected)
    offsets = 0 if not points else 1 if mode == "paired" else 4
    program = []
    position = 0

    def emit(op, value=0):
        nonlocal position
        if op not in OPS or not 0 <= value < 32:
            raise ValueError("instruction out of range")
        program.append((position, op, value))
        position += HOP.get(op, 0)
        if not L <= position <= R:
            raise Boundary("token route left the rail")

    def move(site):
        while site != position:
            emit("west" if site < position else "east")

    for index, x in enumerate(points):
        move(x)
        emit("sense")
        move(0)
        emit("swap", index)
    if mode == "ranked":
        emit("rank")
    capture = len(program)
    # Outward, so the adjacent inward count is available as a control.
    signs = seed().ring.black
    for x in sorted(points, key=lambda i: (i > 0, abs(i))):
        inner = x+(1 if x < 0 else -1)
        j = points.index(x)
        emit("copy", j)
        move(inner)
        if offsets > 1 and inner in points:
            emit("carry")
        move(x)
        emit("offset", int(signs[edge_of(x)] < 0))
        move(inner)
        if offsets > 1 and inner in points:
            emit("carry")
        move(0)
        emit("copy", j)
    armed = len(program)
    delivery = program[capture:armed]
    counts = Counter()
    emit("arm")
    for bunch, order in enumerate(opportunities(right)):
        mix = "mix1" if bunch == 0 else "mix2"
        emit(mix)
        for x in order:
            move(x)
            counts[x] += 1
            emit("first" if bunch == 0 else "second", counts[x])
        move(0)
        if bunch == 0:
            emit("phase", 2)
        emit(mix)
        if bunch == 0:
            emit("switch")
    for _, op, arg in reversed(delivery):
        emit(INVERSE.get(op, op), arg)
    if mode == "ranked":
        emit("expand")
    if position:
        raise ValueError("control not at readout")
    # This local dispatcher is the only program access in the runtime.
    forward = {i: {} for i in range(L, R+1)}
    reverse = {i: {} for i in range(L, R+1)}
    for pc, (x, op, arg) in enumerate(program):
        forward[x][pc] = op, arg
        reverse[x+HOP.get(op, 0)][pc+1] = INVERSE.get(op, op), arg
    return Route(mode, right, width, points, offsets, tuple(program), capture, armed, forward, reverse)


@dataclass
class Token:
    site: int = 0
    pc: int = 0
    bit: int = 0
    carry: int = 0


@dataclass
class Trace:
    """Write-only evidence. The controller never reads this object."""
    fired: list = field(default_factory=list)
    offsets: dict = field(default_factory=dict)
    actions: int = 0
    hops: int = 0
    data_ones: int = 0
    sensed: list = field(default_factory=list)


class Machine:
    def __init__(self, route, state, *, undo=False, capacity=None):
        if capacity is not None and (type(capacity) is not int or capacity < route.width):
            raise Capacity("insufficient persistent record space")
        code = state.register
        if type(code) is not int or not 0 <= code < 1 << route.width:
            raise Pattern("record out of range")
        if not undo and code:
            raise Pattern("entry requires a blank record")
        if undo and route.mode == "ranked":
            Ballot.validate(code)
        self.route = route
        self.world, self.a, self.b = state.world, state.first, state.second
        self.token = Token(pc=len(route.instructions) if undo else 0)
        self.delta = dict.fromkeys(route.sites, 0)
        self.word = 0 if route.mode == "ranked" else code
        self.label = code if route.mode == "ranked" else 0

    @property
    def code(self):
        return self.label if self.route.mode == "ranked" else self.word

    def output(self, *, undo=False):
        """External boundary monitor. It never supplies a firing decision."""
        pc = 0 if undo else len(self.route.instructions)
        if self.token != Token(pc=pc) or any(self.delta.values()):
            raise Pattern("not at a clean boundary")
        if self.route.mode == "ranked" and self.word or undo and self.code:
            raise Pattern("dirty record workspace")
        return Observation(self.world, self.a, self.b, self.code)

    def mark(self, memory, width):
        """Central, nondestructive XOR into a separate environmental register."""
        if self.token.site or self.token.pc != len(self.route.instructions):
            raise Boundary("record unavailable at this port")
        if (type(width) is not int or not 0 <= width <= self.route.width
                or type(memory) is not int or not 0 <= memory < 1 << width):
            raise Capacity("mark exceeds its allocation")
        return memory ^ (self.code & ((1 << width)-1))

    def step(self, back=False, *, blocked=None, audit=None):
        t = self.token
        x = t.site
        port_table = self.route.reverse if back else self.route.forward
        entry = port_table.get(x, {}).get(t.pc)
        if entry is None:
            raise Boundary("no enabled local instruction")
        op, arg = entry
        if op in HOP:
            target = x+HOP[op]
            if blocked == min(x, target):
                raise Boundary("rail link unavailable")
            t.site = target
            if audit is not None:
                audit.hops += 1
                audit.data_ones += t.bit+t.carry.bit_count()
        elif op == "sense":
            t.bit ^= int(self.world.ring.black[edge_of(x)] < 0)
            if audit is not None:
                audit.sensed.append((x, t.pc))
        elif op == "swap":
            memory = (self.word >> arg) & 1
            self.word ^= (memory ^ t.bit) << arg
            t.bit = memory
        elif op == "copy":
            t.bit ^= (self.word >> arg) & 1
        elif op == "carry":
            t.carry ^= self.delta[x]
        elif op == "offset":
            if self.route.mode == "paired":
                value = t.bit ^ arg
            else:
                value = t.carry + (1 if x < 0 else -1)*(t.bit-arg)
            if not 0 <= value < 1 << self.route.offset_bits:
                raise Pattern("prefix count outside the local register")
            self.delta[x] ^= value
            if audit is not None and self.delta[x]:
                audit.offsets[x] = self.delta[x]
        elif op in ("first", "second"):
            if arg > self.delta.get(x, 0):
                self.world = self.world.fire(x, back=back)
                if op == "first":
                    self.a = impulse(self.a, x, back)
                else:
                    self.b = impulse(self.b, x, back)
                if audit is not None:
                    audit.fired.append((int(op == "second"), x))
        elif op == "arm":
            self.world = self.world.particle()
        elif op == "mix1":
            self.a = self.a.mix(back)
        elif op == "mix2":
            self.b = self.b.mix(back)
        elif op == "phase":
            self.a = self.a.phase(-arg if back else arg)
        elif op == "switch":
            self.world = self.world.toggle(port(self.a))
        elif op == "rank":
            self.label ^= rank(self.word)
        elif op == "expand":
            self.word ^= Ballot.expand(self.label)
        else:
            raise ValueError("unknown instruction")
        t.pc += -1 if back else 1
        if audit is not None:
            audit.actions += 1

    def run(self, back=False, *, blocked=None, audit=None):
        # A cut is signalled solely by the local control address and the token.
        stop = 0 if back else len(self.route.instructions)
        while self.token.pc != stop:
            self.step(back, blocked=blocked, audit=audit)
        return self.output(undo=back)


def start(world):
    return Observation(world, Wave.source(), Wave.source(), 0)
