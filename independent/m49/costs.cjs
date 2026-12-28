"use strict";
const {Wiring,makeReducer,digits,insist,same}=require("./frames.cjs");
const {domain}=require("./capture.cjs");
const cfg=require("./protocol.json");

function local(rep) {
  const reduce=makeReducer(cfg.limits);
  const symbol=[0,1].map(x=>{
    const net=new Wiring(rep,1);
    net.export(net.literal(x),0,true);
    return reduce(net.check(),[],false,true).out.frames[0];
  });
  const work={};
  for (const [op,n] of Object.entries({copy:1,erase:1,choose:3,xor:2,read:1})) {
    work[op]=[];
    for (let i=0;i<1<<n;++i) {
      const [a,b,c]=digits(i,n);
      const target={copy:[a,a],erase:[],choose:[a?b:c],xor:[a^b],read:[a]}[op];
      const net=new Wiring(rep,target.length), raw=digits(i,n).map(q=>net.literal(q));
      const result=op==="erase" || op==="copy" ? net.fan(raw[0],target.length) :
        op==="choose"?[net.choose(...raw)]:op==="xor"?[net.xor(...raw)]:raw;
      result.forEach((v,j)=>net.export(v,j,op!=="read"));
      const wanted=op==="read" ? target : {frames:target.map(x=>symbol[x]),garbage:0};
      const a1=reduce(net.check(),[],false,op!=="read"), b1=reduce(net,[],true,op!=="read");
      insist(same(a1.out,wanted) && same(b1.out,wanted) && a1.work===b1.work,"local law "+op);
      work[op].push(a1.work);
    }
  }
  return work;
}

function surcharge({copy,choose,xor,read}) {
  let extra=0;
  for (let x=0;x<16;++x) for (let t=0;t<8;++t) {
    // Relative to the standalone address probe, in one direction and order.
    // Y is the new target. Its two possible values simply exchange places
    // when the truth-table bit is 1. z,w are fresh independent coordinates.
    const [Y,z,w]=digits(t,3), j=x>>2&1, k=x&1, Z=z^(Y&j), W=w^(Z?Y:k);
    extra+=2*copy[Y]+copy[j]+copy[k]+copy[Z];
    extra+=choose[4*Y+2*j]+xor[2*z+(Y&j)];
    extra+=choose[4*Z+2*Y+k]+xor[2*w+(Z?Y:k)]+read[Z]+read[W];
  }
  // Across four tapes, 96 intermediate triples need no end decoding.
  return {extra,saved:96*3*(read[0]+read[1])/2};
}

function countInputs(f) {
  let width=0;
  for (let d=1;d<=8;d*=2)
    if (Array.from({length:16},(_,j)=>j).some(x=>((f>>x)^(f>>(x^d)))&1)) ++width;
  return width;
}

function tables(domain) {
  const rows=[0xff00,0xf0f0,0xcccc,0xaaaa,0,0xffff];
  function evalTree(t) {
    if (Number.isInteger(t)) return rows[t];
    const [test,a,b]=t.map(evalTree);
    return (test&a)|(~test&b);
  }
  const all=domain.source.map(evalTree), hist=[0,0,0,0,0], last={};
  for (const f of new Set(all)) ++hist[countInputs(f)];
  for (const [key,order] of Object.entries(domain.orders)) {
    const seen=new Set();
    order.forEach((id,i)=>{
      const f=all[id-1];
      if (!seen.has(f)) { seen.add(f); last[key]=i+1; }
    });
  }
  return {all,hist,last};
}

function verify(prefix,services) {
  const rates={}, checked={};
  for (const rep of ["S","P"]) {
    const work=local(rep);
    rates[rep]={work,...surcharge(work)};
  }
  const {all,hist,last}=tables(domain("selectors/wrapped/IC-S"));
  for (const [key,p] of Object.entries(prefix)) {
    const price=new Map();
    for (const [id,truth,probe] of p.checks) {
      price.set(id,probe);
      if (key.startsWith("selectors/")) insist(truth===all[id-1],"selector meaning");
    }
    const rate=rates[key.slice(-1)];
    for (const [id,f,a,b] of services[key]) {
      const single=4*price.get(id)+(rate?2*rate.extra:1024);
      const stream=single-(rate?2*rate.saved:0);
      insist(a[1]===single && a[2]===single && b[1]===stream && b[2]===stream,"service bill "+key+" "+id);
    }
    checked[key]={probes:price.size,deliveries:services[key].length};
  }
  return {rates,hist,last,checked};
}
if (require.main===module) {
  const result=verify(require("./prefixes.json"),require("./service.json"));
  require("node:assert/strict").deepStrictEqual(result,require("./costs.json"));
  console.log(JSON.stringify(result,null,2));
}
module.exports={verify};
