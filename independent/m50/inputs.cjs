"use strict";
const {device}=require("../m49/gates.cjs");
const cfg=require("./protocol.json");

function check(x,msg) { if (!x) throw Error(msg); }
function equal(x,y,msg) { check(JSON.stringify(x)===JSON.stringify(y),msg); }
function files() {
  const {readFileSync}=require("node:fs"), {join}=require("node:path");
  const load=file=>readFileSync(join(__dirname,"../..",file));
  const read=(bytes,hash)=>{
    check(require("node:crypto").createHash("sha256").update(bytes).digest("hex")===hash,"input hash");
    return JSON.parse(bytes.toString("utf8"));
  };
  return {
    archive:read(require("node:zlib").gunzipSync(load(cfg.input)),cfg.uncompressed_sha256),
    prefix:read(load(cfg.prefix),cfg.prefix_sha256)
  };
}

// Integer seeding of MT19937 as used by Python Random, then getrandbits(7).
function words(seed,total) {
  const mt=new Uint32Array(624);
  mt[0]=19650218;
  const mix=(i,c)=>Math.imul(mt[i]^(mt[i]>>>30),c);
  for(let i=1;i<624;++i) mt[i]=mix(i-1,1812433253)+i;
  let i=1;
  for(let j=0;j<1247;++j) {
    mt[i]=(mt[i]^mix(i-1,j<624?1664525:1566083941))+(j<624?seed:-i);
    if (++i>=624) { mt[0]=mt[623]; i=1; }
  }
  mt[0]=0x80000000;
  check(total<=624,"only first block requested");
  return Array.from({length:total},(_,j)=>{
    const x=(mt[j]&0x80000000)|(mt[(j+1)%624]&0x7fffffff);
    let y=mt[j]=mt[(j+397)%624]^(x>>>1)^((x&1)?0x9908b0df:0);
    y^=y>>>11;
    y^=(y<<7)&0x9d2c5680;
    y^=(y<<15)&0xefc60000;
    return (y^(y>>>18))>>>25;
  });
}
const inputs=words(36004,64).concat(words(36005,256));

function factory() {
  const programs=new Map();
  return function intern(p) {
    const {inputs:a,outputs:b,private:s,word,witnesses}=p;
    const tag=JSON.stringify([a,b,s,word,witnesses]);
    if (programs.has(tag)) return programs.get(tag);
    const ports=word.map(([op,...line])=>{
      check(({X:1,CX:2,CCX:3})[op]===line.length,"unknown operation");
      return line;
    });
    const width=a+s+b, gates=word.length;
    check(gates>0 && gates<=cfg.temporary && a>=0 && b>0 && s>=0,"gate bounds");
    const io=a+b, links=ports.reduce((v,g)=>v+g.length,width);
    const net=device(width,ports);
    // Link counts include the input edge of each lane.
    check(links===net.ends.reduce((v,k)=>v+k+1,0),"wiring");
    const item={a,b,s,width,io,word,witnesses,ports,gates,links,net,
      cycle:1+3*gates+2*links+width, run:1+2*io+width+gates};
    programs.set(tag,item);
    return item;
  };
}

function block(p,x,y,role,macro) {
  check(p.a===x.length && p.b===y.length && new Set([...x,...y]).size===x.length+y.length,"aliased pins");
  return {p,x,y,role,macro};
}

// Tasks hold a read-only M36 tape. The service policy receives only one
// task at a time. The test controller, not the policy, drives the schedule.
function source(data,cohort,name) {
  const intern=factory(), base=data.archive[cohort], prior=data.prefix.prefix[cohort];
  const isGroup=name.startsWith("groups/") || name.startsWith("arrival/");
  const method=isGroup?name.replace(/^.+\//,"parts/"):name;
  function half(which) {
    const group=base.sets[which][method], first=which==="repeat";
    const r=group.runs[group.policies["31"].cold.run];
    const catalog=base.prefix[method].programs.concat(r.programs).map(intern);
    const notes=first ? prior.rows:base.unseen;
    return r.tape.map((line,j)=>{
      check(line.truth===notes[j].table && line.checked===128,"table manifest");
      const table=BigInt("0x"+line.truth);
      const f=Array.from({length:64},(_,v)=>Number((table>>BigInt(v))&1n));
      const steps=line.forward.map(([id,x,y,t,m])=>
        block(catalog[id],x,y,isGroup||name.startsWith("parts/")?t:"whole",m));
      check(steps.length===line.parent+1,"primitive task");
      return {f,truth:line.truth,parent:line.parent,scan:notes[j].scan,steps};
    });
  }
  const tasks=half("repeat").concat(half("unseen"));
  check(tasks.length===16 && new Set(tasks.map(x=>x.truth)).size===16,"task uniqueness");
  const ref=name.replace("arrival/","groups/");
  const reference={prefix:base.prefix[ref],suffix:{}};
  for(const w of ["repeat","unseen"]) {
    const g=base.sets[w][ref], cold=g.policies["31"].cold;
    reference.suffix[w]={planner:cold.planner,service:g.runs[cold.run].service};
  }
  return {name,intern,tasks,reference,training:name.endsWith("/learned")||name==="shortest_plus"};
}

function schedule(kind) {
  check(cfg.workloads.includes(kind),"workload");
  return inputs.map((bits,i)=>[i<64 || kind==="repeat" ? i%8 :
    8+(kind==="blocks"?Math.floor((i-64)/8)%8:i%8),bits]);
}

function pack(base,i,len,intern) {
  if(len===1) return base[i];
  const items=base.slice(i,i+len), targets=items.flatMap(b=>b.y);
  check(targets.every((t,j)=>t===6+i+j),"noncontiguous parent");
  const sources=[...new Set(items.flatMap(b=>b.x).filter(w=>w<targets[0]))];
  const wires=[...sources,...targets], word=[], witnesses=[];
  for(const b of items) {
    const map=[...b.x,...b.y].map(w=>wires.indexOf(w));
    check(!map.includes(-1) && !b.p.s && b.macro===null,"invalid bundle");
    for(const [op,...args] of b.p.word) word.push([op,...args.map(q=>map[q])]);
    witnesses.push(...b.p.witnesses);
  }
  return block(intern({inputs:sources.length,outputs:len,private:0,word,witnesses}),
    sources,targets,"bundle",null);
}

function maximum(base,i) {
  let n=0,total=0;
  while (i+n<base.length-1 && n<4) {
    const b=base[i+n];
    if (b.macro!==null || b.p.s || total+b.p.gates>12) break;
    total+=b.p.gates;
    ++n;
  }
  return Math.max(n,1);
}

function layout(name,task,intern,resident) {
  const base=task.steps, end=base.length;
  let fee=0;
  function offer(i,n) {
    const b=pack(base,i,n,intern);
    fee+=1+b.p.gates;
    for(let j=i;j<i+n;++j) fee+=base[j].x.length;
    return b;
  }
  let chosen=base;
  if (name.startsWith("groups/")) {
    chosen=[];
    for(let i=0;i<end;) {
      const n=maximum(base,i);
      chosen.push(offer(i,n));
      i+=n;
    }
  }
  if (name.startsWith("arrival/")) {
    const best=[];
    best[end]={price:0,calls:0,pieces:[]};
    for(let i=end-1;i>=0;--i) {
      const limit=maximum(base,i);
      // Descending n implements the final preference for a longer first part.
      for(let n=limit;n>0;--n) {
        const b=offer(i,n), p=b.p, count=i+n===end?1:2;
        fee+=2;
        const access=resident.size?resident.size+1:0;
        const price=best[i+n].price+count*(p.run+access+(resident.has(p)?0:p.cycle));
        const calls=best[i+n].calls+count;
        const old=best[i];
        if (!old || price<old.price || (price===old.price && calls<old.calls))
          best[i]={price,calls,pieces:[b,...best[i+n].pieces]};
      }
    }
    chosen=best[0].pieces;
  }
  const commands=chosen.map(b=>[b,false]).concat(chosen.slice(0,-1).reverse().map(b=>[b,true]));
  check(chosen.at(-1).y[0]===6+task.parent && chosen.at(-1).y.length===1,"root");
  return {fee,commands,lengths:chosen.map(b=>b.y.length)};
}
module.exports={files,words,inputs,source,schedule,layout,check,equal};
