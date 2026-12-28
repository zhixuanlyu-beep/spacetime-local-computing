"use strict";
const {source,layout,schedule,check,equal}=require("./inputs.cjs");
const {Shelf,sum,roles}=require("./shelf.cjs");
const {lower,optimum}=require("./bound.cjs");
const cfg=require("./protocol.json");

function* controls(name) {
  for(const rule of cfg.rules) {
    yield [rule,""];
    if(rule!=="cold" && /^(groups|arrival)\//.test(name)) {
      yield [rule,"bundle"];
      if(name.endsWith("/learned")) yield [rule,"macro"];
    }
  }
}
function total(r,price=1,paid=false) {
  return r.base+price*(r.layout+r.policy)+(paid?r.learning:0);
}

function compareCold(sample,half,service) {
  const saved=sample.bill;
  check(sample.calls===service.calls && !sample.hits && !sample.resident.length,"cold hits");
  for(const [k,v] of Object.entries(saved)) check((service.events[k]??0)===v,half+" cold "+k);
  check(sum(saved)+sample.parent===service.base,"cold parent cost");
  equal(sample.outputs,service.outputs,half+" cold outputs");
}

function snapshot(s,layoutFee,parent,outputs) {
  return {...s.snapshot(),layout:layoutFee,parent,outputs:outputs.slice()};
}

function baseline(s,before,g,kind,layoutFee,parent,outputs) {
  const half=kind==="repeat"?"repeat":"unseen";
  compareCold(before,"prefix",g.reference.prefix.service);
  const now=s.snapshot();
  for(const k in now.bill) now.bill[k]-=before.bill[k];
  now.calls-=before.calls;
  now.parent=parent-before.parent;
  now.outputs=outputs.slice(64);
  const ref=g.reference.suffix[half];
  compareCold(now,"suffix",ref.service);
  check(before.layout===g.reference.prefix.planner && layoutFee-before.layout===ref.planner,"M36 layout fee");
}

function run(g,kind,cap,rule,ban="",memo=new Map(),trace=false,Engine=Shelf,tape=schedule(kind)) {
  const s=new Engine(rule,cap,ban,trace);
  const plans=new Map(), outputs=[], sizes=[];
  let layoutFee=0,parent=0,scan=0,prefix,front;
  for(let job=0;job<tape.length;++job) {
    const [index,bits]=tape[job], task=g.tasks[index];
    if(!plans.has(task)) {
      const result=layout(g.name,task,g.intern,s.live);
      plans.set(task,result);
      sizes.push(result.lengths);
      layoutFee+=result.fee;
      scan+=task.scan;
    }
    const start=Array.from({length:6},(_,i)=>bits>>(6-i)&1);
    const frame=start.concat(Array(task.parent).fill(0),bits&1);
    parent+=2*task.parent;
    for(const [block,back] of plans.get(task).commands) s.call(block,back,job,task.truth,frame);
    const y=frame.at(-1);
    check(y===((bits&1)^task.f[bits>>1]),"incorrect target");
    check(start.every((b,i)=>frame[i]===b) && !frame.slice(6,-1).some(Boolean),"unclean parent");
    outputs.push(y);
    if(job===63) {
      front=snapshot(s,layoutFee,parent,outputs);
      prefix=JSON.stringify([front,sizes,s.calls.map(p=>s.id(p)),s.origin,
        s.intervals.map(([a,b,p])=>[a,b,s.id(p)]),
        Array.from(s.history,([p,h])=>[s.id(p),h.at,h.job])]);
    }
  }
  if(rule==="cold" && (kind==="repeat" || kind==="change") && !g.name.startsWith("arrival/"))
    baseline(s,front,g,kind,layoutFee,parent,outputs);
  const close=s.finish();
  const signature=JSON.stringify([g.name,kind,cap,sizes]);
  if(!memo.has(signature)) {
    const b=lower(s.calls,cap);
    if(g.name.startsWith("whole/") || g.name.startsWith("shortest"))
      b.exact=optimum(s.calls,cap);
    memo.set(signature,b);
  }
  const bound=Object.fromEntries(Object.entries(memo.get(signature)).map(([k,v])=>[k,v+parent]));
  const base=sum(s.bill)+parent;
  check(bound.lower<=(bound.exact??base) && (bound.exact??bound.lower)<=base,"bound violation");
  check(s.peak<=cap+cfg.temporary && s.high<=cap,"capacity violation");
  if(rule==="cold") check(bound.cold===base,"cold baseline");
  const suffix=Object.fromEntries(roles.map(k=>[k,close.roles[k].map((x,i)=>x-front.roles[k][i])]));
  const row={name:g.name,cap,rule,ban,base,layout:layoutFee,policy:sum(s.fees),
    learning:g.training?359978+scan:0,front:sum(front.bill)+front.parent+front.layout+sum(front.selection),
    loads:s.bill.description,hits:close.hits,calls:close.calls,
    high:close.high,peak:close.peak,admissions:s.intervals.length,rent:s.bill.retain,
    probes:s.bill.probe,parent,execution:s.bill.gates,returns:s.bill.lane_return,
    fees:close.selection,bound,suffix};
  if (!trace) return {row,prefix};
  const catalog=Array.from(s.ids.keys(),p=>({inputs:p.a,outputs:p.b,private:p.s,
    word:p.word,witnesses:p.witnesses}));
  return {row,prefix,detail:{front,close,catalog,trace:s.trace,outputs,tape,sizes,
    intervals:s.intervals.map(([a,b,p])=>[a,b,s.id(p)])}};
}
module.exports={run,controls,total};
