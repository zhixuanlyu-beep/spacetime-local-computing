"use strict";
// Regenerate both data sets without importing their archived outputs.
const {mkdirSync,writeFileSync}=require("node:fs");
const {join}=require("node:path");
const {files}=require("./inputs.cjs");
const {collect}=require("./runs.cjs");
const {analyze}=require("./analysis.cjs");
const {challenge,summarize}=require("./frontier.cjs");
const cfg=require("./protocol.json");

function rows(items,indent) {
  const space=" ".repeat(indent);
  return "[\n"+items.map(x=>space+"  "+JSON.stringify(x)).join(",\n")+"\n"+space+"]";
}

function exportAll(dest) {
  mkdirSync(dest);
  const save=(name,s)=>writeFileSync(join(dest,name+".json"),s+"\n",{flag:"wx"});
  const data=files(), primary={}, stress={};
  for(const c of cfg.cohorts) {
    const panel=primary[c]=collect(data,c);
    for(const [w,items] of Object.entries(panel)) save(c+"-"+w,rows(items,0));
    console.log(c,"primary",Object.values(panel).flat().length);
  }
  save("results",JSON.stringify(analyze(primary),null,2));
  for(const c of cfg.cohorts) {
    const more=stress[c]=challenge(data,c);
    const lines=Object.entries(more).map(([w,items])=>"  "+JSON.stringify(w)+": "+rows(items,2));
    save("extra-"+c,"{\n"+lines.join(",\n")+"\n}");
    console.log(c,"stress",Object.values(more).flat().length);
  }
  save("extra-results",JSON.stringify(summarize(primary,stress),null,2));
}

if(require.main===module) {
  if(process.argv.length!==4 || process.argv[2]!=="--out")
    throw Error("usage: node independent/m50/export.cjs --out NEW_DIRECTORY");
  exportAll(process.argv[3]);
}
