"""Optional browser checks for the M19 reader. No network or installed server needed."""
import argparse
import json
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]

# Use only the reader's public controls and text. Expected values come from the
# separate JSON file in Python, never from the document's private data slot.
DRIVER = """
body => {
  const get = id => document.getElementById(id);
  const choose = (id, value) => {
    const el = get(id);
    el.value = value;
    if (el.value !== String(value)) throw Error('no value '+value+' for '+id);
    el.dispatchEvent(new Event(el.type==='range'?'input':'change',{bubbles:true}));
  };
  const all = sel => Array.from(document.querySelectorAll(sel));
  const number = s => Number(s.replaceAll(',','').replace('%',''));
  const bars = id => all('#'+id+' b').map(e=>number(e.textContent));
  const values = id => Array.from(get(id).options).map(o=>o.value);
  const text = id => get(id).textContent;
  const bits = () => all('#frame .bit').map(e=>Number(e.textContent));
  const out = {};
  OPERATIONS
  return out;
}
"""


def controls(page, operations):
    return page.evaluate(DRIVER.replace("OPERATIONS", operations))


def open_panel(page, panel):
    page.locator(f'nav [href="#{panel}"]').click()
    assert page.locator("section:visible").count() == 1
    assert page.locator("#"+panel).is_visible()


def compare_work(page, data):
    open_panel(page, "reuse")
    page.select_option("#placement", "1")
    assert "多做 31,970" in page.locator("#delta").inner_text()
    results = controls(page, """
      for (const jobs of values('jobs')){
        choose('jobs',jobs);
        for (const b of all('#grid button')){
          b.click();
          const key = [b.dataset.key,jobs,b.dataset.cap].join('/');
          out[key] = [number(b.textContent)];
          for(const i of [0,1,2,3,4,5,6,'mean']){
            choose('placement',i);
            out[key].push([bars('work'),all('#rTiming td:not(:first-child)').map(e=>number(e.textContent))]);
          }
        }
      }
    """)
    assert results.keys() == data["series"].keys()
    for key, record in data["series"].items():
        cols = [record[name] for name in ("parts", "fused", "portfolio")]
        work = [[col[i][0] for col in cols] for i in range(7)]
        average = [sum(cell[0] for cell in col[:5])/5 for col in cols]
        wins = sum(a < min(b, c) for a, b, c in work[:5])
        times = [[col[i][j] for col in cols for j in (3, 4, 6)] for i in range(7)]
        mean_times = [sum(t)/5 for t in zip(*times[:5], strict=True)]
        assert results[key] == [20*wins, *map(list, zip(work, times, strict=True)), [average, mean_times]], key


def compare_gates(page, data):
    open_panel(page, "synth")
    results = controls(page, """
      for(const id of values('item')){
        choose('item',id);
        for(const b of all('#methods button')){
          b.click();
          const steps = Number(get('sPos').max);
          const output = bits();
          get('target').click();
          const dirty = bits();
          get('target').click();
          choose('sPos',0);
          const initial = bits();
          get('sNext').click();
          const first = bits();
          get('sPrev').click();
          if(bits().join('')!==initial.join('')) throw Error('bad backstep '+id);
          out[id+'/'+b.dataset.id] = [steps,output,dirty,initial,first];
        }
      }
    """)
    assert len(results) == 270
    for key, obj in data["synthesis"].items():
        n = obj["n"]
        fx = (int(obj["table"], 16) >> (2**n-1)) & 1
        for method, values in obj["m"].items():
            steps, clean, dirty, initial, first = results[key+"/"+method]
            prefix = [1]*n + [0]*values["s"]
            assert steps == len(values["g"]) and initial == prefix+[0]
            assert clean == prefix+[fx] and dirty == prefix+[fx ^ 1], (key, method)
            if steps:
                op = values["g"][0]
                initial[op[-1]] ^= int(all(initial[i] for i in op[1:-1]))
                assert first == initial, (key, method, "first")
    page.select_option("#item", "q16")
    page.locator('[data-id="anf"]').click()
    page.locator('#inputs button').first.click()
    assert "f(011111)" in page.locator("#sOutcome").inner_text()


def compare_clocks(page, data):
    open_panel(page, "clock")
    results = controls(page, """
      for(const p of values('particle')) for(const a of values('phase'))
      for(const w of values('wire')) for(const side of values('side')){
        choose('particle',p); choose('phase',a); choose('wire',w); choose('side',side);
        const key = [p,a,w,side].join('/');
        const ports = all('#pairs tr td:last-child').map(e=>number(e.textContent));
        out[key] = [ports];
        for(const round of values('packet')){
          choose('packet',round);
          const rows = [];
          for(let i=0;i<=Number(get('cPos').max);i++){
            choose('cPos',i);
            const cell = all('#graph g[transform] g').map(g=>parseInt(g.textContent.trim(),2));
            const event = text('event').replace('−','-').match(/[+-]?\\d+/);
            const [a,b,r] = text('instant').match(/\\d+/g).map(Number);
            rows.push([event?Number(event[0]):null,a,b,r,cell,all('#graph [data-edge="d"]').length,
                       all('#graph circle').length-4]);
          }
          out[key].push(rows);
        }
      }
    """)
    assert results.keys() == data["exposures"].keys()
    for key, row in data["exposures"].items():
        ports, *frames = results[key]
        assert ports == row["ports"]
        for view, steps in zip(frames, row["trace"], strict=True):
            assert len(view) == len(steps)
            for number, (got, step) in enumerate(zip(view, steps, strict=True)):
                assert got == [*step[:5], 2*abs(step[6]), sum(map(len, step[7]))], (key, number)
    page.locator("#cPrev").click()
    assert not page.locator("#cNext").is_disabled()
    page.locator("#cNext").click()
    assert page.locator("#cNext").is_disabled()


def compare_probabilities(page, data):
    open_panel(page, "record")
    page.locator("#graphDetails summary").click()
    results = controls(page, """
      for (const p of values('background')) for(const mode of values('optical')){
        choose('background',p); choose('optical',mode);
        out[p+'/'+mode] = bars('probe');
      }
      for(const state of values('prepared')) for(const mode of values('policy'))
      for(const angle of values('angle')){
        choose('prepared',state); choose('policy',mode); choose('angle',angle);
        out[[state,mode,angle].join('/')] = [bars('distances'),text('ops')];
      }
      for(const length of values('tracks')) for(const state of values('gstate'))
      for(const tag of values('gmark')){
        choose('tracks',length); choose('gstate',state); choose('gmark',tag);
        out[[length,state,tag].join('/')] = bars('gprobe');
      }
    """)
    assert len(results) == 202
    for p in "01":
        for mode, v in data["optics"][p+"/3"].items():
            assert results[p+"/"+mode] == [100*x for x in v["reading"]["probabilities"]]
    for key, values in data["observers"].items():
        readings, trace = results[key]
        assert all(abs(x-100*y) <= .0501 for x, y in zip(readings, values[:4], strict=True))
        assert values[4] in trace and ("拒绝" in trace) == bool(values[5])
    for v in data["graph_probe"]:
        key = f"{v['lengths'][0]}/{v['clock']}/{v['tag']}"
        assert results[key] == [100*x for x in v["p_g0"]]


def check_layout(page, data):
    open_panel(page, "ledger")
    assert page.locator("#sources article").count() == 11
    links = page.locator("#sources article > a").evaluate_all("links=>links.map(a=>a.href)")
    for stage, ref in data["sources"].items():
        assert any(link.endswith(f"/{ref['commit']}/results/{stage}.json") for link in links)
    page.evaluate("document.querySelectorAll('details').forEach(el=>el.open=true)")
    for width in (320, 375, 768, 841, 1024, 1440):
        page.set_viewport_size({"width": width, "height": 820})
        for theme in ("light", "dark"):
            page.emulate_media(color_scheme=theme)
            for panel in ("reuse", "synth", "clock", "record", "ledger"):
                open_panel(page, panel)
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (panel, width)
                rects = page.locator("section:visible button,section:visible select,section:visible input")
                assert rects.evaluate_all("""items=>items.every(el=>{
                  const r=el.getBoundingClientRect();
                  return r.width>0 && r.x>=0 && r.right<=innerWidth;
                })"""), (panel, width, theme)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", help="Local Chromium executable")
    args = parser.parse_args()
    document = json.loads((ROOT/"results/M19.json").read_text(encoding="utf-8"))
    html = (ROOT/"docs/explorer.html").read_text(encoding="utf-8")
    errors = []
    with sync_playwright() as runtime:
        browser = runtime.chromium.launch(executable_path=args.browser, headless=True)
        try:
            page = browser.new_page(offline=True)
            page.on("request", lambda request: errors.append(request.url))
            page.on("pageerror", lambda err: errors.append(str(err)))
            page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
            page.set_content(html)
            for test in (compare_work, compare_gates, compare_clocks, compare_probabilities, check_layout):
                test(page, document["result"])
        finally:
            browser.close()
    assert not errors, errors
    print("Offline reader OK. 30 groups, 270 circuits, 16 traces, 202 optical settings, 6 widths × 2 themes.")


if __name__ == "__main__":
    main()
