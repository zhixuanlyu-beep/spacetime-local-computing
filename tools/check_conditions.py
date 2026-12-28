"""Optional offline Chromium audit of the six M51 panels and their arithmetic."""
import argparse
from itertools import product
from pathlib import Path
import sys

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from stlocal.evidence import check, parse, path_for
from stlocal.m19 import archive


def arithmetic(page):
    audit = archive("M51-conditions.json.gz")
    words = ["".join(bits) for n in range(5) for bits in product("01", repeat=n)]
    got = page.evaluate("""words => {
        const names = [...Object.keys(data.terminal.views), "rational/p"];
        return Object.fromEntries(names.map(k => [k, words.map(w=>endpoint(k,w).map(Number))]));
    }""", words)
    check(got, audit["terminal"])
    d = page.evaluate("""() => String(endpoint("rational/p","0".repeat(64)).reduce((a,b)=>a+b))""")
    check(d, str(5**64))

    ledger = page.evaluate("""() => {
        const rows={};
        for (const key of Object.keys(data.delivery)) {
            const items=rows[key]={};
            for (const [level,name] of ["fixed","probe","validation","service"].entries()) {
                for (const limit of [64,256,512]){
                    const [a,b,cap]=discoveryAt(key,limit,level);
                    const diff=(x,y)=>[...x.hits.keys()].filter(t=>!y.hits.has(t)).sort((p,q)=>p-q);
                    items[name+"/"+limit]=[cap,diff(b,a),diff(a,b)];
                }
            }
        }
        return rows;
    }""")
    check(ledger, audit["delivery"])

    prices = page.evaluate("""() => {
        const results={};
        for(const before of [true,false])for(const rate of [0,1,4])for(const paid of [true,false]){
            const p=results[[before?"registered":"combined",rate,paid?"trained":"ready"].join("/")]={};
            for(const k of Object.keys(data.residency.grid)){
                if(before&&["shuffled","revisit"].includes(k.split("/")[1]))continue;
                const a=market(k,before,rate,paid), f=a.total;
                p[k]={best:f(a.records[0]),node:f(a.node),whole:f(a.whole),group:f(a.group),
                    eligible:!!a.valid.length,passes:a.passes.map(row=>row[0]).sort(),
                    primary:a.passes.includes(a.primary),fixed:a.gap?f(a.gap):null,
                    gap:a.gap?f(a.gap)-a.gap[10]:null};
            }
        }
        return results;
    }""")
    for label, records in audit["residency"].items():
        for k, rec in records.items():
            check(prices[label][k], {field: v for field, v in rec.items() if field != "limit"})
    check(sum(map(len, prices.values())), 432)


def exercise(page):
    def switch(name):
        page.locator('nav a[href="#'+name+'"]').click()
        page.locator('nav a[href="#'+name+'"][aria-current]').wait_for()

    def card():
        return page.locator("#result").inner_text()

    def select(name, value):
        page.locator("#"+name).select_option(value)

    check(page.locator("#result .metrics strong").all_text_contents(), ["3/4", "1/2", "1/2"])
    select("record", "keep")
    check(page.locator("#result .metrics strong").all_text_contents(), ["1/2", "1/2", "0"])
    select("record", "relay")
    page.locator('[data-kind="analyzer"][data-value="3"]').click()
    check(page.locator("#result .metrics strong").first.inner_text(), "1/4")
    page.locator('[data-kind="sample"][data-value="2"]').click()
    check("不可读" in card(), True)
    page.locator('[data-kind="sample"][data-value="8"]').click()
    check(page.locator("#result .metrics strong").first.inner_text(), "1")
    page.locator("#mixture").check()
    check(page.locator("#result .metrics strong").first.inner_text(), "1/2")
    select("geometry", "4/5/0")
    check("undefined" in card(), False)
    page.locator("#reset").click()
    check(page.locator("#pair").input_value(), "4")
    page.locator("#pair").press("ArrowRight")
    check(page.locator("#pair").input_value(), "5")

    switch("waiting")
    select("map", "naive")
    check(page.locator("#norm b").all_text_contents(), ["2", "0"])
    page.locator('[data-kind="rank"][data-value="62"]').click()
    check("到不了" in card(), True)
    select("progress", "keep")
    check(page.locator(".scan b").all_text_contents(), ["1/4"]*4)

    switch("hardware")
    check(page.locator(".metrics strong").first.inner_text(), "1,580")
    select("assume", "simplex")
    check(page.locator(".metrics strong").first.inner_text(), "1,924")
    page.locator("#width").press("Home")
    check("无方案" in card(), True)

    switch("terminal")
    check("49 / 625" in card(), True)
    page.locator("#word").fill("012")
    check(page.locator("#word").get_attribute("aria-invalid"), "true")
    page.locator('[data-kind="example"][data-value="tilt"]').click()
    check("3,851" in card(), True)
    page.locator('[data-kind="append"][data-value="back"]').click()
    check(page.locator("#word").input_value(), "101")

    switch("delivery")
    check(page.locator(".metrics strong").all_text_contents(), ["128", "135", "+7"])
    select("backend", "selectors/wrapped/reversible")
    check(page.locator(".metrics strong").nth(1).inner_text(), "137")
    select("budget", "0")
    check(page.locator(".metrics strong").nth(1).inner_text(), "239")
    page.locator("#target").fill("xyz")
    check("十六进制数字" in card(), True)
    page.locator('[data-kind="pick"]').first.click()
    check("未覆盖" in card(), True)

    switch("residency")
    check("54,728" in card() and "程序 9 准入" in card(), True)
    page.locator('#job').press("ArrowRight")
    check("程序 10 准入" in card(), True)
    page.locator('[data-kind="trace"]').first.click()
    check("临时安装" in card(), True)
    page.locator('[data-kind="preset"][data-value="exception"]').click()
    check(all(v in card() for v in ("204,675", "202,272", "195,748")), True)
    select("order", "shuffled")
    select("period", "before")
    check(page.locator("#order").input_value(), "change")
    check("74 条运行" in card(), True)
    page.locator("#reset").click()
    check("90 条运行" in card(), True)

    for width in (320, 390, 768, 920, 1366):
        page.set_viewport_size({"width": width, "height": 900})
        page.emulate_media(color_scheme="dark" if width in (320, 920) else "light")
        for pane in ("matter", "waiting", "hardware", "terminal", "delivery", "residency"):
            switch(pane)
            if pane == "terminal":
                page.locator("#word").fill("0"*64)
            check(page.evaluate("document.documentElement.scrollWidth <= innerWidth"), True)
            check(page.evaluate("""Array.from(document.querySelectorAll('.tablebox')).every(
                n => n.scrollWidth <= n.clientWidth+1)"""), True)
            if width == 320:
                page.locator("#quick").click()
                check(page.evaluate("document.activeElement.id"), "result")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--browser", help="local Chromium executable")
    args = ap.parse_args()
    errors, network = [], []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, executable_path=args.browser)
        page = browser.new_page(offline=True)
        page.set_default_timeout(6000)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("request", lambda req: network.append(req.url))
        page.set_content((ROOT/"docs/conditions.html").read_text())
        check(page.evaluate("data"), parse(path_for("M51").read_bytes())["result"]["book"])
        arithmetic(page)
        exercise(page)
        browser.close()
    check(errors, [])
    check(network, [])
    print("M51 offline OK: 1519 short endpoints, 64 zeros, 108 prefixes, 432 prices, 30 layouts.")


if __name__ == "__main__":
    main()
