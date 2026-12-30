"use strict";
// Separate M63 follow-up replay, including a backward DP in absolute costs.
const {deepStrictEqual:same,ok}=require("node:assert/strict");
const {compile,run,read,words,word,seq,hash,bytes,tables,tidy}=require("./check_switch.cjs");
const variants=["burst","protect","replace"];
const sum=a=>a.reduce((x,y)=>x+y,0);

function replay(input,cap,bank,policy,row) {
  const [slots]=bank, labels=Array(slots).fill(null);
  let previous=null, recent=-99;
  const counts={calls:0,hits:0,admissions:0,blocked:0,permits:0,adjacent:0,fits:0,expired:0,victims:0,live:0,peak:0};
  const b={initial:slots+2};
  for(const [i,c] of input.entries()){
    const now=i+1, fit=c.n<=cap, sameKey=fit&&previous===c.tag;
    if(sameKey)recent=now;
    previous=fit?c.tag:null;
    const left=Math.max(0,4+recent-now);
    const permit=policy==="replace"||(policy==="burst"&&left>0);
    const occupied=labels.filter(Boolean).length;
    let expired=0,victims=0,extra=0;
    for(let j=0;j<slots;j++)if(labels[j]&&now-labels[j].time>32){
      labels[j]=null;expired++;
    }
    const current=labels.filter(Boolean).sort((p,q)=>p.time-q.time);
    const rent=current.length, found=labels.findIndex(r=>r?.tag===c.tag);
    let used=sum(current.map(x=>x.size));
    const hit=found>=0;
    if(fit&&!hit&&permit){
      while(used+c.n>cap||current.length===slots){
        if(victims)extra+=current.length;
        const drop=current.shift();
        used-=drop.size;
        labels[labels.indexOf(drop)]=null;victims++;
      }
    }
    const blocked=fit&&!hit&&(used+c.n>cap||current.length===slots);
    const add=fit&&!hit&&!blocked;
    const peak=used+(hit?0:c.n);
    if(add)used+=c.n;
    if(hit||add)labels[hit?found:labels.indexOf(null)]={tag:c.tag,size:c.n,time:now,deadline:now+32};
    const fees={serve:c.serve,control:4,selector_io:2,statistic:3,invocations:1,updates:+fit,
      expiry:occupied,tags_read:occupied+extra,tags_write:expired+victims+Number(hit||add),rent,
      probe:+(rent>0),build:hit?0:c.load,victims,tags:2*add};
    for(const [k,v] of Object.entries(fees))b[k]=(b[k]||0)+v;
    const flags=+hit+2*add+4*blocked+8*permit+16*sameKey+32*fit;
    same([flags,left,expired,victims,used,peak,sum(Object.values(fees))],row.events[i]);
    counts.calls++;counts.hits+=+hit;counts.admissions+=+add;counts.blocked+=+blocked;
    counts.permits+=+permit;counts.adjacent+=+sameKey;counts.fits+=+fit;
    counts.expired+=expired;counts.victims+=victims;
    counts.live=Math.max(counts.live,used);counts.peak=Math.max(counts.peak,peak);
    if(now%16===0) {
      const state=words({keep:labels,past:[],now,words:slots+1});
      const header=(BigInt(left)<<65n)|(fit?c.tag|(1n<<64n):0n);
      state.splice(1,0,word(header));
      same([sum(Object.values(b)),state],row.cuts[now/16-1]);
    }
  }
  counts.retired=labels.filter(Boolean).length;
  b.final=slots+2;
  same(counts,row.counts);same(tidy(b),tidy(row.bill));same(sum(Object.values(b)),row.charge);
  ok(counts.live<=cap&&slots+2<=bank[2]);
}

function space(tasks,cap,slots) {
  const n=1<<tasks.length, valid=[], count=new Int16Array(n), size=new Int32Array(n);
  const rent=new Int32Array(n);
  for(let i=0;i<n;i++) {
    if(i){
      const lsb=i&-i, rest=i-lsb, k=31-Math.clz32(lsb);
      size[i]=size[rest]+tasks[k].n;
      count[i]=count[rest]+1;
      rent[i]=6+2*count[i];
    }
    if(count[i]<=slots&&size[i]<=cap)valid.push(i);
  }
  return {n,valid:Int32Array.from(valid),rent};
}

function lower(tasks,order,cap,geometry,expected) {
  const {n,valid,rent}=geometry, path=expected.path;
  same(valid.length,expected.states);
  const permitted=new Uint8Array(n);
  for(const v of valid)permitted[v]=1;
  same(path[0],0);same(path.at(-1),0);
  same(path.length,order.length+1);
  let price=0;
  for(const [j,k] of order.entries()){
    const u=path[j],v=path[j+1],bit=1<<k,t=tasks[k];
    ok(permitted[v]&&((u^v)&~bit)===0);
    price+=t.serve+rent[u]+Number(u!==0&&t.n<=cap);
    price+=u&bit ? 1 : t.load+(v&bit ? u?3:9 : 0);
  }
  same(price,expected.best);
  // Work backwards from a cleared store. The only possible successors
  // remove or retain the current item. Invalid successors cost infinity.
  let after=new Float64Array(n).fill(Infinity),before=new Float64Array(n).fill(Infinity);
  after[0]=0;
  for(let j=order.length-1;j>=0;--j){
    const k=order[j], bit=1<<k, t=tasks[k], eligible=Number(t.n<=cap);
    for(let z=0;z<valid.length;z++){
      const u=valid[z], hit=u&bit;
      const exit=after[u&~bit], keep=after[u|bit]+(hit?0:u?3:9);
      before[u]=Math.min(exit,keep)+t.serve+rent[u]+(u?eligible:0)+(hit?1:t.load);
    }
    const swap=after;after=before;before=swap;
  }
  same(after[0],price);
}

function main(){
  const r=read("benchmarks/M63-burst.json"),seal=read("experiments/m63_burst_seal.json",r.seal);
  same(hash(JSON.stringify(seal.files)),seal.root);
  for(const [file,id] of Object.entries(seal.files))same(hash(bytes(file)),id);
  const cfg=read("experiments/m63.json"), data=read("experiments/m63_burst_programs.json.gz",r.programs);
  const records=read("benchmarks/M63-burst.json.gz",r.raw_sha256);
  same(data.seed,seal.root);
  let runs=0,paths=0;
  const gaps=[],vs=[];
  for(const [key,case_] of Object.entries(data.cases)) {
    const tasks=case_.tables.map(t=>compile(t,data.programs));
    for(const cap of cfg.gates)for(const [scale,bank] of Object.entries(cfg.banks)) {
      const geometry=space(tasks,cap,bank[0]);
      const group=[key,cap,scale].join("/"),options=r.groups[group];
      const choices=bank[1]?["one","lru","gap","cold"]:["one","lru","cold"];
      const regrets=Object.fromEntries([...choices,"switch",...variants].map(p=>[p,[]]));
      for(const [name,order] of Object.entries(case_.orders)) {
        const label=group+"/"+name, observed=records[label], summary=r.conditions[label];
        same(order.slice(0,64),case_.orders.pairs.slice(0,64));
        const stream=order.map(i=>tasks[i]);
        lower(tasks,order,cap,geometry,observed.bound);
        same(observed.bound.best,summary.lower);
        same(observed.bound.states,summary.feasible);
        const best=Math.min(...choices.map(p=>observed.runs[p].charge));
        same(best,summary.fixed);
        for(const [policy,list] of Object.entries(regrets)) {
          const record=observed.runs[policy];
          if(variants.includes(policy))replay(stream,cap,bank,policy,record);
          else run(stream,cap,bank,policy,record);
          same(record.charge,summary.prices[policy]);
          ok(record.charge>=summary.lower);
          list.push(record.charge-best);
          runs++;
        }
        same(summary.counts,observed.runs.burst.counts);
        vs.push(summary.prices.burst-best);
        paths++;
      }
      const worst=p=>Math.max(...regrets[p]);
      const fixed=Math.min(...choices.map(worst));
      same(options.static[0],fixed);
      same(worst(options.static[1]),fixed);
      for(const p of [...variants,"switch"])same(worst(p),options.online[p]);
      gaps.push(worst("burst")-fixed);
    }
  }
  for(const [xs,stats] of [[gaps,r.regret.burst],[vs,r.overall.versus.fixed]]) {
    const wins=xs.filter(x=>x<0), losses=xs.filter(x=>x>0);
    same({win:wins.length,loss:losses.length,tie:xs.length-wins.length-losses.length,
      saved:-sum(wins),extra:sum(losses),net:sum(xs),best:Math.min(...xs),worst:Math.max(...xs)},stats);
  }
  same(new Set([...tables,...data.excluded]).size,421);
  same(paths,576);
  console.log("M63 independent burst OK",tables.length,"programs",runs,"paid runs",paths,"backward optima");
}
if(require.main===module)main();
