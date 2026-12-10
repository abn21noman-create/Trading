// Usage: node research/eval_qx_csv.js qx_candles.csv [more.csv ...]
// The extension's "ক্যান্ডেল CSV" export → shipped model checked on every candle (only past data each time) → accuracy by level.
// Same logic as the in-browser 🧪 self-check (content.js evalTick).
const fs=require("fs"); const C=require(__dirname+"/../extension/core.js"); global.window=global; require(__dirname+"/../extension/model.js"); const M=globalThis.QXModel;
const L=M.levels; const rows={};
for (const f of process.argv.slice(2)) {
  const lines=fs.readFileSync(f,"utf8").trim().split("\n").slice(1);
  for (const ln of lines){const [ts,sym,o,h,l,c]=ln.split(","); const t=Date.parse(ts.replace(" ","T")+"Z")/1000;
    (rows[sym]=rows[sym]||new Map()).set(t,{t,o:+o,h:+h,l:+l,c:+c});}
}
const B={all:[0,0],c5:[0,0],c2:[0,0],c1:[0,0],c05:[0,0]}; let per={};
for (const sym of Object.keys(rows)){
  const cs=[...rows[sym].values()].sort((a,b)=>a.t-b.t);
  let seg=[]; const segs=[];
  for(const x of cs){ if(seg.length && x.t-seg[seg.length-1].t!==60){segs.push(seg);seg=[];} seg.push(x);} segs.push(seg);
  for(const s of segs) for(let i=149;i<s.length-1;i++){
    const a=C.analyze(s.slice(Math.max(0,i-599),i+1),M,{}); if(!a) continue;
    const nx=s[i+1]; if(nx.c===nx.o) continue; const hit=(nx.c>nx.o)===(a.dir>0)?1:0;
    const add=k=>{B[k][0]++;B[k][1]+=hit}; add("all"); for(const k of ["c5","c2","c1","c05"]) if(a.conf>=L[k]) add(k);
    per[sym]=per[sym]||[0,0]; per[sym][0]++; per[sym][1]+=hit;
  }
}
for(const k in B) console.log(k.padEnd(4), B[k][0], B[k][0]?(100*B[k][1]/B[k][0]).toFixed(1)+"%":"-");
console.log(per);
