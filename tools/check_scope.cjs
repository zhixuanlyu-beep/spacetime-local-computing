"use strict";

// Independently rewire the M56 services using the M49 JS port reducer.
// No call to the selection loop or the primary Python graph interpreter.
const fs = require("node:fs"), path = require("node:path"), zlib = require("node:zlib");
const {deepStrictEqual: same, ok} = require("node:assert/strict");
const {createHash} = require("node:crypto");
const {digits, Wiring, assemble, makeReducer} = require("../independent/m49/frames.cjs");
const {device} = require("../independent/m49/gates.cjs");
const root = path.resolve(__dirname, "..");
const raw = file => {
  const data = fs.readFileSync(path.join(root,file));
  return file.endsWith(".gz") ? zlib.gunzipSync(data) : data;
};
const read = file => JSON.parse(raw(file));
const digest = bytes => createHash("sha256").update(bytes).digest("hex");
const encode = bits => bits.reduce((p,x) => 2*p+x,0);
const range = n => Array.from({length:n},(_,i)=>i);
const errors = {cycle:"residual bare cycle",garbage:"garbage or wrong cell accounting",
  "not an output":"missing or aliased output",decode:"undecodable IC output"};

function order() {
  const tasks=[];
  for (let k=2;k<=4;k++) for (const s of range(k===4?1:4))
    for (const value of range(1<<k)) for (const slot of ["front","back","typed","negative"]) {
      const id=["M56",1,s,k,value,slot].join("/");
      const slots=range(k).map(t=>(s+t)%4);
      const truth=range(16).reduce((mask,x)=>mask+
        Number(encode(slots.map(i=>digits(x,4)[i]))===value)*(1<<x),0);
      tasks.push({id,slot,truth,rank:digest(id)});
    }
  return tasks.sort((a,b)=>a.rank<b.rank?-1:1);
}

function consumer(rep,tree,task,reverse,dual=false) {
  const w=new Wiring(rep,6), sources=range(6).map(()=>w.literal());
  const counts=[1,1,1,1,Number(reverse)];
  function count(t) {
    if(t===null)return;
    if(Array.isArray(t)){count(t[2]);count(t[3]);}
    else if(t<5)counts[t]++;
  }
  count(tree);
  if(task==="left"||task==="right")counts[0]++;
  if(task==="choose"){counts[1]++;counts[3]++;}
  const inputs=counts.map((n,k)=>w.fan(sources[k],n)), out=inputs.slice(0,4).map(a=>a.shift());
  let y=w.tree(tree,k=>k<5?inputs[k].shift():w.literal(k-5)), readY;
  if(reverse)readY=inputs[4].shift();
  else [y,readY]=w.fan(y,2);
  let term;
  if(dual){
    const addr=inputs[0].shift();
    const yes=task==="left"?w.choose(addr,w.literal(0),w.literal(1)):addr;
    term=w.choose(readY,yes,w.literal(0));
  } else switch(task){
    case "tap": term=readY;break;
    case "left": term=w.choose(inputs[0].shift(),w.literal(0),readY);break;
    case "right": term=w.choose(inputs[0].shift(),readY,w.literal(0));break;
    case "choose": term=w.choose(readY,inputs[1].shift(),inputs[3].shift());break;
    default: throw Error("bad consumer");
  }
  ok(inputs.every(v=>!v.length));
  out.push(y,w.xor(sources[5],term));
  out.forEach((x,i)=>w.export(x,i,false));
  return w.check();
}

function gates(p,task,dual=false) {
  const y=4+p.scratch,z=y+1;
  const suffix={tap:[[y,z]],left:[[y,z],[0,y,z]],right:[[0,y,z]],
    choose:[[3,z],[y,1,z],[3,y,z]]};
  const word=p.gates.map(g=>g.slice(1));
  if(!task)return device(y+1,word);
  if(dual){suffix.left=[[y,0,z],[y,z]];suffix.right=[[y,0,z]];}
  return device(z+1,word.concat(suffix[task]));
}

function frame(bits,blank){return [...bits.slice(0,4),...range(blank).map(()=>0),...bits.slice(4)];}

function addresses(state,blank){
  ok(state.slice(4,4+blank).every(x=>x===0));
  return state.slice(0,4).concat(state.slice(4+blank));
}

function runGate(net,p,bits,lifo) {
  const v=frame(bits,p.scratch), pos=net.start(false);
  const steps=net.run(v,pos,false,lifo);
  // Check a legal schedule that postpones each single-lane terminal
  // crossing until all gates complete, then undo those crossings first.
  for(let j=0;j<pos.length;j++){
    if(pos[j]!==net.ends[j])throw Error("incomplete gate lane");
    pos[j]++;
  }
  const answer=encode(addresses(v,p.scratch));
  for(let i=pos.length-1;i>=0;--i){
    if(pos[i]!==net.ends[i]+1)throw Error("bad inverse lane");
    pos[i]--;
  }
  const count=net.run(v,pos,true,!lifo);
  ok(pos.every(x=>!x));
  return [answer,encode(addresses(v,p.scratch)),steps+net.width,count+net.width];
}

function absolute(rep,reduce){
  return [0,1].map(value=>{
    const w=new Wiring(rep,1);
    w.export(w.literal(value),0,true);
    return reduce(w.check(),[],false,true).out.frames[0];
  });
}

function checkProbe(engine,t,record,task,reduce,symbols) {
  const ic=engine!=="reversible", rep=engine.at(-1);
  const circuit=ic?assemble(rep,true,t,0,false):gates(t);
  const open=ic&&record.open?assemble(rep,true,t,0,false,true):null;
  const costs=range(32).map(()=>0);
  let bad=0,maxPeak=0;
  for(const lifo of [false,true]){
    let work=0,peak=0,bits="";
    for(const r of range(32)){
      const input=digits(r,5);
      let data;
      if(ic){
        const hit=reduce(circuit,input,lifo);
        work+=hit.work;peak=Math.max(peak,hit.peak);
        ok(Array.isArray(hit.out));
        data=hit.out;
        if(open){
          const state=reduce(open,input,lifo,true);
          costs[r]+=state.work;maxPeak=Math.max(maxPeak,state.peak);
          if(state.out.garbage||state.out.frames.some((part,i)=>part!==symbols[data[i]]))
            bad=(bad|(1<<r))>>>0;
        }
      }else{
        const v=frame(input,t.scratch);
        work+=circuit.run(v,circuit.start(false),false,lifo);
        peak=circuit.width;
        if(v.slice(4,4+t.scratch).some(x=>x!==0)){bits+="W";continue;}
        data=addresses(v,t.scratch);
      }
      ok(encode(data.slice(0,4))===(r>>1));
      bits+=String(data[4]);
    }
    same([work,peak],record.rates[Number(lifo)]);
    same(bits,record.symbols[Number(lifo)]);
  }
  same(record.initial,ic?circuit.kind.length-5:t.gates.length);
  same(record.truth,task.slot==="negative"?null:task.truth);
  if(record.open)same(record.open,{bad,cost:costs,peak:ic?maxPeak:circuit.width});
}

function target(truth,task,bits){
  const [a,b,c,d,y,z]=bits, n=encode([a,b,c,d]);
  const Y=y^(truth>>n&1);
  const g={tap:Y,left:Y&(1^a),right:Y&a,choose:Y?b:d};
  return encode([a,b,c,d,Y,z^g[task]]);
}

function checkConnected(engine,t,truth,task,record,reduce,dual=false){
  const ic=engine!=="reversible", rep=engine.at(-1);
  const fw=ic?consumer(rep,t,task,false,dual):gates(t,task,dual);
  const rev=ic?consumer(rep,t,task,true,dual):null;
  checkPhysical(engine,t,truth,task,record,reduce,fw,rev,target);
}

function checkPhysical(engine,t,truth,task,record,reduce,fw,rev,expected) {
  const ic=engine!=="reversible";
  let bad=0,maxF=0,maxB=0,first=null;
  for(const r of range(32)){
    let work=0;
    for(const j of range(4)){
      const slot=2*r+(j>>1), lifo=!!(j&1), bits=digits(slot,6), expect=expected(truth,task,bits);
      let result;
      if(!ic)result=runGate(fw,t,bits,lifo);
      else {
        const a=reduce(fw,bits,lifo);
        const b=Array.isArray(a.out)?reduce(rev,a.out,!lifo):null;
        maxF=Math.max(maxF,a.peak);if(b)maxB=Math.max(maxB,b.peak);
        const number=v=>Array.isArray(v)?encode(v):errors[v];
        result=[number(a.out),b?number(b.out):null,a.work,b?b.work:0];
      }
      const actual=record.trials[r][j];
      if(!result.every((v,i)=>v===actual[i]))
        same(result,actual,engine+" "+truth+" "+task+" row "+slot+" lifo "+lifo);
      if(result[0]!==expect||result[1]!==slot){
        bad=(bad|(1<<r))>>>0;
        if(!first)first={input:slot,policy:lifo?"lifo":"fifo",expected:expect,
                         actual:result[0],recovered:result[1]};
      }
      work+=result[2]+result[3];
    }
    same(work,record.cost[r]);
  }
  if(ic){
    same(record.space.peak,[maxF,maxB]);
    same(record.space.initial,[fw.kind.length-6,rev.kind.length-6]);
  }else {
    same(record.space.gate_events,fw.word.length);
    same(record.space.boundary_moves,fw.width);
  }
  same(bad,record.bad);
  same(first,record.first);
}

function main(){
  const fixture=read("experiments/m56_programs.json.gz"), predicted=read("experiments/m56_standalone.json.gz");
  const source=read("results/M56.json").result, rawName="M56-contracts.json.gz";
  const log=raw("results/"+rawName), archive=JSON.parse(log);
  same(digest(log),read("results/M56.json").raw_sha256[rawName]);
  same(digest(raw("experiments/m56_programs.json.gz")),source.grammar);
  same(digest(raw("experiments/m56_standalone.json.gz")),source.standalone);
  const alternate=read("benchmarks/M56-wiring.json.gz");
  const entries=order();
  same(entries.map(x=>x.id),fixture.order);
  same([...new Set(entries.map(x=>x.truth))].sort((a,b)=>a-b),fixture.goals);
  const reduce=makeReducer({steps:20000,live:20000});
  for(const engine of ["IC-S","IC-P","reversible"]){
    const symbols=engine==="reversible"?[]:absolute(engine.at(-1),reduce);
    let calls=0;
    for(const [j,task] of entries.entries()){
      const t=fixture.programs[engine][j], record=predicted[engine][j];
      checkProbe(engine,t,record,task,reduce,symbols);
      const service=archive[engine].services[String(j+1)];
      if(record.truth===null){ok(!service);continue;}
      for(const name of ["tap","left","right","choose"]){
        checkConnected(engine,t,task.truth,name,service[name],reduce);
        calls+=128;
      }
      for(const name of ["left","right"])
        checkConnected(engine,t,task.truth,name,alternate[engine].cases[String(j+1)][name],reduce,true);
    }
    if(engine!=="reversible"){
      let count=0;
      for(const slot of ["front","back","typed"]){
        const tree=fixture.programs[engine][entries.findIndex(t=>t.slot===slot)];
        for(const bit of [0,1])for(const side of ["left","right"])for(const mode of [0,1]){
          const key=[slot,bit,side,mode].join("/");
          const kernel=[tree[0],tree[1],5+bit,tree[3]];
          checkConnected(engine,kernel,65535*bit,side,alternate[engine].small[key],reduce,!!mode);
          count++;
        }
      }
      same(count,Object.keys(alternate[engine].small).length);
    }
    same(calls,source.engines[engine].audit.performance.calls);
    console.log("M56 independent wiring OK",engine,entries.length,calls,"dual",calls/2);
  }
}
module.exports={absolute, checkProbe, checkPhysical};
if(require.main===module)main();
