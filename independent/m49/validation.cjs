"use strict";

const {catalog, assemble, menu, makeReducer, same, digits, insist} = require("./frames.cjs");

function expected(input,f) {
  const triple=input.length-3;
  let [y,z,w]=input.slice(triple);
  for (let i=0;i<triple;i+=4) {
    const n=8*input[i]+4*input[i+1]+2*input[i+2]+input[i+3];
    y ^= f >> n & 1;
    z ^= y & input[i+1];
    w ^= z ? y : input[i+3];
  }
  return [...input.slice(0,triple),y,z,w];
}

function seeds(tapes) {
  return tapes.flatMap(tape=>{
    const bits=tape.flatMap(n=>digits(n,4));
    return Array.from({length:8},(_,v)=>bits.concat(digits(v,3)));
  });
}

function execution(rep,direct,t,f,batch,reduce) {
  const len=(batch[0].length-3)/4;
  const a=assemble(rep,direct,t,len,false);
  const b=assemble(rep,direct,t,len,true);
  const out={checks:0,wrong:0,missing:0,badReturn:0,forward:0,reverse:0,peak:0,first:null};
  let badMask=0;
  for (let i=0;i<batch.length;++i) {
    const input=batch[i], wanted=expected(input,f);
    for (const lifo of [false,true]) {
      const go=reduce(a,input,lifo);
      const undo=Array.isArray(go.out) ? reduce(b,go.out,!lifo) : null;
      out.checks++;
      out.forward+=go.work;
      out.reverse+=undo?.work ?? 0;
      out.peak=Math.max(out.peak,go.peak,undo?.peak ?? 0);
      const correct=same(go.out,wanted), restored=!!undo && same(undo.out,input);
      if (!correct) out.wrong++;
      if (!undo) out.missing++;
      else if (!restored) out.badReturn++;
      if (!correct || !restored) {
        if (len===1) badMask |= (1 << (i>>2));
        if (!out.first) out.first={i,lifo,input,wanted,actual:go.out,returned:undo?.out ?? null};
      }
    }
  }
  if (len===1) out.mask=badMask>>>0;
  return out;
}

function standalone(rep,direct,t,f,reduce) {
  const net=assemble(rep,direct,t,0,false);
  let ok=true;
  for (let i=0;i<32;++i) {
    const row=digits(i,5), target=row.slice();
    target[4]^=f >> (i>>1) & 1;
    for (const lifo of [false,true]) {
      const result=reduce(net,row,lifo);
      if (!same(result.out,target)) ok=false;
    }
  }
  return ok;
}

function test(rep,direct,panel,cfg,first=1,last=Infinity) {
  const reduce=makeReducer(cfg.limits);
  const one=seeds(Array.from({length:16},(_,i)=>[i]));
  const several=seeds(cfg.addresses);
  const entries={};
  let i=0;
  const zero=4+Number(direct);
  for (const t of catalog(zero+2)) {
    if (++i<first) continue;
    if (i>last) break;
    const f=panel[i-1][0];
    if (f===null) continue;
    const single=execution(rep,direct,t,f,one,reduce);
    const stream=execution(rep,direct,t,f,several,reduce);
    const data=entries[i]={f,single,stream};
    if (single.first || stream.first) {
      const repair=menu(t,zero+1,zero,rep);
      const isolated=standalone(rep,direct,repair,f,reduce);
      const a=execution(rep,direct,repair,f,one,reduce);
      const b=execution(rep,direct,repair,f,several,reduce);
      data.repair={isolated,single:a,stream:b,fixed:isolated && !a.first && !b.first};
    }
  }
  return entries;
}

function summarize(entries,predictions) {
  const bad = new Map(predictions.noncanonical);
  insist(predictions.checked===Object.keys(entries).length,"coverage");
  const result={candidates:0,singleFails:[],streamFails:[],repaired:[],falseAccept:[],falseReject:[],
    firstDifference:[],sameRowMask:0,single:{},stream:{},singleExample:null,streamExample:null};
  for (const [ident,record] of Object.entries(entries)) {
    const i=Number(ident);
    const a=record.single,b=record.stream;
    result.candidates++;
    if (a.first) result.singleFails.push(i);
    if (b.first) result.streamFails.push(i);
    if (record.repair?.fixed) result.repaired.push(i);
    if (!bad.has(i) && (a.first||b.first)) result.falseAccept.push(i);
    if (bad.has(i) && !a.first && !b.first) result.falseReject.push(i);
    if ((bad.get(i) ?? 0)===a.mask) result.sameRowMask++;
    if (Boolean(a.first)!==Boolean(b.first)) result.firstDifference.push(i);
    for (const k of ["single","stream"]) {
      const row=record[k], sums=result[k];
      if (row.first && !result[k+"Example"]) result[k+"Example"]={id:i,...row.first};
      for (const m of ["checks","wrong","missing","badReturn","forward","reverse"]) {
        sums[m]=(sums[m]??0)+row[m];
      }
      sums.peak=Math.max(sums.peak??0,row.peak);
    }
  }
  return result;
}

module.exports={test, summarize, seeds, expected, execution};
