#!/usr/bin/env python3
"""build_my_threads_page.py -- draw "My Threads.html": the maker's whole thread stash on one page.

THE FLOW IN PLAIN WORDS
  * Reads thread_colors_photo.json (every thread she owns: photo estimates + anything she added by
    hand, with duplicates flagged "hidden") and writes "My Threads.html" next to it.
  * The page is ONE self-contained file (no internet, no server): double-click it. It shows each
    thread as a color swatch with its id, name, label number, which canvas mesh it suits and where
    the color came from, grouped by brand with pearl first, with counts. Duplicates are tucked
    into a folded "Hidden" section.
  * A web page opened from a file cannot save files. So its buttons ("Duplicate / hide", "Restore",
    "Add a thread") only remember changes in the browser, then show "N changes not saved" with a
    "Copy for Claude" button. She pastes that line to Claude, who runs add_thread.py and rebuilds.
    (Same idea as the Design Library page.)

Run (any time, safe to repeat):
    ~/.venvs/needlepoint/bin/python3 -m tools.threads.build_my_threads_page [--dir PATH]
"""
import argparse
import datetime as dt
import json
import sys
from pathlib import Path

from tools import paths
from tools.threads.thread_extras import KIND_LABEL


def build(d=None):
    d = Path(d) if d else paths.threads_dir()
    threads = json.loads((d / "thread_colors_photo.json").read_text())
    slim = [{k: t.get(k) for k in ("id", "kind", "name", "label", "hex", "mesh", "source", "palette", "hidden", "extra")}
            for t in threads]
    data = {"threads": slim, "order": list(KIND_LABEL), "labels": KIND_LABEL,
            "generated": dt.datetime.now().strftime("%Y-%m-%d %H:%M")}
    blob = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    out = d / "My Threads.html"
    out.write_text(TEMPLATE.replace("__DATA__", blob))
    return out


TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>My Threads</title>
<link rel="icon" type="image/svg+xml" href="data:image/svg+xml,%3Csvg%20xmlns%3D%22http%3A//www.w3.org/2000/svg%22%20viewBox%3D%220%200%2064%2064%22%3E%3Crect%20width%3D%2264%22%20height%3D%2264%22%20rx%3D%2214%22%20fill%3D%22%238a3b22%22/%3E%3Cpath%20d%3D%22M14%2050%20C%206%2040%2C%2018%2030%2C%2026%2038%20S%2040%2050%2C%2034%2056%22%20fill%3D%22none%22%20stroke%3D%22%23f2c14e%22%20stroke-width%3D%223.5%22%20stroke-linecap%3D%22round%22/%3E%3C/svg%3E">
<style>
:root{
  --bg:#faf5ec; --card:#fffdf8; --ink:#3a2e28; --muted:#65564b; --line:#e4d9c8;
  --accent:#8f4326; --chip:#efe6d6; --mesh-bg:#ebe4d8; --mesh-ink:#45392f;
  --ok-bg:#e1eed8; --ok-ink:#274d1c; --warn-bg:#fff0c9; --warn-ink:#5c4300; --focus:#1d5fa8;
}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.45 -apple-system,BlinkMacSystemFont,"Segoe UI",Helvetica,Arial,sans-serif}
header,main,footer{max-width:1300px;margin:0 auto;padding-left:28px;padding-right:28px}
header{padding-top:26px;padding-bottom:6px}
h1{font:600 32px/1.15 Georgia,"Iowan Old Style",serif;margin:0 0 6px}
.sub{color:var(--muted);margin:0 0 14px;max-width:72ch}
.total{font-weight:700;color:#6a2a10}
.controls{display:flex;flex-wrap:wrap;gap:10px 14px;align-items:center;margin:10px 0 6px}
.search{flex:1 1 240px;max-width:360px;padding:10px 14px;border:1.5px solid var(--line);border-radius:999px;background:#fff;font:inherit;color:var(--ink)}
button,input,select,summary{font:inherit}
button:focus-visible,input:focus-visible,select:focus-visible,summary:focus-visible{outline:3px solid var(--focus);outline-offset:2px}
.btn{border:1.5px solid var(--line);background:#fff;color:var(--ink);border-radius:8px;padding:5px 11px;font-size:14px;cursor:pointer}
.btn:hover{border-color:var(--accent);color:var(--accent)}
.btn.primary{background:var(--accent);color:#fff;border-color:var(--accent)}
.btn.primary:hover{color:#fff;filter:brightness(1.1)}
.addbox{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:0;margin:8px 0 0}
.addbox>summary{cursor:pointer;padding:10px 16px;font-weight:600;color:#6a2a10}
.addform{display:flex;flex-wrap:wrap;gap:12px 16px;align-items:flex-end;padding:4px 16px 16px}
.addform label{display:flex;flex-direction:column;gap:4px;font-size:14px;color:var(--muted)}
.addform input[type=text],.addform select{padding:8px 10px;border:1.5px solid var(--line);border-radius:8px;background:#fff;color:var(--ink);min-width:150px}
.addform input[type=color]{width:46px;height:40px;padding:2px;border:1.5px solid var(--line);border-radius:8px;background:#fff}
.addform .hexrow{display:flex;gap:8px;align-items:center}
.addform .hexrow input[type=text]{min-width:0;width:104px;font-family:ui-monospace,Menlo,monospace}
.meshrow{display:flex;gap:14px;align-items:center;height:40px;color:var(--ink)}
.meshrow label{flex-direction:row;align-items:center;gap:6px;color:var(--ink);font-size:15px}
.formerr{color:#9a2a10;font-size:14px;flex-basis:100%;min-height:1em}
h2{font:600 22px Georgia,serif;margin:30px 0 2px;display:flex;align-items:baseline;gap:10px;flex-wrap:wrap}
h2 .n{font:400 15px -apple-system,Segoe UI,sans-serif;color:var(--muted)}
.fam{font:600 12px -apple-system,Segoe UI,sans-serif;text-transform:uppercase;letter-spacing:.06em;color:var(--muted);margin:26px 0 -18px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(175px,1fr));gap:14px;margin-top:10px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;box-shadow:0 1px 3px rgba(80,55,30,.08);overflow:hidden;display:flex;flex-direction:column}
.card.pending{border:2px dashed var(--accent)}
.sw{height:66px;position:relative;display:flex;border-bottom:1px solid rgba(0,0,0,.12)}
.sw .bar{flex:0 0 auto;height:100%}
.sw.metal::after{content:"";position:absolute;inset:0;background:linear-gradient(115deg,rgba(255,255,255,0) 18%,rgba(255,255,255,.55) 34%,rgba(255,255,255,0) 48%,rgba(255,255,255,0) 62%,rgba(255,255,255,.35) 76%,rgba(255,255,255,0) 90%)}
.sw .mtag{position:absolute;right:6px;bottom:5px;z-index:1;background:rgba(40,30,25,.78);color:#fff;font-size:11px;padding:1px 7px;border-radius:999px;letter-spacing:.03em}
.body{padding:8px 11px 4px}
.top{display:flex;justify-content:space-between;align-items:baseline;gap:6px}
.id{font:700 15px ui-monospace,Menlo,monospace;color:#6a2a10}
.hex{font:12px ui-monospace,Menlo,monospace;color:var(--muted)}
.nm{font:600 16px/1.25 Georgia,serif;margin:2px 0 4px;word-break:break-word}
.tags{display:flex;flex-wrap:wrap;gap:5px;padding:0 11px 8px}
.t{font-size:12px;padding:1px 8px;border-radius:999px;background:var(--mesh-bg);color:var(--mesh-ink);white-space:nowrap}
.t.lbl{background:#dfe8f3;color:#1d3a5c}
.t.ok{background:var(--ok-bg);color:var(--ok-ink);font-weight:600}
.t.unk{background:var(--warn-bg);color:var(--warn-ink)}
.t.est{background:#f2e9dc;color:#5b4a3c}
.t.pend{background:var(--warn-bg);color:var(--warn-ink);font-weight:600}
.act{padding:0 11px 10px;margin-top:auto;display:flex;gap:6px}
.card.isHidden{background:#f1ebe1}
.card.isHidden .sw{filter:grayscale(.7);opacity:.7}
details.hid{margin-top:34px}
details.hid>summary{cursor:pointer;font:600 20px Georgia,serif;color:var(--muted)}
.empty{color:var(--muted);padding:26px 0}
footer{padding-top:8px;padding-bottom:110px;color:var(--muted);font-size:14px}
code{background:#efe6d6;padding:1px 6px;border-radius:5px;font-size:13px}
.savebar{position:fixed;left:0;right:0;bottom:0;background:#3a2e28;color:#fff;padding:12px 20px;display:none;gap:12px;align-items:center;justify-content:center;flex-wrap:wrap;z-index:5;box-shadow:0 -2px 10px rgba(0,0,0,.25)}
.savebar.on{display:flex}
.savebar .btn{border-color:#fff}
.savebar .btn.ghost{background:transparent;color:#fff}
.fallback{display:none;position:fixed;left:50%;bottom:74px;transform:translateX(-50%);width:min(680px,94vw);background:#fff;color:var(--ink);border:2px solid var(--accent);border-radius:12px;padding:12px 14px;z-index:8;box-shadow:0 4px 18px rgba(0,0,0,.3)}
.fallback.on{display:block}
.fallback textarea{width:100%;height:84px;font:14px ui-monospace,Menlo,monospace;padding:8px;border:1.5px solid var(--line);border-radius:8px}
.toast{position:fixed;left:50%;top:18px;transform:translateX(-50%);background:#274d1c;color:#fff;padding:8px 18px;border-radius:999px;display:none;z-index:9}
@media (max-width:640px){header,main,footer{padding-left:14px;padding-right:14px}h1{font-size:27px}.grid{grid-template-columns:repeat(2,1fr);gap:10px}}
</style>
</head>
<body>
<header>
  <h1>My Threads</h1>
  <p class="sub"><span class="total" id="total"></span> Pearl first. Colors marked <b>photo estimate</b> were read off store photos, so treat them as a starting point until the real skeins are scanned. Use <b>Duplicate / hide</b> on repeats, or add a new thread below; then press <b>Copy for Claude</b> and paste it to Claude.</p>
  <div class="controls">
    <input id="q" class="search" type="search" placeholder="Search by name, id, color or brand" aria-label="Search threads">
  </div>
  <details class="addbox" id="addbox">
    <summary>Add a thread</summary>
    <form class="addform" id="addform" autocomplete="off">
      <label>Brand / kind <select id="f_kind"></select></label>
      <label>Color name <input type="text" id="f_name" placeholder="sky blue" maxlength="60"></label>
      <label>Color <span class="hexrow"><input type="color" id="f_pick" value="#7aa7d1" aria-label="Pick a color"><input type="text" id="f_hex" value="#7AA7D1" maxlength="7" aria-label="Hex color"></span></label>
      <label>Canvas mesh <span class="meshrow"><label><input type="checkbox" id="f_m13" value="13"> 13</label><label><input type="checkbox" id="f_m18" value="18"> 18</label></span></label>
      <label>Label number (optional) <input type="text" id="f_label" maxlength="12" style="min-width:110px;width:120px"></label>
      <button type="submit" class="btn primary">Add to my list</button>
      <div class="formerr" id="formerr" role="alert"></div>
    </form>
  </details>
</header>
<main id="main"></main>
<footer>Generated <span id="gen"></span>. Claude rebuilds this page with <code>~/.venvs/needlepoint/bin/python3 -m tools.threads.build_my_threads_page</code>; changes here stay in this browser until Claude saves them.</footer>
<div class="savebar" id="bar" role="status"><span id="barmsg"></span><button class="btn primary" id="copychg">Copy for Claude</button><button class="btn ghost" id="undo">Undo changes</button></div>
<div class="fallback" id="fb"><p style="margin:0 0 6px">Copy did not work here. Select this line, copy it, and paste it to Claude:</p><textarea id="fbta" readonly></textarea><button class="btn" id="fbclose" style="margin-top:6px">Close</button></div>
<div class="toast" id="toast" role="status"></div>
<script>
const DATA = __DATA__;
const KEY = "mythreads_overrides_v1";
const $ = s => document.querySelector(s);
const esc = s => String(s==null?"":s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
let mem = {hide:[],unhide:[],adds:[]};
function load(){ try{ const v=localStorage.getItem(KEY); if(v) return Object.assign({hide:[],unhide:[],adds:[]},JSON.parse(v)); }catch(e){ return mem; } return {hide:[],unhide:[],adds:[]}; }
function save(){ mem=ov; try{ localStorage.setItem(KEY,JSON.stringify(ov)); }catch(e){} }
let ov = load();
const byId = Object.fromEntries(DATA.threads.map(t=>[t.id,t]));
// The saved page wins: drop remembered changes the page already reflects.
(function(){
  const sig = t => (t.kind+"|"+t.name.toLowerCase()+"|"+(t.hex||"").toUpperCase());
  const have = new Set(DATA.threads.map(sig));
  ov.hide = ov.hide.filter(i=>byId[i] && !byId[i].hidden);
  ov.unhide = ov.unhide.filter(i=>byId[i] && byId[i].hidden);
  ov.adds = ov.adds.filter(a=>!have.has(sig(a)));
  save();
})();
const hidden = t => (t.hidden && !ov.unhide.includes(t.id)) || ov.hide.includes(t.id);
const KINDS = DATA.order.slice();
DATA.threads.forEach(t=>{ if(!KINDS.includes(t.kind)) KINDS.push(t.kind); });
const kindLabel = k => DATA.labels[k] || k.replace(/_/g," ");
const isFloss = k => /floss/.test(k);
let q = "";

function meshTag(m){
  if(!m||!m.length) return `<span class="t unk">mesh ?</span>`;
  return `<span class="t ok">${m.length===1 ? m[0]+" only" : m.join(" + ")}</span>`;
}
function srcTag(t){
  const s=(t.source||"");
  if(/^product photo/.test(s)) return `<span class="t est">photo estimate</span>`;
  return `<span class="t est">${esc(s||"typed")}</span>`;
}
function swatch(t){
  if(t.palette && t.palette.length){
    const tot=t.palette.reduce((a,p)=>a+p.share,0);
    return `<div class="sw" role="img" aria-label="variegated: ${t.palette.map(p=>p.hex).join(", ")}">${t.palette.map(p=>`<span class="bar" style="width:${(100*p.share/tot).toFixed(1)}%;background:${p.hex}"></span>`).join("")}<span class="mtag">variegated</span></div>`;
  }
  const metal = t.kind==="artiste_metallic";
  return `<div class="sw${metal?" metal":""}" style="background:${t.hex||"#ddd"}" role="img" aria-label="color ${esc(t.hex)}">${metal?`<span class="mtag">metallic</span>`:""}</div>`;
}
function card(t,mode){   // mode: "vis" | "hid" | "new"
  const pend = mode==="new";
  const pendHide = ov.hide.includes(t.id), pendRestore = ov.unhide.includes(t.id);
  let tags = `${meshTag(t.mesh)}${srcTag(t)}`;
  if(t.label) tags = `<span class="t lbl">label ${esc(t.label)}</span>`+tags;
  if(pend) tags += `<span class="t pend">not saved yet</span>`;
  if(pendHide) tags += `<span class="t pend">hide not saved yet</span>`;
  if(pendRestore) tags += `<span class="t pend">restore not saved yet</span>`;
  let act;
  if(pend) act = `<button class="btn" data-act="rmadd" data-i="${t._i}">Remove</button>`;
  else if(mode==="hid") act = `<button class="btn" data-act="restore" data-id="${t.id}">Restore</button>`;
  else act = `<button class="btn" data-act="hide" data-id="${t.id}">Duplicate / hide</button>`;
  const hexline = t.palette ? t.palette.map(p=>p.hex).slice(0,2).join(" ") : (t.hex||"");
  return `<article class="card${pend?" pending":""}${mode==="hid"?" isHidden":""}">${swatch(t)}
    <div class="body"><div class="top"><span class="id">${esc(t.id)}</span><span class="hex">${esc(hexline)}</span></div><div class="nm">${esc(t.name)}</div></div>
    <div class="tags">${tags}</div><div class="act">${act}</div></article>`;
}
function match(t){
  if(!q) return true;
  const s=[t.id,t.name,t.label,t.hex,kindLabel(t.kind),(t.palette||[]).map(p=>p.hex).join(" ")].join(" ").toLowerCase();
  return q.split(/\s+/).every(w=>s.includes(w));
}
function render(){
  const adds = ov.adds.map((a,i)=>({id:"new",kind:a.kind,name:a.name,hex:a.hex,mesh:a.mesh,label:a.label,source:"typed",_i:i,_new:true}));
  const vis = DATA.threads.filter(t=>!hidden(t));
  const hid = DATA.threads.filter(hidden);
  $("#total").textContent = `${vis.length+adds.length} threads in the stash` + (hid.length?` (${hid.length} hidden as duplicates).`:".");
  let h="", lastFam=null;
  for(const k of KINDS){
    const L = vis.filter(t=>t.kind===k).filter(match).map(t=>({t,m:"vis"}))
      .concat(adds.filter(a=>a.kind===k).filter(match).map(t=>({t,m:"new"})));
    const all = vis.filter(t=>t.kind===k).length + adds.filter(a=>a.kind===k).length;
    if(!all) continue;
    const fam = isFloss(k) ? "Floss" : "Pearl cotton and specialty";
    if(fam!==lastFam){ h+=`<div class="fam">${fam}</div>`; lastFam=fam; }
    const shown = L.length===all ? `${all} thread${all>1?"s":""}` : `${L.length} of ${all} shown`;
    if(!L.length) continue;
    const note = k==="artiste_variegated" ? " &middot; stripes show each color's share" : "";
    h+=`<section><h2>${esc(kindLabel(k))} <span class="n">${shown}${note}</span></h2><div class="grid">${L.map(x=>card(x.t,x.m)).join("")}</div></section>`;
  }
  if(!h) h=`<p class="empty">No threads match. Clear the search box.</p>`;
  const H = hid.filter(match);
  if(hid.length){
    h+=`<details class="hid"${q&&H.length?" open":""}><summary>Hidden (duplicates) &middot; ${hid.length}</summary>${H.length?`<div class="grid">${H.map(t=>card(t,"hid")).join("")}</div>`:`<p class="empty">None match the search.</p>`}</details>`;
  }
  $("#main").innerHTML=h;
  renderBar();
}
function nat(a,b){ return a.localeCompare(b,undefined,{numeric:true}); }
function line(){
  const parts=[];
  if(ov.hide.length) parts.push("hide "+ov.hide.slice().sort(nat).join(", "));
  if(ov.unhide.length) parts.push("unhide "+ov.unhide.slice().sort(nat).join(", "));
  ov.adds.forEach(a=>{
    let s=`add ${kindLabel(a.kind)} "${a.name.replace(/"/g,"'")}" ${a.hex}`;
    if(a.mesh&&a.mesh.length) s+=" mesh "+a.mesh.join(" ");
    if(a.label) s+=" label "+a.label;
    parts.push(s);
  });
  return "Update my threads: "+parts.join("; ");
}
function count(){ return ov.hide.length+ov.unhide.length+ov.adds.length; }
function renderBar(){
  const n=count(), bar=$("#bar");
  if(!n){ bar.classList.remove("on"); $("#fb").classList.remove("on"); return; }
  $("#barmsg").textContent=`${n} change${n>1?"s":""} not saved.`;
  bar.classList.add("on");
}
function toast(m){ const t=$("#toast"); t.textContent=m; t.style.display="block"; setTimeout(()=>t.style.display="none",2200); }
function showFallback(txt){ const ta=$("#fbta"); ta.value=txt; $("#fb").classList.add("on"); ta.focus(); ta.select(); }
function copyText(txt,msg){
  const ok=()=>toast(msg);
  const legacy=()=>{
    const ta=document.createElement("textarea"); ta.value=txt; ta.setAttribute("readonly",""); ta.style.cssText="position:fixed;top:0;left:0;opacity:0";
    document.body.appendChild(ta); ta.select(); let good=false; try{ good=document.execCommand("copy"); }catch(e){} ta.remove();
    good ? ok() : showFallback(txt);
  };
  try{ if(navigator.clipboard&&navigator.clipboard.writeText){ navigator.clipboard.writeText(txt).then(ok,legacy); } else legacy(); }catch(e){ legacy(); }
}
document.addEventListener("click",e=>{
  const b=e.target.closest("[data-act]"); if(!b) return;
  const id=b.dataset.id, a=b.dataset.act;
  if(a==="hide"){ if(ov.unhide.includes(id)) ov.unhide=ov.unhide.filter(x=>x!==id); else if(!ov.hide.includes(id)) ov.hide.push(id); }
  else if(a==="restore"){ if(ov.hide.includes(id)) ov.hide=ov.hide.filter(x=>x!==id); else if(!ov.unhide.includes(id)) ov.unhide.push(id); }
  else if(a==="rmadd"){ ov.adds.splice(+b.dataset.i,1); }
  save(); render();
});
$("#copychg").onclick=()=>copyText(line(),"Copied. Paste it to Claude");
$("#undo").onclick=()=>{ ov={hide:[],unhide:[],adds:[]}; save(); render(); };
$("#fbclose").onclick=()=>$("#fb").classList.remove("on");
$("#q").addEventListener("input",e=>{ q=e.target.value.trim().toLowerCase(); render(); });
// ---- add form
const fk=$("#f_kind");
KINDS.filter(k=>k!=="artiste_variegated").forEach(k=>{ const o=document.createElement("option"); o.value=k; o.textContent=kindLabel(k); fk.appendChild(o); });
fk.value="loops_pearl";
const pick=$("#f_pick"), hex=$("#f_hex");
const okHex = s => /^#[0-9a-fA-F]{6}$/.test(s);
pick.addEventListener("input",()=>{ hex.value=pick.value.toUpperCase(); });
hex.addEventListener("input",()=>{ let v=hex.value.trim(); if(v && v[0]!=="#") v="#"+v; if(okHex(v)) pick.value=v.toLowerCase(); });
$("#addform").addEventListener("submit",e=>{
  e.preventDefault();
  const name=$("#f_name").value.trim(); let hv=hex.value.trim(); if(hv&&hv[0]!=="#") hv="#"+hv;
  const err=$("#formerr");
  if(!name){ err.textContent="Give the color a name, like sky blue."; $("#f_name").focus(); return; }
  if(!okHex(hv)){ err.textContent="The color should look like #7AA7D1."; hex.focus(); return; }
  const mesh=[13,18].filter(m=>$("#f_m"+m).checked);
  ov.adds.push({kind:fk.value,name,hex:hv.toUpperCase(),mesh:mesh.length?mesh:null,label:$("#f_label").value.trim()||null});
  err.textContent=""; $("#f_name").value=""; $("#f_label").value=""; $("#f_m13").checked=false; $("#f_m18").checked=false;
  save(); render(); toast("Added to the page. Press Copy for Claude to save it.");
});
$("#gen").textContent=DATA.generated;
render();
</script>
</body>
</html>
"""


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Build My Threads.html")
    ap.add_argument("--dir", default=None, help="threads folder (default: threads/ in the media folder)")
    out = build(ap.parse_args().dir)
    print(f"-> {out}")
