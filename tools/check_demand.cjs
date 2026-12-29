"use strict";

// Reconstruct M62 with the independent JS graph reducer and lane device.
const {deepStrictEqual: same, ok} = require("node:assert/strict");
const {createHash} = require("node:crypto");
const {readFileSync} = require("node:fs");
const {resolve} = require("node:path");
const {gunzipSync} = require("node:zlib");
const {digits, Wiring, makeReducer} = require("../independent/m49/frames.cjs");
const {device} = require("../independent/m49/gates.cjs");
const {absolute, checkProbe, checkPhysical} = require("./check_scope.cjs");
const digest = bytes => createHash("sha256").update(bytes).digest("hex");
const read = (path, hash) => {
  const raw = readFileSync(resolve(__dirname, "..", path));
  const data = path.endsWith(".gz") ? gunzipSync(raw) : raw;
  if (hash) same(digest(data),hash);
  return JSON.parse(data);
};
const seq = n => Array.from({length:n},(_,i)=>i);
const integer = bits => bits.reduce((a,b)=>2*a+b,0);

function conditions() {
  const cores = [];
  for (const i of seq(4)) for (const j of seq(4)) if(i<j) {
    for (const op of j-i===2 ? ["eq","xor"] : ["xor"]) {
      for (const k of seq(op==="eq" ? 4 : 2)) {
        let truth = 0;
        for (const x of seq(16)) {
          const addr = digits(x,4);
          const match = op==="xor" ? addr[i]^addr[j]^k : integer([addr[i],addr[j]])===k;
          if (match) truth += 1<<x;
        }
        for (const slot of ["typed","negative","front","back"]) {
          const key = ["M62",1,op,i,j,k,slot].join("/");
          cores.push({key,rank:digest(key),truth,slot});
        }
      }
    }
  }
  return cores.sort((a,b)=>a.rank<b.rank?-1:1);
}

function net(rep, core, expr, inverse) {
  const w = new Wiring(rep,6), bits = seq(6).map(()=>w.literal());
  const uses = [1,1,1,1,Number(inverse)];
  function visit(t) {
    if (Array.isArray(t)) { visit(t[2]); visit(t[3]); }
    else if (t!==null && t<5) uses[t]++;
  }
  visit(core);
  const leaves = [expr].flat(Infinity);
  for (const p of leaves) if(p<4) uses[p]++;
  const banks = uses.map((n,i)=>w.fan(bits[i],n));
  const outputs = banks.slice(0,4).map(b=>b.shift());
  const leaf = p=>p<5 ? banks[p].shift() : w.literal(p-5);
  const result = w.tree(core,leaf);
  const [y,feed] = inverse ? [result,banks[4].shift()] : w.fan(result,2);
  ok(!banks[4].length);
  banks[4] = w.fan(feed,leaves.filter(i=>i===4).length);
  function build(t) { return Array.isArray(t) ? w.choose(...t.map(build)) : leaf(t); }
  outputs.push(y,w.xor(bits[5],build(expr)));
  ok(banks.every(b=>!b.length));
  outputs.forEach((out,i)=>w.export(out,i,false));
  return w.check();
}

function gates(p, pair) {
  const scratch = p.scratch + Number(pair===1);
  const y = 4+scratch, z = y+1, s = y-1;
  const word = p.gates.map(g=>g.slice(1).map(i=>i===4+p.scratch ? y : i));
  const tail = [[[1,y,z],[1,2,z]], [[0,2,s],[s,y,z],[0,2,s]], [[3,z]], [[y,z]], []][pair];
  return [{scratch}, device(z+1,word.concat(tail))];
}

function target(truth, pair, input) {
  const [a,b,c,d,y,z] = input, addr = [a,b,c,d];
  const Y = y^(truth>>integer(addr)&1);
  const h = [b&(Y^c),a&c&Y,d,Y,0][pair];
  return integer([...addr,Y,z^h]);
}

function main() {
  const doc = read("results/M62.json"), out = doc.result;
  const cfg = read("experiments/m62.json",doc.protocol);
  const fixture = read("experiments/m62_catalogue.json.gz",out.catalogue);
  const forecast = read("experiments/m62_forecasts.json.gz",out.forecasts);
  const file = "M62-demand.json.gz", rows = read("results/"+file,doc.raw_sha256[file]);
  const tasks = conditions(), reduce = makeReducer({steps:20000,live:20000});
  same(tasks.map(t=>t.key),fixture.order);
  same([...new Set(tasks.map(t=>t.truth))].sort((a,b)=>a-b),fixture.goals);
  same(Object.keys(cfg.contexts),cfg.pairs.flat());
  for (const engine of cfg.engines) {
    const ic = engine!=="reversible", rep = engine.at(-1), roots = ic ? absolute(rep,reduce) : [];
    let calls=0;
    for (const [j,task] of tasks.entries()) {
      const core = fixture.programs[engine][j], probe = forecast[engine][j];
      checkProbe(engine,core,probe,task,reduce,roots);
      const cases = rows[engine].services[String(j+1)];
      if (probe.truth===null) { ok(!cases); continue; }
      same(Object.keys(cases).sort(),Object.keys(cfg.contexts).sort());
      for (const [pair,names] of cfg.pairs.entries()) for (const name of names) {
        const expr = cfg.contexts[name];
        const [p,fwd] = ic ? [core,net(rep,core,expr,false)] : gates(core,pair);
        const back = ic ? net(rep,core,expr,true) : null;
        checkPhysical(engine,p,task.truth,pair,cases[name],reduce,fwd,back,target);
        calls += 128;
      }
    }
    same(calls,out.engines[engine].audit.performance.calls);
    console.log("M62 independent circuits OK",engine,tasks.length,"candidates,",calls,"calls");
  }
}
if(require.main===module) main();
