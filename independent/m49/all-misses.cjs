"use strict";
// Exploratory follow-up: expand the first registered witness to all misses.
const {makeReducer}=require("./frames.cjs");
const {population,physical}=require("./transfer.cjs");
const cfg=require("./protocol.json");

function run() {
  const reduce=makeReducer(cfg.limits), records=[];
  const panel=population("S",false,reduce,({tree,program,truth,mask})=>{
    const r=physical("S",false,reduce,cfg,tree,truth,mask);
    records.push({program,tree,truth,mask,...r});
  });
  return {panel,records};
}
if (require.main===module) {
  const {deepStrictEqual}=require("node:assert/strict");
  const {panel,records}=run();
  const {calibration,minimum,replay,...reference}=require("./transfer-results.json").panels["wrapped/IC-S"];
  deepStrictEqual(panel,reference);
  deepStrictEqual(records,require("./misses.json"));
  console.log("Physical replays verified",records.length);
}
module.exports={run};
