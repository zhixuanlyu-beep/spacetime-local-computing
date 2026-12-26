"""Optional offline UI audit. Expected data comes from Python, independent of the page."""
import argparse
import json
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
DRIVER = r"""
expected => {
  const el=id=>document.getElementById(id);
  const text=id=>el(id).textContent;
  const list=sel=>[...document.querySelectorAll(sel)];
  const numbers=s=>[...s.replaceAll(",","").matchAll(/\d+(?:\.\d+)?/g)].map(x=>Number(x[0]));
  const press=sel=>document.querySelector(sel).click();
  const set=(id,v)=>{
    const e=el(id);e.value=v;
    if(e.value!==String(v))throw Error("Bad control "+id+"="+v);
    e.dispatchEvent(new Event(e.tagName==="SELECT"?"change":"input",{bubbles:true}));
  };
  const eq=(a,b,n)=>{if(JSON.stringify(a)!==JSON.stringify(b)) throw Error(n+" "+JSON.stringify([a,b]))};
  const tab=id=>{press('[data-view="'+id+'"]');eq(el(id).hidden,false,"unopened panel")};
  const money=id=>list("#"+id+" .barrow b").map(e=>numbers(e.textContent)[0]);
  OPERATIONS
}
"""


def drive(page, script, expected=None):
    return page.evaluate(DRIVER.replace("OPERATIONS", script), expected)


def tables(page, data):
    return drive(page, r"""
    tab("find");
    let rows=0;
    for(const n of [2,3]){
      set("width",n);
      const entries=expected[n];
      let last=parseInt(text("hex"),16);
      for(let t=0;t<entries.length;t++){
        for(let k=0;k<1<<n;k++) if(((last^t)>>k)&1) el("truth").children[k].click();
        last=t;
        eq(parseInt(text("hex"),16),t,"truth");
        eq(el("steps").children.length,entries[t].program.length,"shortest program");
        for(let ctx=0;ctx<3;ctx++){
          set("consumer",ctx);
          const costs=entries[t].service[ctx];
          const observed=list("#bill tr").map(e=>numbers(e.textContent));
          eq(observed,costs,"native work");
          // Alternate seeds on each row. Full seed coverage belongs to the physical suite.
          for(let x=0;x<1<<n;x++){
            set("input-x",x);
            el("y").click();
            if(ctx && x%2)el("z").click();
            const y=+el("y").getAttribute("aria-pressed").includes("true");
            const z=+el("z").getAttribute("aria-pressed").includes("true");
            const first=y^((t>>x)&1), bit=x>>(n-1);
            const second=z^(ctx===1?(first&bit):(first^bit));
            const input=x.toString(2).padStart(n,"0");
            eq(text("result"),"x="+input+"　y′="+first+(ctx?"　z′="+second:""),"example");
            rows++;
          }
        }
      }
    }
    return rows
    """, data["tables"])


def reuse(page, data):
    return drive(page, r"""
    tab("reuse");let runs=0;
    for(const [key,prices] of Object.entries(expected.pricing.series)){
      const [group,cap,shape]=key.split("/");
      set("workload",group);set("capacity",cap);set("shape",shape);
      for(let p=0;p<prices.length;p++){
        set("price",p);
        const [all,suffix]=prices[p];
        eq(money("allocation"),all.slice(0,2),"deployment");
        eq(numbers(text("margin")),[Math.abs(all[1]-all[0]),Math.abs(suffix[1]-suffix[0])],"margins");
        eq(el("margin").classList.contains("good"),all[1]>all[0]&&suffix[1]>suffix[0],"decision");
        eq(numbers(text("advantage")),[45,expected.pricing.passed[p]],"price");
        runs++;
      }
    }
    expected.transfer.cases.forEach((row,i)=>{
      set("library-case",i);eq(money("gates"),row.slice(3),"gates");
    });
    set("library-case","formula");eq(money("gates"),[410,360,372,382.375],"formulas");
    set("library-case","random");eq(money("gates"),[3712,3712,3712,3712],"random tables");
    for(const count of [1,5298,5299,1000000]){
      set("calls",count);
      const net=414+68*count-360706;
      eq(numbers(text("net")),[Math.abs(net)],"payback");
      eq(el("net").classList.contains("good"),net>0,"gain sign");
    }
    set("calls",0);eq(el("net").classList.contains("bad"),true,"range");
    return runs
    """, {"pricing": data["pricing"], "transfer": data["transfer"]})


def cuts(page, data):
    return drive(page, r"""
    tab("undo");
    const code=()=>list("#witnesses .bits")[1].textContent;
    set("origin-b",0);
    for(let i=0;i<10;i++){
      el("positions").children[i].click();
      eq(+el("origin-b").value,(1<<(i+1))-1,"site change");
    }
    for(let i=0;i<expected.pairs.length;i++){
      set("origin-b",i);
      eq(code(),expected.pairs[i][0].toString(2).padStart(10,"0"),"10-bit record");
    }
    press("#family [data-num='1']");
    for(let i=0;i<expected.family;i++){
      set("origin-b",i);
      eq(code(),i.toString(2).padStart(15,"0"),"15-bit record");
      const l=expected.left[Math.floor(i/14)][1],r=expected.right[i%14][1];
      const word=l.concat(r);
      const visible=list("#witnesses .record p:first-of-type")[1].textContent;
      if(word.length)eq([...visible.matchAll(/[+-]\d+/g)].map(x=>Number(x[0])),word,"preparation");
      else eq(visible,"没有提前触发","empty prefix");
    }
    set("origin-b",expected.family);eq(el("comparison").hidden,true,"invalid rank");
    set("origin-a",398);set("origin-b",738);press("#swap");
    eq(numbers(text("restored")),[738,398],"swapped");
    press("#swap");eq(numbers(text("restored")),[398,738],"unswapped");
    return expected.pairs.length+expected.family
    """, data["cuts"])


def optics(page, data):
    return drive(page, r"""
    tab("phase");let cases=0;
    for(const [key,sample] of Object.entries(expected.samples)){
      const [p,w,q]=key.split("/");
      set("carrier",p);set("wire",w);el("quarters").children[q].click();
      eq(numbers(text("first-ticks")),sample.first,"ticks");
      eq(list("#arms b").map(n=>numbers(n.textContent)[0]),sample.ports.map(v=>100*v),"ports");
      eq(numbers(text("active-summary"))[0],100*sample.active[1],"active");
      for(const [mode,echo] of Object.entries(sample.echo)){
        press('[data-mode="'+mode+'"]');
        eq(numbers(text("visibility")),[100*echo.visibility],"visibility");
        for(let i=0;i<4;i++){
          el("sweep").children[i].click();
          eq(numbers(text("echo-value")),[100*echo.return[i]],"probability");
          eq(numbers(text("joint")),[100*echo.joint_blank[i]],"joint");
          cases++;
        }
      }
    }
    return cases
    """, data["optics"])


def layout(page, data):
    page.evaluate("document.querySelectorAll('details').forEach(e=>e.open=true)")
    left, right = data["cuts"]["left"], data["cuts"]["right"]
    longest = max((len(a[1])+len(b[1]), i*len(right)+j)
                  for i, a in enumerate(left) for j, b in enumerate(right))[1]
    drive(page, """
        tab("undo");
        set("origin-a",0);
        set("origin-b",expected);
        set("calls",5299);
    """, longest)
    for width in (320, 355, 390, 570, 576, 768, 850, 851, 1024, 1440):
        page.set_viewport_size({"width": width, "height": 850})
        for view in ("find", "reuse", "undo", "phase"):
            page.locator(f'[data-view="{view}"]').click()
            if page.evaluate("document.documentElement.scrollWidth > innerWidth"):
                raise ValueError(f"document overflow on {view} at {width}")
            outside = page.locator("button:visible,input:visible,select:visible").evaluate_all("""
                els=>els.filter(e=>{
                  const b=e.getBoundingClientRect();
                  return b.x<0 || b.width<=0 || b.right>innerWidth+0.1 ||
                    (e.tagName==="BUTTON" && e.scrollWidth>e.clientWidth+1)
                }).map(e=>e.id||e.textContent)
            """)
            if outside:
                raise ValueError(f"unavailable controls at {width} on {view}: {outside}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", help="Local Chromium executable")
    parser.add_argument("--html", type=Path, default=ROOT / "docs/atlas.html")
    args = parser.parse_args()
    data = json.loads((ROOT / "results/M25.json").read_bytes())["result"]
    html = args.html.read_text(encoding="utf-8")
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=args.browser, headless=True)
        try:
            page = browser.new_page(offline=True)
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("request", lambda r: errors.append(r.url))
            page.on("console", lambda c: errors.append(c.text) if c.type == "error" else None)
            page.set_content(html)
            for test in (tables, reuse, cuts, optics):
                print(test.__name__, test(page, data), flush=True)
            layout(page, data)
        finally:
            browser.close()
    if errors:
        raise ValueError(errors[:10])
    print("All four panels passed at 10 viewport widths, no network requests.")


if __name__ == "__main__":
    main()
