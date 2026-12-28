"use strict";
const {files,inputs,source,check,schedule}=require("./inputs.cjs");
const {run,controls}=require("./study.cjs");
const {Shelf}=require("./shelf.cjs");
const {loadPanel}=require("./runs.cjs");
const {condition,grouped,whole,cheapest}=require("./analysis.cjs");
const cfg=require("./protocol.json");
const extra=["shuffled","revisit"];
const workloads=cfg.workloads.concat(extra);

class Gap extends Shelf {
  constructor(rule,cap,ban,trace) {
    check(rule==="gap","wrong controller");
    super("lease",cap,ban,trace);
  }
  admit(p,role,t,job) {
    const f=this.fees;
    ++f.request;
    for(const q of this.live.keys()) {
      ++f.expiry;
      if(t>this.history.get(q).until) this.evict(q,t-1);
    }
    this.bill.retain+=this.live.size;
    this.bill.probe+=Number(this.live.size>0);
    const hit=this.live.has(p);
    if(p.gates>this.cap || role===this.ban) {
      check(!hit,"overlapping banned role");
      return [false,false];
    }
    ++f.history;
    ++f.update;
    const prior=this.history.get(p), repeat=prior && prior.job!==job;
    const gap=repeat?t-prior.at:0;
    const until=repeat ? t+Math.min(p.cycle-3,2*gap) : prior?.until??0;
    this.history.set(p,{job,at:t,until});
    const keep=!!repeat && gap+3<p.cycle && this.occupied+p.gates<=this.cap;
    return [hit,!hit && keep];
  }
}
function order(kind) {
  if(cfg.workloads.includes(kind)) return schedule(kind);
  check(extra.includes(kind),"challenge stream");
  const index=Array.from({length:64},(_,i)=>i%8);
  let x=50201;
  for(let pass=0;pass<32;++pass) {
    const start=kind==="revisit" && Math.floor(pass/8)%2 ? 0:8;
    const ids=Array.from({length:8},(_,i)=>i+start);
    if(kind==="shuffled") for(let j=7;j>0;--j) {
      x=(Math.imul(1664525,x)+1013904223)>>>0;
      const i=Math.floor(x*(j+1)/4294967296);
      [ids[i],ids[j]]=[ids[j],ids[i]];
    }
    index.push(...ids);
  }
  return index.map((id,i)=>[id,inputs[i]]);
}

function* choices(name) {
  yield* controls(name);
  for(const [rule,ban] of controls(name)) if(rule==="lease") yield ["gap",ban];
}

function challenge(data,c) {
  const grid=Object.fromEntries(workloads.map(w=>[w,[]])), cache=new Map();
  for(const name of cfg.layouts) {
    const g=source(data,c,name);
    for(const cap of cfg.capacities) for(const [rule,ban] of choices(name)) {
      let prefix=null;
      for(const w of rule==="gap"?workloads:extra) {
        const res=run(g,w,cap,rule,ban,cache,false,rule==="gap"?Gap:Shelf,order(w));
        if(prefix!==null) check(res.prefix===prefix,"changed prefix");
        else prefix=res.prefix;
        grid[w].push(res.row);
      }
    }
  }
  return grid;
}

function summarize(primary,more) {
  let calls=0,installs=0,runs=0,hits=0,gates=0;
  const results={}, tally={};
  for(const w of workloads) {
    const counters=tally[w]={};
    for(const p of cfg.prices) for(const paid of [false,true])
      counters[p+(paid?"paid":"ready")]={primary:0,any:0,wholeBest:0,gapStrict:0};
    for(const c of cfg.cohorts) {
      for(const r of more[c][w]) {
        ++runs; calls+=r.calls; installs+=r.loads; hits+=r.hits; gates+=r.execution;
      }
      for(const cap of cfg.capacities) {
        const trial=results[[c,w,cap].join("/")]={};
        const rows=(primary[c][w]??[]).concat(more[c][w]).filter(r=>r.cap===cap);
        for(const p of cfg.prices) for(const paid of [false,true]) {
          const name=p+(paid?"paid":"ready"), ctr=counters[name];
          const before=condition(rows.filter(r=>r.rule!=="gap"),p,paid);
          const after=condition(rows,p,paid);
          const pick=f=>cheapest(rows,f,p,paid);
          const gap=pick(r=>r.rule==="gap" && whole(r));
          const groupedBefore=pick(r=>r.rule!=="gap" && grouped(r));
          trial[name]={before:before.winner,after:after.winner,wholeBefore:before.control.whole,
            wholeAfter:after.control.whole,gap,groupedBefore,groupedAfter:pick(grouped),
            oracle:after.bestWholeOffline[0],bestNodes:after.control.nodes,
            primary:after.primaryPass,winners:after.winners};
          ctr.primary+=Number(after.primaryPass);
          ctr.any+=Number(after.winners.length>0);
          ctr.wholeBest+=Number(after.control.whole[0]===after.winner[0]);
          ctr.gapStrict+=Number(gap[0]<groupedBefore[0]);
        }
      }
    }
  }
  return {extra:{runs,calls,installs,hits,gates},tally,results};
}

function stored(c) {
  check(cfg.cohorts.includes(c),"cohort");
  return require("./extra-"+c+".json");
}

if(require.main===module) {
  const {deepStrictEqual}=require("node:assert/strict");
  const data=files();
  const [c,w,name,cap,ban=""]=process.argv.slice(2);
  if(c) {
    check(process.argv.length<=7 && cfg.layouts.includes(name) && cfg.cohorts.includes(c)
      && Array.from(choices(name)).some(([r,b])=>r==="gap" && b===ban),"replay arguments");
    const g=source(data,c,name);
    const x=run(g,w,+cap,"gap",ban,new Map(),true,Gap,order(w));
    const target=stored(c)[w].find(r=>r.cap===+cap && r.name===name && r.rule==="gap" && r.ban===ban);
    deepStrictEqual(x.row,target);
    console.log(JSON.stringify({row:x.row,...x.detail}));
  } else {
    const all={}, primary={};
    for(const k of cfg.cohorts) {
      all[k]=challenge(data,k);
      deepStrictEqual(all[k],stored(k));
      primary[k]=loadPanel(k);
      console.error("verified challenge",k);
    }
    const report=summarize(primary,all);
    deepStrictEqual(report,require("./extra-results.json"));
    console.log(JSON.stringify({counts:report.extra,tally:report.tally},null,2));
  }
}

module.exports={Gap,order,challenge,choices,summarize};
