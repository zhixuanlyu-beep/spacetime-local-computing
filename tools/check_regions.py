"""Optional second execution engine for the complete M21 program inventory."""
from collections import Counter
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from stlocal.evidence import check, parse, path_for
from stlocal.logic import Gate, bit_rows
from stlocal.m19 import archive
from stlocal.net import Net


def main():
    evidence = archive("M21-circuits.json.gz")
    expected = parse(path_for("M21").read_bytes())["result"]
    cases, pairs = Counter(), 0
    for group, rows in evidence.items():
        for row in rows:
            n, table = row["width"], int(row["table"], 16)
            for ops, info in zip(row["programs"], row["metrics"], strict=True):
                net = Net(n+info["scratch"]+1, [Gate.parse(g) for g in ops])
                pairs += 1
                for j, x in enumerate(bit_rows(n)):
                    for target in (0, 1):
                        start = net.load(x+(0,)*info["scratch"]+(target,))
                        end = net.run(start, "seed17").final
                        check(end.bits, (*start.bits[:-1], target ^ ((table >> j) & 1)))
                        if net.run(end, "fifo", backward=True).final != start:
                            raise ValueError("static gate table did not rewind")
                        cases[group] += 1
    check([pairs, cases.total()], [expected["distinct_per_table"], expected["complete_trials"]])
    print(pairs, "programs, forward seed17 and reverse FIFO:", dict(cases))


if __name__ == "__main__":
    main()
