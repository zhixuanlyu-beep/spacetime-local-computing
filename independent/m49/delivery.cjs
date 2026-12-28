"use strict";
const gate=require("./gates.cjs");
const {domain,freeze}=require("./capture.cjs");
const {archive}=require("./run.cjs");
const {assemble,makeReducer,insist,same}=require("./frames.cjs");
const {expected,seeds,execution}=require("./validation.cjs");
const plan=require("./delivery.json");
const cfg=require("./protocol.json");
const one=seeds(Array.from({length:16},(_,i)=>[i])), tapes=seeds(cfg.addresses);

function negativeIC(rep,direct,tree,rows,reduce) {
  const net=assemble(rep,direct,tree,(rows[0].length-3)/4,false);
  let count=0;
  for (const x of rows) {
    const a=reduce(net,x,false).out;
    if (!Array.isArray(a) || !same(reduce(net,a,true).out,x)) ++count;
  }
  return count;
}

function checkIC(rep,direct,t,f,rows,reduce) {
  const r=execution(rep,direct,t,f,rows,reduce);
  return [r.checks,r.forward,r.reverse,r.peak,negativeIC(rep,direct,t,rows,reduce),r.first];
}

function checkGate(program,f,rows) {
  const net=gate.extend(program), scratch=program.y-4;
  const n=(rows[0].length-3)/4, end=4*n;
  let forward=0, reverse=0, badControl=0, first=null;
  for (const input of rows) {
    const wanted=expected(input,f);
    for(const high of [false,true]) {
      // Keep the separate physical lane cursors until inverse traversal.
      const frames=Array.from({length:n},()=>net.start(false));
      const bits=input.slice(), aux=Array(scratch).fill(0);
      function visit(i,back,order,cursors,ports,work) {
        const data=[...ports.slice(4*i,4*i+4),...work,...ports.slice(end)];
        const cost=net.run(data,cursors,back,order);
        for(let j=0;j<4;++j) ports[4*i+j]=data[j];
        for(let j=0;j<scratch;++j) work[j]=data[4+j];
        for(let j=0;j<3;++j) ports[end+j]=data[program.y+j];
        insist(work.every(v=>v===0),"persistent garbage after step");
        return cost;
      }
      for (let i=0;i<n;++i) forward+=visit(i,false,high,frames[i],bits,aux);
      const actual=bits.slice();
      if (!high) {
        const clone=actual.slice(), extra=aux.slice();
        for(let i=0;i<n;++i) visit(i,false,true,net.start(false),clone,extra);
        if (!same(clone,input)) ++badControl;
      }
      for (let i=n-1;i>=0;--i) reverse+=visit(i,true,!high,frames[i],bits,aux);
      insist(frames.every(p=>p.every(v=>v===0)),"unreturned cursor");
      if (!first && (!same(actual,wanted) || !same(bits,input)))
        first={input,high,wanted,actual,returned:bits};
    }
  }
  return [2*rows.length,forward,reverse,net.width,badControl,first];
}

function examine(key,first,only) {
  const {rep,direct,realize}=domain(key), reduce=makeReducer(cfg.limits);
  const table=new Map();
  for (const records of Object.values(first)) for(const [,id,f] of records) {
    if (table.has(id)) insist(table.get(id)===f,"conflicting truth");
    if (!only || id===only) table.set(id,f);
  }
  const rows=[];
  for(const [id,f] of Array.from(table).sort((a,b)=>a[0]-b[0])) {
    const target=realize(id);
    const check=inputs=>rep ? checkIC(rep,direct,target,f,inputs,reduce) :
      checkGate(target,f,inputs);
    rows.push([id,f,check(one),check(tapes)]);
  }
  insist(rows.length>0,"not a first solution at either cutoff");
  return rows;
}

function sensitive(f) {
  for (const bit of [1,2,4,8]) {
    let depends=false;
    for (let a=0;a<16;++a) if (((f>>a)^(f>>(a^bit)))&1) depends=true;
    if (!depends) return false;
  }
  return true;
}

function curve(ids,checks,deliveries) {
  const probe=new Map(checks.map(row=>[row[0],row]));
  const service=new Map(deliveries.map(row=>[row[0],row]));
  const seen=new Set(), tables=[], out=[];
  let total=0, material=0, verify=0, undo=0, flow=0, ret=0, full=0;
  function record() {
    return {n:out.length,found:seen.size,delivered:tables.length,full,material,
      probe:total,forward:verify,inverse:undo,delivery:total+verify+undo,
      stream:flow,back:ret,all:total+verify+undo+flow+ret,tables:tables.slice()};
  }
  out.push(record());
  for (const id of ids) {
    const [,f,work,size]=probe.get(id);
    total+=work;
    material+=size;
    if (f!==null && !seen.has(f)) {
      seen.add(f);
      const [,v,a,b]=service.get(id);
      insist(f===v,"first-hit truth changed");
      verify+=a[1]; undo+=a[2]; flow+=b[1]; ret+=b[2];
      if (!a[5] && !b[5]) { tables.push(f); full+=Number(sensitive(f)); }
    }
    out.push(record());
  }
  return out;
}

function comparePanel(prefix,deliveries) {
  const {checks,orders}=prefix;
  const orig=curve(orders.original,checks,deliveries), ahead=curve(orders.ports,checks,deliveries);
  const strip=({tables,...r})=>r;
  const result={};
  for(const n of plan.stops) {
    const old=orig[n], target=ahead[n];
    const point=result[n]={original:strip(old),ports:strip(target)};
    for (const fee of ["probe","delivery","all"]) {
      const best=ahead.slice(0,n+1).filter(r=>r[fee]<=old[fee]).at(-1);
      const gained=best.tables.filter(t=>!old.tables.includes(t)).length;
      const lost=old.tables.filter(t=>!best.tables.includes(t)).length;
      point[fee]={prefix:best.n,served:best.delivered,full:best.full,
        spent:best[fee],limit:old[fee],gained,lost};
    }
  }
  return result;
}

function analyze(prefixes,evidence) {
  const panels={};
  const total={candidateIDs:0,firstIDs:0,failed:0,single:0,stream:0,
    wrongControlSingle:0,wrongControlStream:0};
  for (const k of plan.panels) {
    const p=prefixes[k], d=evidence[k];
    total.candidateIDs+=p.checks.length;
    total.firstIDs+=d.length;
    for(const [,f,a,b] of d) {
      total.failed+=Number(!!(a[5]||b[5]));
      total.single+=a[0]; total.stream+=b[0];
      total.wrongControlSingle+=a[4]; total.wrongControlStream+=b[4];
    }
    panels[k]=comparePanel(p,d);
  }
  return {total,panels};
}

function main(args) {
  const {deepStrictEqual}=require("node:assert/strict");
  const {performance}=require("node:perf_hooks");
  const timing=args[0]==="--time";
  if (timing) args=args.slice(1);
  const [k,id]=args;
  insist(!args.length || args.length===2 && plan.panels.includes(k) && /^[1-9][0-9]*$/.test(id),
    "usage: node independent/m49/delivery.cjs [--time] [PANEL ID]");
  const data=archive(cfg);
  const t0=performance.now();
  const {panels,first}=freeze(data);
  deepStrictEqual(panels,require("./prefixes.json"));
  deepStrictEqual(first,require("./first.json"));
  const timingMs={capture:Math.round(performance.now()-t0)};
  const measured={}, reference=require("./service.json");
  for(const key of plan.panels) {
    if(k && k!==key) continue;
    const start=performance.now();
    measured[key]=examine(key,first[key],id ? +id : null);
    timingMs[key]=Math.round(performance.now()-start);
    deepStrictEqual(measured[key],id ? reference[key].filter(r=>r[0]===+id) : reference[key],key);
  }
  if (timing) console.error(JSON.stringify({node:process.version,platform:process.platform,timingMs}));
  if (k) {
    const set=domain(k);
    return {key:k,id:+id,syntax:set.source[id-1],program:set.realize(+id),result:measured[k][0]};
  }
  const report=analyze(panels,measured);
  deepStrictEqual(report,require("./delivery-results.json"));
  return report;
}
if (require.main===module) console.log(JSON.stringify(main(process.argv.slice(2)),null,2));
module.exports={analyze,examine,curve,sensitive};
