"""Offline Chromium verification of the M44 reader against earlier experiments."""
import argparse
import gzip
import json
from pathlib import Path
import sys

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from stlocal.active_batch import sensor
from stlocal.edition import spec
from stlocal.learn_terminal import normalized
from stlocal.mode_batch import targets


def load(name):
    path = ROOT/"results"/name
    return json.loads(gzip.decompress(path.read_bytes()) if path.suffix == ".gz" else path.read_bytes())


def visit(page, section):
    page.locator(f'nav a[href="#{section}"]').click()
    page.locator(f"main>section#{section}").wait_for(state="visible", timeout=4000)
    if page.locator("main>section:visible").count() != 1:
        raise ValueError("expected a single visible section")


DRIVER = r"""
data => {
    const el=k=>document.getElementById(k);
    const all=q=>Array.from(document.querySelectorAll(q));
    const txt=k=>el(k).textContent;
    const num=s=>Number(s.replaceAll(",","").replace("%",""));
    const eq=(a,b,label)=>{
      if(JSON.stringify(a)!==JSON.stringify(b))
        throw Error(label+" got "+JSON.stringify(a)+" want "+JSON.stringify(b));
    };
    const set=(id,val,type="change")=>{
      const e=el(id);
      e.value=String(val);
      eq(e.value,String(val),id);
      e.dispatchEvent(new Event(type,{bubbles:true}));
    };
    const press=id=>el(id).click();
    function setGroup(ids,values){
      ids.forEach((k,i)=>el(k).value=values[i]);
      set(ids[0],values[0]);
      ids.forEach((k,i)=>eq(el(k).value,values[i],k));
    }
"""


def test(page, body, data=None):
    return page.evaluate(DRIVER+body+"\n}", data)


def chamber(page):
    visit(page, "chamber")
    source = load("M43-chambers.json.gz")
    inputs = []
    for field in ("histories", "coherent"):
        for key, row in source[field].items():
            if not key.startswith("5/6/0/"):
                continue
            ids = key.split("/")[3:]
            if field == "coherent":
                ids = ["coherent", "k1", *ids]
            inputs.append([ids, [[a*100/b, c*100/d, *[100*u/v for u, v in bins]]
                                 for (a, b), (c, d), bins in row["values"]]])
    return test(page, r"""
        let frames=0;
        for(const [ids,values] of data){
          setGroup(["load","clock","q","marker","cut"],ids);
          const [load,clock,q,marker,cut]=ids;
          eq(el("clock").disabled,load==="coherent","coherent availability");
          for(const [i,[u,h,a,b,c,d]] of values.entries()){
            const k=ids.join("/")+" "+i;
            all("#timeline button")[i].click();
            const expected=[u,h,b+d,c+d];
            eq(["u","h","p","g"].map(k=>num(txt(k))),expected,k+" displayed");
            eq(txt("joint").split("、").map(num),[a,b,c,d],k+" joint");
            eq(all('#timeline [aria-pressed="true"] i').map(t=>num(t.style.height)),expected,k+" plotted");
            eq(el("choice").hidden,h===0||h===100,k+" mixture");
            for(const yes of (h===0?[0]:h===100?[1]:[0,1])){
              if(h>0&&h<100)press(yes?"on":"off");
              const words=all("#chamber .events").map(e=>e.textContent);
              eq(words,yes?["FWFC","FWC"]:["FWC","FWFC"],k+" words");
              const ticks=cut==="clock"?[0,0]:cut==="straight"?[3,2]:[2+yes,3-yes];
              eq(txt("ticks").includes("("+ticks.join(", ")+")"),true,k+" ticks");
            }
            frames++;
          }
        }
        setGroup(["load","clock","q","marker","cut"],["first","k1","1","off","none"]);
        set("pair",1,"input");press("later");
        eq(el("pair").value,"2","step");press("prior");
        eq(el("prior").disabled,true,"first pair");
        eq(txt("chamber-note").includes("437")&&txt("chamber-note").includes("438"),true,"live runs");
        return frames;
    """, inputs)


def circuits(page):
    visit(page, "circuit")
    cases = load("M42-switches.json.gz")["cases"]
    words = spec("M44")["observer"]["controls"]+["10110101101001001110010110010111"]
    tests = []
    for name, pair in targets():
        sense, clear = sensor(pair)
        for view in ("p", "g", "joint"):
            key = name+"/"+view
            case = cases[key]
            den = case["output_den"]
            ids = [*name.split("/")[1:3], view]
            prices = [[case[k]["gates"], case[k]["wires"]] for k in ("hardware", "previous")]
            prices.extend([[case["earlier"][k][v] for v in ("gates", "wires")]
                           if k in case["earlier"] else None for k in ("cache", "recompute", "direct")])
            for word in words:
                signs = [(a > 0)-(a < 0) for a, _ in case["basis"]["initial"]]
                rows = []
                for i in range(len(word)+1):
                    if i:
                        signs = [sign*signs[k] for k, sign in case["basis"]["moves"][int(word[i-1])]]
                    weights = normalized(sense(word[:i]), view)
                    rows.append([[n*den//sum(weights) for n in weights], signs])
                tests.append([ids, word, rows, prices, den])
        clear()
    return test(page, r"""
        let trials=0;
        for(const [ids,word,steps,prices,den] of data){
          for(const invert of ["0","1"]){
            setGroup(["analyzer","memory","view","mask"],[...ids,invert]);
            set("word",word,"input");
            const info=ids.join("/")+" "+word+" mask "+invert;
            const table=all("#price-list tr").map(row=>row.cells[1].textContent==="—"?null:
              [1,2].map(i=>num(row.cells[i].textContent)));
            eq(table,prices,info+" prices");
            function checkCut(i){
              const [v,r]=steps[i],cut=info+" cut "+i;
              eq(all("#bins strong").map(e=>e.textContent),v.map(n=>n+"/"+den),cut+" distribution");
              eq(all("#wires button").map(b=>b.className==="pos"?1:b.className==="neg"?-1:0),r,cut+" rails");
              const raw=v.map(n=>n^(invert==="1"?2*den-1:0));
              eq(txt("public").includes("("+raw.join(", ")+")"),true,cut+" accumulator");
              eq(el("undo").disabled,i===0,cut+" reverse");
              eq(el("step").disabled,i===word.length,cut+" forward");
            }
            checkCut(0);
            for(let i=1;i<=word.length;i++){press("step");checkCut(i)}
            for(let i=word.length-1;i>=0;i--){press("undo");checkCut(i)}
            if(word.length){
              eq(txt("check").includes("恢复初态"),true,info+" inverse");
              press("end");checkCut(word.length);press("start");checkCut(0);
            }
            trials++;
          }
        }
        set("word","10x","input");
        eq([el("step").disabled,el("word-error").hidden],[true,false],"invalid word");
        set("word","0".repeat(33),"input");
        eq(el("word-error").hidden,false,"length");
        setGroup(["analyzer","memory","view","mask"],["01","keep","joint","0"]);
        set("word","1000","input");
        all("#wires button")[5].click();press("step");
        eq(txt("wire-info").includes("坐标 5"),true,"tracked coordinate");
        press("end");
        return trials;
    """, tests)


def discovery(page):
    visit(page, "native")
    samples = load("M35-orders.json.gz")
    tests = []
    for key, data in samples.items():
        width, mode, engine = key.split("/")
        if width != "4" or engine == "reversible":
            continue
        for budget in ("fixed", "work"):
            for cut in (("16", "64", "130", "256") if budget == "fixed" else ("64", "256")):
                points = []
                targets = set()
                for label in ("original", "shape", "ports", "random_35002"):
                    row = data["orders"][label][budget][cut]
                    targets.update(row["found"])
                    points.append([row["count"], len(row["found"]), len(row["served"]),
                                   row["probe"]["fifo"]+row["probe"]["lifo"]])
                tests.append([[mode, engine, budget], cut, points, sorted(targets)])
    return test(page, r"""
        for(const [ids,cut,points,targets] of data){
          setGroup(["mode","engine","budget"],ids);set("limit",cut,"input");
          eq(all("#totals tr").map(r=>Array.from(r.cells).slice(1).map(c=>num(c.textContent))),points,ids);
          eq(all("#found button").map(b=>+b.value),targets,ids+" tables");
        }
        setGroup(["mode","engine","budget"],["wrapped","IC-S","fixed"]);press("main-cut");
        const chosen=all("#found button").find(e=>+e.value===0xf0cc);
        chosen.click();
        eq(txt("witness").includes("第 7 个命中原编号 2823"),true,"selector");
        eq(all("#truth b").map(t=>t.textContent).join(""),"0011001100001111","truth");
        set("limit",1,"input");set("mode","direct");set("engine","IC-P");
        press("full-cut");eq(el("limit").value,"256","last prefix");
        setGroup(["mode","engine","budget"],["wrapped","IC-S","work"]);press("main-cut");
        return data.length;
    """, tests)


def reuse(page):
    visit(page, "reuse")
    groups = load("M36.json")["result"]["cohorts"]
    bills = []
    for task, records in groups.items():
        for regime in ("unseen", "repeat"):
            for cap, prices in records[regime]["budget"].items():
                for price, types in prices.items():
                    for library, row in types.items():
                        for scope in ("paid", "ready"):
                            unit = row[scope]
                            bills.append([[task, regime, cap, price, library, scope],
                                          [unit["goal"], unit["whole"][0], unit["singles"][0], unit["ban"]],
                                          row[scope+"_passes"], row["forward"], row["macro"]])
    return test(page, r"""
        for(const [ids,prices,ok,bundle,macro] of data){
          setGroup(["family","regime","cap","planner","library","fee"],ids);
          eq(all("#costs strong").map(e=>num(e.textContent)),prices,ids+" totals");
          eq(all("#invoice b").reduce((n,e)=>n+num(e.textContent),0),prices[0],ids+" breakdown");
          eq(!txt("decision").includes("未通过"),ok,ids+" condition");
          eq(txt("hits").includes("多输出片段正向命中 "+bundle+" 次，学习片段正向命中 "+macro+" 次"),true,ids+" hits");
        }
        setGroup(["family","regime","cap","planner","library","fee"],["formula","unseen","62","1","learned","ready"]);
        return data.length;
    """, bills)


def layout(page):
    checks = 0
    page.evaluate("document.querySelectorAll('details').forEach(e=>e.open=true)")
    for color in ("light", "dark"):
        page.emulate_media(color_scheme=color)
        for w in (320, 360, 375, 390, 441, 600, 670, 671, 768, 870, 871, 956, 1100, 1440):
            page.set_viewport_size({"width": w, "height": 885})
            for name in ("chamber", "circuit", "native", "reuse"):
                visit(page, name)
                if name == "chamber":
                    test(page, """
                      setGroup(["load","clock","q","marker","cut"],["coherent","k1","1","keep","straight"]);
                      set("pair",1,"input");
                    """)
                if page.evaluate("document.documentElement.scrollWidth>innerWidth"):
                    raise ValueError(f"document overflow at {name} {w}")
                bad = page.locator("button:visible,nav a,input:visible,select:visible,td:visible,th:visible,"
                                   ".evidence strong:visible,.branch h3:visible").evaluate_all("""
                  elements=>elements.filter(e=>{
                    const box=e.getBoundingClientRect();
                    return box.width<1||box.left<0||box.right>innerWidth+.01||
                      (e.type!=="text"&&e.scrollWidth>e.clientWidth+1)
                  }).map(e=>e.id||e.textContent)
                """)
                if bad:
                    raise ValueError(f"content at {name} {w} unavailable: {bad}")
                checks += 1
    return checks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", help="path to local Chromium executable")
    parser.add_argument("--html", type=Path, default=ROOT/"docs/laboratory.html")
    args = parser.parse_args()
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=args.browser, headless=True)
        try:
            page = browser.new_page(offline=True)
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("request", lambda req: errors.append(req.url))
            page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
            page.set_content(args.html.read_text(encoding="utf-8"))
            for check in (chamber, circuits, discovery, reuse, layout):
                print(check.__name__, check(page), flush=True)
                if errors:
                    raise ValueError(errors[:5])
        finally:
            browser.close()
    print("All four sections passed offline without network requests.")


if __name__ == "__main__":
    main()
