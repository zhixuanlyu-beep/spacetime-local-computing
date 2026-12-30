"use strict";
// Independent M63 service with explicit objects. Packed words are reconstructed
// after each window, never used as the state of this checker.
const fs = require("node:fs"), path = require("node:path"), zlib = require("node:zlib");
const {deepStrictEqual:same, ok} = require("node:assert/strict");
const hash = data => require("node:crypto").createHash("sha256").update(data).digest("hex");
const bytes = name => fs.readFileSync(path.resolve(__dirname,"..",name));
function read(name, digest) {
  const raw = name.endsWith(".gz") ? zlib.gunzipSync(bytes(name)) : bytes(name);
  if (digest) same(hash(raw),digest);
  return JSON.parse(raw);
}
const seq = n=>Array.from({length:n},(_,i)=>i);
const sum = a=>a.reduce((s,v)=>s+v,0);
const word = n=>n.toString(16).padStart(32,"0");
const mode = ["cold","one","gap","lru"], agents=["switch","wait","many"];
const meta = ["control","initial","final","tags_read","tags_write","history","selector_io"];
const total = (bill,q=1)=>sum(Object.values(bill))+(q-1)*sum(meta.map(k=>bill[k]||0));
const tidy = obj=>Object.fromEntries(Object.entries(obj).filter(([,v])=>v));
const tables = [];
function compile(task, programs) {
  const f=BigInt("0x"+task.truth), row=task.methods.shortest;
  const [[id,inputs,outputs,role]]=row.forward;
  same([row.parent,row.forward.length,inputs,outputs,role],[0,1,seq(6),[6],"whole"]);
  const p=programs[id], width=7+p.private, n=p.word.length;
  same(hash(JSON.stringify(p)).slice(0,16),id);
  same([p.inputs,p.outputs,n],[6,1,row.primitive]);
  for (const i of seq(128)) {
    const x=i>>1, frame=seq(6).map(k=>x>>(5-k)&1).concat(Array(p.private).fill(0),i&1);
    const v=frame.slice();
    function gate(op) {
      const [name,...ports]=op;
      same(["X","CX","CCX"][ports.length-1],name);
      const out=ports.pop();
      if(ports.every(w=>v[w]))v[out]^=1;
    }
    p.word.forEach(gate);
    same(v.slice(0,-1),frame.slice(0,-1));
    same(v.at(-1),Number(f>>BigInt(x)&1n)^(i&1));
    for(let k=n-1;k>=0;k--) gate(p.word[k]);
    same(v,frame);
  }
  tables.push(task.canonical);
  return {tag:BigInt("0x"+id), n, serve:15+n+width, load:1+3*n+3*width+2*sum(p.word.map(g=>g.length-1))};
}

const empty = ()=>({build:0,serve:0,rent:0,probe:0,tags:0,fee_invocations:0,fee_updates:0,
  fee_victims:0,fee_history:0,fee_expiry:0,initial:0,final:0,control:0,tags_read:0,tags_write:0,
  history:0,layout_read:0,layout_write:0,selector_io:0});
function open(rule,bank,bill) {
  const slots=rule==="cold"?0:rule==="one"?1:bank[0], h=rule==="gap"?bank[1]:0;
  const words=slots+h+Number(!!slots);
  bill.initial+=words;
  return {rule, now:0, keep:Array(slots).fill(null), past:Array(h).fill(null),words};
}
function step(s,call,cap,b,stats) {
  const {rule,keep,past}=s, {n,tag,load,serve}=call;
  b.serve+=serve;
  if (rule==="cold") {
    b.build+=load;
    if(stats)stats.peak_gates=Math.max(stats.peak_gates,n);
    return;
  }
  s.now++;
  b.control+=4; b.fee_invocations++; b.fee_updates+=Number(n<=cap);
  const gap=rule==="gap";
  let used=0, count=0, index=-1;
  for (let i=0;i<keep.length;i++) {
    const r=keep[i];
    if(!r)continue;
    b.tags_read++;
    if(gap)b.fee_expiry++;
    if(gap&&s.now>r.deadline) {
      keep[i]=null; b.tags_write++;
      if(stats)stats.expired++;
    } else {
      count++; used+=r.size;
      if(r.tag===tag)index=i;
    }
  }
  b.rent+=count; b.probe+=Number(count!==0);
  const hit=index>=0;
  if(!hit)b.build+=load;
  else if(stats)stats.hits++;
  let insert=n<=cap&&!hit, deadline=0;
  if(gap&&n<=cap){
    const j=Number(tag%BigInt(past.length)), prev=past[j];
    if(prev&&prev.tag!==tag&&stats)stats.replaced_history++;
    const last=hit ? keep[index].time : prev?.tag===tag ? prev.time : null;
    past[j]={tag,time:s.now};b.history+=2;b.fee_history++;
    if(!last)insert=false;
    else {
      const dist=s.now-last;
      deadline=s.now+Math.min(load-3,2*dist);
      if(insert&&dist+3<load) {
        if(stats) {
          stats.blocked_gates+=Number(used+n>cap);
          stats.blocked_slots+=Number(count===keep.length);
        }
        insert=used+n<=cap&&count<keep.length;
      } else insert=false;
    }
  }
  if(insert){
    let victims=0;
    while(used+n>cap||count===keep.length) {
      ok(!gap && count>0);
      const oldest=Math.min(...keep.filter(Boolean).map(a=>a.time));
      const i=keep.findIndex(r=>r?.time===oldest);
      if(victims++)b.tags_read+=count;
      b.tags_write++; b.fee_victims++;
      used-=keep[i].size; keep[i]=null; count--;
    }
    index=keep.indexOf(null);
    b.tags+=2;
    if(stats)stats.admissions++;
  }
  if(stats)stats.peak_gates=Math.max(stats.peak_gates,used+(hit?0:n));
  if(hit||insert) {
    keep[index]={tag,size:n,time:s.now,deadline};
    b.tags_write++;
    if(insert)used+=n;
  }
  if(stats)stats.live=Math.max(stats.live,used);
}
function words(store) {
  if(!store.words)return [];
  const {now,keep,past}=store;
  let control=BigInt(now)+BigInt(now-1)*65536n;
  const slots=keep.map((r,k)=>{
    if(!r)return 0n;
    control|=1n<<BigInt(k+32);
    return r.tag|(BigInt(r.size)<<64n)|(BigInt(r.time)<<71n)|(BigInt(r.deadline)<<87n);
  });
  const hist=past.map(p=>p?p.tag|(BigInt(p.time)<<64n):0n);
  return [control,...slots,...hist].map(word);
}
function run(input,cap,bank,policy,record) {
  const controller=agents.includes(policy), b=empty();
  const stats={hits:0,admissions:0,expired:0,blocked_gates:0,blocked_slots:0,
    replaced_history:0,retired:0,peak_gates:0,live:0,switches:0,flushed:0};
  let memory=0, next=controller?(bank[1]?"gap":"cold"):policy,previous=null,last=4;
  if(controller)b.selector_io++;
  let s=open(next,bank,b);
  for(const w of seq(20)){
    if(next!==s.rule){
      stats.switches++; b.reconfigure=(b.reconfigure||0)+3;
      b.final+=s.words;
      const done=s.keep.filter(Boolean).length;
      stats.retired+=done;stats.flushed+=done;
      s=open(next,bank,b);
    }
    memory=Math.max(memory,s.words+Number(controller));
    let eligible=0,repeat=0;
    for(const call of input.slice(16*w,16*w+16)){
      step(s,call,cap,b,stats);
      if(call.n<=cap) {
        eligible++;if(call.tag===previous)repeat++;
        previous=call.tag;
      }else previous=null;
    }
    const state=words(s);
    if(controller) {
      b.selector_io+=32;
      b.statistic=(b.statistic||0)+48;
      b.threshold=(b.threshold||0)+(policy==="wait"?2:1);
      const winner=eligible>0&&4*repeat>=eligible?(policy==="many"?3:1):
        eligible&&bank[1]?2:0;
      if(policy!=="wait"||winner===last)next=mode[winner];
      last=winner;
      state.unshift(word((previous===null ? 0n : (1n<<64n)|previous)|
        (BigInt(mode.indexOf(s.rule))<<79n)|(BigInt(mode.indexOf(next))<<81n)|(BigInt(last)<<83n)));
    }
    same({mode:s.rule,bill:tidy(b),state,hits:stats.hits,switches:stats.switches},record.windows[w]);
  }
  b.final+=s.words;
  if(controller)b.selector_io++;
  stats.retired+=s.keep.filter(Boolean).length;
  const {peak_gates,live,...rest}=stats;
  same({peak_gates,live,words:memory},record.peak);
  same({...rest,calls:320},record.counts);
  same(b,record.bill);same(total(b),record.charge);
  ok(live<=cap&&memory<=bank[2]);
}
function checkOracle(input,cap,bank,item,rules) {
  const C=item.matrix, oracle=item.oracle;
  for(const rule of rules)for(const i of seq(20)) {
    const b=empty(), s=open(rule,bank,b);
    const series=[];
    for(let k=16*i;k<320;k++) {
      step(s,input[k],cap,b,null);
      if(k%16===15)series.push(total(b)+s.words);
    }
    same(C[rule][i],series);
  }
  const cost=(p,i,j)=>C[p][i][j-i-1];
  function path(plan) {
    let from=0, charge=0;
    for(const [to,p] of plan) {
      ok(from<to&&to<=20);
      charge+=cost(p,from,to)+(from?3:0); from=to;
    }
    same(from,20);
    return charge;
  }
  same(path(oracle.plan),oracle.best);
  // Independent forward recurrence for each suffix.
  for(const start of seq(21)) {
    const best=Array(21).fill(Infinity); best[start]=0;
    for(let j=start+1;j<=20;j++)for(let i=start;i<j;i++)for(const rule of rules) {
      best[j]=Math.min(best[j],best[i]+(i===start?0:3)+cost(rule,i,j));
    }
    same(best[20],oracle.suffix[start]);
    if(!start) {
      same(oracle.best,best[20]);
      same(oracle.prefix.map(p=>p[0]),best.slice(0,5));
    }
  }
  // Enumerate EVERY common-prefix policy, including a paid reset to
  // the same mode. Collapse only after counting all completed pieces.
  const openPrices={};
  function enumerate(at,paid) {
    for (const p of rules) {
      const key=at+"/"+p;
      openPrices[key]=Math.min(openPrices[key]??Infinity,paid);
      for(let j=at+1;j<4;j++)enumerate(j,paid+cost(p,at,j)+3);
    }
  }
  enumerate(0,0);
  for(const [key,paid] of Object.entries(openPrices)) {
    const [start,p]=key.split("/");
    let best=Infinity, end=0;
    for(let j=4;j<=20;j++) {
      const quote=paid+cost(p,+start,j)+oracle.suffix[j]+(j===20?0:3);
      if(quote<best){best=quote;end=j;}
    }
    same([best,end],oracle.conditional[key]);
  }
  same(Object.keys(openPrices).sort(),Object.keys(oracle.conditional).sort());
}

function checkGroups(group,columns,rules) {
  const rows=group.orders.map(n=>columns[n]);
  const fixed=rows.map(r=>Math.min(...rules.map(p=>r.runs[p].charge)));
  function test(expected,keys,prices) {
    let worst=Infinity;
    for(const k of keys) {
      const gaps=rows.map((r,j)=>prices(r,j,k));
      worst=Math.min(worst,Math.max(...gaps));
      if(expected.choice===k)same(gaps,expected.gaps);
    }
    ok(keys.includes(expected.choice));
    same([expected.loss, Math.max(...expected.gaps)],[worst,worst]);
  }
  test(group.static,rules,(r,j,p)=>r.runs[p].charge-fixed[j]);
  test(group.reveal,Object.keys(rows[0].oracle.conditional),(r,j,k)=>
    r.oracle.conditional[k][0]-r.oracle.best);
  for (const p of agents) {
    same(group.online_static[p],Math.max(...rows.map((r,j)=>r.runs[p].charge-fixed[j])));
    same(group.online_oracle[p],Math.max(...rows.map(r=>r.runs[p].charge-r.oracle.best)));
  }
}

function main(){
  const doc=read("results/M63.json"), result=doc.result;
  const cfg=read("experiments/m63.json",doc.protocol);
  const seal=read("experiments/m63_seal.json",result.seal);
  same(hash(JSON.stringify(seal.files)),seal.root);
  for(const [name,id] of Object.entries(seal.files))same(hash(bytes(name)),id);
  const corpus=read("experiments/m63_programs.json.gz",result.programs);
  same(corpus.seed,seal.root);
  const file="M63-switching.json.gz", evidence=read("results/"+file,doc.raw_sha256[file]);
  let jobs=0,runs=0,intervals=0;
  const programs={};
  for(const [key,row] of Object.entries(corpus.cases))programs[key]=row.tables.map(t=>compile(t,corpus.programs));
  same(tables.length,96);same(new Set([...corpus.excluded,...tables]).size,325);
  for(const [key,columns] of Object.entries(evidence)){
    const [fold,family,gates,size]=key.split("/"), which=fold+"/"+family;
    const bank=cfg.banks[size],cap=+gates;
    const rules=mode.filter(x=>x!=="gap"||bank[1]);
    const actions=[...rules,...agents], seen={};
    for(const [name,item] of Object.entries(columns)) {
      const inputs=corpus.cases[which].orders[name].map(id=>programs[which][id]);
      const review=result.conditions[key+"/"+name];
      same(item.oracle.best,review.oracle);
      same(inputs.length,320);
      same(inputs.filter(a=>a.n<=cap).length,review.fits);
      for(const name of actions) {
        const r=item.runs[name];
        run(inputs,cap,bank,name,r);
        same(r.charge,review.prices[name]);
        const front=r.windows.slice(0,4);
        if (seen[name])same(front,seen[name]);else seen[name]=front;
        jobs+=320;runs++;
      }
      for(const q of [0,1,4]) {
        const least=Math.min(...rules.map(p=>total(item.runs[p].bill,q)));
        for (const a of agents)same(total(item.runs[a].bill,q)-least,
          (q===1?review.gap:review.repriced[q])[a]);
      }
      checkOracle(inputs,cap,bank,item,rules);intervals+=210*rules.length;
    }
    for (const g of Object.values(result.groups[key]))checkGroups(g,columns,rules);
  }
  same([jobs,runs],[result.counts.jobs,result.counts.runs]);
  console.log("M63 independent OK",tables.length,"programs",jobs,"jobs",runs,"runs",intervals,"intervals");
}
module.exports={compile,run,read,words,word,seq,hash,bytes,tables,tidy};
if(require.main===module)main();
