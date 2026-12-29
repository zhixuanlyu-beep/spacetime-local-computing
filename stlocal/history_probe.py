"""Compare physical records or predict an individual complete history on an M53 ring."""
from argparse import ArgumentParser
from fractions import Fraction
import json

from .chamber import Ring
from .record_return import Codebook, Returns
from .record_service import services, trial
from .record_station import readings


def at(row, phase):
    return str(Fraction(*readings(row)["pure"][phase]))


def probe(s, t, word, site, visits, clock, q, phase, *, rank=None, history=None, code=False):
    ring = Ring(s, t)
    ring.entrance(word)
    if visits <= 0 or site not in ring.swaps:
        raise ValueError("positive visit count and interior site required")
    d = Returns.chain(t, word >> (s-1), site-s-3)
    book = Codebook(d, visits)
    info = {"returns": [d.left, d.right], "first_hits": [d.a, d.b],
            "common_hit": d.a if d.meeting() is not None else None,
            "words": book.size, "rank_bits": book.width}
    if history is not None:
        if len(history) != visits or set(history)-set("01"):
            raise ValueError("expected one binary digit per visit")
        rank = book.rank(int(history, 2))
    if rank is not None:
        value = book.unrank(rank)
        row = d.matrix(value, visits, clock, q)
        info.update(rank=rank, history=format(value, f"0{visits}b"),
                    probability=at(row, phase), effect=row,
                    encoded=book.encode(value, 0), decoded=book.encode(0, rank, True))
    if code or rank is not None:
        return info
    if visits > 16:
        raise ValueError("use --code for long streams, explicit materialization grows exponentially")
    board, plans = services(ring, word, site, {"b": 0, "visits": visits, "policies": ["low", "high"]})
    data = trial(board, word, site, plans, clock, q)
    rows = []
    for j in range(visits):
        rows.append({"visit": j+1, "support": len(data["fresh"][j]["histories"]),
                     "left": {key: at(entries[j]["left"], phase) for key, entries in data.items()},
                     "odd": {key: at(data[key][j]["parity"], phase) for key in ("xor", "fresh")}})
    info.update(measurements=rows, restored=True, shift_cost=plans[0].tape.summary())
    return info


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("s", type=int, nargs="?", default=2)
    parser.add_argument("t", type=int, nargs="?", default=4)
    parser.add_argument("--word", type=int, default=0)
    parser.add_argument("--site", type=int)
    parser.add_argument("--clock", choices=("z", "k1"), default="z")
    parser.add_argument("--q", type=int, choices=range(4), default=0)
    parser.add_argument("--phase", type=int, choices=range(4), default=0)
    parser.add_argument("--visits", type=int, default=8)
    parser.add_argument("--code", action="store_true", help="only the fresh-record prediction")
    select = parser.add_mutually_exclusive_group()
    select.add_argument("--rank", type=int, help="zero-based index in lexicographic order")
    select.add_argument("--history", help="exact binary word, oldest first")
    a = parser.parse_args()
    try:
        data = probe(a.s, a.t, a.word, a.s+a.t+1 if a.site is None else a.site,
                     a.visits, a.clock, a.q, a.phase, rank=a.rank, history=a.history, code=a.code)
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(data, indent=2))


if __name__ == "__main__":
    main()
