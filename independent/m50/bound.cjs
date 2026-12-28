"use strict";
const {check}=require("./inputs.cjs");

// Calling a program at t can save one setup cycle iff the same word
// from its last use at a is retained in every slot a+1,...,t. Allocate
// the net possible saving over these slots and let every slot choose
// its own packing. This relaxes the requirement of uninterrupted use.
function lower(calls,cap) {
  const last=new Map(), offers=Array.from({length:calls.length},()=>[]);
  let cold=0, free=0;
  calls.forEach((p,t)=>{
    cold+=p.cycle+p.run;
    const a=last.get(p);
    last.set(p,t);
    if(a===undefined || p.gates>cap) return;
    const gap=t-a, value=p.cycle-gap-1;
    if(value<=0) return;
    free+=value;
    const q=Math.floor(value/gap), r=value%gap;
    for(let j=1;j<=gap;++j) {
      const v=q+Number(j<=r);
      if(v) offers[a+j].push([p.gates,v]);
    }
  });
  let saved=0;
  for(const bucket of offers) {
    if(!bucket.length) continue;
    const dp=new Int32Array(cap+1);
    for(const [size,v] of bucket) for(let j=cap;j>=size;--j)
      dp[j]=Math.max(dp[j],dp[j-size]+v);
    saved+=dp[cap];
  }
  check(saved<=free,"upper savings inconsistent");
  return {cold,noPacking:cold-free,lower:cold-saved};
}

// An optimal policy can drop a program immediately after its last useful
// invocation. Keeping an idle suffix only increases rent and cannot avoid
// a tag clear. Thus, only the current bit can change after a call.
function optimum(calls,cap) {
  const keys=Array.from(new Set(calls)), bits=new Map(), end=new Map();
  check(keys.length<=16,"exact oracle limited to whole tapes");
  keys.forEach((k,i)=>bits.set(k,1<<i));
  calls.forEach((p,t)=>end.set(p,t));
  const count=new Uint8Array(1<<keys.length), sites=new Uint16Array(count.length);
  for(let i=1;i<count.length;++i) {
    const j=i&(i-1), n=31-Math.clz32(i^j);
    count[i]=count[j]+1;
    sites[i]=sites[j]+keys[n].gates;
  }
  let dp=new Map([[0,0]]);
  for(let t=0;t<calls.length;++t) {
    const p=calls[t], bit=bits.get(p), next=new Map();
    function save(mask,price) {
      if (price<(next.get(mask)??Infinity)) next.set(mask,price);
    }
    for(const [mask,work] of dp) {
      const hit=!!(mask&bit);
      const before=work+p.run+count[mask]+Number(mask!==0)+(hit?0:p.cycle);
      save(mask&~bit,before+Number(hit)); // clear the old tag, if any
      if(end.get(p)>t && sites[mask|bit]<=cap)
        save(mask|bit,before+Number(!hit)); // new tag on a miss
    }
    dp=next;
  }
  check(dp.size===1 && dp.has(0),"hindsight teardown");
  return dp.get(0);
}

// Independent exhaustive transitions, including gratuitous early removal.
function brute(calls,cap) {
  const keys=Array.from(new Set(calls));
  check(keys.length<=4,"small control");
  let states=new Map([[0,0]]);
  const sizes=Array.from({length:1<<keys.length},(_,mask)=>
    keys.reduce((x,k,j)=>x+((mask>>j)&1)*k.gates,0));
  const ones=x=>x.toString(2).split("1").length-1;
  for(const p of calls) {
    const next=new Map(), bit=1<<keys.indexOf(p);
    for(const [before,total] of states) {
      for(let after=0;after<sizes.length;++after) {
        if(sizes[after]>cap || (after&~(before|bit))) continue;
        const fee=total+ones(before)+Number(!!before)+ones(before^after)
          +p.run+((bit&before)?0:p.cycle);
        if(fee<(next.get(after)??Infinity)) next.set(after,fee);
      }
    }
    states=next;
  }
  return Math.min(...Array.from(states,([m,c])=>c+ones(m)));
}

function verifySmall() {
  const types=[{gates:2,cycle:5,run:1},{gates:3,cycle:27,run:3},{gates:1,cycle:11,run:2}];
  let n=0;
  for(let size=0;size<=6;++size) for(let i=0;i<3**size;++i) {
    const calls=Array.from({length:size},(_,j)=>types[Math.floor(i/3**j)%3]);
    for(const cap of [0,1,2,3,4,5,6]) {
      const v=optimum(calls,cap), b=lower(calls,cap);
      check(v===brute(calls,cap) && v>=b.lower && v<=b.cold,"invalid offline result");
      ++n;
    }
  }
  return n;
}
module.exports={lower,optimum,brute,verifySmall};
