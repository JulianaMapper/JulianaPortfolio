"""Canvas Sheet: lay several designs on ONE canvas piece, at true size (2026-11-27).

Her idea: cut one piece of canvas (letter transfer paper + 0.25 in all around to tape = 9 x 11.5 in max; more designs = more pieces, packed onto the fewest), tape it, scan it once, print one
transfer with all the designs on it, press once, then cut the pieces apart. The transfer already maps the WHOLE scanned
canvas to its real thread crossings with 4 pinholes, so the only new thing is the layout: where each design sits and how
much bare canvas each one keeps around it for finishing.

This builds the planning page only (no transfer yet):
  Canvas Sheet.html          in the media root; also a tab on the Workbench (build_workbench calls build())
  .workbench_sheet/data.js   every active design with a primary cells file: size, mesh, background, colors
  .workbench_sheet/start.json  optional list of slugs the page starts with before she has saved a layout
  .workbench_sheet/<slug>.png  the design at 1 px per stitch (bare canvas = transparent), redrawn when the cells change

The page: check designs, they arrange themselves inside the design area with the bare canvas you pick around each
(slider), drag to adjust (snaps to whole stitches), rotate a quarter turn, red = too close. The cut piece is sized to the
layout: its outer border is the outer pieces' bare canvas (not added on top), with the 4 pinholes 0.25 in in from each corner.
Layout is remembered in the browser.

Run: ~/.venvs/needlepoint/bin/python3 -m tools.build_canvas_sheet [--open]
"""
import argparse, json, os, subprocess

import numpy as np
from PIL import Image

from tools import paths


def hidden_slugs():
    f = paths.media_root() / ".workbench_hidden.json"
    try:
        return set(json.loads(f.read_text()))
    except Exception:
        return set()


def load_rgb(f):
    """Primary cells as (rows, cols, 3) uint8, white (255,255,255) = bare. .npy or a chartlib cells .json."""
    if f.suffix == ".npy":
        a = np.load(f)
        return a[..., :3].astype(np.uint8) if a.ndim == 3 else None
    j = json.loads(f.read_text())
    pal = np.array([p["rgb"] for p in j["palette"]], np.uint8)
    return pal[np.array(j["cells"], int)]


def bg_inches(bg):
    """(shape, w_in, h_in) of a picked background with a size, else None."""
    if not isinstance(bg, dict) or not bg.get("size_in"):
        return None
    si = bg["size_in"]
    w, h = (si[0], si[1]) if isinstance(si, (list, tuple)) else (si, si)
    return bg.get("shape") or "rect", float(w), float(h)


def build(recent=()):
    root = paths.media_root()
    out = root / ".workbench_sheet"; out.mkdir(exist_ok=True)
    hidden, items = hidden_slugs(), []
    order = {s: i for i, s in enumerate(recent)}
    for ddir in sorted(paths.designs_dir().iterdir()):
        dj = ddir / "design.json"
        if not dj.is_file() or ddir.name in hidden:
            continue
        try:
            d = json.loads(dj.read_text())
        except Exception:
            continue
        if d.get("status") in ("done", "dropped"):
            continue
        prim = (d.get("cells") or {}).get("primary")
        if not prim or not (ddir / prim).is_file():
            continue
        f = ddir / prim
        png = out / f"{ddir.name}.png"
        try:
            if not png.exists() or png.stat().st_mtime < f.stat().st_mtime:
                rgb = load_rgb(f)
                if rgb is None:
                    continue
                bare = (rgb == 255).all(2)
                rgba = np.dstack([rgb, np.where(bare, 0, 255).astype(np.uint8)])
                Image.fromarray(rgba, "RGBA").save(png)
            im = np.array(Image.open(png))
        except Exception:
            continue
        h, w = im.shape[:2]
        ink = im[..., 3] > 0
        cols = sorted({"#%02x%02x%02x" % tuple(c) for c in im[ink][:, :3].tolist()})
        meshes = [int(m) for m in (d.get("mesh") or []) if m] or [13]
        bg = bg_inches(d.get("background"))
        edge = (d.get("background") or {}).get("edge_st") if bg else None   # ring size in stitches: scales to any mesh
        items.append({"slug": ddir.name, "name": d.get("name") or ddir.name, "w": int(w), "h": int(h),
                      "mesh": meshes, "bg": bg, "edge": edge, "colors": cols, "recent": ddir.name in order,
                      "rank": order.get(ddir.name, 999),
                      "img": f".workbench_sheet/{png.name}?v={int(png.stat().st_mtime)}"})
    items.sort(key=lambda x: (x["rank"], x["name"].lower()))
    try:                                   # designs to start with when the page has no saved layout yet
        start = json.loads((out / "start.json").read_text())
    except Exception:
        start = []
    data = "sheetData(" + json.dumps(items) + ", " + json.dumps({"start": start}) + ");\n"
    dp = out / "data.js"
    if not dp.exists() or dp.read_text() != data:
        tmp = dp.with_suffix(".tmp"); tmp.write_text(data); os.replace(tmp, dp)
    pp = root / "Canvas Sheet.html"
    if not pp.exists() or pp.read_text() != PAGE:
        pp.write_text(PAGE)
    return pp, items


PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Canvas Sheet</title>
<style>
:root{--bg:#f6f3ee;--panel:#fffdf9;--ink:#2a2622;--muted:#7a7068;--line:#e3dcd2;--accent:#2f5d3a;--accent-ink:#fff;--hover:#efe9e0;
  --bad:#c0392b;--bad-bg:rgba(192,57,43,.13);--ok:#2f7d46;--canvas:#f4efe3;--mesh:rgba(120,105,80,.16);--tape:#efe2b8;--zone:#5b7fa6}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){--bg:#1d1b19;--panel:#262320;--ink:#ece6de;--muted:#a59b90;--line:#3a3530;
  --accent:#7fb48a;--accent-ink:#11160f;--hover:#302c28;--bad:#ff7b6b;--bad-bg:rgba(255,123,107,.16);--ok:#7fd196;--zone:#8fb3dc}}
:root[data-theme="dark"]{--bg:#1d1b19;--panel:#262320;--ink:#ece6de;--muted:#a59b90;--line:#3a3530;--accent:#7fb48a;--accent-ink:#11160f;
  --hover:#302c28;--bad:#ff7b6b;--bad-bg:rgba(255,123,107,.16);--ok:#7fd196;--zone:#8fb3dc}
*{box-sizing:border-box}html,body{margin:0;height:100%}
body{background:var(--bg);color:var(--ink);font:14px/1.4 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;display:flex;min-height:100%}
#side{width:320px;flex:none;border-right:1px solid var(--line);background:var(--panel);display:flex;flex-direction:column;max-height:100vh}
#side .top{padding:14px 16px 10px;border-bottom:1px solid var(--line)}
h1{font-size:17px;margin:0 0 4px}.lead{color:var(--muted);font-size:12.5px;margin:0 0 10px}
label.row{display:flex;align-items:center;gap:8px;font-size:13px;margin:6px 0}
.seg{display:inline-flex;border:1px solid var(--line);border-radius:7px;overflow:hidden}
.seg button{border:0;background:transparent;color:var(--ink);padding:3px 10px;font:inherit;font-size:12.5px;cursor:pointer}
.seg button.on{background:var(--accent);color:var(--accent-ink)}
input[type=range]{flex:1;accent-color:var(--accent)}
.hint{font-size:11.5px;color:var(--muted);margin:2px 0 0}
#search{width:100%;margin-top:8px;padding:6px 9px;border:1px solid var(--line);border-radius:7px;background:var(--bg);color:var(--ink);font:inherit}
#list{overflow:auto;flex:1;padding:4px 8px 16px}
.grp{font-size:11px;text-transform:uppercase;letter-spacing:.06em;color:var(--muted);margin:12px 8px 4px}
.it{display:flex;align-items:center;gap:9px;padding:5px 8px;border-radius:8px;cursor:pointer}
.it:hover{background:var(--hover)}.it.on{background:var(--hover)}
.it input{accent-color:var(--accent)}
.it .th{width:34px;height:34px;flex:none;display:flex;align-items:center;justify-content:center;background:var(--canvas);border-radius:5px;border:1px solid var(--line)}
.it .th img{max-width:30px;max-height:30px;image-rendering:pixelated}
.it .tx{flex:1;min-width:0}.seg.mini{display:none}.it.on .seg.mini,.it:hover .seg.mini{display:inline-flex}
.seg.mini button{padding:2px 6px;font-size:11.5px}
.it .nm{font-size:13px;line-height:1.25}.it .sz{font-size:11.5px;color:var(--muted)}
.it.dim{opacity:.55}
#main{flex:1;display:flex;flex-direction:column;min-width:0}
#bar{display:flex;flex-wrap:wrap;gap:8px;align-items:center;padding:10px 16px;border-bottom:1px solid var(--line);background:var(--panel)}
.btn{border:1px solid var(--line);background:var(--bg);color:var(--ink);border-radius:7px;padding:5px 11px;font:inherit;font-size:13px;cursor:pointer}
.btn:hover{background:var(--hover)}.btn.pri{background:var(--accent);color:var(--accent-ink);border-color:var(--accent)}
#status{font-weight:650;margin-left:4px}#status.ok{color:var(--ok)}#status.bad{color:var(--bad)}
#msg{width:100%;font-size:12.5px;color:var(--muted)}
#wrap{flex:1;display:flex;gap:22px;padding:18px 16px;overflow:auto;align-items:flex-start}
#sheets{display:flex;flex-wrap:wrap;gap:24px;align-items:flex-start;flex:1;min-width:0}
.sheetbox{flex:none}
.shead{font-size:12px;font-weight:650;color:var(--zone);margin:0 0 4px}.shead.bad{color:var(--bad)}
.frame{position:relative;flex:none}
.maxp{position:absolute;border:1.5px dashed var(--line);border-radius:2px}
.paper{position:absolute;border:1.5px solid var(--zone);border-radius:1px;pointer-events:none;z-index:6;opacity:.75}
.paper .plab{position:absolute;left:4px;top:2px;font-size:10.5px;color:var(--zone);white-space:nowrap}
.sheet{position:absolute;background-color:var(--canvas);border:1px solid #cdbf9f;box-shadow:0 2px 10px rgba(0,0,0,.12);touch-action:none}
.tape{position:absolute;background:var(--tape);opacity:.95}
.pin{position:absolute;width:7px;height:7px;margin:-3.5px 0 0 -3.5px;border-radius:50%;background:#222}
.pin.or{box-shadow:0 0 0 3px #e0457b}
.zone{position:absolute;border:1.5px dashed var(--zone);border-radius:2px;pointer-events:none}
.zlab{position:absolute;font-size:10.5px;color:var(--zone);transform:translateY(-100%);padding-bottom:2px;white-space:nowrap}
.key{position:absolute;display:flex;gap:2px;align-items:center;pointer-events:none}
.key i{display:block;border:0}
.pc{position:absolute;cursor:grab;user-select:none}
.pc.drag{cursor:grabbing;z-index:5}
.pc .halo{position:absolute;border:1.5px dashed rgba(47,93,58,.55);background:rgba(47,93,58,.07);border-radius:3px;pointer-events:none}
.pc.bad .halo{border-color:var(--bad);background:var(--bad-bg)}
.pc .bgs{position:absolute;inset:0;border:1.5px solid rgba(90,80,60,.45);background:rgba(255,255,255,.35)}
.pc img{position:absolute;image-rendering:pixelated;pointer-events:none}
.pc .tl{position:absolute;left:0;bottom:100%;font-size:10.5px;white-space:nowrap;color:#3d352c;background:rgba(255,253,249,.85);padding:0 4px;border-radius:3px;margin-bottom:1px;pointer-events:none}
.pc .tools{position:absolute;right:-2px;top:-2px;transform:translateY(-100%);display:none;gap:2px}
.pc:hover .tools,.pc.sel .tools{display:flex}
.pc .tools button{border:1px solid var(--line);background:var(--panel);color:var(--ink);border-radius:5px;font-size:12px;line-height:1;padding:3px 5px;cursor:pointer}
#info{min-width:220px;max-width:300px;font-size:13px}
#info h2{font-size:14px;margin:0 0 6px}#info h2+ul{margin-bottom:4px}
#info ul{margin:0 0 12px;padding-left:18px}#info li{margin:2px 0}
#info .bad{color:var(--bad)}#info .ok{color:var(--ok)}
#info p{margin:0 0 10px;color:var(--muted);font-size:12.5px}
@media (max-width:760px){body{flex-direction:column}#side{width:auto;max-height:none;border-right:0;border-bottom:1px solid var(--line)}#list{max-height:260px}
  #wrap{flex-direction:column;padding:16px}#info{max-width:none}}
</style></head><body>
<aside id="side"><div class="top">
  <h1>Canvas Sheet</h1>
  <p class="lead">Check as many designs as you like. They go onto the fewest pieces of canvas (biggest 9 x 11.5 in: letter paper plus 0.25 in to tape). The blue line is the letter paper (8.5 x 11), the most it can print. Per piece: tape, scan, press once, then cut apart. Too big? Pick 18 on a design: the same chart, about 3/4 the size.</p>
  <label class="row">Bare canvas around each <input type="range" id="marg" min="0.5" max="2" step="0.25"> <b id="margv"></b></label>
  <p class="hint" id="marghint"></p>
  <input id="search" type="search" placeholder="Find a design">
</div><div id="list"></div></aside>
<main id="main">
  <div id="bar"><button class="btn pri" id="arrange">Arrange for me</button><button class="btn" id="clear">Clear</button>
    <span id="status"></span><div id="msg"></div></div>
  <div id="wrap"><div id="sheets"></div><div id="info"></div></div>
</main>
<script>
// ---- the physical pieces (inches). Each piece is cut to fit its layout: the designs, plus the bare canvas you pick
// around the outside. That outer border IS the outer pieces' bare canvas (one padding, not two). It also holds the
// TAPE strip all around and the 4 pinholes, PIN in from each corner. Biggest piece: letter paper (8.5 x 11) plus 0.25 in
// of canvas on every side for tape = 9 x 11.5 (hers, 2026-11-27). The ET-2800 can't print the outer 3 mm (0.118 in) of
// Letter (its PPD ImageableArea), so the pinholes sit 0.25 + 0.125 = 0.375 in in: on the paper, inside the printable area.
// Too many designs for one piece = more pieces (Piece 2, 3, ...), packed onto as few as possible.
var MAXW = 9, MAXH = 11.5, TAPE = 0.25, PIN = 0.375, PAPW = 8.5, PAPH = 11, S = 60;
var MESHES = [13, 18];                   // per design: 18 = the same chart about 3/4 the size (13/18 = 72%)
var ITEMS = [], BY = {};
var st = {m: 1, pcs: []};     // pcs: {slug, x, y, rot, sheet, mesh}: x,y = top-left of the design's footprint, inches, in its piece's layout space
function sget(){ try{ var v = JSON.parse(localStorage.getItem("canvas_sheet") || "null"); if (v && v.pcs) st = v; }catch(e){}
  st.pcs.forEach(function(p){ if (p.sheet == null) p.sheet = 0; if (!p.mesh) p.mesh = st.mesh || 13; }); delete st.mesh; }
function sput(){ try{ localStorage.setItem("canvas_sheet", JSON.stringify(st)); }catch(e){} }
function el(t, c, x){ var e = document.createElement(t); if (c) e.className = c; if (x != null) e.textContent = x; return e; }
function f1(v){ return (Math.round(v * 10) / 10).toFixed(1); }
function f2(v){ return String(Math.round(v * 100) / 100); }
function snap(v, mesh){ return Math.round(v * mesh) / mesh; }
function slugOf(p){ return p.slug; }
function entry(p){ return {slug: p.slug, mesh: p.mesh}; }
function base(it){ return it.mesh[0]; }             // the mesh it was charted for
function onMesh(slug){ for (var i = 0; i < st.pcs.length; i++) if (st.pcs[i].slug === slug) return st.pcs[i].mesh; return null; }
// footprint in inches on a mesh: the background ring if one is picked (its stitch count scales with the mesh), else the stitches
function foot(it, rot, mesh){ var w, h;
  if (it.edge){ w = it.edge[0] / mesh; h = it.edge[1] / mesh; }
  else if (it.bg){ var k = base(it) / mesh; w = it.bg[1] * k; h = it.bg[2] * k; }
  else { w = it.w / mesh; h = it.h / mesh; }
  return rot % 180 ? {w: h, h: w} : {w: w, h: h}; }
function sizeTxt(it, mesh){ mesh = mesh || base(it); var f = foot(it, 0, mesh);
  return it.w + " x " + it.h + " st · " + f1(it.w / mesh) + " x " + f1(it.h / mesh) + " in on " + mesh
    + (it.bg ? " · " + f1(f.w) + " x " + f1(f.h) + " " + it.bg[0] : ""); }
function rect(p){ var f = foot(BY[p.slug], p.rot, p.mesh); return {x: p.x, y: p.y, w: f.w, h: f.h}; }
// one piece: bounding box of its designs + the bare canvas all around; ox, oy shift layout space onto the piece
function geom(list){
  if (!list.length) return {w: MAXW, h: MAXH, ox: 0, oy: 0};
  var x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9;
  list.forEach(function(p){ var r = rect(p); x0 = Math.min(x0, r.x); y0 = Math.min(y0, r.y); x1 = Math.max(x1, r.x + r.w); y1 = Math.max(y1, r.y + r.h); });
  return {w: (x1 - x0) + 2 * st.m, h: (y1 - y0) + 2 * st.m, ox: st.m - x0, oy: st.m - y0};
}
function tooBig(g){ return g.w > MAXW + 1e-6 || g.h > MAXH + 1e-6; }
// pieces in order, renumbered 0, 1, 2 ... with no gaps (a piece whose last design was taken off disappears)
function sheets(){
  var used = {}; st.pcs.forEach(function(p){ used[p.sheet || 0] = 1; });
  var ids = Object.keys(used).map(Number).sort(function(a, b){ return a - b; }), map = {};
  ids.forEach(function(v, i){ map[v] = i; });
  st.pcs.forEach(function(p){ p.sheet = map[p.sheet || 0]; });
  return ids.map(function(v, i){ return st.pcs.filter(function(p){ return p.sheet === i; }); });
}

// ---- checks: enough gap to every neighbor on the same piece (each keeps st.m when you cut down the middle)
function problems(list){
  var m = st.m, e = 1e-6, out = {};
  list.forEach(function(p, i){
    var r = rect(p), why = [];
    list.forEach(function(q, j){ if (i === j) return; var s = rect(q);
      if (r.x - m < s.x + s.w + m - e && s.x - m < r.x + r.w + m - e && r.y - m < s.y + s.h + m - e && s.y - m < r.y + r.h + m - e)
        why.push("too close to " + BY[q.slug].name); });
    if (list.some(function(q){ return q.mesh !== p.mesh; })) why.push("a piece of canvas is one mesh: press Arrange for me");
    if (why.length) out[p.slug] = why;
  });
  return out;
}

// ---- arrange ONE piece (all one mesh): rows of designs; tries every order, quarter turn and row break (fewer when
// there are many), keeps the smallest piece of canvas that fits 9 x 11.5 (ties: fewer turns)
function shelf(list, breaks, mesh){
  var g = 2 * st.m, IW = MAXW - 2 * st.m, IH = MAXH - 2 * st.m, x = 0, y = 0, rowH = 0, pos = [], rows = [[]];
  for (var i = 0; i < list.length; i++){
    var f = foot(BY[list[i].slug], list[i].rot, mesh);
    if (f.w > IW + 1e-6 || f.h > IH + 1e-6) return null;
    var brk = breaks == null ? x > 0 && x + f.w > IW + 1e-6 : i > 0 && (breaks >> (i - 1)) & 1;
    if (brk){ x = 0; y += rowH + g; rowH = 0; rows.push([]); }
    if (x + f.w > IW + 1e-6 || y + f.h > IH + 1e-6) return null;
    pos.push({slug: list[i].slug, rot: list[i].rot, x: x, y: y, w: f.w, h: f.h}); rows[rows.length - 1].push(pos.length - 1);
    x += f.w + g; rowH = Math.max(rowH, f.h);
  }
  // center each row under the widest one; nudge each piece to the middle of its row's height
  var W = 0, H = 0, rw = rows.map(function(r){ var b = 0; r.forEach(function(k){ b = Math.max(b, pos[k].x + pos[k].w); }); W = Math.max(W, b); return b; });
  rows.forEach(function(r, ri){ if (!r.length) return; var top = pos[r[0]].y, rh = 0;
    r.forEach(function(k){ rh = Math.max(rh, pos[k].h); });
    r.forEach(function(k){ pos[k].x += (W - rw[ri]) / 2; pos[k].y = top + (rh - pos[k].h) / 2; }); H = Math.max(H, top + rh); });
  pos.forEach(function(p){ p.x = snap(p.x, mesh); p.y = snap(p.y, mesh); });
  var turns = list.filter(function(l){ return l.rot; }).length;
  return {pos: pos, score: (W + 2 * st.m) * (H + 2 * st.m) + turns * 1e-3};
}
function perms(a){ if (a.length < 2) return [a.slice()]; var out = [];
  a.forEach(function(v, i){ perms(a.slice(0, i).concat(a.slice(i + 1))).forEach(function(r){ out.push([v].concat(r)); }); }); return out; }
function arrange(slugs, mesh){
  var best = null, n = slugs.length;
  function tryOne(list, brk){ var r = shelf(list, brk, mesh); if (r && (!best || r.score < best.score - 1e-9)) best = r; }
  if (n <= 6){
    perms(slugs).forEach(function(order){
      for (var mask = 0; mask < (1 << n); mask++){
        var list = order.map(function(s, i){ return {slug: s, rot: (mask >> i) & 1 ? 90 : 0}; });
        if (n <= 4) for (var bk = 0; bk < (1 << (n - 1)); bk++) tryOne(list, bk); else tryOne(list, null);
      } });
  } else {                               // many: tallest first, all as-is / all lying down / all standing up
    [0, 1, 2].forEach(function(mode){
      var list = slugs.map(function(s){ var f = foot(BY[s], 0, mesh);
        return {slug: s, rot: mode === 1 ? (f.h > f.w ? 90 : 0) : mode === 2 ? (f.w > f.h ? 90 : 0) : 0}; });
      list.sort(function(a, b){ return foot(BY[b.slug], b.rot, mesh).h - foot(BY[a.slug], a.rot, mesh).h; });
      tryOne(list, null); });
  }
  return best && best.pos.map(function(p){ return {slug: p.slug, x: p.x, y: p.y, rot: p.rot, mesh: mesh}; });
}
// ---- pack ALL the checked designs onto the fewest pieces. Each piece is one mesh, so 13 and 18 pack separately.
// Within a mesh: biggest first, each one onto the piece it grows least (a new piece only when it fits on none).
// entries [{slug, mesh}] -> {pcs, n} or {fail: slug} when one is too big even on its own.
function areaOf(pos){ var g = geom(pos); return g.w * g.h; }
function packMesh(slugs, mesh){
  var order = slugs.slice().sort(function(a, b){ var fa = foot(BY[a], 0, mesh), fb = foot(BY[b], 0, mesh); return fb.w * fb.h - fa.w * fa.h; });
  var bins = [];
  for (var k = 0; k < order.length; k++){
    var s = order[k], alone = arrange([s], mesh);
    if (!alone) return {fail: s};
    var bi = -1, bp = null, add = Infinity;
    bins.forEach(function(b, i){ var got = arrange(b.slugs.concat([s]), mesh);
      if (got){ var a = areaOf(got) - b.area; if (a < add - 1e-9){ add = a; bi = i; bp = got; } } });
    if (bi < 0) bins.push({slugs: [s], pos: alone, area: areaOf(alone)});
    else { bins[bi].slugs.push(s); bins[bi].pos = bp; bins[bi].area += add; }
  }
  return {bins: bins};
}
function pack(entries){
  var by = {}; entries.forEach(function(e){ (by[e.mesh] = by[e.mesh] || []).push(e.slug); });
  var out = [], n = 0, ms = Object.keys(by).map(Number).sort(function(a, b){ return a - b; });
  for (var i = 0; i < ms.length; i++){
    var r = packMesh(by[ms[i]], ms[i]); if (r.fail) return r;
    r.bins.forEach(function(b){ b.pos.forEach(function(p){ p.sheet = n; out.push(p); }); n++; });
  }
  return {pcs: out, n: n};
}

// ---- drawing. Each piece sits in the middle of the biggest one (9 x 11.5, faint dashes) with the letter paper on
// top (8.5 x 11: the most the printer can print), so you see how much room is left on the paper.
function frameOf(G){ return {w: Math.max(MAXW, G.w), h: Math.max(MAXH, G.h)}; }
function scale(fs){
  var wrap = document.getElementById("wrap"), narrow = innerWidth <= 760;
  var aw = wrap.clientWidth - 32 - (narrow ? 0 : 250), ah = narrow ? 1e9 : innerHeight - document.getElementById("bar").offsetHeight - 70;
  var maxW = 0, maxH = 0, k = fs.length; fs.forEach(function(g){ maxW = Math.max(maxW, g.w); maxH = Math.max(maxH, g.h); });
  // every piece in view at once when possible: try 1..k columns, keep the grid that shows them biggest
  var s = 0;
  for (var c = 1; c <= k; c++){ var rows = Math.ceil(k / c);
    s = Math.max(s, Math.min((aw - 24 * (c - 1)) / (c * maxW), (ah - rows * 44) / (rows * maxH))); }
  S = Math.max(22, Math.min(s, 110));
}
function px(v){ return (v * S) + "px"; }
function box(c, x, y, w, h){ var d = el("div", c); d.style.left = px(x); d.style.top = px(y); d.style.width = px(w); d.style.height = px(h); return d; }
function draw(){
  var groups = sheets(), gs = groups.map(geom);
  if (!groups.length){ groups = [[]]; gs = [geom([])]; }
  var fs = gs.map(frameOf); scale(fs);
  var host = document.getElementById("sheets"), allBad = {}; host.innerHTML = "";
  groups.forEach(function(list, si){
    var G = gs[si], F = fs[si], bad = problems(list), big = list.length && tooBig(G), mesh = list.length ? list[0].mesh : 13;
    Object.keys(bad).forEach(function(k){ allBad[k] = bad[k]; });
    var wrapS = el("div", "sheetbox");
    var head = el("div", "shead" + (big ? " bad" : ""), (groups.length > 1 ? "Piece " + (si + 1) + " of " + groups.length + " · " : "")
      + (list.length ? mesh + " mesh · cut " + f2(G.w) + " x " + f2(G.h) + " in" + (big ? " (biggest is " + MAXW + " x " + MAXH + ")" : "")
                     : "biggest piece " + MAXW + " x " + MAXH + " in"));
    wrapS.appendChild(head);
    var fr = el("div", "frame"); fr.style.width = px(F.w); fr.style.height = px(F.h); wrapS.appendChild(fr);
    fr.appendChild(box("maxp", (F.w - MAXW) / 2, (F.h - MAXH) / 2, MAXW, MAXH));
    var sx0 = (F.w - G.w) / 2, sy0 = (F.h - G.h) / 2;
    var sh = el("div", "sheet"); fr.appendChild(sh);
    sh.style.left = px(sx0); sh.style.top = px(sy0); sh.style.width = px(G.w); sh.style.height = px(G.h);
    var g = S / mesh;
    sh.style.backgroundImage = "linear-gradient(var(--mesh) 1px,transparent 1px),linear-gradient(90deg,var(--mesh) 1px,transparent 1px)";
    sh.style.backgroundSize = g + "px " + g + "px";
    // taping edge all the way around; pinholes just inside it (on the paper, past the printer's 3 mm edge)
    [[0, 0, G.w, TAPE], [0, G.h - TAPE, G.w, TAPE], [0, TAPE, TAPE, G.h - 2 * TAPE], [G.w - TAPE, TAPE, TAPE, G.h - 2 * TAPE]].forEach(function(t){
      sh.appendChild(box("tape", t[0], t[1], t[2], t[3])); });
    [[PIN, PIN, 1], [G.w - PIN, PIN], [PIN, G.h - PIN], [G.w - PIN, G.h - PIN]].forEach(function(c){
      var d = el("div", "pin" + (c[2] ? " or" : "")); d.style.left = px(c[0]); d.style.top = px(c[1]); sh.appendChild(d); });
    // color key along the bottom border, between the pinholes
    var cols = {}; list.forEach(function(p){ BY[p.slug].colors.forEach(function(c){ cols[c] = 1; }); });
    var key = el("div", "key"); key.style.left = px(PIN + 0.25); key.style.top = px(G.h - TAPE - (st.m - TAPE) / 2 - 0.09);
    Object.keys(cols).forEach(function(c){ var i = el("i"); i.style.width = i.style.height = px(0.18); i.style.background = c; key.appendChild(i); });
    sh.appendChild(key);
    list.forEach(function(p){
      var it = BY[p.slug], r = rect(p), d = box("pc" + (bad[p.slug] ? " bad" : ""), r.x + G.ox, r.y + G.oy, r.w, r.h);
      d.appendChild(box("halo", -st.m, -st.m, r.w + 2 * st.m, r.h + 2 * st.m));
      if (it.bg){ var b = el("div", "bgs"); if (/circle|oval|ellipse/.test(it.bg[0])) b.style.borderRadius = "50%"; d.appendChild(b); }
      var iw = it.w / p.mesh, ih = it.h / p.mesh;
      var im = el("img"); im.src = it.img; im.alt = it.name; im.draggable = false;
      im.style.width = px(iw); im.style.height = px(ih);
      im.style.left = px((r.w - iw) / 2); im.style.top = px((r.h - ih) / 2); im.style.transform = "rotate(" + p.rot + "deg)";
      d.appendChild(im);
      d.appendChild(el("div", "tl", it.name + (p.mesh !== base(it) ? " · on " + p.mesh : "")));
      var other = p.mesh === 13 ? 18 : 13;
      var tools = el("div", "tools"), rb = el("button", null, "↻"), sb = el("button", null, other === 18 ? "smaller" : "bigger"),
          mb = el("button", null, "⇄"), xb = el("button", null, "✕");
      rb.title = "Quarter turn"; sb.title = "Stitch it on " + other + " mesh: the same chart, " + (other === 18 ? "about 3/4 the size" : "back to full size");
      mb.title = "Move to another piece of canvas"; xb.title = "Take off the sheet";
      rb.onpointerdown = sb.onpointerdown = mb.onpointerdown = xb.onpointerdown = function(e){ e.stopPropagation(); };
      rb.onclick = function(){ p.rot = (p.rot + 90) % 180; var f = foot(it, p.rot, p.mesh); p.x = snap(p.x + (r.w - f.w) / 2, p.mesh); p.y = snap(p.y + (r.h - f.h) / 2, p.mesh); sput(); draw(); };
      sb.onclick = function(){ setMesh(p.slug, other); };
      mb.onclick = function(){ moveOver(p); };
      xb.onclick = function(){ st.pcs = st.pcs.filter(function(q){ return q !== p; }); hintFewer(); sput(); render(); };
      tools.appendChild(rb); tools.appendChild(sb); if (st.pcs.length > 1) tools.appendChild(mb); tools.appendChild(xb); d.appendChild(tools);
      drag(d, p, G);
      sh.appendChild(d);
    });
    // the letter paper on top: 8.5 x 11, the most it can print (outline only, so the designs show through)
    var pp = box("paper", (F.w - PAPW) / 2, (F.h - PAPH) / 2, PAPW, PAPH); fr.appendChild(pp);
    pp.appendChild(el("span", "plab", "letter paper " + PAPW + " x " + PAPH + " · prints inside"));
    host.appendChild(wrapS);
  });
  info(groups, gs, allBad);
}
function drag(d, p, G){
  d.onpointerdown = function(e){
    if (e.button) return; e.preventDefault(); d.setPointerCapture(e.pointerId); d.classList.add("drag");
    var sx = e.clientX, sy = e.clientY, x0 = p.x, y0 = p.y, moved = false;
    d.onpointermove = function(ev){ moved = true;
      p.x = snap(x0 + (ev.clientX - sx) / S, p.mesh); p.y = snap(y0 + (ev.clientY - sy) / S, p.mesh);
      d.style.left = px(p.x + G.ox); d.style.top = px(p.y + G.oy); };
    d.onpointerup = d.onpointercancel = function(){ d.onpointermove = d.onpointerup = d.onpointercancel = null; d.classList.remove("drag");
      if (moved){ sput(); draw(); } };
  };
}
// ⇄: the next piece of the same mesh it fits on (then a new piece of its own); both pieces re-arrange
function moveOver(p){
  var groups = sheets(), n = groups.length, from = p.sheet, cands = [];
  for (var k = 1; k < n; k++){ var to0 = (from + k) % n; if (groups[to0][0].mesh === p.mesh) cands.push(to0); }
  if (groups[from].length > 1) cands.push(n);
  for (var c = 0; c < cands.length; c++){
    var to = cands[c], got = arrange((groups[to] || []).map(slugOf).concat([p.slug]), p.mesh);
    if (!got) continue;
    var rest = groups[from].filter(function(q){ return q !== p; }), back = rest.length ? arrange(rest.map(slugOf), p.mesh) || rest : [];
    st.pcs = st.pcs.filter(function(q){ return q.sheet !== from && q.sheet !== to; });
    got.forEach(function(q){ q.sheet = to; st.pcs.push(q); });
    back.forEach(function(q){ q.sheet = from; st.pcs.push(q); });
    say(BY[p.slug].name + (to === n ? " is on a new piece of its own." : " moved to another piece."));
    sput(); render(); return;
  }
  say(n === 1 ? "It's the only design on the sheet." : BY[p.slug].name + " doesn't fit on any other " + p.mesh + " mesh piece. Try less bare canvas.");
}
function hintFewer(){
  var have = sheets().length, got = st.pcs.length && pack(st.pcs.map(entry));
  say(got && got.pcs && got.n < have ? "These fit on " + (got.n === 1 ? "1 piece" : got.n + " pieces") + " now. Press Arrange for me." : "");
}
function info(groups, gs, bad){
  var box_ = document.getElementById("info"), s = document.getElementById("status"), n = st.pcs.length, k = groups.length; box_.innerHTML = "";
  if (!n){ s.textContent = ""; s.className = ""; box_.appendChild(el("p", null, "Check designs on the left to put them on the sheet. Check as many as you like: when they don't fit on one piece of canvas, they go onto more.")); return; }
  var nb = Object.keys(bad).length, big = gs.filter(tooBig).length;
  s.textContent = nb ? nb + " of " + n + " need room" : big ? "A piece is bigger than " + MAXW + " x " + MAXH + " in"
    : (n === 1 ? "1 design fits" : "All " + n + " fit") + (k > 1 ? " on " + k + " pieces of canvas" : " on 1 piece of canvas");
  s.className = nb || big ? "bad" : "ok";
  groups.forEach(function(list, si){
    var G = gs[si], cols = {}, mesh = list[0].mesh;
    box_.appendChild(el("h2", null, (k > 1 ? "Piece " + (si + 1) : "On this piece") + " · " + mesh + " mesh"));
    var ul = el("ul");
    list.forEach(function(p){ var it = BY[p.slug], li = el("li"); li.appendChild(el("b", null, it.name));
      li.appendChild(document.createTextNode(" · " + sizeTxt(it, p.mesh) + (p.rot ? " · turned" : "")));
      if (p.mesh !== base(it)) li.appendChild(el("div", null, "Charted for " + base(it) + " mesh: on " + p.mesh + " it's "
        + Math.round(100 * base(it) / p.mesh) + "% the size (" + f1(it.w / base(it)) + " x " + f1(it.h / base(it)) + " in on " + base(it) + "). Same chart, " + (p.mesh > base(it) ? "thinner" : "thicker") + " thread."));
      if (bad[p.slug]) { li.appendChild(el("div", "bad", bad[p.slug].join("; "))); }
      ul.appendChild(li); it.colors.forEach(function(c){ cols[c] = 1; }); });
    box_.appendChild(ul);
    box_.appendChild(el("p", tooBig(G) ? "bad" : null, "Cut " + f2(G.w) + " x " + f2(G.h) + " in (" + Math.round(G.w * mesh) + " x " + Math.round(G.h * mesh)
      + " holes). Prints " + f2(G.w - 2 * TAPE) + " x " + f2(G.h - 2 * TAPE) + " in of the " + PAPW + " x " + PAPH + " paper. "
      + Object.keys(cols).length + " colors on its color key."));
  });
  box_.appendChild(el("p", null, "Each design keeps " + st.m + " in of bare canvas on every side. On the outside that's the border of the piece, "
    + "which also holds the " + TAPE + " in tape strip and the pinholes, " + PIN + " in in from each corner. Between designs they sit "
    + (2 * st.m) + " in apart; cut down the middle."));
  box_.appendChild(el("p", null, "Biggest piece: " + MAXW + " x " + MAXH + " in = letter paper (" + PAPW + " x " + PAPH + ", the most it can print) plus " + TAPE + " in all around to tape."
    + (k > 1 ? " Each piece gets its own scan, its own transfer page and its own press." : "")));
  box_.appendChild(el("p", null, "Too big? Hover a design and press smaller: it goes on 18 mesh, the same chart at about 3/4 the size. 13 and 18 mesh go on separate pieces."));
  if (big) box_.appendChild(el("p", "bad", "Make it smaller: less bare canvas, a quarter turn, smaller (18 mesh), or ⇄ to move one to another piece."));
  box_.appendChild(el("p", null, "Close guide: the real transfer finds the exact pinhole spots and key side from your scan."));
}
function render(){
  document.getElementById("marg").value = st.m; document.getElementById("margv").textContent = st.m + " in";
  document.getElementById("marghint").textContent = st.m < 1 ? "Tight: enough only to trim and turn under."
    : st.m < 1.5 ? "Enough to finish an ornament or flat after you cut apart (stitch them all on one frame first)."
    : "Room for stretcher bars on each piece after you cut apart.";
  var q = document.getElementById("search").value.trim().toLowerCase(), list = document.getElementById("list"); list.innerHTML = "";
  var groups = [["On the Workbench", ITEMS.filter(function(i){ return i.recent; })], ["Everything else", ITEMS.filter(function(i){ return !i.recent; })]];
  groups.forEach(function(gr){
    var its = gr[1].filter(function(i){ return !q || i.name.toLowerCase().indexOf(q) >= 0; });
    if (!its.length) return; list.appendChild(el("div", "grp", gr[0]));
    its.forEach(function(it){
      var m = onMesh(it.slug), r = el("label", "it" + (m ? " on" : "")), cb = el("input"); cb.type = "checkbox"; cb.checked = !!m;
      var th = el("span", "th"), im = el("img"); im.src = it.img; im.alt = ""; th.appendChild(im);
      var tx = el("span", "tx"); tx.appendChild(el("div", "nm", it.name)); tx.appendChild(el("div", "sz", sizeTxt(it, m || base(it))));
      r.appendChild(cb); r.appendChild(th); r.appendChild(tx);
      // mesh per design: 18 = the same chart, smaller
      var seg = el("span", "seg mini");
      MESHES.forEach(function(v){ var b = el("button", v === (m || base(it)) ? "on" : null, String(v)); b.type = "button";
        b.title = v === base(it) ? "Charted for " + v + " mesh" : "On " + v + " mesh: " + Math.round(100 * base(it) / v) + "% the size";
        b.onclick = function(e){ e.preventDefault(); e.stopPropagation(); if (m) setMesh(it.slug, v); else toggle(it.slug, true, v); };
        seg.appendChild(b); });
      r.appendChild(seg);
      cb.onchange = function(){ toggle(it.slug, cb.checked); };
      list.appendChild(r);
    });
  });
  draw();
}
function say(t){ document.getElementById("msg").textContent = t || ""; }
function tooBigMsg(slug){ return BY[slug].name + " is too big for a " + MAXW + " x " + MAXH + " in piece by itself with " + st.m + " in around it. Try less bare canvas or 18 mesh."; }
function repackAll(){
  var got = pack(st.pcs.map(entry));
  if (got.pcs){ st.pcs = got.pcs; say(got.n > 1 ? "They need " + got.n + " pieces of canvas; this is the fewest." : ""); }
  else say(tooBigMsg(got.fail));
  return got;
}
function toggle(slug, add, mesh){
  if (!add){ st.pcs = st.pcs.filter(function(p){ return p.slug !== slug; }); hintFewer(); sput(); render(); return; }
  var have = sheets().length, got = pack(st.pcs.map(entry).concat([{slug: slug, mesh: mesh || base(BY[slug])}]));
  if (got.pcs){ st.pcs = got.pcs; say(got.n > have && have ? "That one needed another piece of canvas: now " + got.n + " pieces (the fewest they fit on)." : ""); }
  else say(tooBigMsg(got.fail));
  sput(); render();
}
function setMesh(slug, mesh){
  var es = st.pcs.map(entry); es.forEach(function(e){ if (e.slug === slug) e.mesh = mesh; });
  var got = pack(es);
  if (!got.pcs){ say(tooBigMsg(got.fail)); return; }
  st.pcs = got.pcs; var it = BY[slug];
  say(it.name + " on " + mesh + " mesh: " + f1(it.w / mesh) + " x " + f1(it.h / mesh) + " in" + (mesh !== base(it) ? " (" + Math.round(100 * base(it) / mesh) + "% of its " + base(it) + " mesh size)" : "")
    + ". " + (got.n === 1 ? "Everything fits on 1 piece." : got.n + " pieces of canvas" + (MESHES.some(function(v){ return es.some(function(e){ return e.mesh !== mesh; }); }) ? " (13 and 18 mesh are separate pieces)." : ".")));
  sput(); render();
}
document.getElementById("arrange").onclick = function(){ if (!st.pcs.length) return; repackAll(); sput(); render(); };
document.getElementById("clear").onclick = function(){ st.pcs = []; say(""); sput(); render(); };
document.getElementById("marg").oninput = function(e){ st.m = +e.target.value; if (st.pcs.length) repackAll(); sput(); render(); };
document.getElementById("search").oninput = render;
addEventListener("resize", function(){ draw(); });
window.sheetData = function(list, opt){
  ITEMS = list || []; BY = {}; ITEMS.forEach(function(i){ BY[i.slug] = i; });
  ITEMS.forEach(function(i){ i.mesh.forEach(function(m){ if (MESHES.indexOf(m) < 0) MESHES.push(m); }); }); MESHES.sort(function(a, b){ return a - b; });
  var saved = false; try{ saved = localStorage.getItem("canvas_sheet") != null; }catch(e){}
  sget(); st.pcs = (st.pcs || []).filter(function(p){ return BY[p.slug]; });
  if (!saved && opt && opt.start){ var s0 = opt.start.filter(function(s){ return BY[s]; }).map(function(s){ return {slug: s, mesh: base(BY[s])}; });
    var got = s0.length && pack(s0); if (got && got.pcs) st.pcs = got.pcs; }
  render();
};
</script>
<script src=".workbench_sheet/data.js"></script>
</body></html>
"""


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--open", action="store_true")
    a = ap.parse_args()
    pp, items = build()
    print(f"{len(items)} designs; {pp.as_uri()}")
    if a.open:
        subprocess.run([os.path.expanduser("~/bin/openhtml"), str(pp)])


if __name__ == "__main__":
    main()
