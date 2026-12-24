"""Optional offline browser QA. Requires Playwright and a local Chromium executable."""
import argparse
import json
from math import cos, radians, sin
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def audit(page, measurements):
    def read(key):
        return page.locator("#" + key).inner_text().strip()

    columns = ("per_task", "library", "resident")
    metrics = ("assemblies", "component_lookups", "graph_instances", "gate_sites", "data_bits",
               "cursor_bits", "gate_events", "boundary_moves", "clean_returns", "depth",
               "validation_events")
    for task, batches in measurements["reuse"]["by_task"].items():
        page.select_option("#task", task)
        for n, resources in batches.items():
            page.select_option("#count", n)
            cells = page.locator("#cost td").all_text_contents()
            expected = [f"{resources[k][m]:,}" for m in metrics for k in columns]
            assert cells == expected, (task, n, cells)
            timing = measurements["reuse"]["resident_readout"][task][n]["fifo"]
            for stamp in timing.values():
                assert f"第 {stamp} 次" in read("readout")
    for name, spec in measurements["discovery"]["tasks"].items():
        page.select_option("#contract", name)
        assert read("localHits") == f'{spec["compatible"]:,} / {spec["candidates"]:,} 个候选通过'
        assert read("baseHits") == f'{spec["ic_verified"]:,} / {spec["ic_candidates"]:,} 个候选通过'
        assert (read("capHit") == "找到") == spec["within_cap"]
        assert (read("gates") == "无解") == (spec["rank"] is None)
    clock = measurements["clock"]
    for key, sample in (clock["calibration"] | clock["layouts"]).items():
        page.select_option("#experiment", key)
        reading = sample["measurement"]
        assert read("visibility") == f'{reading["visibility"]:.0%}'
        assert float(read("purity")) == reading["path_purity"]
        n = (sample["proof_per_case"]["orders"] if "ticks" in sample
             else clock["independent_orders"])
        assert read("orders") == f"{n:,}"
        real, imag = reading["off_diagonal"]
        for phase in (0, 45, 90, 155, 180, 270, 360):
            page.locator("#phase").fill(str(phase))
            predicted = 0.5 + real * cos(radians(phase)) + imag * sin(radians(phase))
            assert abs(float(read("prob")) - predicted) < 0.00051, (key, phase)
        assert page.locator("#wave .point").count() == 4
    for width in (320, 375, 768, 800, 1024, 1440):
        page.set_viewport_size({"width": width, "height": 900})
        page.emulate_media(color_scheme="dark" if width % 3 == 0 else "light")
        page.evaluate("() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), width
        for key in ("#task", "#count", "#experiment", "#contract", "#wave"):
            rect = page.locator(key).bounding_box()
            assert rect and rect["width"] > 60 and rect["x"] + rect["width"] <= width, key
        assert page.locator("#wave").evaluate("el => el.getBBox().width <= el.clientWidth")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", help="Chromium executable (defaults to Playwright's browser)")
    args = parser.parse_args()
    data = json.loads((ROOT / "results/M8.json").read_text(encoding="utf-8"))["result"]
    html = (ROOT / "docs/report.html").read_text(encoding="utf-8")
    errors = []
    with sync_playwright() as runtime:
        browser = runtime.chromium.launch(executable_path=args.browser, headless=True)
        try:
            page = browser.new_page(offline=True)
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            page.on("request", lambda req: errors.append(req.url))
            page.set_content(html)
            audit(page, data)
        finally:
            browser.close()
    assert not errors, errors
    print("Offline report OK: 15 deployment settings, 36 contracts, 19 experiments, 6 widths.")


if __name__ == "__main__":
    main()
