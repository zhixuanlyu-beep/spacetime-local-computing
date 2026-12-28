"use strict";
const {total}=require("./study.cjs");
const {loadPanel}=require("./runs.cjs");
const {check}=require("./inputs.cjs");
const cfg=require("./protocol.json");

const whole=r=>r.name.startsWith("whole/") || r.name.startsWith("shortest");
const grouped=r=>r.name.startsWith("groups/") || r.name.startsWith("arrival/");
const learned=r=>grouped(r) && r.name.endsWith("/learned");
const viable=r=>learned(r) && r.rule!=="cold" && !r.ban;
const label=r=>[r.name,r.rule,r.ban].filter(Boolean).join(":");
const productive=(r,type)=>r.suffix[type][4]+r.suffix[type][6];
const both=r=>productive(r,"macro")>0 && productive(r,"bundle")>0;

function cheapest(rows,filter,price=1,paid=false,score=r=>total(r,price,paid)) {
  let best=null;
  for(const r of rows) if(filter(r) && (!best || score(r)<score(best))) best=r;
  check(!!best,"missing comparison");
  return [score(best),label(best)];
}

function condition(rows,price=1,paid=false) {
  const pick=f=>cheapest(rows,f,price,paid);
  const control={
    cold:pick(r=>r.rule==="cold"),
    whole:pick(whole),
    nodes:pick(r=>r.name.startsWith("parts/")),
    noBook:pick(r=>grouped(r)&&!learned(r)),
    banMacro:pick(r=>r.ban==="macro"),
    banBundle:pick(r=>r.ban==="bundle")
  };
  const limit=Math.min(...Object.values(control).map(r=>r[0]));
  const primary=rows.find(r=>r.name==="groups/learned" && r.rule==="lease" && !r.ban);
  const winners=rows.filter(r=>viable(r) && both(r) && total(r,price,paid)<limit);
  const candidates=rows.filter(r=>viable(r) && both(r));
  return {
    control,limit,primary:total(primary,price,paid),
    primaryPass:winners.includes(primary),winners:winners.map(label),
    bestLearned:pick(viable),
    bestWithHits:candidates.length?pick(r=>viable(r) && both(r)):null,
    winner:pick(()=>true),wholeCold:pick(r=>whole(r)&&r.rule==="cold"),
    bestWholeOffline:cheapest(rows,whole,price,paid,
      r=>r.bound.exact+(paid?r.learning:0)),
    groupedLower:cheapest(rows,grouped,price,paid,
      r=>r.bound.lower+(paid?r.learning:0))
  };
}

function analyze(panels) {
  const totals={runs:0,requests:0,calls:0,hits:0,installs:0,admissions:0,
    gates:0,returns:0,prefixChecks:0}, claims={}, counts={};
  for(const w of cfg.workloads) {
    counts[w]={};
    for(const p of cfg.prices) for(const paid of [false,true]) {
      counts[w][p+(paid?"paid":"ready")]={primary:0,any:0,wholeCheaperThanCold:0,wholeBest:0};
    }
  }
  for(const cohort of cfg.cohorts) for(const w of cfg.workloads) {
    const panel=panels[cohort][w];
    for(const row of panel) {
      ++totals.runs;
      totals.requests+=320;
      totals.calls+=row.calls;
      totals.hits+=row.hits;
      totals.installs+=row.loads;
      totals.admissions+=row.admissions;
      totals.gates+=row.execution;
      totals.returns+=row.returns;
      if(w!=="repeat") ++totals.prefixChecks;
      check(row.hits+row.loads===row.calls,"call count");
    }
    for(const cap of cfg.capacities) {
      const rows=panel.filter(r=>r.cap===cap), primary=rows.find(r=>
        r.name==="groups/learned" && r.rule==="lease" && !r.ban);
      const mark=claims[[cohort,w,cap].join("/")]={};
      const productiveRows=rows.filter(viable);
      mark.hits={macro:productive(primary,"macro"),bundle:productive(primary,"bundle"),
        crossMacro:primary.suffix.macro[6],crossBundle:primary.suffix.bundle[6],
        anyBoth:productiveRows.some(both),anyCrossMacro:productiveRows.some(r=>r.suffix.macro[6]>0)};
      for (const p of cfg.prices) for(const paid of [false,true]) {
        const tag=p+(paid?"paid":"ready"), n=counts[w][tag];
        const r=mark[tag]=condition(rows,p,paid);
        n.primary+=Number(r.primaryPass);
        n.any+=Number(r.winners.length>0);
        n.wholeCheaperThanCold+=Number(r.control.whole[0]<r.wholeCold[0]);
        n.wholeBest+=Number(r.control.whole[0]===r.winner[0]);
      }
    }
  }
  return {totals,counts,claims};
}

if(require.main===module) {
  const panels=Object.fromEntries(cfg.cohorts.map(c=>[c,loadPanel(c)]));
  const got=analyze(panels);
  require("node:assert/strict").deepStrictEqual(got,require("./results.json"));
  console.log(JSON.stringify({totals:got.totals,counts:got.counts},null,2));
}
module.exports={analyze,condition,cheapest,whole,grouped,label};
