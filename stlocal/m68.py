"""M68. Accumulated center translations turn the matched apparatus into a walk."""
from .count_device import counters, totals, trials
from .count_wave import line_trial, rings
from .edition import spec
from .evidence import canonical

ARCHIVE = "M68-counts.json.gz"


def endpoint(data, j, n, J):
    # Explicit integer numerators. The distribution of y=Jn-x is different
    # from the count modulo a smaller pointer's range.
    cell = data["line"][str(j)]
    scale = 2 << n
    y1 = cell["Y"][n-1]
    y2 = cell["Y2"][n-1]
    mean = ((2*J-1)*n*scale+y1)//2
    variance = (y2*scale-y1*y1)//4
    return {"n": n, "norm": scale, "mean_center": mean, "variance_center": variance}


def artifacts():
    cfg = spec("M68")
    data, early, line = line_trial(cfg["line"])
    data["cyclic"], finite = rings(cfg["finite"], early)
    data["device"], physical = trials(cfg["physical"], cfg["layouts"])
    data["counters"] = counters()
    n = cfg["line"]["length"]
    J, _ = totals(cfg["layouts"][0])
    line["absolute_positions"] = n*J+1
    line["end"] = {str(j): endpoint(data, j, n, J) for j in cfg["line"]["phases"]}
    costs = {size: [trial["scratch"], trial["gates"]] for size, trial in data["counters"].items()}
    limits = ["Sharp position is an extra quantum register, not a log of a previous evolution.",
              "The comparison surface is a matched local return, not a global unit of time.",
              "An ensemble mean is not a sharp trajectory; the coherent width is linear in n.",
              "Cyclic aliasing can mix amplitudes. Folding probabilities discards that effect.",
              "Powers of two are separately priced. Other translations are cyclic primitives."]
    report = {"line": line, "cyclic": finite, "physical": physical, "increments": costs,
              "layout_counts": [totals(layout) for layout in cfg["layouts"]], "limits": limits}
    return report, {ARCHIVE: canonical(data)}
