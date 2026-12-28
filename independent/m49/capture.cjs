"use strict";

const gate=require("./gates.cjs");
const {catalog,menu,assemble,digits,makeReducer,insist,same}=require("./frames.cjs");
const {archive}=require("./run.cjs");
const plan=require("./delivery.json");
const cfg=require("./protocol.json");

function* selectors() {
  const labels=n=>Array.from({length:n},(_,j)=>Math.floor(i/6**(n-1-j))%6);
  let i;
  for(i=0;i<6;++i) yield i;
  for(i=0;i<216;++i) yield labels(3);
  for (let middle=0;middle<3;++middle) {
    for (i=0;i<6**5;++i) {
      const xs=labels(5);
      xs.splice(middle,3,xs.slice(middle,middle+3));
      yield xs;
    }
  }
}

function translate(t,rep) {
  if (!Array.isArray(t)) return t;
  return menu(...t.map(x=>translate(x,rep)),rep);
}

function profile(tree,expanded,classic,direct) {
  if (expanded) {
    const leaves=Array.isArray(tree)?tree.flat():[tree];
    const set=new Set(leaves);
    return [leaves.length,-set.size,-Array.from(set).filter(i=>i<4).length];
  }
  if (!classic) {
    const other=tree.filter(g=>g.at(-1)!==4);
    const visible=new Set(tree.flat().filter(i=>i<4));
    return [other.length,tree.length,-visible.size];
  }
  if (Number.isInteger(tree)) return [0];
  const [g,port,c,t]=tree;
  if (g===1 && port===1 && Number.isInteger(c) && Array.isArray(t) &&
      t[0]===1 && t[1]===0 && t.slice(2).every(Number.isInteger)) {
    const set=new Set([c,...t.slice(2)]);
    return [1,Number(direct && c!==4),-set.size,-Array.from(set).filter(i=>i<4).length];
  }
  return [2];
}

function compare(a,b) {
  for (let j=0;j<Math.min(a.length,b.length);++j) if (a[j]!==b[j]) return a[j]-b[j];
  return a.length-b.length;
}

function domain(key) {
  const [kind,mode,engine]=key.split("/");
  const expanded=kind==="selectors", direct=mode==="direct";
  const rep=engine==="reversible"?null:engine.at(-1);
  const source=Array.from(expanded?selectors():rep?catalog(direct?7:6):gate.nativeWords());
  insist(source.length===(expanded?23550:rep?(direct?24997:15774):3081),"candidate count");
  const rank=source.map(t=>profile(t,expanded,!!rep,direct));
  const ids=source.map((_,i)=>i+1);
  const ahead=ids.slice().sort((a,b)=>compare(rank[a-1],rank[b-1])||a-b);
  const realize=id=>{
    const t=source[id-1];
    return !rep ? (expanded?gate.selector(t):gate.raw(t,direct)) : (expanded?translate(t,rep):t);
  };
  return {source,orders:{original:ids,ports:ahead},realize,direct,expanded,rep,prior:"4/"+mode+"/"+engine};
}

function classify(bits) {
  insist(bits.length===2 && bits.every(v=>v.length===32),"all probes");
  if (bits[0]!==bits[1] || /[^01]/.test(bits[0])) return null;
  let f=0;
  for (let i=0;i<16;++i) {
    if (bits[0][2*i]===bits[0][2*i+1]) return null;
    f|=Number(bits[0][2*i])<<i;
  }
  return f;
}

function probeG(program) {
  const {word,y}=program,net=gate.device(y+1,word);
  const readings=[];
  for(const high of [false,true]) {
    let seq="";
    for(let i=0;i<32;++i) {
      const input=digits(i,5);
      const data=[...input.slice(0,4),...Array(y-4).fill(0),input[4]];
      net.run(data,net.start(false),false,high);
      seq+=data.slice(4,y).some(Boolean)?"W":
        input.slice(0,4).some((v,p)=>data[p]!==v)?"X":String(data[y]);
    }
    readings.push(seq);
  }
  return [classify(readings),64*word.length,word.length,...readings];
}

function probeIC(tree,rep,reduce) {
  const net=assemble(rep,false,tree,0,false);
  const readings=[];
  let cost=0;
  for (const lifo of [false,true]) {
    let seq="";
    for(let i=0;i<32;++i) {
      const input=digits(i,5), {out,work}=reduce(net,input,lifo);
      insist(Array.isArray(out) && input.slice(0,4).every((v,p)=>out[p]===v),"typed selector failed");
      seq+=String(out[4]);
      cost+=work;
    }
    readings.push(seq);
  }
  const f=classify(readings);
  insist(f!==null,"typed target");
  return [f,cost,net.kind.length-net.n,...readings];
}

function capturePanel(key,archiveData) {
  const {orders,realize,rep,prior,expanded,source}=domain(key);
  const stop=Math.max(...plan.stops), reduce=makeReducer(cfg.limits);
  const next=Object.fromEntries(Object.entries(orders).map(([k,v])=>[k,v.slice(0,stop)]));
  const visited=Array.from(new Set(Object.values(next).flat())).sort((a,b)=>a-b);
  const checks=[];
  for (const id of visited) {
    let row=null;
    if (!expanded) {
      const a=archiveData[prior].rows[id-1];
      if (a) row=[a[0],a[5][0]+a[6][0],a[2],a[3],a[4]];
    }
    if (expanded || !rep) {
      const got=rep ? probeIC(realize(id),rep,reduce) : probeG(realize(id));
      if (row) insist(same(row,got),"M35 overlap "+key+" "+id);
      row=got;
    }
    insist(row!==null,"missing archive row");
    checks.push([id,...row.slice(0,3)]);
  }
  return {size:source.length,orders:next,checks};
}

function firsts(capture) {
  const truths=new Map(capture.checks.map(([id,truth])=>[id,truth]));
  const found={};
  for (const [name,ids] of Object.entries(capture.orders)) {
    const seen=new Set();
    found[name]=[];
    ids.forEach((id,j)=>{
      const f=truths.get(id);
      if (f===null || seen.has(f)) return;
      seen.add(f);
      found[name].push([j+1,id,f]);
    });
  }
  return found;
}

function capture(data) {
  const panels={};
  for(const key of plan.panels) panels[key]=capturePanel(key,data);
  return panels;
}

function freeze(data) {
  const panels=capture(data);
  const first=Object.fromEntries(Object.entries(panels).map(([k,p])=>[k,firsts(p)]));
  return {panels,first};
}

if(require.main===module) {
  const {deepStrictEqual}=require("node:assert/strict");
  const {panels,first}=freeze(archive(cfg));
  deepStrictEqual(panels,require("./prefixes.json"));
  deepStrictEqual(first,require("./first.json"));
  console.log("Verified 18 discovery prefixes before evaluating successors.");
}

module.exports={freeze,domain,firsts};
