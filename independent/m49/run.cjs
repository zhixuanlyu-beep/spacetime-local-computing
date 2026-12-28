"use strict";

// node independent/m49/run.cjs [GROUP [ID]]
// Detailed evidence on stdout, progress to stderr. No dependencies or writes.
const {readFileSync} = require("node:fs");
const {join} = require("node:path");
const {gunzipSync} = require("node:zlib");
const {createHash} = require("node:crypto");
const {deepStrictEqual} = require("node:assert/strict");
const {screen, insist, catalog} = require("./frames.cjs");
const {test, summarize} = require("./validation.cjs");
const groups = ["direct/IC-S","direct/IC-P","wrapped/IC-S","wrapped/IC-P"];

function predict({codebook,chosen}) {
  const noncanonical = Object.entries(chosen)
    .filter(([,v])=>v.mask!==0).map(([id,v])=>[Number(id),v.mask]);
  return {checked:Object.keys(chosen).length,codebook,noncanonical};
}

function pack(entries) {
  const cases=[], profiles=[], ids=new Map();
  const index=v=>{
    if (v===undefined) return -1;
    const key=JSON.stringify(v);
    if (!ids.has(key)) { ids.set(key,profiles.length); profiles.push(v); }
    return ids.get(key);
  };
  for (const [id,row] of Object.entries(entries))
    cases.push([Number(id),row.f,index(row.single),index(row.stream),index(row.repair)]);
  return {cases,profiles};
}

function evaluate(source,cfg,seals,expected,args=[],log=()=>{},archiveCases=null) {
  const [only,id] = args;
  insist(args.length<=2 && (!args.length || groups.includes(only)) &&
    (id===undefined || /^[1-9][0-9]*$/.test(id)),
    "usage: node independent/m49/run.cjs ["+groups.join("|")+" [ID]]");
  const pending=[], reports={};
  for (const key of groups) {
    if (only && key!==only) continue;
    const direct=key.startsWith("direct/"), rep=key.slice(-1);
    const panel=source["4/"+key].rows;
    if (id) insist(Number.isSafeInteger(+id) && Number.isInteger(panel[id-1]?.[0]),
      "ID missing or failed standalone probes");
    const open=screen(panel,rep,direct,cfg.limits);
    deepStrictEqual(predict(open),seals[key],"prediction "+key);
    pending.push({key,direct,rep,panel,open});
    log("sealed predictions reproduced for "+key);
  }
  for (const {key,direct,rep,panel,open} of pending) {
    if (id) {
      let n=0, tree;
      for (const t of catalog(direct ? 7:6)) if (++n===+id) { tree=t; break; }
      const record=test(rep,direct,panel,cfg,+id,+id)[id];
      const predicted=open.chosen[id];
      const checks={id:+id,tree,predicted,codebook:open.codebook,record};
      for (const [label,mode] of [["singleFails","single"],["streamFails","stream"]])
        deepStrictEqual(!!record[mode].first,expected[key][label].includes(+id));
      deepStrictEqual(!!record.repair?.fixed,expected[key].repaired.includes(+id));
      if (archiveCases) {
        const {cases,profiles}=archiveCases[key];
        const [,f,a,b,r]=cases.find(x=>x[0]===+id);
        deepStrictEqual(record,{f,single:profiles[a],stream:profiles[b],
          ...(r<0 ? {} : {repair:profiles[r]})});
      }
      return checks;
    }
    const entries=test(rep,direct,panel,cfg);
    if (archiveCases) deepStrictEqual(pack(entries),archiveCases[key],"cases "+key);
    const report=summarize(entries,seals[key]);
    deepStrictEqual(report,expected[key],"successor results "+key);
    reports[key]=report;
    log(key+" verified "+report.candidates+" programs");
  }
  return reports;
}

function archive(cfg) {
  const data=gunzipSync(readFileSync(join(__dirname,"../..",cfg.input)));
  deepStrictEqual(createHash("sha256").update(data).digest("hex"),cfg.uncompressed_sha256);
  return JSON.parse(data.toString("utf8"));
}

if (require.main===module) {
  const cfg=require("./protocol.json");
  const results=evaluate(archive(cfg),cfg,require("./predictions.json"),
    require("./results.json"),process.argv.slice(2),s=>console.error(s),require("./cases.json"));
  console.log(JSON.stringify(results,null,2));
}
module.exports={predict,evaluate,archive,groups,pack};
