"""Optional offline Chromium checks for the M58 single-file laboratory."""
import argparse
from fractions import Fraction as F
from itertools import combinations
from pathlib import Path
import sys

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from stlocal.evidence import check
from stlocal.m19 import archive
from stlocal.record_station import readings


def fractions(v):
    row = readings(v)
    return [str(F(*r)) for r in row["pure"]+[row["mixed"]]]


def arithmetic(page):
    source = archive("M58-observatory.json.gz")
    data = source["book"]
    check(page.evaluate("book"), data)
    report = page.evaluate("""() => {
        const matrix = v=>range(5).map(i=>exact(v,i));
        const writes=Object.fromEntries(Object.entries(book.record).map(([name,row])=>[name,
          Object.fromEntries(Object.entries(row[2]).map(([prep,data])=>[prep,data[0].map(matrix)]))]));
        const history={};
        for(const [name,row] of Object.entries(book.history)){
          for(const [prep,entries] of Object.entries(row[1])){
            history[name+"/"+prep]=entries.map(v=>matrix(v[1]));
            for(const item of entries)for(let phase=0;phase<=4;phase++){
              const total=item[5].reduce((p,[h,m])=>p+value(m,phase),0);
              const odd=item[5].reduce((p,[h,m])=>p+(h.toString(2).split("1").length%2===0?value(m,phase):0),0);
              if(total!==1||odd!==value(item[4],phase))throw Error("wrong stored distribution");
            }
          }
        }
        const gap=[];
        for(let i=0;i<120;i++)for(let j=i+1;j<120;j++){
           const c=contrast(book.identify,i,j);gap.push([c.first,c.max]);
        }
        const costs={},commit={};
        for(const [key,g] of Object.entries(book.pricing.grid)){
          commit[key]=commitment(g).min;
          for(const [order,v] of Object.entries(g)){
             costs[key+"/"+order]=[true,false].flatMap(p=>["0","1","4","25927/33936"].map(q=>{
               const [n,d]=tariff(q),r=priceRows(v,n,d,p);
               return [fmt(r[0].cost,d),r.filter(x=>x.cost===r[0].cost).map(x=>x.id).sort()];
             }));
          }
        }
        return {writes,history,gap,costs,commit};
    }""")
    primary = archive("M52-records.json.gz")
    for name, by_prep in report["writes"].items():
        for prep, output in by_prep.items():
            check(output, list(map(fractions, primary[name]["effects"][prep]["scatter"])))
    histories = archive("M53-histories.json.gz")
    for key, values in report["history"].items():
        name, clock, q = key.rsplit("/", 2)
        check(values, [fractions(r["left"]) for r in histories[name]["effects"][clock+"/"+q]["fresh"]])
    g = data["identify"]
    pairs = archive("M55-questions.json.gz")["pair_certificate"]
    for (i, j), (first, maximum) in zip(combinations(range(120), 2), report["gap"], strict=True):
        check(first or "commutes", pairs[f"{i}/{j}"])
        check(maximum, max(abs(values[i]-values[j]) for values in g["table"].values()))
    invoices = archive("M57-invoices.json.gz")
    for name, values in report["costs"].items():
        block, order = name.rsplit("/", 1)
        batch = invoices[block]["orders"][order]
        results = []
        for paid in (True, False):
            for q in (0, 1, 4, F(25927, 33936)):
                costs = {k: v["charge"]+(q-1)*sum(v["traffic"].values())-
                         (0 if paid else v["cost"]["training"]) for k, v in batch.items()}
                least = min(costs.values())
                results.append([str(least), sorted(k for k, v in costs.items() if v == least)])
        check(values, results)
    check(report["commit"], {k: r["minimum"] for k, r in
                             source["audit"]["pricing"]["guarantees"].items()})


def controls(page):
    def act(name):
        page.locator(f'button[data-a="{name}"]').click()

    def tab(index):
        page.locator("#experiment"+str(index)).click()

    def select(name, k):
        page.locator("#"+name).select_option(str(k))

    def text(selector):
        return page.locator(selector).inner_text()

    def press(name, v):
        page.locator(f'button[data-k="{name}"][data-v="{v}"]').click()

    check(text("#recordValue"), "1")
    press("mode", "tag")
    check(text("#recordValue"), "1/2")
    press("mode", "mix")
    press("phase", 3)
    check(text("#recordValue"), "0")
    act("delay")
    check(text("#recordValue"), "21/32")
    press("phase", 2)
    check(text("#recordValue"), "13/32")
    select("prep", "k1/1")
    page.locator("#reset").click()
    check(text("#recordValue"), "1")
    page.locator("#experiment0").focus()
    page.keyboard.press("ArrowRight")
    check(text("#historyValue"), "21/64")
    press("record", "xor")
    check(text("#historyValue"), "55/64")
    page.locator("details summary").click()
    check(page.locator("tbody tr").count()>1, True)
    press("read", 0)
    check(text("#historyValue"), "0")
    tab(2)
    check("1149/4096" in text("#result"), True)
    press("read", 7)
    check(text("#announce").count("25/64"), 3)
    act("eleven")
    check(text("#announce").endswith("、1、0"), True)
    check("76" in text("#result") and "106" in text("#result"), True)
    select("mode", "clock")
    check("两种干预结果相同" in text("#result"), True)
    select("mode", "shape")
    check("自然运行" in text("#result"), True)
    tab(3)
    check("1/4" in text("#announce"), True)
    press("mark", "R")
    select("n", 1)
    check(page.locator("#pulse").input_value(), "0")
    act("short")
    check("none:0001" in text("#result"), True)
    act("same")
    check("0 / 405" in text("#result"), True)
    act("strong")
    check("0 / 405" in text("#result"), True)
    page.locator('button[data-a="ask"]').nth(1).click()
    check(page.locator("#n").input_value(), "2")
    tab(4)
    check(text("#announce").endswith("000101 和 000100"), True)
    check("46 / 64" in text("#result"), True)
    press("row", 31)
    press("policy", "lifo")
    select("demand", "all")
    select("quarter", 3)
    check("64 / 64" in text("#result"), True)
    act("swap")
    select("engine", "IC-P")
    check("无法解码" in text("#result"), True)
    select("engine", "reversible")
    check(page.locator(".grid32 .failure").count(), 0)
    tab(5)
    check(text("#chosenPrice"), "256,435")
    act("tie")
    check("只留一个" in text("#winners") and "分组" in text("#winners"), True)
    page.locator("#price").fill("1/0")
    check(page.locator("[role=alert]").count(), 1)
    page.locator("#price").fill("0.5")
    check(text("#winners"), "分组 · 近期逐出")
    act("regret")
    check("23,416" in text("#result"), True)
    select("trained", "no")
    page.locator("#next").click()
    check(text("#recordValue"), "1")
    tab(4)
    check(page.locator("#engine").input_value(), "reversible")

def sizes(page):
    for width in (320, 390, 740, 768, 960, 1360):
        page.set_viewport_size({"width": width, "height": 920})
        for i in range(6):
            page.evaluate("i=>{states[i]={...start[i]};activate(i);}", i)
            def measure():
                return page.evaluate("""()=>{
                    const out=[];
                    if(document.body.scrollWidth>innerWidth)out.push("document");
                    for(const e of document.querySelectorAll("button,select,.compare,.band,.hero,.witness,.graph")){
                      if(e.clientWidth&&e.scrollWidth>e.clientWidth+2)out.push(e.outerHTML.slice(0,100));
                    }
                    return out;
                }""")
            result = measure()
            if result:
                raise ValueError((width, i, result[:4]))
            if i == 5:
                page.locator('button[data-a="tie"]').click()
                check(measure(), [])
            if i == 2:
                page.locator('button[data-a="eleven"]').click()
                check(measure(), [])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--browser", help="local Chromium executable")
    args = p.parse_args()
    errors, requests = [], []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, executable_path=args.browser)
        page = browser.new_page(offline=True, viewport={"width": 1280, "height": 900})
        page.set_default_timeout(5000)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("request", lambda req: requests.append(req.url))
        page.set_content((ROOT/"docs/observatory.html").read_text())
        arithmetic(page)
        controls(page)
        sizes(page)
        browser.close()
    check(errors, [])
    check(requests, [])
    print("M58 offline OK. 5904 writes, 768 histories, 7140 pairs, 1296 tariff comparisons, 36 layouts.")


if __name__ == "__main__":
    main()
