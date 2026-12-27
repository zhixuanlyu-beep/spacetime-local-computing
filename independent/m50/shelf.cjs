"use strict";
const {device}=require("../m49/gates.cjs");
const {check,equal}=require("./inputs.cjs");
const cfg=require("./protocol.json");

function empty() {
  return {description:0,install:0,connect:0,validate:0,disconnect:0,retire:0,
          probe:0,retain:0,binding:0,attach:0,detach:0,gates:0,lane_return:0,tag:0};
}
const sum=x=>Object.values(x).reduce((a,b)=>a+b,0);
const roles=["node","bundle","macro","whole"];

// Every installation binds a new word and a new collection of lane cursors.
// A reverse traversal restores the exact input using the other scheduler.
// The diagnostic never writes the parent frame.
function invoke(cell,b,back,frame) {
  const {p,net}=cell;
  check(cell.live && b.p===p,"stale binding");
  const input=b.x.map(i=>frame[i]), out=b.y.map(i=>frame[i]);
  const bits=input.concat(Array(p.s).fill(0),out);
  check(bits.every(x=>x===0 || x===1),"invalid parent");
  const saved=bits.slice();
  const pos=net.start(back);
  // Each return edge follows the last gate on its lane. Inverse calls
  // cross the return edges before executing any gates.
  for(let i=0;i<p.width;++i) {
    check(cell.cursors[i]===0,"busy lane");
    if (back) { cell.cursors[i]=net.ends[i]+1; --cell.cursors[i]; }
    check(cell.cursors[i]===pos[i],"wrong edge");
  }
  net.run(bits,cell.cursors,back,false);
  for (let j=0;j<p.a+p.s;++j) check(bits[j]===saved[j],"source or private bit was altered");
  for (let j=0;j<p.b;++j) frame[b.y[j]]=bits[p.a+p.s+j];
  for(let i=0;i<p.width;++i) {
    if (!back) {
      ++cell.cursors[i];
      check(cell.cursors[i]===net.ends[i]+1,"return edge");
      cell.cursors[i]=0;
    } else check(cell.cursors[i]===0,"inverse edge");
  }
  net.run(bits,net.start(!back),!back,true);
  check(bits.every((v,i)=>v===saved[i]),"diagnostic undo");
}

class Shelf {
  constructor(policy,cap,ban="",trace=false) {
    check(cfg.rules.includes(policy) && cfg.capacities.includes(cap),"unsupported policy");
    this.policy=policy;
    this.cap=cap;
    this.ban=ban;
    this.live=new Map();
    this.history=new Map();
    this.occupied=this.high=this.peak=0;
    this.bill=empty();
    this.fees={request:0,update:0,victim:0,history:0,expiry:0};
    this.usage=Object.fromEntries(roles.map(k=>[k,Array(8).fill(0)]));
    this.calls=[];
    this.hits=[];
    this.origin=[];
    this.intervals=[];
    this.ids=new Map();
    this.trace=trace?[]:null;
  }
  id(p) {
    if(!this.ids.has(p)) this.ids.set(p,this.ids.size);
    return this.ids.get(p);
  }
  install(p) {
    const e=this.bill;
    e.description++;
    e.install+=p.gates;
    e.connect+=p.links;
    e.validate+=p.gates+p.width;
    this.peak=Math.max(this.peak,this.occupied+p.gates);
    const net=device(p.width,p.ports.map(g=>g.slice()));
    check(net.ends.every((v,i)=>v===p.net.ends[i]),"bad installation");
    return {p,net,cursors:net.start(false),live:true};
  }
  dispose(cell) {
    check(cell.live && !cell.cursors.some(Boolean),"retiring unready cell");
    this.bill.disconnect+=cell.p.links;
    this.bill.retire+=cell.p.gates;
    cell.live=false;
  }
  evict(p,until) {
    const c=this.live.get(p);
    this.dispose(c);
    this.live.delete(p);
    this.occupied-=p.gates;
    this.intervals.push([c.start,until,p]);
    ++this.bill.tag;
    if (this.trace) this.removed.push([this.id(p),until]);
  }
  // Called with the past and current call only. No access to the task stream.
  admit(p,role,t,job) {
    const online=this.policy!=="cold", lease=this.policy==="lease";
    const f=this.fees;
    if(online) f.request++;
    if(lease) for(const [q,c] of this.live) {
      f.expiry++;
      if (t-c.last>Math.floor((q.cycle-2)/2)) this.evict(q,t-1);
    }
    this.bill.probe+=Number(this.live.size>0);
    this.bill.retain+=this.live.size;
    const hit=this.live.has(p);
    const eligible=online && p.gates<=this.cap && role!==this.ban;
    check(!hit || eligible,"inconsistent ban");
    if(!eligible) return [false,false];
    f.update++;
    let take=true;
    if(lease) {
      f.history++;
      const prior=this.history.get(p);
      take=!!prior && prior.job!==job && t-prior.at+3<p.cycle;
      this.history.set(p,{at:t,job});
    }
    if(hit) return [true,false];
    if(!take || (this.policy==="first" && this.occupied+p.gates>this.cap)) return [false,false];
    while (this.live.size && (this.policy==="one" || this.occupied+p.gates>this.cap)) {
      f.victim++;
      this.evict(this.live.keys().next().value,t);
    }
    return [false,true];
  }
  call(b,back,job,truth,frame) {
    const p=b.p, t=this.calls.length+1, id=this.id(p);
    if(this.trace) this.removed=[];
    const [hit,admit]=this.admit(p,b.role,t,job);
    const c=hit?this.live.get(p):this.install(p);
    const code=!hit?0:c.job===job?1:c.truth===truth?2:3;
    const usage=this.usage[b.role];
    ++usage[Number(back)];
    if(hit) ++usage[2*code+Number(back)];
    if(admit) {
      this.occupied+=p.gates;
      check(this.occupied<=this.cap,"over capacity");
      this.high=Math.max(this.high,this.occupied);
      c.start=t;
      ++this.bill.tag;
    }
    if(admit || hit) {
      c.job=job; c.truth=truth; c.last=t;
      this.live.delete(p);
      this.live.set(p,c);
    }
    const e=this.bill;
    ++e.binding;
    e.attach+=p.io;
    invoke(c,b,back,frame);
    e.gates+=p.gates;
    e.lane_return+=p.width;
    e.detach+=p.io;
    if(!hit && !admit) this.dispose(c);
    this.calls.push(p);
    this.hits.push(Number(hit));
    this.origin.push(code);
    if(this.trace) this.trace.push({t,job,id,role:b.role,back,hit,origin:code,admit,
      removed:this.removed,sites:this.occupied,bindings:[b.x,b.y],state:frame.slice()});
  }
  snapshot() {
    return {bill:{...this.bill},selection:{...this.fees},high:this.high,peak:this.peak,
      resident:[...this.live].map(([p,c])=>[this.id(p),c.start,c.last,c.job]),
      calls:this.calls.length,hits:this.hits.reduce((a,b)=>a+b,0),
      roles:Object.fromEntries(roles.map(k=>[k,this.usage[k].slice()]))};
  }
  finish() {
    if(this.trace) this.removed=[];
    for(const p of this.live.keys()) this.evict(p,this.calls.length);
    check(!this.occupied && !this.live.size,"not empty on exit");
    if(this.trace) this.trace.push({teardown:this.removed,sites:this.occupied});
    audit(this);
    return this.snapshot();
  }
}

// Reprice solely from the primitive words, the call tape and the closed
// retention intervals. The installation and policy implementations are unused.
function audit(s) {
  const n=s.calls.length, occupancy=new Int32Array(n+1), sites=new Int32Array(n+1);
  const paid=empty(), hits=Array(n).fill(0);
  let rent=0;
  const times=new Map();
  s.calls.forEach((p,i)=>{
    if(!times.has(p)) times.set(p,[]);
    times.get(p).push(i);
  });
  for (const [a,b,p] of s.intervals) {
    check(1<=a && a<=b && b<=n && s.calls[a-1]===p,"invalid lifetime");
    ++occupancy[a]; --occupancy[b];
    sites[a]+=p.word.length; sites[b]-=p.word.length;
    rent+=b-a;
    const seq=times.get(p);
    let lo=0,hi=seq.length;
    while(lo<hi) {
      const m=(lo+hi)>>1;
      if(seq[m]<a) lo=m+1; else hi=m;
    }
    for(let j=lo;j<seq.length && seq[j]<b;++j) ++hits[seq[j]];
  }
  paid.tag=s.intervals.length*2;
  let count=0,used=0;
  for(let i=0;i<n;++i) {
    count+=occupancy[i]; used+=sites[i];
    check(count>=0 && used>=0 && used<=s.cap,"invalid interval capacity");
    paid.probe+=Number(count>0);
    paid.retain+=count;
    const p=s.calls[i], total=p.a+p.b+p.s;
    check(hits[i]===s.hits[i],"unexplained hit");
    if(!hits[i]) {
      ++paid.description;
      paid.install+=p.word.length;
      paid.retire+=p.word.length;
      paid.validate+=p.word.length+total;
      const connections=p.word.reduce((a,g)=>a+g.length-1,total);
      paid.connect+=connections;
      paid.disconnect+=connections;
    }
    ++paid.binding;
    paid.attach+=p.a+p.b;
    paid.detach+=p.a+p.b;
    paid.gates+=p.word.length;
    paid.lane_return+=total;
  }
  check(rent===paid.retain,"rent disagrees");
  equal(s.bill,paid,"accounting audit");
}
module.exports={Shelf,sum,roles};
