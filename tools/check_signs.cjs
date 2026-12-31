"use strict";

// M70. Rewire each controller in a second reducer and compare all service calls.
const {deepStrictEqual: eq, ok} = require("node:assert/strict");
const {readFileSync} = require("node:fs");
const {gunzipSync} = require("node:zlib");
const {resolve} = require("node:path");
const {createHash} = require("node:crypto");
const {digits,Wiring,makeReducer} = require("../independent/m49/frames.cjs");
const {device} = require("../independent/m49/gates.cjs");
const {absolute,checkProbe} = require("./check_scope.cjs");
const range = n => Array.from({length:n}, (_,i)=>i);
const read = (f, sig) => {
  const buf = readFileSync(resolve(__dirname,"..",f));
  const data = f.endsWith(".gz") ? gunzipSync(buf) : buf;
  if (sig) eq(createHash("sha256").update(data).digest("hex"),sig);
  return JSON.parse(data);
};
const val = row => row.reduce((a,b)=>2*a+b,0);
const errors = {cycle:"residual bare cycle",garbage:"garbage or wrong cell accounting",
  "not an output":"missing or aliased output",decode:"undecodable IC output"};
const number = x => Array.isArray(x) ? val(x) : errors[x];

function ic(rep,tree,n,right,reverse) {
  const net = new Wiring(rep,4*n+2);
  const tape = range(n).map(()=>range(4).map(()=>net.literal()));
  const result = Array(n);
  let u = net.literal(), v = net.literal();
  const demand = [1+Number(right),1,1,1,Number(reverse)];
  const count = a => {
    if(Array.isArray(a)){count(a[2]);count(a[3]);}
    else if(a!==null && a<5)demand[a]++;
  };
  count(tree);
  for(const k of range(n)){
    const i = reverse ? n-1-k : k;
    const wires = [...tape[i],u].map((p,j)=>net.fan(p,demand[j]));
    result[i] = wires.slice(0,4).map(group=>group.shift());
    const next = net.tree(tree,p=>p<5?wires[p].shift():net.literal(p-5));
    let feed;
    [u,feed] = reverse ? [next,wires[4].shift()] : net.fan(next,2);
    if(right)feed=net.choose(wires[0].shift(),feed,net.literal(0));
    v=net.xor(v,feed);
    ok(wires.every(group=>!group.length));
  }
  [...result.flat(),u,v].forEach((p,i)=>net.export(p,i,false));
  return net.check();
}

function runGates(p,n,right){
  const u = 4+p.scratch, v = u+1;
  const ops = p.gates.map(g=>g.slice(1)).concat([right?[0,u,v]:[u,v]]);
  const net = device(v+1,ops);
  return (row,lifo) => {
    const data = row.slice(), pos = net.start(false);
    const work = [0,0];
    let done;
    for(const back of [false,true]){
      for(const t of range(n)){
        const i=4*(back?n-1-t:t);
        const rolls = data.slice(i,i+4).concat(Array(p.scratch).fill(0),data.slice(-2));
        if(back)for(let j=0;j<net.width;j++)eq(--pos[j],net.ends[j]);
        work[+back]+=net.run(rolls,pos,back,back?!lifo:lifo)+net.width;
        ok(rolls.slice(4,u).every(bit=>!bit));
        data.splice(i,4,...rolls.slice(0,4));
        data.splice(-2,2,...rolls.slice(-2));
        if(!back)for(let j=0;j<net.width;j++)pos[j]++;
        if(t<n-1){
          // Cross to the next row in each lane only at a complete boundary.
          for(let j=0;j<net.width;j++){
            eq(pos[j],back?0:net.ends[j]+1);
            pos[j]=back?net.ends[j]+1:0;
          }
        }
      }
      if(!back)done=val(data);
    }
    ok(pos.every(x=>x===0));
    return [done,val(data),...work];
  };
}

function exercise(engine,program,truth,kind,batch,reduce) {
  const gates = engine==="reversible", n = kind==="chain"?3:1, right = kind==="right";
  let fw, rev, gateRun, bad=0, peak=0, undo=0;
  if(gates)gateRun=runGates(program,n,right);
  else {
    [fw,rev]=[false,true].map(back=>ic(engine.at(-1),program,n,right,back));
    eq(batch.space.initial,[fw,rev].map(o=>o.kind.length-4*n-2));
  }
  for(const k of range(32)){
    let work=0;
    for(const j of range(4)){
      const addr = k>>1, lifo = !!(j&1), xs = n===1?[addr]:[0,addr,addr];
      const row = xs.flatMap(x=>digits(x,4)).concat(k&1,j>>1);
      let y=k&1,z=j>>1;
      for(const x of xs){
        y^=(truth>>x)&1;
        z^=(right?x>>3:1)&y;
      }
      let outcome;
      if(gates)outcome=gateRun(row,lifo);
      else {
        const a=reduce(fw,row,lifo);
        const b=Array.isArray(a.out)?reduce(rev,a.out,!lifo):null;
        peak=Math.max(peak,a.peak);
        if(b)undo=Math.max(undo,b.peak);
        outcome=[number(a.out),b?number(b.out):null,a.work,b?b.work:0];
      }
      eq(outcome,batch.trials[k][j]);
      if(outcome[0]!==val(row.slice(0,-2).concat(y,z))||outcome[1]!==val(row))
        bad=(bad|(1<<k))>>>0;
      work+=outcome[2]+outcome[3];
    }
    eq(work,batch.cost[k]);
  }
  if(!gates)eq([peak,undo],batch.space.peak);
  eq(bad,batch.bad);
  return 128;
}

const report=read("results/M70.json");
const cores=read("experiments/m70_solo.json.gz",report.result.independent);
const f="M70-signs.json.gz", services=read("results/"+f,report.raw_sha256[f]).service;
const reduce=makeReducer({steps:20000,live:20000});
for(const [engine,rows] of Object.entries(cores.engines)){
  const symbols=engine==="reversible"?[]:absolute(engine.at(-1),reduce);
  let calls=0;
  for(const [i,{program,solo}] of rows.entries()){
    const [m,slot]=cores.order[i];
    const truth=range(16).reduce((a,x)=>a+(digits(x&m,4).reduce((p,q)=>p^q,0)<<x),0);
    checkProbe(engine,program,solo,{truth,slot},reduce,symbols);
    for(const name of ["tap","right","chain"])
      calls+=exercise(engine,program,truth,name,services[engine][i][name],reduce);
  }
  eq(calls,report.result.physical[engine].forward_calls);
  console.log("M70 independent graph replay",engine,calls);
}
