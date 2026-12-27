"use strict";
const {files,source,check,equal}=require("./inputs.cjs");
const {run,controls}=require("./study.cjs");
const {verifySmall}=require("./bound.cjs");
const cfg=require("./protocol.json");

function collect(data,cohort,each=()=>{}) {
  const panel=Object.fromEntries(cfg.workloads.map(w=>[w,[]]));
  const memo=new Map();
  for (const name of cfg.layouts) {
    const g=source(data,cohort,name);
    for (const cap of cfg.capacities) for(const [rule,ban] of controls(name)) {
      let prefix=null;
      for(const workload of cfg.workloads) {
        const v=run(g,workload,cap,rule,ban,memo);
        if (prefix!==null) check(v.prefix===prefix,"future-dependent prefix");
        else prefix=v.prefix;
        panel[workload].push(v.row);
      }
    }
    each(name);
  }
  return panel;
}
function loadPanel(cohort) {
  check(cfg.cohorts.includes(cohort),"cohort");
  return Object.fromEntries(cfg.workloads.map(kind=>[kind,require("./"+cohort+"-"+kind+".json")]));
}
function main(args) {
  const {deepStrictEqual}=require("node:assert/strict");
  const data=files();
  if (args.length>1) {
    const [cohort,kind,name,c,rule,ban=""]=args;
    check(args.length<=6 && cfg.cohorts.includes(cohort) && cfg.layouts.includes(name) &&
      Array.from(controls(name)).some(([r,b])=>r===rule && b===ban),"invalid replay");
    const g=source(data,cohort,name), result=run(g,kind,+c,rule,ban,new Map(),true);
    const target=loadPanel(cohort)[kind].find(x=>x.name===name && x.cap===+c && x.rule===rule && x.ban===ban);
    deepStrictEqual(result.row,target);
    console.log(JSON.stringify({row:result.row,...result.detail}));
    return;
  }
  console.log("Small exact comparisons",verifySmall());
  for(const cohort of args.length?args:cfg.cohorts) {
    const expected=loadPanel(cohort);
    const got=collect(data,cohort,n=>console.error(cohort,n));
    deepStrictEqual(got,expected);
    console.log("Replayed",cohort,Object.values(got).flat().length,"runs");
  }
}
if (require.main===module) main(process.argv.slice(2));
module.exports={collect,loadPanel};
