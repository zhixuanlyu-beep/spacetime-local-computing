"use strict";

// A program is a list of X, CX or CCX involutions. Gate names here are
// their arity: [target], [control,target] or [c1,c2,target].
function check(ok,msg) { if (!ok) throw Error(msg); }

function device(width,word) {
  const ends=Array(width).fill(0), paths=ends.map(()=>[]);
  const slots=word.map((ports,g)=>{
    check(ports.length>=1 && ports.length<=3 && new Set(ports).size===ports.length,"gate arity");
    return ports.map(p=>{
      check(Number.isInteger(p) && p>=0 && p<width,"gate port");
      paths[p].push(g);
      return ends[p]++;
    });
  });
  // A schedule depends only on links. Each call still has to satisfy the
  // local preconditions. Duplicate predecessor edges belong to distinct lanes.
  function schedule(back,high) {
    const used=word.map(()=>false), order=[];
    const cursor=back ? ends.slice() : ends.map(()=>0);
    const start=high ? word.length-1 : 0;
    while (order.length<word.length) {
      let found=-1;
      for (let i=start;i>=0 && i<word.length;i+=high?-1:1) {
        if (!used[i] && word[i].every(p=>paths[p][cursor[p]-Number(back)]===i)) {
          found=i;
          break;
        }
      }
      check(found>=0,"no enabled event");
      used[found]=true;
      order.push(found);
      for (const p of word[found]) cursor[p]+=back?-1:1;
    }
    return order;
  }
  const schedules=new Map();
  function run(data,cursor,back=false,high=false) {
    check(data.length===width && cursor.length===width,"frame width");
    const key=2*Number(back)+Number(high);
    if (!schedules.has(key)) schedules.set(key,schedule(back,high));
    for (const g of schedules.get(key)) {
      const ports=word[g], places=slots[g];
      for (let i=0;i<ports.length;++i) {
        const p=ports[i];
        check(cursor[p]===places[i]+Number(back),"absent token");
        cursor[p]+=back?-1:1;
      }
      const [a,b,c]=ports;
      if (c!==undefined) data[c]^=data[a]&data[b];
      else if (b!==undefined) data[b]^=data[a];
      else data[a]^=1;
    }
    for (let i=0;i<width;++i) check(cursor[i]===(back?0:ends[i]),"missed path end");
    return word.length;
  }
  const start=back=>back ? ends.slice() : ends.map(()=>0);
  return {run,start,ends,word,width};
}

function* nativeWords() {
  const gs=[], xs=[0,1,2,3,4];
  for (const i of xs) gs.push([i]);
  for (const i of xs) for (const j of xs) if (i!==j) gs.push([i,j]);
  for (const i of xs) for (const j of xs) if (j>i)
    for (const k of xs) if (k!==i && k!==j) gs.push([i,j,k]);
  yield [];
  for (const g of gs) yield [g];
  for (const g of gs) for (const h of gs) yield [g,h];
}

function raw(word,direct) {
  return direct ? {y:4,word} : {y:5,word:[...word,[4,5],...word.slice().reverse()]};
}

// Compile target ^= b ^ c*a ^ c*b. Literal leaves 4 and 5 are
// constants; intermediate wire 4 has a distinct reference in the tree.
function selector(tree) {
  const word=[], nested=Array.isArray(tree) ? tree.findIndex(Array.isArray) : -1;
  const y=nested===-1?4:5;
  function product(target,...factors) {
    if (factors.includes(4)) return;
    const xs=factors.filter(x=>x!==5).map(x=>x===-1 ? 4 : x);
    word.push([...new Set(xs),target]);
  }
  function emit(t,target) {
    if (!Array.isArray(t)) { product(target,t); return; }
    const [c,a,b]=t;
    if (c===4 || c===5) product(target,c===4?b:a);
    else {
      product(target,b);
      product(target,c,a);
      product(target,c,b);
    }
  }
  if (nested<0) emit(tree,y);
  else {
    emit(tree[nested],4);
    const erase=word.slice().reverse();
    emit(tree.map((x,j)=>j===nested?-1:x),y);
    word.push(...erase);
  }
  return {y,word};
}

function extend({word,y}) {
  const z=y+1,w=y+2;
  return device(w+1,[...word,[y,1,z],[3,w],[z,y,w],[z,3,w]]);
}

module.exports={device,nativeWords,raw,selector,extend};
