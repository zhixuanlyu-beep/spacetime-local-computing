"use strict";

// M57. Reconstruct the physical programs and the bounded-store bills from
// immutable materials. No imports from the Python controller or its scoring code.
const fs = require("node:fs"), path = require("node:path"), zlib = require("node:zlib");
const {deepStrictEqual: same, ok} = require("node:assert/strict");
const {createHash} = require("node:crypto");
const {device} = require("../independent/m49/gates.cjs");
const root = path.resolve(__dirname, "..");
function raw(name) {
  const b=fs.readFileSync(path.join(root,name));
  return name.endsWith(".gz")?zlib.gunzipSync(b):b;
}
const read = name => JSON.parse(raw(name));
const digest = b => createHash("sha256").update(b).digest("hex");
const ids = n => Array.from({length:n},(_,i)=>i);
const hex = (x,n=16) => x.toString(16).padStart(n,"0");
const bits = (x,n) => ids(n).map(i=>x>>(n-i-1)&1);
const add = xs => xs.reduce((a,b)=>a+b,0);
const sum = x => add(Object.values(x));
function* permutations(xs, start=[]) {
  if(!xs.length)yield start;
  else for(const x of xs)yield* permutations(xs.filter(y=>x!==y),start.concat(x));
}

function identity(t, reorders, seen) {
  const table=BigInt("0x"+t.truth);
  const on=ids(64).filter(i=>table>>BigInt(i)&1n);
  for(let b=1;b<64;b*=2)ok(on.some(x=>!on.includes(x^b)),"redundant input");
  let best=table;
  for(const p of reorders){
    let next=0n;
    for(const x of on)next|=p[x];
    if(next<best)best=next;
  }
  same(hex(best),t.canonical);
  ok(!seen.has(t.canonical),"old or repeated orbit");
  seen.add(t.canonical);
}

function program(p) {
  const width=p.inputs+p.outputs+p.private, size=p.word.length;
  ok(size>=1&&size<=512);
  same(p.witnesses.length,size);
  const w=p.word.map(([op,...pins])=>{
    same(pins.length,({X:1,CX:2,CCX:3})[op]);
    return pins;
  });
  const links=width+add(w.map(g=>g.length));
  const install=1+2*size+width+links;
  const retire=size+links;
  return {...p,width,size,load:install+retire,price:1+2*(p.inputs+p.outputs)+size+width,
          net:device(width,w)};
}

function certify(row, task, programs, whole) {
  let count=0, ends=0n, gates=0;
  const expansion=[];
  const fw=row.forward.map(([tag,xs,ys,role])=>{
    const p=programs[tag];
    same(xs.length,p.inputs);same(ys.length,p.outputs);
    same(new Set(xs.concat(ys)).size,xs.length+ys.length);
    same(ys,ids(p.outputs).map(i=>i+count+6));
    ok(xs.every(x=>x>=0&&x<count+6));
    if(whole)same(role,"whole");
    else if(ys.length>1)same(role,"bundle");
    else ok(role==="node"||role==="macro");
    const ports=xs.concat(ids(p.private).map(x=>7+row.parent+x),ys);
    p.word.forEach(([op,...g],j)=>expansion.push([op,g.map(k=>ports[k]),p.witnesses[j]]));
    gates+=p.size;
    count+=ys.length;
    ends|=1n<<BigInt(count-1);
    return {tag,p,xs,ys,role,rev:0};
  });
  same(gates,row.primitive);
  same(count,row.parent+1);
  same(fw.at(-1).ys.length,1);
  const calls=fw.concat(fw.slice(0,-1).reverse().map(c=>({...c,rev:1})));
  function apply(frame,c,back,high){
    const {p,xs,ys}=c;
    const src=xs.map(x=>frame[x]).concat(Array(p.private).fill(0));
    const local=src.concat(ys.map(x=>frame[x]));
    same(p.net.run(local,p.net.start(back),back,high),p.size);
    for(let j=0;j<src.length;j++)same(local[j],src[j]);
    ys.forEach((a,j)=>frame[a]=local[src.length+j]);
  }
  for(let x=0;x<128;x++){
    const initial=bits(x>>1,6).concat(Array(row.parent).fill(0),[x&1]);
    const frame=initial.slice(), goal=initial.slice();
    goal[goal.length-1]^=Number(BigInt("0x"+task.truth)>>BigInt(x>>1)&1n);
    for(const c of calls)apply(frame,c,!!c.rev,true);
    same(frame,goal);
    for(let i=calls.length-1;i>=0;i--)apply(frame,calls[i],!calls[i].rev,false);
    same(frame,initial);
  }
  return {calls,fw,expansion,ends,plan:row.plan,parent:2*row.parent};
}

function regroup(single, grouped) {
  same(single.expansion,grouped.expansion);
  let begin=0, cost=0;
  for(const next of grouped.fw) {
    const seq=single.fw;
    let end=begin+1, gates=seq[begin].p.size, pins=seq[begin].xs.length;
    if(!seq[begin].p.private&&seq[begin].role==="node")
      while(end<seq.length-1&&end<begin+4&&!seq[end].p.private&&seq[end].role==="node"
            &&gates+seq[end].p.size<=12) {
        gates+=seq[end].p.size;
        pins+=seq[end].xs.length;
        end++;
      }
    same(next.ys.length,end-begin);same(next.p.size,gates);
    if(end===begin+1)same(next.tag,seq[begin].tag);
    cost+=1+gates+pins;
    begin=end;
  }
  same(begin,single.fw.length);
  same(cost,grouped.plan);
}

function layout(t, r, learned) {
  const truth=BigInt("0x"+t.truth);
  const list=learned?t.macros:[];
  same(r.fw.filter(c=>c.role==="macro").length,list.length);
  if(list.length>10)return null;
  let bits=(1n<<64n)|truth|(r.ends<<65n)|(BigInt(list.length)<<128n);
  let shift=132n;
  for(const [a,b,key,i,j,k] of list){
    for(const [v,width] of [[a,6],[b-a,2],[key,8],[i,7],[j,7],[k,7]]){
      ok(0<=v&&v<1<<width);
      bits|=BigInt(v)<<shift;shift+=BigInt(width);
    }
  }
  return ids(4).map(i=>hex(BigInt.asUintN(128,bits>>BigInt(128*i)),32));
}

function current(t,methods,programs) {
  const index=parseInt(digest(Buffer.from(t.truth,"hex")).slice(8,16),16);
  const material={};
  for(const method of methods){
    const r=certify(t.methods[method],t,programs,method==="shortest");
    const learned=method.endsWith("/learned");
    r.packed=layout(t,r,learned);
    r.truth=t.truth;r.index=index;r.scan=learned?t.scan:0;
    for(const c of r.calls)c.index=parseInt(c.tag.slice(-8),16);
    material[method]=r;
  }
  for(const v of ["learned","no_book"])regroup(material["parts/"+v],material["groups/"+v]);
  return material;
}

function replay(tables,order,key,cap,banks,expected) {
  const [method,rule,ban]=key.split(":");
  const learned=method.endsWith("/learned"), groups=method.startsWith("groups/");
  const enabled=rule!=="cold", gap=rule==="gap";
  const R=enabled?(rule==="one"?1:banks[0]):0,H=gap?banks[1]:0;
  const L=learned||groups?banks[2]:0;
  const history=Array(H).fill(null), plans=Array(L).fill(null), live=new Map();
  const words=Number(enabled)+R+H+4*L;
  const cost={build:0,serve:0,parent:0,rent:0,probe:0,tags:0,planner:0,scans:0,
              training:learned?359978:0};
  const fees={invocations:0,updates:0,victims:0,history:0,expiry:0};
  const traffic={initial:words,final:0,control:0,tags_read:0,tags_write:0,
                 history:0,layout_read:0,layout_write:0};
  const suffix=Object.fromEntries(["node","bundle","whole","macro"].map(r=>[r,Array(8).fill(0)]));
  const receipt={cost,fees,traffic,words,hits:0,calls:0,admissions:0,expired:0,history_replaced:0,
    layout_replaced:0,layout_hits:0,layout_misses:0,layout_overflow:0,tag_block:0,gate_block:0,
    live_gates:0,live_slots:0,peak:0,gate_work:0,lane_returns:0};
  let now=0,first=0,sites=0;
  function snapshot(){
    const tags=Array(R).fill(hex(0,32));
    let control=BigInt(now)+(BigInt(first)<<16n);
    for(const [k,r] of live){
      control|=1n<<BigInt(32+r.place);
      const w=BigInt("0x"+k)+(BigInt(r.size)<<64n)+(BigInt(r.t)<<71n)+(BigInt(r.end)<<87n);
      tags[r.place]=hex(w,32);
    }
    const last=history.map(r=>r?hex(r.t,16)+r.tag:hex(0,32));
    return [...(enabled?[hex(control,32)]:[]),...tags,...last,
            ...plans.flatMap(t=>t?t.packed:Array(4).fill(hex(0,32)))];
  }
  function bill(){
    return {...receipt,charge:sum(cost)+sum(fees)+sum(traffic)};
  }
  for(let j=0;j<order.length;j++){
    const table=tables[order[j]][method];
    first=now;
    if(enabled)traffic.control+=2;
    cost.parent+=table.parent;
    if(groups||learned){
      const i=table.index&(L-1);
      if(L)traffic.layout_read++;
      if(L&&plans[i]&&plans[i].truth===table.truth){
        traffic.layout_read+=3;
        receipt.layout_hits++;
        ok(plans[i]===table);
      }else{
        cost.planner+=table.plan;
        cost.scans+=table.scan;
        receipt.layout_misses++;
        if(L){
          if(table.packed){
            receipt.layout_replaced+=Number(!!plans[i]);
            plans[i]=table;
            traffic.layout_write+=4;
          }else receipt.layout_overflow++;
        }
      }
    }
    for(const {tag,p,role,rev,index} of table.calls){
      now++;
      const accept=enabled&&role!==ban&&p.size<=cap;
      if(enabled){
        traffic.control+=2;
        traffic.tags_read+=live.size;
        fees.invocations++;
        fees.updates+=Number(accept);
      }
      if(gap){
        fees.expiry+=live.size;
        for(const [k,v] of live)if(v.end<now){
          live.delete(k);sites-=v.size;receipt.expired++;traffic.tags_write++;
        }
      }
      cost.rent+=live.size;
      cost.probe+=Number(live.size>0);
      const hit=accept?live.get(tag):null;
      let end=hit?hit.end:0;
      let enter=accept&&!hit;
      if(gap&&accept){
        const i=index&(H-1), record=history[i];
        traffic.history+=2;
        if(record&&record.tag!==tag)receipt.history_replaced++;
        const past=hit||(record&&record.tag===tag?record:null);
        history[i]={tag,t:now,job:j};
        fees.history++;
        if(past&&past.job!==j){
          const d=now-past.t;
          end=now+Math.min(p.load-3,2*d);
          if(enter&&d+3<p.load){
            receipt.tag_block+=Number(live.size===R);
            receipt.gate_block+=Number(sites+p.size>cap);
            enter=live.size<R&&sites+p.size<=cap;
          }else enter=false;
        }else enter=false;
      }
      if(enter){
        let removed=0;
        while(sites+p.size>cap||live.size===R){
          ok(!gap);
          // Map insertion order is the independent LRU order.
          const [k,v]=live.entries().next().value;
          if(removed++)traffic.tags_read+=live.size;
          fees.victims++;traffic.tags_write++;live.delete(k);sites-=v.size;
        }
      }
      if(j>=64){
        suffix[role][rev]++;
        if(hit)suffix[role][rev+(hit.job===j?2:hit.truth===table.truth?4:6)]++;
      }
      if(hit)receipt.hits++;
      else cost.build+=p.load;
      receipt.peak=Math.max(receipt.peak,sites+(hit?0:p.size));
      if(hit||enter){
        let place;
        if(hit){place=hit.place;live.delete(tag);}
        else{
          const used=new Set();
          for(const r of live.values())used.add(r.place);
          place=0;while(used.has(place))place++;
          ok(place<R);cost.tags+=2;sites+=p.size;receipt.admissions++;
        }
        traffic.tags_write++;
        live.set(tag,{place,size:p.size,t:now,end,job:j,truth:table.truth});
      }
      receipt.live_slots=Math.max(receipt.live_slots,live.size);
      receipt.live_gates=Math.max(receipt.live_gates,sites);
      receipt.gate_work+=p.size;
      receipt.lane_returns+=p.width;
      receipt.calls++;
      cost.serve+=p.price;
      ok(sites<=cap&&live.size<=R&&now<65536&&end<65536);
    }
    if(j===63)same({...bill(),state:snapshot()},expected);
  }
  same(receipt.admissions,receipt.expired+fees.victims+live.size);
  const retired=live.size;
  for(const v of live.values())sites-=v.size;
  live.clear();history.fill(null);plans.fill(null);
  now=first=0;
  ok(snapshot().every(w=>w===hex(0,32))&&sites===0);
  traffic.final=words;
  return {...bill(),suffix,retired};
}

function compare(rows,rate,paid) {
  const money={}, names=Object.keys(rows);
  for(const [name,r] of Object.entries(rows)){
    money[name]=sum(r.cost)+sum(r.fees)+rate*sum(r.traffic)-(paid?0:r.cost.training);
  }
  const best=(test=()=>true)=>names.filter(test).sort().map(k=>[money[k],k])
      .reduce((a,b)=>a[0]<=b[0]?a:b);
  const group=best(k=>k.startsWith("groups/"));
  const unrestricted=best(k=>k.startsWith("groups/")&&k.split(":").length===2);
  const limit=best(k=>!/^groups\/learned:(gap|one|lru)$/.test(k));
  const no_book_limit=best(k=>/^(shortest|parts)/.test(k)||/^groups\/no_book:(cold|.*:bundle)$/.test(k));
  const whole={},eligible=[],passes=[],no_book=[];
  for(const rule of ["gap","lru","one","cold"]){
    whole[rule]=money["shortest:"+rule];
    if(rule==="cold")continue;
    const learned="groups/learned:"+rule, plain="groups/no_book:"+rule;
    const used=(k,unit)=>rows[k].suffix[unit][4]+rows[k].suffix[unit][6]>0;
    if(used(learned,"macro")&&used(learned,"bundle")){
      eligible.push(rule);if(money[learned]<limit[0])passes.push(rule);
    }
    if(used(plain,"bundle")&&money[plain]<no_book_limit[0])no_book.push(rule);
  }
  const gap_delta={group:whole.gap-group[0]};
  for(const k of ["lru","one","cold"])gap_delta[k]=whole.gap-whole[k];
  return {group,unrestricted,limit,no_book_limit,whole,eligible,passes,no_book,gap_delta,best:best()};
}

function main(){
  const cfg=read("experiments/m57.json"),sealed=read("experiments/m57_seal.json");
  const doc=read("results/M57.json"),report=doc.result;
  same(digest(raw("experiments/m57_seal.json")),report.seal);
  for(const [name,expected] of Object.entries(sealed.files))same(digest(raw(name)),expected);
  same(digest(Object.values(sealed.files).join("")),sealed.root);
  const input=raw("experiments/m57_programs.json.gz");same(digest(input),report.programs);
  const source=JSON.parse(input),archive=raw("results/M57-invoices.json.gz");
  same(source.seed,sealed.root);
  same(digest(archive),doc.raw_sha256["M57-invoices.json.gz"]);
  const actual=JSON.parse(archive), programs={}, groups={}, seen=new Set(source.previous);
  const reorders=[...permutations(ids(6))].map(p=>ids(64).map(x=>
    1n<<BigInt(p.reduce((v,b)=>2*v+(x>>(5-b)&1),0))));
  same(reorders.length,720);
  for(const [name,p] of Object.entries(source.programs)){
    same(digest(JSON.stringify(p)).slice(0,16),name);programs[name]=program(p);
  }
  const keys=[];
  for(const m of cfg.methods)for(const r of cfg.rules){
    keys.push(m+":"+r);
    if(m.startsWith("groups/")&&r!=="cold"){
      keys.push(m+":"+r+":bundle");
      if(m.endsWith("/learned"))keys.push(m+":"+r+":macro");
    }
  }
  keys.sort();same(keys.length,29);
  const totals={runs:0,jobs:0,common_prefixes:0,hits:0,visits:0,gate_work:0,access:0,overflow:0};
  for(const [caseId,c] of Object.entries(source.cases)){
    same(c.tables.length,16);
    for(const t of c.tables)identity(t,reorders,seen);
    const tables=c.tables.map(t=>current(t,cfg.methods,programs));
    for(const seq of Object.values(c.orders)){
      same(seq.length,320);same(seq.slice(0,64),c.orders.pairs.slice(0,64));
      same(new Set(seq).size,16);
    }
    for(const cap of cfg.gates)for(const [bank,banks] of Object.entries(cfg.banks)){
      const block=caseId+"/"+cap+"/"+bank;
      const corpus=actual[block];
      same(Object.keys(corpus.front).sort(),keys);
      totals.common_prefixes+=keys.length;
      for(const [name,order] of Object.entries(c.orders)){
        const rows=corpus.orders[name];
        same(Object.keys(rows).sort(),keys);
        for(const key of keys){
          const receipt=replay(tables,order,key,cap,banks,corpus.front[key]);
          same(receipt,rows[key]);
          totals.runs++;totals.jobs+=order.length;
          totals.visits+=receipt.calls;totals.hits+=receipt.hits;
          totals.gate_work+=receipt.gate_work;totals.access+=sum(receipt.traffic);
          totals.overflow+=receipt.layout_overflow;
        }
        for(const rate of [0,1,4])for(const paid of [false,true]){
          const condition=compare(rows,rate,paid);
          if(paid&&rate===1)same(condition,report.conditions[block+"/"+name]);
          const key=caseId.split("/")[0]+"/"+rate+"/"+(paid?"trained":"ready");
          (groups[key]??=[]).push(condition);
        }
      }
    }
    console.log("M57 independent program, bank and receipt checks",caseId,totals.runs);
  }
  same(totals,report.counts);
  same(seen.size,source.previous.length+96);
  for(const [key,items] of Object.entries(groups)){
    const count=test=>items.filter(test).length;
    const counts={conditions:items.length,any_eligible:count(r=>r.eligible.length),
       any_learned:count(r=>r.passes.length),any_no_book:count(r=>r.no_book.length),
       whole_best:count(r=>Math.min(...Object.values(r.whole))===r.best[0]),
       gap_best:count(r=>r.whole.gap===r.best[0]),cold_best:count(r=>r.whole.cold===r.best[0])};
    for(const rule of ["lru","gap","one"]){
      counts["eligible_"+rule]=count(r=>r.eligible.includes(rule));
      counts["learned_"+rule]=count(r=>r.passes.includes(rule));
      counts["no_book_"+rule]=count(r=>r.no_book.includes(rule));
      counts[rule+"_beats_group"]=count(r=>r.whole[rule]<r.group[0]);
    }
    for(const other of ["lru","one","group","cold"]){
      counts["gap_less_"+other]=count(r=>r.gap_delta[other]<0);
      counts["gap_more_"+other]=count(r=>r.gap_delta[other]>0);
      counts["gap_equal_"+other]=count(r=>r.gap_delta[other]===0);
    }
    same(counts,report.sensitivity[key]);
  }
  console.log("M57 all invocations independently verified",totals.visits);
}
if(require.main===module)main();
module.exports={replay,current,program,compare};
