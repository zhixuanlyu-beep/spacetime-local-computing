"""M46 local issuer: audits separated from all permit decisions."""
from collections import Counter

from .local_issuer import Issuer
from .pulse_ideals import bitsets
from .pulse_order import SHARED, precedence

POLICIES = ("low", "high", "first", "defer")


def kind(event):
    x, _, sel = event
    return x, sel


def event_id(issuer, pulse, occurrence):
    """Comparison labels, never used as a token guard."""
    ring = issuer.ring
    x, sel = pulse
    j = occurrence
    if x == ring.a.fast:
        j = 3*j if sel == SHARED else 3*(j//2)+1+j % 2
    elif x == ring.a.center:
        j = 2*j+int(sel == SHARED)
    return x, j, sel


def inspect(ring, start, b, limit):
    board = Issuer(ring, b)
    before = precedence(ring, start, b)
    rules = bitsets(before)
    cap = Counter(map(kind, before))
    bits = {e: bit for bit, _, e in rules}
    children = {bit: 0 for bit in bits.values()}
    for event, parents in before.items():
        for p in parents:
            children[bits[p]] |= bits[event]
    full = (1 << len(before))-1
    initial = board.entrance(start)
    queue, visited = [0], {0: (initial, Counter())}
    claims = Counter()
    for done in queue:
        state, counts = visited.pop(done)
        if board.recover(start, state, counts[(ring.a.center, SHARED)]) != counts:
            raise ArithmeticError("lost inverse boundary")
        if done == full and state != initial:
            raise ArithmeticError("tokens did not close")
        forward = {kind(e) for bit, parents, e in rules if not done & bit and not parents & ~done}
        backward = {kind(e) for bit, _, e in rules if done & bit and not children[bit] & done}
        for pulse in board.rules:
            old = board.move(state, pulse, back=True)
            if not counts[pulse]:
                claims["before"] += old is not None
            elif (old is not None) != (pulse in backward):
                raise ArithmeticError("wrong backward permit")
            successor = board.move(state, pulse)
            if counts[pulse] == cap[pulse]:
                claims["after"] += successor is not None
                continue
            if (successor is not None) != (pulse in forward):
                raise ArithmeticError("wrong forward permit")
            if successor is None:
                continue
            if board.move(successor, pulse, back=True) != state:
                raise ArithmeticError("local token inverse")
            event = event_id(board, pulse, counts[pulse])
            after = done | bits[event]
            if not before[event] <= {e for bit, _, e in rules if done & bit}:
                raise ArithmeticError("wrong occurrence")
            claims["arcs"] += 1
            if after not in visited:
                if len(queue) >= limit:
                    raise OverflowError("issuer ideal cap")
                queue.append(after)
                after_counts = counts.copy()
                after_counts[pulse] += 1
                visited[after] = successor, after_counts
            if visited[after][0] != successor:
                raise ArithmeticError("schedule-dependent permits")
    return {"ideals": len(queue), "width": board.width, **claims}


def choose(board, state, policy, remaining=None):
    """Host grant among independent local permits. No trace is inspected."""
    back = remaining is not None
    options = []
    for pulse in board.rules:
        if back and not remaining[pulse]:
            continue
        target = board.move(state, pulse, back)
        if target is not None:
            options.append((board.priority(state, pulse, policy, back), pulse, target))
    if not options:
        raise ArithmeticError("no granted move")
    _, pulse, target = min(options)
    if board.move(target, pulse, not back) != state:
        raise ArithmeticError("not a token inverse")
    return pulse, target


def reverse(board, start, state, pairs, policy):
    """The only duration input is the A close count. No trace/occupations."""
    pending = board.recover(start, state, pairs)
    inverse = []
    for _ in range(sum(pending.values())):
        pulse, state = choose(board, state, policy, pending)
        pending[pulse] -= 1
        inverse.append(event_id(board, pulse, pending[pulse]))
    if state != board.entrance(start) or any(pending.values()):
        raise ArithmeticError("failed to recover token entrance")
    return inverse


def issue(board, start, pairs, policy):
    """Only the stop counter bounds the forward issuer. ID labels are audit outputs."""
    ring = board.ring
    state = board.entrance(start)
    counter, path, frames = Counter(), [], []
    for _ in range(100*ring.n*(pairs+1)):
        pulse, state = choose(board, state, policy)
        path.append(event_id(board, pulse, counter[pulse]))
        frames.append(state)
        counter[pulse] += 1
        if counter[ring.a.center, SHARED] == pairs:
            break
    else:
        raise OverflowError("local issuer cap")
    if board.recover(start, state, pairs) != counter:
        raise ArithmeticError("edge balance at A return")
    opposite = POLICIES[POLICIES.index(policy) ^ 1]
    undo = reverse(board, start, state, pairs, opposite)
    return path, undo, frames


def order_check(before, path, undo):
    """After the fact, compare to the finite issuer. Any extra step fails."""
    done = set()
    for route in (path, reversed(undo)):
        seen = set()
        for e in route:
            if e in seen or e not in before or not before[e] <= seen:
                raise ArithmeticError("not a topological prefix")
            seen.add(e)
        if done and seen != done:
            raise ArithmeticError("inverse does not cover the forward ideal")
        done = seen


# (half, FW WC, chord) as a function of the two local gate sequences.
TRIANGLES = (
    ((0, 0, -1), (0, 2, -1), (0, 1, -1), (1, 0, -1), (1, 2, 1), (1, 1, 0), (1, 3, 1)),
    ((0, 0, -1), (0, 2, 1), (0, 1, 0), (0, 3, 1), (1, 0, -1), (1, 2, -1), (1, 1, -1)),
)


def front(board, b, tokens, packet, *, forced=None):
    """Read-only validation after issuing. Never feed this information back."""
    ring = board.ring
    for state, field in packet.items():
        for h in ({forced} if forced is not None else {(v >> 1) & 1 for v in field}):
            for side, choice, r in ((0, h, tokens.positions[h]), (1, b, tokens.positions[2])):
                actual = ((state.half >> side) & 1, ring.code(state, side), state.chords[side])
                if actual != TRIANGLES[choice][r]:
                    raise ArithmeticError("local cursor disagrees with physical chamber")
            for j in board.tokens:
                if (state.black >> j) & 1 != int(bool(tokens.rim & board.mask(j, h))):
                    raise ArithmeticError("lane polarity disagrees with edge")
