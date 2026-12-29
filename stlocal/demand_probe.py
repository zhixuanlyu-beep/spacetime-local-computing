"""Replay one M62 candidate with its consumer. Compare a forecast to a real run."""
from argparse import ArgumentParser
import json

from .demand import ordered
from .demand_service import Mux, frozen, service
from .edition import spec
from .logic import bits_of
from .port_algebra import potential, predict, raw, representatives
from .port_replay import count_residue
from .scope_service import ServiceIC


def replay(engine, position, name, x, y, z):
    cfg = spec("M62")
    if engine not in cfg["engines"] or name not in cfg["contexts"]:
        raise ValueError("unknown representation or service")
    if position not in range(1, 81) or x not in range(16) or y not in (0, 1) or z not in (0, 1):
        raise ValueError("expected an ID in 1..80, a four-bit address and two bits")
    _, archive = frozen(cfg, False)
    row = archive[engine][position-1]
    source = ordered(cfg)[position-1]
    result = {"program": source.key, "standalone": row["status"]}
    if row["truth"] is None:
        return result
    term, f = cfg["contexts"][name], row["truth"]
    core = source.lower(engine)
    actual = service(engine, core, f, name, cfg)
    i = 2*x+y
    slot = 2*i+z
    output = actual["trials"][i][2*z:2*z+2]
    guesses = row["forecast"][name]
    result.update(consumer=name, truth=f"0x{f:04x}", input=f"{slot:06b}",
                  forecast_masks={p: f"0x{m:08x}" for p, m in guesses.items()},
                  physical_mask=f"0x{actual['bad']:08x}", service_pass=not actual["bad"],
                  failed_row=bool((actual["bad"] >> i) & 1), fifo=output[0], lifo=output[1])
    if engine == "reversible":
        return result

    def opened(addr, b):
        value = b ^ ((f >> addr) & 1)
        key = 2*addr+b
        obs = row["open"]
        symbol = raw(engine[-1], value) if (obs["bad"] >> key) & 1 else str(value)
        return symbol, obs["cost"][key]//2

    amended = predict(engine[-1], term, f, slot, opened)
    net = ServiceIC(core, engine[-1], name, consumer=Mux(term))
    direct = net.run(bits_of(slot, 6), boundary=count_residue, policy="fifo",
                     limit=cfg["limits"]["service_work"], live_limit=cfg["limits"]["service_space"])
    mask = representatives(f, potential(engine[-1], term))
    result["supplement"] = {"port": opened(x, y)[0], "test_rows": [j for j in range(32) if mask >> j & 1],
                            "forecast": amended, "measured_closed_cells": direct[1],
                            "matches": output == [amended[:4]]*2 and amended[4] == direct[1]}
    return result


def main():
    cfg = spec("M62")
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--engine", choices=cfg["engines"], default="IC-P")
    parser.add_argument("--id", type=int, default=14)
    parser.add_argument("--context", choices=cfg["contexts"], default="nested")
    parser.add_argument("--x", type=int, default=2)
    parser.add_argument("--y", type=int, default=0)
    parser.add_argument("--z", type=int, default=0)
    args = parser.parse_args()
    try:
        print(json.dumps(replay(args.engine, args.id, args.context, args.x, args.y, args.z), indent=2))
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
