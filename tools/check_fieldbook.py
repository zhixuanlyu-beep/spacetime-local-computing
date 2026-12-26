"""Optional offline browser audit of M31 against M26–30, independent of the renderer."""
import argparse
import gzip
import json
from pathlib import Path

from playwright.sync_api import sync_playwright

from check_rings import State

ROOT = Path(__file__).resolve().parents[1]
DRIVER = r"""
expected => {
    const get=id=>document.getElementById(id);
    const all=sel=>[...document.querySelectorAll(sel)];
    const txt=id=>get(id).textContent;
    const val=e=>Number(e.textContent.split(' ')[0].replaceAll(',','').replace('%',''));
    const numbers=sel=>all(sel).map(val);
    function eq(a,b,what){
        if(JSON.stringify(a)!==JSON.stringify(b))
            throw Error(what+': '+JSON.stringify(a)+' vs '+JSON.stringify(b));
    }
    const set=(id,value,type='change')=>{
        const elem=get(id);
        elem.value=String(value);
        eq(elem.value,String(value),id);
        elem.dispatchEvent(new Event(type,{bubbles:true}));
    };
    const press=id=>get(id).click();
    const signed=x=>String(x).replace('-','−');
    const toggle=(selector,values)=>all(selector).forEach((el,i)=>{
        if((el.getAttribute('aria-pressed')==='true')!==Boolean(values[i]))el.click();
    });
"""


def raw(name, folder="results"):
    path = ROOT / folder / name
    blob = path.read_bytes()
    return json.loads(gzip.decompress(blob) if name.endswith(".gz") else blob)


def drive(page, body, expected=None):
    return page.evaluate(DRIVER + body + "\n}", expected)


def visit(page, name):
    page.locator(f'nav a[href="#{name}"]').click()
    page.locator(f"main>section#{name}").wait_for(state="visible", timeout=3000)
    if page.locator("main>section:visible").count() != 1:
        raise ValueError("ambiguous section")


def replay(item, priority):
    """Build expectations from raw schedules using the separate rational-coordinate checker."""
    r, word = item["r"], item["word"]
    state = State(r, word, (), None)
    history, count = [], 0

    def remember(label):
        bits = sum(1 << j for j, x in enumerate(state.b) if x < 0)
        history.append([label, bits, state.d, count])

    remember("initial")
    for row in item["measured"]["returns"]:
        state.d = row["on"]
        remember("on" if state.d else "off")
        for x in row[("order", "alternate")[priority]]:
            if state.step(x, 16) != "ok":
                raise ValueError("invalid recorded event")
            count += 1
            remember(x)
        refused = row["rejected"][priority]
        if refused is not None:
            if state.copy().step(refused, 16) != "cycle":
                raise ValueError("failure not reproduced")
            remember("!" + str(refused))
    return [r, word, priority, item["targets"], history]


def rings(page):
    visit(page, "ring")
    actual = raw("M30-rings.json.gz")["exhaustive"]
    checked = 0
    body = r"""
    let nframes=0;
    for(const [r,mask,priority,levels,history] of expected){
        if(+get('radius').value!==r)set('radius',r);
        toggle('#edges button',Array.from({length:2*r-2},(_,i)=>mask>>i&1));
        toggle('#levels button',levels);
        if(+get('priority').value!==priority)set('priority',priority);
        const where=[r,mask,priority,levels.join('')].join('/');
        eq(txt('mask'),'方向字 '+mask,where);
        eq(Number(get('cursor').max),history.length-1,where+' length');
        const cap=mask.toString(2).split('1').length-1;
        let b=0, h=0, complete=0;
        while(b<3 && h+levels[b]<=cap)h+=levels[b++];
        eq(numbers('#ring-stats b'),[cap,b,cap-h],where+' counts');
        eq(get('ring-message').classList.contains('warn'),b!==3,where+' forecast');
        for(const [i,[tag,bits,d,count]] of history.entries()){
            set('cursor',i,'input');
            const edges=all('#drawing g[data-edge]').map(e=>+e.dataset.dir);
            let wanted=Array.from({length:2*r+1},(_,j)=>1-2*(bits>>j&1));
            if(d)wanted.push(d,wanted[0]);
            eq(edges,wanted,where+' arrows '+i);
            eq(txt('drawing').endsWith(count+' 个事件'+(d?'柱已接入':'柱未接入')),true,where+' events '+i);
            const label=typeof tag==='number'?'触发站点 '+signed(tag):
                tag==='initial'?'初始切面':tag==='on'?'设置为接柱':tag==='off'?'设置为断开':
                '拒绝站点 '+signed(tag.slice(1));
            eq(txt('action').endsWith(label),true,where+' action '+i);
            if(tag===0)complete=count;
            nframes++;
        }
        eq(txt('ring-message').includes('需 '+complete+' 个事件，实测 '+complete+' 个'),true,where+' predicted');
        eq(get('next').disabled,true,where+' terminal');
    }
    return nframes;
    """
    for j in range(0, len(actual), 96):
        batch = [replay(item, p) for item in actual[j:j+96] for p in (0, 1)]
        checked += drive(page, body, batch)
    drive(page, """
        press('stop-example'); press('next'); eq(+get('cursor').value,1,'next');
        press('back'); eq(+get('cursor').value,0,'back');
        press('jump'); eq(+get('cursor').value,12,'jump');
        press('end'); eq(txt('action').includes('拒绝'),true,'end');
        press('pass-example'); eq(numbers('#ring-stats b'),[2,3,0],'extra edge');
        press('plain'); eq(numbers('#ring-stats b'),[2,3,2],'no bar');
    """)
    return {"schedules": 2*len(actual), "frames": checked}


def clocks(page):
    visit(page, "clock")
    records = raw("M29-scales.json.gz")
    tests = []
    for case in records["primary"]:
        k, m = case["k"], case["m"]
        if case["seam"] or case["load"] or case["gray"] or case["radius"] != 8*k+4:
            continue
        for setting, config in case["settings"].items():
            block = records["blocks"][config["block"]]
            for q, ports in enumerate(block["joint"]):
                on = m % 2 and setting != "cut_matter"
                a = k * (1 + int(on and setting != "equal_inner"))
                b = k - int(setting == "equal_outer")
                d = 0 if setting == "cut_clock" else a-b
                phase = ["0", "π/2", "π", "3π/2"][(q-d) % 4]
                rate = sum(n for j, n in enumerate(ports) if block["active"][j//2])
                ticks = [[k*(1+int(flag and setting != "equal_inner")), k] for flag in block["active"]]
                tests.append([k, m, setting, q, a, b, phase, ports, ticks, rate])
    return drive(page, """
        for(const [k,m,s,q,a,b,phase,ports,ticks,rate] of expected){
            const where=[k,m,s,q].join('/');
            set('k',k); set('carrier',m); set('intervention',s); set('q',q);
            eq(all('#tickstats b').map(e=>e.textContent),[String(a),String(b),phase],where+' phase');
            eq(numbers('#probability td'),ports.map(p=>25*p),where+' joint');
            const first=25*(ports[0]+ports[1]);
            eq(numbers('#branches b'),[first,100-first],where+' marginal');
            for(const [j,[u,v]] of ticks.entries())
                eq(all('#branches small')[j].textContent.includes('A 触发 '+u+' 次，B 触发 '+v+' 次'),true,where+' successor');
            eq(txt('clock-message').includes('概率 '+rate*25+'%'),true,where+' active');
        }
        press('full-turn'); eq(numbers('#probability td'),[100,0,0,0],'alias');
        press('half-turn'); eq(numbers('#probability td'),[0,0,100,0],'half turn');
        eq(expected.length,960,'clock count'); return expected.length;
    """, tests)


def observers(page):
    visit(page, "observer")
    primary = raw("M28.json")["result"]
    records = raw("M28-observer.json.gz")["raw"]["rows"]
    data = {"cuts": [], "costs": [], "echo": {}}
    for view, rows in primary["raw"]["views"].items():
        for row in rows:
            words = [f'{records[i]["code"]:020b}'[::-1] for i in row["witness"]]
            data["cuts"].append([view, row["radius"], row["classes"], row["largest"], row["bits"], words])
    plans = raw("M28-packing.json", "benchmarks")["layouts"]
    for mode in ("raw", "ranked", "dense", "split"):
        route = primary["raw" if mode in plans else mode]["routes"][0]
        retained = plans[mode]["retained"] if mode in plans else route["retained"]
        costs = [retained, route["mutable_layout"], route["hops"], route["actions"]]
        if mode in plans:
            costs.extend([plans[mode]["gates"], plans[mode]["serial_index_bits"]])
        else:
            costs.append(route["record_ready"])
            if mode == "ranked":
                costs.append(route["codec_flat_rom_bits"])
        data["costs"].append([mode, costs])
        source = primary["raw" if mode == "raw" else "ranked"]["environment"]
        data["echo"][mode] = {k: row["echo"] for k, row in source.items()}
    return drive(page, """
        for(const [view,r,classes,largest,bits,words] of expected.cuts){
            set('view',view); set('reach',r,'input');
            eq(numbers('#near-stats b'),[classes,largest,bits],view+' at '+r);
            eq(all('#pair .digits').map(e=>e.textContent),words,'witnesses');
            for(const el of all('#pair .digits')){
                for(const [j,cell] of [...el.children].entries()){
                    const visible=Math.abs(j<14?j-16:j-12)<=r+Number(view==='incident');
                    eq(cell.classList.contains('diff'),words[0][j]!==words[1][j],'differences');
                    if(visible)eq(cell.className,'','visible');
                }
            }
        }
        let echoes=0;
        for(const [mode,costs] of expected.costs){
            set('codec',mode); eq(numbers('#record-costs dd'),costs,'costs '+mode);
            for(const [mark,[a,b]] of Object.entries(expected.echo[mode])){
                set('mark',mark);
                eq(get('echo').firstChild.textContent.replaceAll(',',''),'相干回波概率 '+(a===b?'1':a+' / '+b),'echo');
                echoes++;
            }
        }
        return {views:expected.cuts.length,echoes};
    """, data)


def discovery(page):
    visit(page, "native")
    primary = raw("M27.json")["result"]["panels"]
    supplement = raw("M27-selectors.json", "benchmarks")["panels"]
    typed = raw("M27-selectors.json.gz", "benchmarks")
    tests = []
    for key, panel in primary.items():
        n, mode = key.split("/")
        comparisons = []
        for source, engine in [(panel, "reversible"), (panel, "IC-S"), (panel, "IC-P"),
                               (supplement[key], "IC-S"), (supplement[key], "IC-P")]:
            audit = source[engine]["service"]
            if source is panel:
                first = source[engine]["discovery"]["first"]
            else:
                first = [None]*(1 << (1 << int(n)))
                for i, row in reversed(list(enumerate(typed[key][engine]["rows"], 1))):
                    if row[0] is not None:
                        first[row[0]] = i
            comparisons.append([first, audit["served"]])
        for cap in map(int, supplement[key]["IC-S"]["controls"]):
            counts = [sum(first[t] <= cap for t in passed) for first, passed in comparisons]
            tests.append([n, mode, cap, comparisons, counts])
    return drive(page, """
        let tested=0, rejected=0;
        for(const [n,mode,cap,methods,counts] of expected){
            set('width',n); set('mode',mode); set('limit',cap);
            eq(numbers('#cover b'),counts,'counts '+[n,mode,cap]);
            for(let t=0;t<methods[0][0].length;t++){
                toggle('#truth button',Array.from({length:1<<n},(_,j)=>t>>j&1));
                eq(txt('table'),'0x'+t.toString(16).padStart(2,'0'),'table');
                for(const [i,[first,served]] of methods.entries()){
                    const note=all('#cover small')[i].textContent.replaceAll(',','');
                    const failed=!!first[t]&&!served.includes(t);
                    if(failed)rejected++;
                    eq(note.includes('接续失败'),failed,'context');
                    eq(note.includes('超出预算'),first[t]>cap,'budget');
                    eq(note.includes('· 通过'),!!first[t]&&first[t]<=cap&&!failed,'passed');
                    eq(note.includes(first[t]?'第 '+first[t]+' 名':'未找到'),true,'rank');
                }
                tested++;
            }
        }
        press('mux'); eq(txt('table'),'0xca','mux'); eq(numbers('#cover b'),[17,5,5,32,32],'frontier');
        press('failed'); eq(txt('table'),'0x0c','context'); eq(txt('cover').includes('接续失败'),true,'sample');
        return {truth_queries:tested,failed_witnesses_across_budgets:rejected};
    """, tests)


def prices(page):
    visit(page, "fees")
    tests = []
    for family, series in raw("M26.json")["result"]["cohorts"].items():
        for change, cases in series["outcomes"].items():
            for cap, items in cases["budgets"].items():
                for price, scopes in items["prices"].items():
                    for scope, row in scopes.items():
                        settings = [family, change, cap, price, scope]
                        amounts = [row["learned"], row["same_gates"][0], row["whole"][0],
                                   row["other_parts"][0], row["ban"]]
                        tests.append([settings, amounts, row["macro_forward_hits"], row["passes"]])
    return drive(page, """
        for(const [values,costs,hits,passed] of expected){
            ['family','change','cap','price','scope'].forEach((id,i)=>set(id,values[i]));
            eq(numbers('#totals b'),costs,values.join('/'));
            eq(numbers('#fee-stats b')[0],hits,'hits');
            eq(all('#fee-stats b')[1].textContent,passed?'通过':'未通过','decision');
            const diff=costs[0]-costs[2];
            const label=diff?(diff>0?'多用 ':'少用 ')+Math.abs(diff):'持平';
            eq(txt('fee-message').replaceAll(',','').includes(label),true,'margin');
        }
        press('suffix'); eq(numbers('#totals b')[0],207102,'suffix');
        press('both'); eq(numbers('#totals b')[0],309342,'both');
        eq(expected.length,108,'deployment count'); return expected.length;
    """, tests)


def layout(page):
    page.evaluate("document.querySelectorAll('details').forEach(e=>e.open=true)")
    views = ("ring", "clock", "observer", "native", "fees")
    count = 0
    for theme in ("light", "dark"):
        page.emulate_media(color_scheme=theme)
        for width in (320, 341, 355, 390, 580, 581, 768, 810, 811, 951, 1080, 1440):
            page.set_viewport_size({"width": width, "height": 850})
            for name in views:
                visit(page, name)
                drive(page, """
                    if(expected==='ring'){set('radius',5);press('next')}
                    if(expected==='observer'){set('view','incident');set('reach',14,'input');set('codec','ranked')}
                    if(expected==='native')press('mux');
                """, name)
                if page.evaluate("document.documentElement.scrollWidth>innerWidth"):
                    raise ValueError(f"document overflow on {name} at {width}")
                outside = page.locator("button:visible,input:visible,select:visible,nav a").evaluate_all("""
                    els=>els.filter(e=>{
                      const b=e.getBoundingClientRect();
                      return b.x<0 || b.width<=0 || b.right>innerWidth+0.1 ||
                        e.scrollWidth>e.clientWidth+1;
                    }).map(e=>e.id||e.textContent)
                """)
                if outside:
                    raise ValueError(f"unavailable controls at {width} on {name}: {outside}")
                count += 1
    return count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", help="Local Chromium executable")
    parser.add_argument("--html", type=Path, default=ROOT / "docs/fieldbook.html")
    args = parser.parse_args()
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=args.browser, headless=True)
        try:
            page = browser.new_page(offline=True)
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("request", lambda r: errors.append(r.url))
            page.on("console", lambda c: errors.append(c.text) if c.type == "error" else None)
            page.set_content(args.html.read_text(encoding="utf-8"))
            for test in (clocks, observers, discovery, prices, layout, rings):
                print(test.__name__, test(page), flush=True)
                if errors:
                    raise ValueError(errors[:10])
        finally:
            browser.close()
    print("All five panels passed offline with no network requests.")


if __name__ == "__main__":
    main()
