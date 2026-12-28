"use strict";

const {Wiring,catalog,assemble,makeReducer,insist,digits,same} = require("./frames.cjs");
const {execution,seeds} = require("./validation.cjs");
const {archive,groups} = require("./run.cjs");

function* skeletons(k,slot=0) {
  if (!k) { yield slot; return; }
  for (const g of [1,2]) for (const p of [0,1,2]) {
    for (let l=0;l<k;++l) {
      for (const a of skeletons(l,slot)) for (const b of skeletons(k-1-l,slot+l+1))
        yield [g,p,a,b];
    }
  }
}

function mapTree(t,leaf) {
  return Array.isArray(t) ? [t[0],t[1],mapTree(t[2],leaf),mapTree(t[3],leaf)] : leaf(t);
}

// The truth value and the exported shape are tested using different nets.
// Codes: 0,1 canonical, 2,3 noncanonical, 4,5 unresolved open, -1 unreadable.
function kernel(t,width,direct,rep,reduce) {
  const n=width+Number(!direct);
  const symbols=[0,1].map(bit=>{
    const net=new Wiring(rep,1);
    net.export(net.literal(bit),0,true);
    return reduce(net.check(),[],false,true).out.frames[0];
  });
  const out=new Int8Array(1<<n);
  for (let i=0;i<out.length;++i) {
    const values=digits(i,n);
    function build(open) {
      const net=new Wiring(rep,1);
      let v=net.tree(t,j=>net.literal(values[j]));
      if (!direct) v=net.xor(net.literal(values[width]),v);
      net.export(v,0,open);
      return net.check();
    }
    const closed=build(false), exposed=build(true);
    let prior;
    for (const lifo of [false,true]) {
      const x=reduce(closed,[],lifo);
      let code=-1;
      if (Array.isArray(x.out)) {
        const b=x.out[0], y=reduce(exposed,[],lifo,true).out;
        code=b+(typeof y==="string" ? 4 :
          y.garbage===0 && y.frames[0]===symbols[b] ? 0 : 2);
      }
      if (lifo) insist(code===prior,"order disagreement");
      prior=code;
    }
    out[i]=prior;
  }
  return out;
}

function substitution(slots,direct) {
  const n=direct ? 5:4, rows=new Uint8Array(32);
  for (let i=0;i<32;++i) {
    let x=0;
    for (const j of slots) x=2*x+(j<n ? i>>(4-j)&1 : j-n);
    rows[i]=direct ? x : 2*x+(i&1);
  }
  return rows;
}

function classify(table,rows) {
  let truth=0, mask=0, unknown=false;
  for (let x=0;x<16;++x) {
    const a=table[rows[x*2]], b=table[rows[x*2+1]];
    if (a<0 || b<0 || !((a^b)&1)) return null;
    if (a>=4 || b>=4) unknown=true;
    truth|=(a&1)<<x;
    mask|=((a>>1&1) | (b&2))<<(2*x);
  }
  return {truth,mask:mask>>>0,unknown};
}

function calibrate(rep,direct,reduce,panel,sealed) {
  const lookup=new Map(), failures=new Map(sealed.noncanonical);
  let id=0, count=0;
  for (const t of catalog(direct?7:6)) {
    const binding=[];
    const s=mapTree(t,j=>binding.push(j)-1), key=JSON.stringify(s);
    if (!lookup.has(key)) lookup.set(key,kernel(s,binding.length,direct,rep,reduce));
    const run=classify(lookup.get(key),substitution(binding,direct));
    const truth=panel[id++][0];
    if (!run) { insist(truth===null,"miss "+id); continue; }
    insist(!run.unknown && truth===run.truth && run.mask===(failures.get(id)??0),"extra or changed "+id);
    count++;
  }
  insist(count===sealed.checked && id===panel.length,"calibration coverage");
  return {programs:id,accepted:count};
}

function support(truth) {
  let n=0;
  for (const d of [1,2,4,8]) {
    for (let x=0;x<16;++x) if ((truth>>x ^ truth>>(x^d))&1) { ++n; break; }
  }
  return n;
}

function population(rep,direct,reduce,replayMiss=null) {
  const m=direct?7:6, bindings=[];
  for (let i=0;i<m**4;++i) {
    const slots=Array.from({length:4},(_,j)=>Math.floor(i/m**(3-j))%m);
    bindings.push({slots,rows:substitution(slots,direct)});
  }
  let templates=0, programs=0, accepted=0, unknown=0, bad=0, missed=0;
  const masks={}, all=new Set(), passed=new Set(), lost=new Set();
  let witness=null;
  for (const skeleton of skeletons(3)) {
    ++templates;
    const table=kernel(skeleton,4,direct,rep,reduce);
    for (const {slots,rows} of bindings) {
      ++programs;
      const v=classify(table,rows);
      if (!v) continue;
      ++accepted;
      all.add(v.truth);
      if (v.unknown) { ++unknown; continue; }
      if (!v.mask) { passed.add(v.truth); continue; }
      ++bad;
      masks[v.mask]=(masks[v.mask]??0)+1;
      if (!(v.mask&3)) {
        ++missed;
        lost.add(v.truth);
        const item={program:programs,tree:mapTree(skeleton,j=>slots[j]),...v};
        if (!witness) witness=item;
        if (replayMiss) replayMiss(item);
      }
    }
  }
  insist(templates===1080 && programs===1080*m**4,"domain size");
  function histogram(set) {
    const counts=[0,0,0,0,0];
    for (const v of set) ++counts[support(v)];
    return counts;
  }
  return {programs,accepted,unknown,bad,missed,masks,witness,
          bySupport:{terminal:histogram(all),canonical:histogram(passed),missed:histogram(lost)}};
}

function minimum(masks) {
  const family=Array.from(new Set(masks));
  const tried=[];
  for (let depth=0;depth<=32;++depth) {
    let inspected=0, covers=0, first=null;
    const rows=[];
    function visit(start,bits) {
      if (rows.length===depth) {
        ++inspected;
        if (family.every(m=>(m&bits)!==0)) {
          ++covers;
          if (!first) first=rows.slice();
        }
        return;
      }
      for (let i=start;i<=32-depth+rows.length;++i) {
        rows.push(i);
        visit(i+1,bits|1<<i);
        rows.pop();
      }
    }
    visit(0,0);
    tried.push({inspected,covers});
    if (first) return {masks:family.length,first,tried};
  }
  throw Error("uncoverable");
}

function physical(rep,direct,reduce,cfg,tree,truth,mask) {
  const open=assemble(rep,direct,tree,0,false,true);
  const closed=assemble(rep,direct,tree,0,false);
  const symbols=[0,1].map(bit=>{
    const n=new Wiring(rep,1);
    n.export(n.literal(bit),0,true);
    return reduce(n.check(),[],false,true).out.frames[0];
  });
  let work=0, shape=0;
  for (let i=0;i<32;++i) {
    const input=digits(i,5), out=input.slice();
    out[4]^=truth>>(i>>1)&1;
    for (const lifo of [false,true]) {
      const standalone=reduce(closed,input,lifo), frames=reduce(open,input,lifo,true).out;
      insist(same(standalone.out,out),"physical standalone");
      work+=standalone.work;
      const hit=frames.garbage===0 && same(frames.frames,out.map(x=>symbols[x]));
      if (!hit) shape|=1<<i;
      insist(Number(!hit)===(mask>>i&1),"physical open classification");
    }
  }
  const one=seeds(Array.from({length:16},(_,i)=>[i])), several=seeds(cfg.addresses);
  const single=execution(rep,direct,tree,truth,one,reduce);
  const stream=execution(rep,direct,tree,truth,several,reduce);
  return {standalone:64,work,shape:shape>>>0,single,stream};
}

// For the S representation put a two-agent defective core on one branch
// of a four-level test. Every off-branch returns the input y unchanged.
function hideAt(row) {
  const y=row&1;
  let t=[1,1,4,[1,2,5+y,6]];
  for (let j=3;j>=0;--j) {
    const b=row>>(4-j)&1;
    t=[1,1,j,[1,0,b?t:4,b?4:t]];
  }
  return {tree:t,truth:y<<(row>>1),mask:(1<<row)>>>0};
}

function adversarial(cfg) {
  const reduce=makeReducer(cfg.limits), runs=[];
  for (let i=0;i<32;++i) {
    const {tree,truth,mask}=hideAt(i);
    const a=physical("S",true,reduce,cfg,tree,truth,mask);
    runs.push({row:i,truth,shape:a.shape,failed:a.single.mask,
      wrong:a.single.wrong,streamFailed:!!a.stream.first});
  }
  return runs;
}

function study(source,cfg,seals) {
  const panels={}, combined=[], base=[];
  for (const key of groups) {
    const rep=key.slice(-1), direct=key.startsWith("direct");
    const r=makeReducer(cfg.limits);
    panels[key]={calibration:calibrate(rep,direct,r,source["4/"+key].rows,seals[key])};
    base.push(...seals[key].noncanonical.map(([id,mask])=>mask));
  }
  for (const key of groups) {
    const rep=key.slice(-1), direct=key.startsWith("direct");
    const r=makeReducer(cfg.limits);
    const data=population(rep,direct,r), w=data.witness;
    const masks=Object.keys(data.masks).map(Number);
    combined.push(...masks);
    Object.assign(panels[key],data,{minimum:minimum(masks)});
    if (w) panels[key].replay=physical(rep,direct,r,cfg,w.tree,w.truth,w.mask);
  }
  return {base:minimum(base),panels,union:minimum(combined),adversarial:adversarial(cfg)};
}

if (require.main===module) {
  const cfg=require("./protocol.json");
  const actual=study(archive(cfg),cfg,require("./predictions.json"));
  require("node:assert/strict").deepStrictEqual(actual,require("./transfer-results.json"));
  console.log(JSON.stringify(actual,null,2));
}
module.exports={study,calibrate,physical,minimum,hideAt,population,adversarial};
