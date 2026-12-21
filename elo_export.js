// Esporta per l'app Results gli ELO e le posizioni in classifica calcolati dall'app ELO Rating.
// Usa lo stesso codice della pagina ELO (index.html), quindi i numeri sono identici a quelli dell'app.
// Classifica come nella vista predefinita dell'app: "Solo attivi" e minimo 5 incontri (o gare).
// Scrive risultati/data/elo.json. Si lancia con:  node elo_export.js
const fs = require("fs"), vm = require("vm");

const html = fs.readFileSync("index.html", "utf8");
const dataTxt = html.match(/<script type="application\/json" id="elo-data">([\s\S]*?)<\/script>/)[1];
let app = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map(m => m[1]).join("\n").trim();
// la pagina racchiude tutto il codice in un blocco { ... }: lo tolgo per poter usare le sue funzioni da qui
if (app.startsWith("{") && app.endsWith("}")) app = app.slice(1, -1);

// finta pagina: gli elementi rispondono a tutto senza fare nulla (non serve disegnare)
const valori = { att: { checked: true }, minm: { value: "5" }, ita: { checked: false }, q: { value: "" }, ord: { value: "elo" } };
const finto = () => new Proxy(function () {}, {
  get: (t, k) => k === Symbol.toPrimitive ? () => "" : k === "value" ? "" : k === "checked" ? false :
    k === "textContent" || k === "innerHTML" ? "" : k === "classList" || k === "style" || k === "dataset" ? finto() : finto(),
  set: () => true, apply: () => finto(),
});
const elemento = id => id === "elo-data" ? { textContent: dataTxt } : Object.assign(finto(), valori[id] || {});
const ctx = {
  console, Intl, Date, Math, JSON, Map, Set, Promise, setTimeout: () => 0, clearTimeout: () => 0, requestAnimationFrame: () => 0,
  localStorage: { getItem: () => null, setItem: () => {} },
  location: { hash: "", search: "", href: "" }, history: { replaceState() {}, pushState() {} },
  navigator: { userAgent: "node" }, matchMedia: () => ({ matches: false, addEventListener() {} }),
  addEventListener() {}, removeEventListener() {}, fetch: () => new Promise(() => {}),
};
ctx.window = ctx; ctx.self = ctx;
ctx.document = { getElementById: elemento, querySelector: () => finto(), querySelectorAll: () => [], createElement: () => finto(),
  addEventListener() {}, body: finto(), documentElement: finto(), title: "" };
vm.createContext(ctx);
try { vm.runInContext(app, ctx, { timeout: 120000 }); } catch (e) { console.log("(avvio pagina ELO:", String(e.message).slice(0, 200), ")"); }
ctx.__RAW = dataTxt;
vm.runInContext(`if(!DATA){DATA=JSON.parse(__RAW)}`, ctx);

const out = vm.runInContext(`(()=>{
  const out={generated:DATA.generated,sports:{}};
  for(const sp of Object.keys(DATA.sports)){
    try{
      sport=sp;const c=compute(sp);if(!c||!c.byPool)continue;
      const d=DATA.sports[sp],A=d.athletes,isA=s=>s.last>=dAgo(REF(),365);
      const nome=p=>{try{return typeof fullPool==="function"?fullPool(sp,d.pools[p]):d.pools[p]}catch(e){return d.pools[p]}};
      const pools=d.pools.map((_,p)=>nome(p)),a={};
      c.byPool.forEach((L,p)=>{
        if(!L)return;const el=[...L].sort((x,y)=>y.r-x.r).filter(s=>s.n>=5&&isA(s)),tot=el.length,pos=new Map(el.map((s,i)=>[s,i+1]));
        for(const s of L){const at=A[s.a];if(!at)continue;const k=at[0]+"|"+at[1];
          (a[k]=a[k]||[]).push([p,Math.round(s.r),pos.get(s)||0,tot,s.n>=1e8?0:s.n])}
      });
      out.sports[sp]={pools,a};
    }catch(e){console.log("ELO "+sp+": "+e.message)}
  }
  return out})()`, ctx);

fs.mkdirSync("risultati/data", { recursive: true });
fs.writeFileSync("risultati/data/elo.json", JSON.stringify(out));
console.log("elo.json: " + Object.entries(out.sports).map(([k, v]) => k + " " + Object.keys(v.a).length).join(", "));
