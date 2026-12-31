"""Optional Playwright check of the self-contained eighth reader, offline."""
import argparse
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def check(test, reason):
    if not test:
        raise ValueError(reason)


def chapter(page, name):
    page.locator("#"+name).click()
    page.wait_for_function("name=>current===name && location.hash==='#'+name", arg=name)
    page.locator("#reset").click()


def controls(page):
    def content():
        return page.locator("#view").inner_text()

    chapter(page, "stream")
    check("快站 72 次" in page.locator("#announce").inner_text(), "opening clock")
    page.locator("#f_src_110").click()
    check("快站 63 次" in page.locator("#announce").inner_text(), "one rise")
    page.locator("#f_mode_off").click()
    check("快站 56 次" in page.locator("#announce").inner_text(), "no rise")
    page.locator("#f_high_1").click()
    page.locator("#prevC").click()
    check("中心 55 次" in page.locator("#announce").inner_text(), "step backward")
    page.locator("#v_event").press("Home")
    check("初始切面" in content(), "range keyboard")
    page.locator("#v_event").press("End")
    page.locator("#v_event").press("ArrowLeft")
    check(page.locator("#v_event").input_value() == "563", "drag keeps focus")
    page.locator("#reset").click()
    chapter(page, "pulse")
    check("第 6 次 F" in content(), "isolated first pass")
    for key in ("clock", "tag", "mixed", "mixer"):
        page.select_option("#f_ablation", key)
        check("概率相同" in content(), key)
    page.select_option("#f_ablation", "undo")
    check("第 6 次 F" in content(), "restore interference")
    page.locator("#f_side_1").click()
    check("第 3 次 F" in content(), "other end")
    chapter(page, "observer")
    page.select_option("#f_group", "offset")
    page.select_option("#f_pos", "absent")
    check("没有写入" in content() and "54" in content(), "inactive marker")
    page.select_option("#f_pos", "dense")
    page.locator("#pt_read_18").click()
    check("第 18 次 O" in content(), "dense marker")
    page.select_option("#f_group", "transfer")
    page.select_option("#f_prefix", "01011")
    check("快路 8" in content(), "different layout")
    chapter(page, "consumer")
    check("残留见证" in content() and "8 个断开" in content(), "wire failure")
    page.select_option("#f_context", "both")
    check("实测通过" in content() and "残留见证" not in content(), "rewired consumer")
    page.select_option("#f_engine", "reversible")
    page.locator("#pt_row_31").click()
    check("第 31 行" in content(), "unsigned failure bits")
    chapter(page, "switching")
    check("+46,542" in content() and "210,041" in content(), "worst switching")
    page.locator("#f_rate_0").click()
    check("+47,163" in content() and "210,041" not in content(), "free traffic")
    page.locator("#f_rate_1").click()
    page.locator("#f_fold_repeat").click()
    page.select_option("#f_bank", "small")
    page.select_option("#f_tail", "runs")
    check("节省 1,482" in content(), "best switching")
    page.locator("summary").click()
    check("窗口范围" in content(), "hindsight segments")
    chapter(page, "decoder")
    check("NOT IIYZ" in content() and "保留" in content(), "phase check")
    page.locator("summary").click()
    check("CCX" in content(), "gate order")
    page.locator("#f_a_1").click()
    page.locator("#pt_m_6").click()
    check("拒答" in content() and "完全相同" in content(), "identical states")
    page.select_option("#f_scope", "full")
    check("XYII" in content(), "privileged decoder")
    page.select_option("#f_scope", "local")
    page.locator("#f_r_1").click()
    page.locator("#f_hand_3").click()
    page.select_option("#f_shot", "4")
    check("误报" in content() and "IYI" in content() and "CCX" not in content(), "empirical error")
    page.select_option("#f_layout", "flat")
    check("u = 0" in content(), "flat clock")
    page.go_back()
    page.wait_for_function("current==='switching'")
    check("节省 1,482" in content(), "chapter state")


def layouts(page):
    inspect = """() => {
      const bad=[];
      if(document.documentElement.scrollWidth > innerWidth+1)bad.push('viewport');
      for(const el of document.querySelectorAll('main, nav, .panel, .settings, .metric, button, .dist, .step, .sample, table, svg')){
        const box=el.getBoundingClientRect();
        if(!box.width||!box.height)continue;
        if(box.x < -1 || box.right > innerWidth+1 || el.scrollWidth>el.clientWidth+3)
          bad.push([el.tagName, el.className.toString(),el.textContent.slice(0,25),el.scrollWidth,el.clientWidth]);
      }
      if(document.querySelectorAll('nav [aria-current=page]').length!==1) bad.push('nav');
      if(/NaN|undefined|\\[object Object\\]/.test(document.body.innerText))bad.push('bad value');
      return bad.slice(0,5);
    }"""
    count = 0
    for width in (320, 375, 430, 600, 711, 940, 941, 1024, 1280, 1680):
        page.set_viewport_size({"width": width, "height": 1000})
        for dark in (False, True):
            if (page.locator("html").get_attribute("data-theme") == "dark") != dark:
                page.locator("#theme").click()
            for name in ("stream", "pulse", "observer", "consumer", "switching", "decoder"):
                chapter(page, name)
                page.evaluate("()=>document.querySelectorAll('details').forEach(d=>d.open=true)")
                bad = page.evaluate(inspect)
                check(not bad, (name, width, dark, bad))
                count += 1
            if width <= 430:
                chapter(page, "observer")
                page.select_option("#f_group", "offset")
                page.select_option("#f_pos", "dense")
                page.select_option("#f_hand", "z")
                page.locator("#pt_read_18").click()
                bad = page.evaluate(inspect)
                check(not bad, ("long radical", width, bad))
    return count


def sweep(page):
    """Inspect text and cell decisions after changing the actual displayed experiment."""
    totals = {}
    for name, query in SWEEPS.items():
        chapter(page, name)
        totals[name] = page.evaluate("""() => {
          const need=(cond,id)=>{if(!cond)throw Error('output '+id)};
          const text=()=>document.getElementById('view').textContent;
          const cells=()=>[...document.querySelectorAll('.bits button')];
          let count=0;
          """+query+"""
          return count;
        }""")
    return totals


SWEEPS = {
    "stream": """
        for(const [key,value] of Object.entries(D.stream)){
          [s.mode,s.src]=key.split('/');
          for(const [n,row] of value.series.entries()){
            s.high=String(n);
            for(const j of row.stops){
              s.event=j;stream();
              const field=[...document.querySelectorAll('.metrics b')].map(v=>v.textContent);
              need(+field[0]===row.log[j][7]&&+field[1]===row.log[j][8],key+' '+j);
              count++;
            }
          }
        }
    """,
    "pulse": """
        for(const [key,device] of Object.entries(D.pulse)){
          s.direction=key;
          s.pulse=device.sites.length;
          for(const [entry,table] of Object.entries(device.response)){
            [s.hand,s.phase]=entry.split('/');
            for(const [mode,values] of Object.entries(table)){
              s.ablation=mode;pulse();
              const actual=[...document.querySelectorAll('.dist .amount')].map(v=>v.textContent);
              need(values.every((v,i)=>['0','1/2','1'][v]===actual[i]),key+entry+mode);
              count++;
            }
          }
        }
    """,
    "observer": """
        for(const item of D.observer){
          for(const k of ['group','prefix','hand','pos','r','phase'])s[k]=String(item[k]);
          s.read=1;observer();
          need(cells().length===item.series.length,JSON.stringify(item).slice(0,90));
          count++;
        }
    """,
    "consumer": """
        for(const [e,cores] of Object.entries(D.consumer.rows)){
          s.engine=e;
          for(const [id,core] of Object.entries(cores)){
            s.program=id;
            for(const [name,obs] of Object.entries(core.cells)){
              s.context=name;
              for(const [i,key] of D.consumer.methods.entries()){
                s.method=key;consumer();
                const buttons=cells();
                need(buttons.length===32,name);
                for(const [j,v] of buttons.entries()){
                  const left=(obs[i+1]>>>j)&1,right=(obs[0]>>>j)&1;
                  need(v.querySelector('small').textContent===left+' / '+right&&
                    v.classList.contains('miss')===(left!==right),name+e+id+j);
                }
                count++;
              }
            }
          }
        }
    """,
    "switching": """
        for(const [key,data] of Object.entries(D.switching.cases)){
          [s.fold,s.family,s.cap,s.bank,s.tail]=key.split('/');
          for(const p of Object.keys(data.windows)){
            s.policy=p;
            for(const rate of [0,1,4]){
              s.rate=String(rate);switching();
              const fields=[...document.querySelectorAll('.metrics b')].map(e=>+e.textContent.replaceAll(',',''));
              const entries=Object.entries(data.prices);
              const opt=Math.min(...entries.filter(([k])=>!(k in data.windows)).map(([,v])=>v[0]+(rate-1)*v[1]));
              const price=data.prices[p][0]+(rate-1)*data.prices[p][1];
              need(fields[0]===price&&fields[1]===opt&&fields[2]===price-opt,key);
              count++;
            }
          }
        }
    """,
    "decoder": """
        for(const [key,row] of Object.entries(D.decoder.tasks)){
          const [r,u,m]=key.split('/');
          s.r=r;s.hand=u;s.m=+m;
          for(const [scope,choice] of Object.entries(row.select)){
            s.scope=scope;
            for(const shots of ['exact','4','8','16']){
              s.shot=shots;decoder();
              const item=choice[shots],label=item[1]===null?'拒答':item[1]?'通过':'误报';
              const block=document.querySelector('.status');
              need(block.textContent.includes(label)&&(!item[0]||block.textContent.includes(item[0][0])),key+scope+shots);
              need(cells()[s.m-1].querySelector('small').textContent===label,key);
              count++;
            }
          }
        }
    """,
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", help="local Chromium executable")
    parser.add_argument("--quick", action="store_true", help="skip exhaustive setting sweeps")
    args = parser.parse_args()
    errors, requests = [], []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, executable_path=args.browser)
        page = browser.new_page(offline=True, viewport={"width": 1280, "height": 900})
        page.set_default_timeout(5000)
        page.on("pageerror", lambda err: errors.append(str(err)))
        page.on("request", lambda req: requests.append(req.url))
        page.set_content((ROOT/"docs/relay.html").read_text())
        controls(page)
        print("M65 controls OK", flush=True)
        count = layouts(page)
        print("M65 layouts OK", count, flush=True)
        if not args.quick:
            totals = sweep(page)
            check(totals == dict(stream=684, pulse=1920, observer=424, consumer=9000,
                                 switching=4536, decoder=5760), totals)
            print("M65 settings OK", totals, flush=True)
        browser.close()
    check(not errors and not requests, (errors, requests))
    print("M65 offline OK")


if __name__ == "__main__":
    main()
