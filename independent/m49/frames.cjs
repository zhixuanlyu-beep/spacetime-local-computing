"use strict";

// The only operations on the live graph are the six IC interactions.
// Ports are (principal, auxiliary 1, auxiliary 2). Boundary cells use
// just auxiliary 1, so a port can never interact with its observer.
const E = 0, G = 1, D = 2;
const insist = (ok, msg) => { if (!ok) throw Error(msg); };
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
const digits = (x, n) => Array.from({length:n}, (_, i) => x >> (n-1-i) & 1);

function* catalog(m) {
  const xs = Array.from({length:m}, (_, i) => i);
  yield* xs;
  const h = [[G,0],[G,1],[G,2],[D,0],[D,1],[D,2]];
  for (const [g,p] of h)
    for (const i of xs) for (const j of xs) yield [g,p,i,j];
  for (const [g,p] of h) {
    for (const i of xs) for (const [k,s] of h)
      for (const j of xs) for (const l of xs) yield [g,p,i,[k,s,j,l]];
    for (const [k,s] of h) for (const i of xs)
      for (const j of xs) for (const l of xs) yield [g,p,[k,s,i,j],l];
  }
}

function menu(c, a, b, rep) {
  const inner = [G,0,a,b];
  return [G,1,c,rep === "S" ? inner : [G,0,inner,null]];
}

function countUses(t, uses) {
  if (t === null) return;
  if (Number.isInteger(t)) {
    if (t < uses.length) ++uses[t];
    return;
  }
  countUses(t[2], uses);
  countUses(t[3], uses);
}

class Wiring {
  constructor(rep, ports) {
    insist(rep === "S" || rep === "P", "encoding");
    this.rep = rep;
    this.n = ports;
    this.kind = Array(ports).fill(-1);
    this.w = Array(3*ports).fill(-1);
    this.inputs = [];
  }
  make(k) {
    const p = this.w.length;
    this.kind.push(k);
    this.w.push(-1,-1,-1);
    return p;
  }
  join(p,q) {
    insist(p !== q && this.w[p] === -1 && this.w[q] === -1, "wire reuse");
    this.w[p] = q;
    this.w[q] = p;
  }
  bare(bit) {
    const p = this.make(bit ? G : E);
    if (bit) this.join(p+1,p+2);
    return p;
  }
  literal(b = null) {
    const erase = this.make(E), sw = this.make(G);
    const bypass = this.rep === "S" ? null : this.bare(b);
    const core = this.make(G);
    let root = core;
    if (bypass === null) {
      this.join(core+1,sw);
    } else {
      this.join(core+1,bypass);
      this.join(core+2,sw);
      root = this.make(G);
      this.join(root+1,core);
    }
    this.join(sw+(b ? 1 : 2),erase);
    this.join(sw+(b ? 2 : 1),root+2);
    if (b === null) this.inputs.push([sw,bypass]);
    return root;
  }
  fan(value, n) {
    if (!n) {
      this.join(value,this.make(E));
      return [];
    }
    const out = [];
    while (out.length+1 < n) {
      const d = this.make(D);
      this.join(value,d);
      out.push(d+1);
      value = d+2;
    }
    return [...out,value];
  }
  tree(t, leaf) {
    if (t === null) return this.make(E);
    if (Number.isInteger(t)) return leaf(t);
    const [g,parent,a,b] = t, p = this.make(g);
    const [i,j] = [0,1,2].filter(k => k !== parent);
    this.join(p+i,this.tree(a,leaf));
    this.join(p+j,this.tree(b,leaf));
    return p+parent;
  }
  read(value) {
    const head = this.make(G);
    if (this.rep === "S") {
      this.join(head,value);
      return [head+2,head+1];
    }
    const top = this.make(G);
    this.join(head,top+2);
    this.join(top,value);
    return [head+2,head+1,top+1];
  }
  choose(test, yes, no) {
    const ports = this.read(test);
    if (ports.length === 3) this.join(ports.shift(),this.make(E));
    const choices = this.make(G);
    this.join(choices+1,yes);
    this.join(choices+2,no);
    this.join(choices,ports[0]);
    return ports[1];
  }
  xor(a,b) {
    const [left,right] = this.fan(b,2);
    return this.choose(a,this.choose(left,this.literal(0),this.literal(1)),right);
  }
  export(v, i, open) {
    let p = v;
    if (!open && this.rep === "P") {
      const [out,a,b] = this.read(v);
      this.join(a,this.make(E));
      this.join(b,this.make(E));
      p = out;
    } else if (!open) {
      p = this.choose(v,this.bare(1),this.bare(0));
    }
    this.join(3*i+1,p);
  }
  check() {
    for (let i=0; i<this.kind.length; ++i) {
      const k = this.kind[i];
      for (const s of k < 0 ? [1] : k === E ? [0] : [0,1,2]) {
        const p = 3*i+s, q = this.w[p];
        insist(q >= 0 && q !== p && this.w[q] === p,"open port");
      }
    }
    return this;
  }
}

// slot 4 means y only on direct interfaces. Otherwise it means constant 0.
function assemble(rep, direct, t, length, backward, open = false) {
  const n = direct ? 5 : 4;
  const uses = Array(n).fill(0);
  countUses(t,uses);
  if (length === 0) {
    const net = new Wiring(rep,5), banks = [];
    for (let j=0; j<5; ++j)
      banks.push(net.fan(net.literal(),j < 4 ? uses[j]+1 : direct ? uses[j] : 1));
    const x = banks.slice(0,4).map(b => b.shift());
    let y = net.tree(t,i => i < n ? banks[i].shift() : net.literal(i-n));
    if (!direct) y = net.xor(banks[4].shift(),y);
    insist(banks.every(b => !b.length),"isolated fan");
    [...x,y].forEach((v,i) => net.export(v,i,open));
    return net.check();
  }
  const net = new Wiring(rep,4*length+3);
  const tape = Array.from({length}, () => Array.from({length:4}, () => net.literal()));
  let y = net.literal(), z = net.literal(), w = net.literal();
  const address = Array(length);
  for (let j=0; j<length; ++j) {
    const i = backward ? length-1-j : j;
    const banks = tape[i].map((p,k) => net.fan(p,1+uses[k]+(k&1)));
    address[i] = banks.map(b => b.shift());
    const ys = net.fan(y,(direct ? uses[4] : 1)+(backward ? 2 : 0));
    banks.push(ys);
    let effect = net.tree(t,k => k<n ? banks[k].shift() : net.literal(k-n));
    if (!direct) effect = net.xor(ys.shift(),effect);
    let first, second, control;
    if (backward) {
      [y, first, second] = [effect,ys.shift(),ys.shift()];
      [z, control] = net.fan(z,2);
    } else {
      [y, first, second] = net.fan(effect,3);
    }
    z = net.xor(z,net.choose(first,banks[1].shift(),net.literal(0)));
    if (!backward) [z, control] = net.fan(z,2);
    w = net.xor(w,net.choose(control,second,banks[3].shift()));
    insist(banks.every(b => !b.length),"continuation fan");
  }
  [...address.flat(),y,z,w].forEach((v,i) => net.export(v,i,open));
  return net.check();
}

function reducedSources(rep, direct, t, bits) {
  const net = new Wiring(rep,1);
  const n = direct ? 5 : 4;
  let v = net.tree(t,i => net.literal(i < n ? bits[i] : i-n));
  if (!direct) v = net.xor(net.literal(bits[4]),v);
  net.export(v,0,true);
  return net.check();
}

// Signature follows every ordered port from a single named free wire.
// A second contact with the exterior or any disconnected garbage rejects
// a putative canonical frame, even if a final decoder would return a bit.
function components(kinds,wires,ports,live) {
  const touched = new Set(), frames = [];
  for (let h=0; h<ports; ++h) {
    const origin = 3*h+1;
    const ids = new Map(), cells = [], code = [];
    const rename = p => {
      if (p < 0) return -1;
      if (p === origin) return -2;
      const u = Math.floor(p/3);
      if (u < ports) return -3;
      if (!ids.has(u)) {
        ids.set(u,ids.size);
        cells.push(u);
        touched.add(u);
      }
      return 3*ids.get(u)+p%3;
    };
    code.push(rename(wires[origin]));
    for (const i of cells) {
      const kind = kinds[i];
      insist(kind >= 0,"contact with retired node");
      code.push(kind,rename(wires[i*3]));
      if (kind !== E) code.push(rename(wires[i*3+1]),rename(wires[i*3+2]));
    }
    frames.push(code.join(","));
  }
  return {frames,garbage:live-touched.size};
}

function makeReducer({steps,live:maximum}) {
  const capacity = maximum + 4*steps + 100;
  const kind = new Int8Array(capacity), links = new Int32Array(3*capacity);
  const active = new Int32Array(capacity);
  let next, head, tail;
  function pair(a,b) {
    links[a]=b;
    links[b]=a;
    if (a%3===0 && b%3===0) active[tail++]=a;
  }
  function fresh(k) {
    kind[next] = k;
    const p = 3*next++;
    links[p]=links[p+1]=links[p+2]=-1;
    return p;
  }
  function stitch(a,b) {
    if (links[a] === b) return false;
    pair(links[a],links[b]);
    return true;
  }
  return function reduce(net,bits,lifo=false,open=false) {
    insist(bits.length===net.inputs.length,"input width");
    next=net.kind.length;
    head=tail=0;
    kind.set(net.kind);
    links.set(net.w);
    const m=net.n;
    let work=0, alive=next-m, peak=alive;
    const finish = out => ({out,work,peak});
    if (peak > maximum) return finish("space");
    for (let i=0; i<bits.length; ++i) {
      if (bits[i]===0) continue;
      insist(bits[i]===1,"invalid bit");
      const [sel,spare] = net.inputs[i];
      const a=links[sel+1], b=links[sel+2];
      pair(sel+1,b); pair(sel+2,a);
      if (spare!==null) {
        kind[spare/3]=G;
        pair(spare+1,spare+2);
      }
    }
    for (let p=3*m; p<3*next; p+=3) {
      if (links[p]>p && links[p]%3===0) active[tail++]=p;
    }
    while (head<tail) {
      if (work===steps) return finish("steps");
      ++work;
      let p = lifo ? active[--tail] : active[head++];
      let q=links[p];
      if (kind[p/3]>kind[q/3]) [p,q]=[q,p];
      const a=kind[p/3], b=kind[q/3];
      insist(a>=0 && b>=0 && q%3===0 && p!==q && links[q]===p,"bad active pair");
      kind[p/3]=kind[q/3]=-2;
      if (a===b) {
        alive-=2;
        if (a!==E && (!stitch(p+1,q+(a===G ? 2:1)) || !stitch(p+2,q+(a===G ? 1:2))))
          return finish("cycle");
      } else if (a===E) {
        pair(links[q+1],fresh(E));
        pair(links[q+2],fresh(E));
      } else {
        alive+=2;
        peak=Math.max(peak,alive);
        if (peak>maximum) return finish("space");
        const l=fresh(D),r=fresh(D),u=fresh(G),v=fresh(G);
        pair(l+1,u+1); pair(l+2,v+1);
        pair(r+1,u+2); pair(r+2,v+2);
        pair(links[p+1],l); pair(links[p+2],r);
        pair(links[q+1],u); pair(links[q+2],v);
      }
    }
    insist(alive===next-m-2*work,"bad terminal accounting");
    if (open) return finish(components(kind,links,m,alive));
    if (alive!==m) return finish("garbage");
    const out=[];
    for (let i=0;i<m;++i) {
      const h=3*i+1, p=links[h];
      if (p<3*m || p%3!==0 || links[p]!==h) return finish("not an output");
      if (kind[p/3]===E) out.push(0);
      else if (kind[p/3]===G && links[p+1]===p+2 && links[p+2]===p+1) out.push(1);
      else return finish("decode");
    }
    return finish(out);
  };
}

function alphabet(rep, reduce) {
  return [0,1].map(b => {
    const net = new Wiring(rep,1);
    net.export(net.literal(b),0,true);
    return reduce(net.check(),[],false,true).out.frames[0];
  });
}

function judge(components, target, symbols) {
  if (typeof components==="string") return components;
  if (components.garbage) return "garbage";
  if (components.frames.slice(0,-1).some((v,j)=>v!==symbols[target[j]])) return "address";
  const v=components.frames.at(-1);
  return v===symbols[target.at(-1)] ? "canonical" :
    v===symbols[1-target.at(-1)] ? "flipped" : "other";
}

function openTest(rep, direct, tree, table, reduce, symbols) {
  const full = assemble(rep,direct,tree,0,false,true);
  const isolated = assemble(rep,direct,tree,0,false);
  const cases=[], price=[0,0,0];
  let mismatch = null;
  for (let i=0;i<32;++i) {
    const seed = digits(i,5), ideal=seed.slice();
    ideal[4] ^= table >> (i>>1) & 1;
    const short = reducedSources(rep,direct,tree,seed);
    let previous;
    for (const lifo of [false,true]) {
      const closed=reduce(isolated,seed,lifo);
      if (!same(closed.out,ideal)) {mismatch={i,lifo,actual:closed.out,ideal}; break;}
      price[0]+=closed.work;
      price[1]=Math.max(price[1],closed.work);
      price[2]=Math.max(price[2],closed.peak);
      const a=reduce(full,seed,lifo,true), b=reduce(short,[],lifo,true);
      const kind=judge(a.out,ideal,symbols);
      insist(kind===judge(b.out,[ideal[4]],symbols),"disagreement on factoring");
      if (previous) insist(same(previous,a.out),"different exposed outputs by order");
      previous=a.out;
      if (!lifo) cases.push([kind,a.out.frames?.at(-1) ?? ""]);
    }
    if (mismatch) break;
  }
  const mask=cases.reduce((s,[status],i)=>s+(status==="canonical" ? 0 : 2**i),0);
  return {price,cases,mask,mismatch};
}

function screen(panel,rep,direct,limits) {
  const reduce=makeReducer(limits), symbols=alphabet(rep,reduce);
  const chosen={}, shapes={}, codebook=[];
  function code(signature) {
    if (!(signature in shapes)) {
      shapes[signature]=codebook.length;
      codebook.push(signature);
    }
    return shapes[signature];
  }
  symbols.forEach(code);
  let id=0;
  for (const t of catalog(direct?7:6)) {
    const row=panel[++id-1];
    if (row[0]===null) continue;
    const entry=openTest(rep,direct,t,row[0],reduce,symbols);
    if (entry.mismatch) throw Error(JSON.stringify([id,t,entry.mismatch]));
    const [work,maximum,peak] = entry.price;
    insist(work===row[5][0]+row[6][0] && maximum===Math.max(row[5][1],row[6][1])
      && peak===Math.max(row[5][2],row[6][2]),"standalone bill "+id);
    const shapes=entry.cases.map(v=>code(v[1]));
    chosen[id]={truth:row[0],mask:entry.mask,shapes};
  }
  insist(id===panel.length,"candidate numbering");
  return {codebook,chosen};
}

module.exports={Wiring, catalog, assemble, menu, reducedSources, makeReducer, screen, same, digits, insist};
