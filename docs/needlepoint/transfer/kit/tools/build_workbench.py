"""Workbench: ONE page with a tab per design she has going, so she can flip between them (2026-11-26).

Her ask: "I'm working across multiple chats ... is there a way to have all these be different tabs in one file, so I
could just tab between and see all these different ones."

Writes two files in the media root:
  Workbench.html        the page (a shell; rewritten only when this script changes)
  .workbench_data.js    the tab list: every design touched in the last --hours (default 240 = 10 days, hers 2026-12-12: "update it with all of our recent projects"; was 12 h), newest first, and inside
                        each, its qa/*.html pages (Stitch Studio, Backgrounds, Options, ...) and its transfer, newest first.
The page re-reads .workbench_data.js every 20 s and adds new designs/pages WITHOUT reloading the page she is on, so
pages other chats make show up by themselves. Something has to re-run this script for that: the LaunchAgent
~/Library/LaunchAgents/com.local.np-workbench.plist runs it every 60 s (unload: launchctl unload <that plist>).

Hiding a tab (hers, 2026-11-26: "remove Molly McIntyre from the page"): list the slug in .workbench_hidden.json in the
media root (a JSON list of slugs). The design itself is untouched; delete the slug from that file to bring the tab back.

Run: ~/.venvs/needlepoint/bin/python3 -m tools.build_workbench [--hours 240] [--open]
"""
import argparse, html, json, os, re, subprocess, sys, time
from pathlib import Path

from tools import paths

LABELS = [  # (filename regex, tab label, sort weight: lower = further left)
    (r"_editor\.html$", "Stitch Studio", 0),
    (r"_background_options\.html$", "Backgrounds", 1),
    (r"_options\.html$", "Options", 2),
    (r"^print_check\.html$", "Print check", 5),
]


def label_for(name):
    for rx, lab, w in LABELS:
        if re.search(rx, name):
            if lab == "Stitch Studio":
                stem = re.sub(r"_editor\.html$", "", name)
                return lab, w, stem                     # variants (advent_angel_cap_editor) keep a hint
            if lab == "Options":                        # cookie_rack_d_options -> "Options D" (three bare "Options" tabs
                return lab, w, re.sub(r"_options\.html$", "", name)   # were indistinguishable, 2026-11-27)
            return lab, w, ""
    stem = re.sub(r"\.html$", "", name).replace("_", " ").strip()
    return stem[:1].upper() + stem[1:], 3, ""


def pretty_variant(stem, slug):
    base = slug.replace("-", "_")
    extra = stem[len(base):].strip("_") if stem.startswith(base) else stem
    return extra.replace("_", " ")


def size_text(d, ddir):
    """Stitch count + inches for the tab and the bar (hers, 2026-11-26: "put on there how many stitches this is ... what's
    the dimensions"). Stitches come from the primary cells file when there is one (the truth), else design.json size.
    Inches at every mesh the design lists (else the meshes its size block has, else 13). A picked background with a size
    adds the finished size. Returns (long bar text, short tab text); both "" when nothing is known."""
    wh = None
    prim = (d.get("cells") or {}).get("primary")
    if prim and (ddir / prim).is_file() and prim.endswith(".npy"):
        try:
            import numpy as np
            h, w = np.load(ddir / prim, mmap_mode="r").shape[:2]
            wh = [int(w), int(h)]
        except Exception:
            wh = None
    size = d.get("size") or {}
    wh = wh or size.get("stitches_wh")
    if not wh:
        return "", ""
    meshes = [m for m in (d.get("mesh") or []) if m]
    if not meshes:
        meshes = sorted({int(k.rsplit("_", 1)[1]) for k in size if re.match(r"inches_wh_at_mesh_\d+$", k)}) or [13]
    w, h = wh
    inch = " · ".join(f"{w / m:.1f} x {h / m:.1f} in on {m} mesh" for m in meshes)
    sub = f"{w} x {h} stitches · {inch}"
    st = f"{w} x {h} st · {w / meshes[0]:.1f} x {h / meshes[0]:.1f} in"
    bg = d.get("background")
    if isinstance(bg, dict) and bg.get("size_in"):
        si = bg["size_in"]; shape = bg.get("shape", "")
        fin = (f"{round(si[0], 1):g} x {round(si[1], 1):g} in" if isinstance(si, (list, tuple)) else f"{round(si, 1):g} in") + (f" {shape}" if shape else "")
        sub += f" · finished {fin}"
    return sub, st


def hidden_slugs():
    f = paths.designs_dir().parent / ".workbench_hidden.json"
    try:
        return set(json.loads(f.read_text()))
    except Exception:
        return set()


def design_tabs(days):
    now = time.time(); out = []
    hidden = hidden_slugs()
    for ddir in sorted(paths.designs_dir().iterdir()):
        dj = ddir / "design.json"
        if not dj.is_file() or ddir.name in hidden:
            continue
        files = [p for p in ddir.rglob("*") if p.is_file() and not p.name.startswith(".")]
        if not files:
            continue
        newest = max(p.stat().st_mtime for p in files)
        if now - newest > days * 86400:
            continue
        try:
            d = json.loads(dj.read_text())
        except Exception:
            d = {}
        if d.get("status") in ("done", "dropped"):
            continue
        pages = []
        for p in (ddir / "qa").glob("*.html") if (ddir / "qa").is_dir() else []:
            if p.name.startswith("_"):
                continue
            lab, w, stem = label_for(p.name)
            var = pretty_variant(stem, ddir.name) if stem else ""
            if lab == "Options":
                label = f"Options {var.upper() if len(var) <= 2 else var}" if var else "Options"
            else:
                label = lab + (f" ({var})" if var else "")
            pages.append({"label": label, "w": w, "url": p.as_uri(),
                          "mtime": p.stat().st_mtime})
        tdir = ddir / "transfer"
        for p in tdir.glob("*_transfer.png") if tdir.is_dir() else []:
            pages.append({"label": "Transfer", "w": 4, "url": p.as_uri(), "mtime": p.stat().st_mtime, "image": True})
        # pages made in the last hour go first among equals; otherwise the usual order
        if len(pages) > 8:                              # long histories (buffalo: 33 pages): newest 8 only
            pages = sorted(pages, key=lambda x: -x["mtime"])[:8]
        pages.sort(key=lambda x: (x["w"], -x["mtime"]))
        src = d.get("source")
        icon = (ddir / src).as_uri() if src and (ddir / src).is_file() else ""
        sub, st = size_text(d, ddir)
        out.append({"slug": ddir.name, "name": d.get("name") or ddir.name, "sub": sub, "st": st, "icon": icon,
                    "mtime": newest, "pages": pages})
    out.sort(key=lambda x: -x["mtime"])
    return out


PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Needlepoint Workbench</title>
<style>
:root{--bg:#f6f3ee;--panel:#fffdf9;--ink:#2a2622;--muted:#7a7068;--line:#e3dcd2;--accent:#2f5d3a;--accent-ink:#fff;--hover:#efe9e0}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){--bg:#1d1b19;--panel:#262320;--ink:#ece6de;--muted:#a59b90;--line:#3a3530;--accent:#7fb48a;--accent-ink:#11160f;--hover:#302c28}}
*{box-sizing:border-box}html,body{height:100%;margin:0}
body{background:var(--bg);color:var(--ink);font:14px/1.35 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;display:flex;flex-direction:column}
header{display:flex;align-items:center;gap:10px;padding:8px 12px 0;flex-wrap:wrap}
h1{font-size:15px;margin:0 8px 6px 0;font-weight:650;letter-spacing:.2px}
#designs{display:flex;gap:6px;flex-wrap:wrap;flex:1}
.dtab{display:flex;align-items:center;gap:7px;padding:6px 10px 7px;border:1px solid var(--line);border-bottom:none;border-radius:9px 9px 0 0;background:var(--bg);cursor:pointer;color:var(--ink);font:inherit;position:relative}
.dtab:hover{background:var(--hover)}
.dtab.on{background:var(--panel);font-weight:650}
.dtab img{width:22px;height:22px;object-fit:cover;border-radius:4px;border:1px solid var(--line)}
.dtab .new{position:absolute;top:-5px;right:-5px;background:#d2463c;color:#fff;font-size:10px;border-radius:8px;padding:0 5px;line-height:15px}
#bar{display:flex;align-items:center;gap:6px;padding:7px 12px;background:var(--panel);border-top:1px solid var(--line);border-bottom:1px solid var(--line);flex-wrap:wrap}
#pages{display:flex;gap:4px;flex-wrap:wrap;flex:1}
.ptab{padding:4px 10px;border-radius:14px;border:1px solid var(--line);background:transparent;color:var(--ink);cursor:pointer;font:inherit;font-size:13px}
.ptab:hover{background:var(--hover)}.ptab.on{background:var(--accent);color:var(--accent-ink);border-color:var(--accent)}
#sub{order:-1;font-size:13px;font-weight:650;color:var(--ink);background:var(--bg);border:1px solid var(--line);border-radius:6px;padding:4px 9px;margin-right:6px}#sub:empty{display:none}
.dtab .dn{display:flex;flex-direction:column;align-items:flex-start;text-align:left}.dtab .dsz{font-size:11px;font-weight:400;color:var(--muted);line-height:1.2}
.tool{font-size:12px;color:var(--muted);text-decoration:none;border:1px solid var(--line);border-radius:6px;padding:3px 8px;background:transparent;cursor:pointer;font-family:inherit}
.tool:hover{color:var(--ink);background:var(--hover)}
#stage{flex:1;position:relative;background:var(--panel)}
#stage iframe{position:absolute;inset:0;width:100%;height:100%;border:0;background:#fff;display:none}
#stage iframe.on{display:block}
#empty{padding:40px;color:var(--muted);max-width:560px}
#help{position:absolute;inset:0;z-index:3;overflow:auto;background:var(--panel);padding:22px 24px 40px;display:none}
#help.on{display:block}#help>div{max-width:640px}
#help h2{font-size:17px;margin:0 0 4px}#help h3{font-size:14px;margin:18px 0 4px}
#help p,#help li{color:var(--ink);font-size:13.5px;line-height:1.5}#help p{margin:4px 0}#help ul{margin:4px 0;padding-left:20px}
#help .lead{color:var(--muted)}#help b{font-weight:650}
#helpbtn.on{background:var(--accent);color:var(--accent-ink);border-color:var(--accent)}
.dtab.hid{opacity:.62;border-style:dashed}.dtab .tag{font-size:10.5px;font-weight:600;color:var(--muted);text-transform:uppercase;letter-spacing:.3px}
.dtab.hidtog{color:var(--muted);font-size:13px}.dtab.hidtog.on{color:var(--ink)}
.tool.st{color:var(--ink)}.tool.st.wont{border-color:#c9a5a0}.tool.st.back{border-color:var(--accent);color:var(--accent)}
@media (max-width:600px){#help{padding:18px 16px 32px}header{padding:6px 16px 0}#bar{padding:7px 16px}.dtab .dn span{max-width:110px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}}
</style></head><body>
<header><h1>Workbench</h1><div id="designs"></div></header>
<div id="bar"><div id="pages"></div><span id="sub"></span>
<button class="tool st" id="ignore" title="Hide this design until a chat works on it again">Ignore for now</button>
<button class="tool st wont" id="wont" title="Hide this design for good (find it under Hidden to bring it back)">Won't pursue</button>
<button class="tool" id="reload" title="Reload this page (after a chat updates it)">Reload page</button>
<a class="tool" id="pop" target="_blank" rel="noopener">Open on its own</a>
<button class="tool" id="helpbtn" title="What everything on this page does">How this works</button></div>
<div id="stage"><div id="empty">Nothing to show here yet. New pages appear on their own as your chats make them.</div>
<div id="help"><div>
<h2>How the Workbench works</h2>
<p class="lead">One page for every design you have going, so you can flip between them instead of hunting through Chrome tabs. Click "How this works" again to close this.</p>
<h3>The top row: one tab per design</h3>
<ul>
<li>Every design a chat has worked on in the <b>last 10 days</b> gets a tab, newest first.</li>
<li>Under each name: its size in <b>stitches and inches</b>.</li>
<li>A <b>red number</b> on a tab = that many pages are new or changed since you last looked at it.</li>
<li><b>Canvas Sheet</b> is always the last tab (see below).</li>
</ul>
<h3>The second row: that design's pages</h3>
<ul>
<li>The chip on the left repeats the size and mesh (and the finished size, if a background is picked).</li>
<li><b>Stitch Studio</b> = the chart editor. <b>Backgrounds</b> = background choices. <b>Options ...</b> = side-by-side versions to pick from. <b>Print check</b> = how it will print. <b>Transfer</b> = the finished transfer sheet. Anything else is named after its file.</li>
</ul>
<h3>When a chat changes something</h3>
<ul>
<li>New designs and pages show up <b>on their own</b> within about a minute. You never need to reopen this page.</li>
<li>It never reloads the page you are looking at (so you can't lose edits). When a chat has updated it, the button changes to <b>"Updated: reload page"</b>. Click it when you're ready.</li>
<li><b>Open on its own</b> pops the current page into its own Chrome tab.</li>
</ul>
<h3>Canvas Sheet</h3>
<ul>
<li>Check as many designs as you like. <b>Arrange for me</b> packs them onto the fewest pieces of canvas, using as little canvas as it can.</li>
<li>One piece = one sheet of letter paper (8.5 x 11 in) plus 0.25 in of canvas all around for tape, so the biggest piece is <b>9 x 11.5 in</b>. If they don't all fit on one, it adds Piece 2, Piece 3, ...</li>
<li>Drag designs to adjust, use the turn button for a quarter turn, and the swap button to move one to another piece. Red = too close.</li>
</ul>
<h3>Missing or extra tabs</h3>
<ul>
<li>An older design isn't here? Ask any chat: "put Fancy Nancy back on the Workbench".</li>
<li>Don't want one here? Ask: "take Molly McIntyre off the Workbench". The design itself is not touched.</li>
<li><b>Ignore for now</b> hides the design you're on. It comes back <b>by itself</b> as soon as a chat works on it again.</li>
<li><b>Won't pursue</b> hides it for good, even if a chat touches it later.</li>
<li>Both go under the <b>Hidden</b> tab at the end of the top row. Open one there and click <b>Bring back</b>. This is saved in this Chrome only.</li>
</ul>
</div></div></div>
<script>
var DATA = [], frames = {}, cur = {design: null, page: null}, seen = {}, since = 0;
function store(k, v){ try{ if(v===undefined) return localStorage.getItem(k); localStorage.setItem(k, v);}catch(e){ return null; } }
try{ seen = JSON.parse(store("wb_seen") || "{}") || {}; }catch(e){ seen = {}; }
since = +(store("wb_since") || 0); if (!since){ since = Date.now() / 1000; store("wb_since", String(since)); }
var wbStatus = {}, showHidden = false;
try{ wbStatus = JSON.parse(store("wb_status") || "{}") || {}; }catch(e){ wbStatus = {}; }
function newest(d){ var m = d.mtime || 0; d.pages.forEach(function(p){ if (p.mtime > m) m = p.mtime; }); return m; }
function stateOf(d){ var s = wbStatus[d.slug]; if (!s) return null;
  if (s.s === "ignore" && newest(d) > s.t){ delete wbStatus[d.slug]; store("wb_status", JSON.stringify(wbStatus)); return null; }  // a chat worked on it again
  return s.s; }
function visible(){ return DATA.filter(function(d){ return !stateOf(d); }); }
function hidden(){ return DATA.filter(function(d){ return stateOf(d); }); }
function setState(slug, s){
  if (s){ wbStatus[slug] = {s: s, t: Date.now() / 1000}; } else { delete wbStatus[slug]; }
  store("wb_status", JSON.stringify(wbStatus));
  if (s && !showHidden){ var v = visible().filter(function(x){ return x.pages.length; })[0] || visible()[0]; if (v){ show(v.slug, null); return; } }
  renderDesigns(); renderPages();
}
function isNew(d, p){ return p.mtime > (seen[key(d,p)] || since); }
function el(t, cls, txt){ var e = document.createElement(t); if(cls) e.className = cls; if(txt!=null) e.textContent = txt; return e; }
function design(slug){ for (var i=0;i<DATA.length;i++) if (DATA[i].slug===slug) return DATA[i]; return null; }
function key(d, p){ return d.slug + "|" + p.url; }
function renderDesigns(){
  var box = document.getElementById("designs"); box.innerHTML = "";
  var hid = hidden(), list = visible().concat(showHidden ? hid : []);
  list.forEach(function(d){
    var st = stateOf(d);
    var b = el("button", "dtab" + (d.slug===cur.design ? " on" : "") + (st ? " hid" : ""));
    if (d.icon){ var im = el("img"); im.src = d.icon; im.alt = ""; b.appendChild(im); }
    var nm = el("div", "dn"); nm.appendChild(el("span", null, d.name)); if (st){ nm.appendChild(el("small", "tag", st === "wont" ? "Won't pursue" : "Ignored for now")); } else if (d.st){ nm.appendChild(el("small", "dsz", d.st)); } b.appendChild(nm);
    var fresh = d.pages.filter(function(p){ return isNew(d, p); }).length;
    if (fresh && d.slug!==cur.design){ b.appendChild(el("i", "new", String(fresh))); }
    b.onclick = function(){ show(d.slug, null); };
    box.appendChild(b);
  });
  if (hid.length){
    var t = el("button", "dtab hidtog" + (showHidden ? " on" : ""), (showHidden ? "Hide these again" : "Hidden (" + hid.length + ")"));
    t.title = "Designs you marked Ignore for now or Won't pursue";
    t.onclick = function(){ showHidden = !showHidden;
      if (!showHidden){ var c = design(cur.design); if (c && stateOf(c)){ var v = visible()[0]; if (v){ show(v.slug, null); return; } } }
      renderDesigns(); };
    box.appendChild(t);
  }
}
function renderStatus(){
  var d = design(cur.design), ig = document.getElementById("ignore"), wo = document.getElementById("wont");
  var sys = !d || d.slug.charAt(0) === "_";
  ig.style.display = wo.style.display = sys ? "none" : "";
  if (sys) return;
  var st = stateOf(d);
  if (st){ ig.textContent = "Bring back"; ig.className = "tool st back"; ig.title = "Put this design back in the top row";
           wo.style.display = "none"; }
  else { ig.textContent = "Ignore for now"; ig.className = "tool st"; ig.title = "Hide this design until a chat works on it again";
         wo.style.display = ""; }
}
function renderPages(){
  var d = design(cur.design), box = document.getElementById("pages"); box.innerHTML = "";
  document.getElementById("sub").textContent = d ? d.sub : "";
  renderStatus();
  if (!d) return;
  if (!d.pages.length){ box.appendChild(el("span", "", "No pages yet (another chat is still working on it).")); }
  d.pages.forEach(function(p){
    var b = el("button", "ptab" + (p.url===cur.page ? " on" : ""), p.label);
    b.onclick = function(){ show(d.slug, p.url); };
    box.appendChild(b);
  });
}
function show(slug, url){
  var d = design(slug); if (!d) return;
  if (!url){ url = store("wb_page_" + slug); if (!d.pages.some(function(p){return p.url===url;})) url = d.pages.length ? d.pages[0].url : null; }
  cur.design = slug; cur.page = url; store("wb_design", slug); if (url) store("wb_page_" + slug, url);
  document.getElementById("empty").style.display = url ? "none" : "block";
  Object.keys(frames).forEach(function(k){ frames[k].classList.remove("on"); });
  if (url){
    var p = d.pages.filter(function(x){return x.url===url;})[0];
    seen[key(d,p)] = p.mtime; store("wb_seen", JSON.stringify(seen));
    var f = frames[url];
    if (!f){ f = document.createElement("iframe"); f.src = url + "?v=" + Math.round(p.mtime); f.dataset.mtime = p.mtime;
             f.title = d.name + " " + p.label; document.getElementById("stage").appendChild(f); frames[url] = f; }
    f.classList.add("on");
    document.getElementById("pop").href = url;
  }
  renderDesigns(); renderPages();
}
document.getElementById("reload").onclick = function(){
  var f = frames[cur.page]; if (!f) return; var d = design(cur.design);
  var p = d && d.pages.filter(function(x){return x.url===cur.page;})[0];
  f.src = cur.page + "?v=" + Date.now(); if (p){ f.dataset.mtime = p.mtime; }
};
document.getElementById("ignore").onclick = function(){ var d = design(cur.design); if (!d) return;
  setState(d.slug, stateOf(d) ? null : "ignore"); };
document.getElementById("wont").onclick = function(){ var d = design(cur.design); if (d) setState(d.slug, "wont"); };
document.getElementById("helpbtn").onclick = function(){
  var on = document.getElementById("help").classList.toggle("on"); this.classList.toggle("on", on); };
window.workbenchData = function(list){
  DATA = list || [];
  // a page a chat rebuilt shows "Reload page" as updated; we never reload it ourselves (could lose unsaved editing)
  var d = design(cur.design); var rb = document.getElementById("reload");
  var p = d && d.pages.filter(function(x){return x.url===cur.page;})[0];
  var f = frames[cur.page];
  rb.textContent = (p && f && +f.dataset.mtime < p.mtime) ? "Updated: reload page" : "Reload page";
  if (!cur.design || !design(cur.design)){
    var want = store("wb_design"); cur.design = null;
    var first = visible().filter(function(x){ return x.pages.length; })[0] || visible()[0];
    if (want && design(want) && !stateOf(design(want))) show(want, null); else if (first) show(first.slug, null);
    else { renderDesigns(); renderPages(); }
  } else { renderDesigns(); renderPages(); }
};
function poll(){ var s = document.createElement("script"); s.src = ".workbench_data.js?t=" + Date.now();
  s.onload = s.onerror = function(){ s.remove(); }; document.head.appendChild(s); }
poll(); setInterval(poll, 20000);
</script></body></html>
"""


def build(days=10):
    root = paths.media_root()
    tabs = design_tabs(days)
    try:                                       # Canvas Sheet: several designs on one canvas piece, always the last tab
        from tools import build_canvas_sheet
        sp, _ = build_canvas_sheet.build([t["slug"] for t in tabs])
        tabs.append({"slug": "_canvas_sheet", "name": "Canvas Sheet", "st": "several designs, fewest canvas pieces", "icon": "",
                     "sub": "Several designs per canvas piece (up to 9 x 11.5 in): tape, scan, press once per piece, cut apart",
                     "mtime": 0, "pages": [{"label": "Layout", "w": 0, "url": sp.as_uri(), "mtime": sp.stat().st_mtime}]})
    except Exception as e:
        print("canvas sheet skipped:", e, file=sys.stderr)
    try:                                       # Blank Canvases: numbered canvases scanned ahead of time
        from tools import blank_canvases
        if blank_canvases.list_blanks():
            bp = blank_canvases.build_page()
            tabs.append({"slug": "_blank_canvases", "name": "Blank Canvases", "st": "numbered, scanned, ready", "icon": "",
                         "sub": "Numbered canvases scanned ahead of time; a transfer uses 3 of their pin-pricks",
                         "mtime": 0, "pages": [{"label": "Inventory", "w": 0, "url": bp.as_uri(), "mtime": bp.stat().st_mtime}]})
    except Exception as e:
        print("blank canvases skipped:", e, file=sys.stderr)
    data = "workbenchData(" + json.dumps(tabs) + ");\n"
    dp = root / ".workbench_data.js"
    if not dp.exists() or dp.read_text() != data:
        tmp = dp.with_suffix(".tmp"); tmp.write_text(data); os.replace(tmp, dp)
    pp = root / "Workbench.html"
    if not pp.exists() or pp.read_text() != PAGE:
        pp.write_text(PAGE)
    return pp, tabs


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--hours", type=float, default=240)
    ap.add_argument("--open", action="store_true")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args()
    pp, tabs = build(a.hours / 24)
    if not a.quiet:
        for t in tabs:
            print(f"  {t['name']:28} {len(t['pages'])} page(s): " + ", ".join(p["label"] for p in t["pages"]))
        print(pp.as_uri().replace(" ", "%20"))
    if a.open:
        subprocess.run([os.path.expanduser("~/bin/openhtml"), str(pp)])


if __name__ == "__main__":
    main()
