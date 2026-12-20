"""Ornament sizes: can every ornament be a 3.5 or 4 in round? (2026-11-28)

Her: "some of them obviously have to be big, but for a lot of these ornaments they do not have to be that big ... can we
make them three and a half or four inch round?"  (after "curious george doesn't need to be huge").

For every design that isn't size-locked, this finds its finished edge and the gentlest way to reach the target:
  shape   circle (roughly square art), oval (tall/wide art, aspect > 1.25), or rect (art with its own painted frame /
          full background: the frame IS the edge, no ring)
  edge    smallest circle/oval whose 1-stitch ring clears every painted stitch (same rule as tools/fit_edge.py:
          every design cell and its 8 neighbors inside the shape), searched fast: circles by diameter, ovals at the
          art's own aspect
  route   "as is"     edge already <= 4 in on its own mesh
          "18 mesh"   the SAME chart on 18 mesh gets the edge <= 4 in (nothing redrawn)
          "re-chart"  still over 4 in on 18: needs N% fewer stitches (safe for lettering/shapes, risky for faces)
Nothing in any design is changed. Writes a JSON summary + an HTML page (default: under Curious George's qa, where she
asked, so the Workbench shows it as the "ornament sizes" sub-tab).

Run: python -m tools.ornament_sizes [--out-html PATH] [--out-json PATH]
"""
import argparse, base64, html, io, json
from pathlib import Path

import numpy as np
from PIL import Image

from tools import paths
from tools.bg_patterns import compose_background, shape_edge_dist, solid_ring
from tools.build_design_library import load_cells
from tools.fit_edge import edge_dist_at, place

TARGET, SMALL = 4.0, 3.5
TOL = 0.12          # 4.1 in counts as 4 (a stitch or two)
CANVAS = (246, 242, 232)

# size is set by how it's finished; listed at the bottom, not sized as ornaments
LOCKED = {
    "molly-pillow": "5 x 7 velvet pillow window", "grandma-hobbies": "5 x 7 pillow",
    "hot-girls-have-library-cards-5x7": "5 x 7 pillow", "winner-winner": "5 x 7 pillow window",
    "hot-girls-have-library-cards-v2": "padded to 7 x 9 on purpose",
    "kirsten-calico-bookmark": "leather bookmark window", "molly-sweater-bookmark": "leather bookmark window",
    "old-town-alexandria-topo": "big map piece", "stitch-sampler": "sampler", "verdant-map-sampler": "sampler",
    "verdant-practice-strip": "practice strip", "sun-demo": "editor demo", "candle-crown": "crown band, not a round",
}
# my guess: bigger pieces, not ornaments. Shown in their own group so she can move any of them over.
NOT_ORNAMENT = {
    "love-you-a-latte": "9.5 in square with stripes: pillow or frame size",
    "hot-girls-have-library-cards": "the pillow family's tall version",
    "happy-birthday": "7 x 5 banner",
    "miss-rumphius": "7 x 5 scene",
}
# risky to redraw smaller: faces / painted characters (memory: shrinking characters by hand loses them)
FACES = {"angelina-carnation", "bear-green", "curious-george", "paddington", "pooh-eeyore-balloon", "goodnight-moon-fireplace",
         "pilgrim-girl", "advent-angel", "holy-family-set", "three-wise-men", "zoe", "ba-cat", "lucy-lamppost", "miss-rumphius",
         "hunt-club", "geode", "e-house", "cookie-rack"}
# sets: the primary cells file is a sheet of several figures; size ONE figure (kings LOG: 39 x 65 + 2-stitch ring = 43 x 69)
SETS = {"three-wise-men": "Set: sized by one king, 43 x 69 with its ring. The sheet holds two.",
        "holy-family-set": "Set: sized by one figure, 43 x 69 with its ring (matches the kings)."}


def mesh_of(d):
    m = d.get("mesh") or [13]
    return int(m[0] if isinstance(m, list) else m)


def ok_at(painted_rc, dr, dc, shape, bw, bh, off):
    rr, cc = painted_rc
    gh, gw, r0, c0 = place(dr, dc, bw, bh, off)
    for ddy in (-1, 0, 1):
        for ddx in (-1, 0, 1):
            if edge_dist_at(shape, bw, bh, gh, gw, rr + r0 + ddy, cc + c0 + ddx).min() < 0:
                return False
    return True


def fit_fast(des, shape):
    painted = ~np.all(des == 255, axis=2)        # white THREAD (e.g. 252) is a stitch; only pure white is bare
    dr, dc = des.shape[:2]
    rr, cc = np.nonzero(painted)
    # outline cells are enough for a convex shape test
    from scipy import ndimage
    edge = painted & ~ndimage.binary_erosion(painted)
    pr = np.nonzero(edge)
    offs = sorted(((oy, ox) for oy in range(-3, 4) for ox in range(-3, 4)), key=lambda o: (abs(o[0]) + abs(o[1]), o))
    # center the painted bbox: start offset
    if shape == "circle":
        lo = max(rr.max() - rr.min(), cc.max() - cc.min()) + 3
        for s in range(lo, 4 * max(dr, dc)):
            for off in offs:
                if ok_at(pr, dr, dc, shape, s, s, off):
                    return s, s, list(off)
    else:
        # ovals: try aspects from round to 1.3x the art's own; keep the one with the shortest long side
        w0, h0 = cc.max() - cc.min() + 3, rr.max() - rr.min() + 3
        art = max(w0, h0) / min(w0, h0)
        best = None
        for asp in np.linspace(1.0, art * 1.3, 25):
            for k in np.arange(0.8, 2.0, 0.01):
                short = min(w0, h0) * k
                bw, bh = (int(round(short)), int(round(short * asp))) if h0 >= w0 else (int(round(short * asp)), int(round(short)))
                hit = next((off for off in offs if ok_at(pr, dr, dc, shape, bw, bh, off)), None)
                if hit is not None:
                    if best is None or max(bw, bh) < max(best[0], best[1]) or (max(bw, bh) == max(best[0], best[1]) and bw * bh < best[0] * best[1]):
                        best = (bw, bh, list(hit))
                    break
        if best:
            return best
    raise RuntimeError("no fit")


def ring_color(des):
    px = des.reshape(-1, 3)
    px = px[~np.all(px >= 245, axis=1)]
    cols, n = np.unique(px, axis=0, return_counts=True)
    top = cols[np.argsort(-n)[:6]]
    return [int(v) for v in top[np.argmin(top.sum(1))]]


def uri(cells, px=4):
    rgb = cells[..., :3].astype(np.uint8).copy()
    rgb[np.all(rgb == 255, axis=-1)] = CANVAS
    h, w = rgb.shape[:2]
    im = Image.fromarray(rgb).resize((w * px, h * px), Image.NEAREST)
    b = io.BytesIO(); im.save(b, "PNG")
    return "data:image/png;base64," + base64.b64encode(b.getvalue()).decode()


def analyse(slug):
    d = paths.load_design(slug)
    pc = paths.primary_cells(slug, d)
    des = load_cells(pc) if pc else None
    if des is None:
        return None
    mesh = mesh_of(d)
    dr, dc = des.shape[:2]
    ring = np.concatenate([des[0], des[-1], des[:, 0], des[:, -1]])
    painted = ~np.all(des == 255, axis=2)
    rr, cc = np.nonzero(painted)
    fill = painted.sum() / ((rr.max() - rr.min() + 1) * (cc.max() - cc.min() + 1))
    framed = (~np.all(ring == 255, axis=1)).mean() >= 0.9 or fill >= 0.95   # painted frame / full background / ticket
    aspect = max(dr, dc) / min(dr, dc)
    out = dict(slug=slug, name=d.get("name") or slug, mesh=mesh, w=dc, h=dr, lic=bool(d.get("licensing")))
    if slug in SETS:
        out.update(shape="rect", edge=[43, 69], off=[0, 0], note=SETS[slug])
        finished = des
    elif framed:
        out.update(shape="rect", edge=[dc, dr], off=[0, 0])
        finished = des
    else:
        shape, (bw, bh, off) = "circle", fit_fast(des, "circle")
        if aspect > 1.1:
            ow, oh, ooff = fit_fast(des, "oval")
            if max(ow, oh) + 2 < bw:                 # an oval only when it is clearly smaller than the round
                shape, bw, bh, off = "oval", ow, oh, ooff
        col = ring_color(des)
        spec = {"shape": shape, "size_in": bw / mesh, "offset": off, "pattern": "solid", "color": [255, 255, 255],
                "border": {"width": 1, "color": col, "solid_line": True}}
        cells, rep = compose_background(des, spec, bw, bh, (255, 255, 255))
        gh, gw = cells.shape[:2]
        ed = shape_edge_dist(shape, bw, bh, gh, gw)
        band = solid_ring(ed >= 0, 1)
        broken = int((~np.all(cells[band] == np.array(col), axis=1)).sum())
        ys, xs = np.nonzero(ed >= 0)
        finished = cells[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
        out.update(shape=shape, edge=[bw, bh], off=off, ring_rgb=col, ring_broken=broken, outside=rep["outside"])
    long_st = max(out["edge"])
    on = {m: round(long_st / m, 2) for m in (13, 18)}
    if mesh == 18:
        on.pop(13)
    if mesh == 12:
        on[12] = round(long_st / 12, 2)
    out["inches"] = on
    here = long_st / mesh
    if here <= TARGET + TOL:
        route = "as is"
    elif mesh < 18 and long_st / 18 <= TARGET + TOL:
        route = "18 mesh"
    else:
        route = "re-chart"
    out["route"] = route
    out["fits_35"] = {m: long_st / m <= SMALL + TOL for m in on}
    if route == "re-chart":
        out["need_pct_18"] = round(100 * (1 - (TARGET * 18) / long_st))
        out["need_pct_13"] = round(100 * (1 - (TARGET * 13) / long_st))
    out["redraw_risk"] = "faces" if slug in FACES else "safe"
    out["_today"] = des
    out["_finished"] = finished
    return out


CSS = """
:root{--bg:#f2eee4;--ink:#2b2420;--mute:#6b625a;--card:#fbf9f4;--line:#ddd5c6;--ok:#2f6b4f;--okbg:#e4f0e8;--mid:#8a6a14;--warn:#9a4a2a}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){--bg:#1f1c19;--ink:#efe9df;--mute:#b3a99c;--card:#2a2622;--line:#443d36;--ok:#8fd1ad;--okbg:#23382c;--mid:#e0c068;--warn:#e2a17f}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.5 -apple-system,"Segoe UI",Helvetica,Arial,sans-serif;padding:24px 16px 64px}
.wrap{max-width:1250px;margin:0 auto}
h1{font-size:26px;margin:0 0 6px} h2{font-size:20px;margin:34px 0 4px} h3{font-size:16px;margin:0}
.lead{color:var(--mute);max-width:860px;margin:0 0 10px} .meta{color:var(--mute);font-size:14px;margin:2px 0 0}
.sum{display:flex;gap:10px;flex-wrap:wrap;margin:14px 0}
.sum div{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:10px 14px;min-width:150px}
.sum b{display:block;font-size:26px;line-height:1.1}
.d{display:grid;grid-template-columns:28px minmax(170px,260px) 1fr;gap:12px;align-items:end;padding:12px 0;border-top:1px solid var(--line)}
.d>*{min-width:0} .d input{width:20px;height:20px;margin:0 0 6px}
.pair{display:flex;gap:20px;align-items:flex-end;flex-wrap:wrap} .pair figure{margin:0;max-width:100%}
.pair figcaption{font-size:13px;color:var(--mute)} .pair figcaption b{color:var(--ink)}
img.st{display:block;max-width:100%;height:auto;image-rendering:pixelated;margin-bottom:6px}
.pill{display:inline-block;font-size:12px;font-weight:600;padding:1px 9px;border-radius:99px;margin:4px 6px 0 0;color:var(--bg)}
.p-ok{background:var(--ok)} .p-mid{background:var(--mid)} .p-warn{background:var(--warn)}
.bar{position:sticky;top:0;z-index:2;background:var(--bg);padding:8px 0;border-bottom:1px solid var(--line);display:flex;gap:12px;align-items:center;flex-wrap:wrap}
button{font:inherit;padding:6px 14px;border-radius:8px;border:1px solid var(--ok);background:var(--ok);color:var(--bg);cursor:pointer}
#out{font-size:14px;color:var(--mute)}
@media (max-width:640px){.d{grid-template-columns:28px 1fr}.d .pair{grid-column:1/-1}}
"""

PPI = 48


def row(o, check=True, note=""):
    m = o["mesh"]
    long_st = max(o["edge"])
    figs = [f'<figure><img class="st" alt="{html.escape(o["name"])} today" src="{uri(o["_today"])}" style="width:{round(o["w"] / m * PPI)}px">'
            f'<figcaption><b>Today</b> · {o["w"]} x {o["h"]} st · {o["w"] / m:.1f} x {o["h"] / m:.1f} in on {m}</figcaption></figure>']
    if note == "" and o["slug"] not in SETS:
        tm = m if o["route"] == "as is" else 18
        fw, fh = o["_finished"].shape[1], o["_finished"].shape[0]
        shape_word = {"circle": "round", "oval": "oval", "rect": "its own frame"}[o["shape"]]
        figs.append(f'<figure><img class="st" alt="{html.escape(o["name"])} finished {shape_word}" src="{uri(o["_finished"])}" '
                    f'style="width:{round(fw / tm * PPI)}px"><figcaption><b>{"Ornament" if o["route"] != "re-chart" else "On 18, still"}</b> · '
                    f'{shape_word} {fw} x {fh} st · {fw / tm:.1f} x {fh / tm:.1f} in on {tm}</figcaption></figure>')
    pills = ""
    if not note:
        if o["route"] == "as is":
            pills += '<span class="pill p-ok">fits now</span>'
        elif o["route"] == "18 mesh":
            pills += '<span class="pill p-ok">fits on 18 mesh</span>'
        else:
            pills += (f'<span class="pill p-mid">needs {o["need_pct_18"]}% fewer stitches on 18</span>'
                      + ('<span class="pill p-warn">face: redraw is risky</span>' if o["redraw_risk"] == "faces" else '<span class="pill p-ok">safe to redraw</span>'))
        if any(o["fits_35"].values()):
            mm = [str(k) for k, v in o["fits_35"].items() if v]
            pills += f'<span class="pill p-ok">3.5 in on {" or ".join(mm)}</span>'
    box = f'<input type="checkbox" value="{o["slug"]}" aria-label="{html.escape(o["name"])}">' if check else "<span></span>"
    n = note or o.get("note", "")
    return (f'<div class="d">{box}<div><h3>{html.escape(o["name"])}</h3>'
            f'<p class="meta">edge {long_st} st across ({"; ".join(f"{v:.1f} in on {k}" for k, v in sorted(o["inches"].items()))})</p>'
            f'{f"<p class=meta>{html.escape(n)}</p>" if n else ""}<div>{pills}</div></div><div class="pair">{"".join(figs)}</div></div>')


def page(rows, locked, notorn, nocells):
    asis = [o for o in rows if o["route"] == "as is"]
    m18 = [o for o in rows if o["route"] == "18 mesh"]
    rc = [o for o in rows if o["route"] == "re-chart"]
    key = lambda o: -max(o["edge"]) / o["mesh"]
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Ornament Sizes</title><style>{CSS}</style></head><body><div class="wrap">
<h1>Can every ornament be a 3.5 or 4 in round?</h1>
<p class="lead">Each ornament gets its finished edge: a tight round with a 1-stitch ring (an oval for tall pieces, or the
painted frame for framed ones). Then I took the gentlest way to get it to 4 in or under: leave it as it is, put the same chart
on 18 mesh (nothing redrawn), or, if it's still too big, mark how many fewer stitches it needs. Pictures are at the same scale ({PPI} px = 1 in).
Ring colors here are placeholders. Nothing in any design has been changed yet.</p>
<div class="sum"><div><b>{len(asis)}</b>fit now</div><div><b>{len(m18)}</b>fit on 18 mesh</div><div><b>{len(rc)}</b>need a smaller re-chart</div><div><b>{len(notorn)}</b>bigger pieces (not ornaments?)</div></div>
<div class="bar"><button id="copy" type="button">Copy my picks</button><span id="out">Tick the ones to make, then copy and paste into the chat.</span></div>
<h2>Fit on 18 mesh ({len(m18)})</h2><p class="lead">The same chart, stitched on 18 instead of 13. Needs thinner thread.</p>
{''.join(row(o) for o in sorted(m18, key=key))}
<h2>Still over 4 in on 18 ({len(rc)})</h2><p class="lead">These need a smaller chart. Lettering, frames and shapes redraw fine. Faces and painted scenes don't,
so the honest options for those are: 18 mesh at a little over 4 in, or keep them as bigger pieces.</p>
{''.join(row(o) for o in sorted(rc, key=key))}
<h2>Already 4 in or under ({len(asis)})</h2><p class="lead">Nothing to do. Ticking one means "make it 3.5 in", where the pills say that works.</p>
{''.join(row(o) for o in sorted(asis, key=key))}
<h2>Bigger pieces, not ornaments? ({len(notorn)})</h2><p class="lead">My guess from their size and shape. Tick any that should be an ornament too.</p>
{''.join(row(o, True, NOT_ORNAMENT[o["slug"]]) for o in notorn)}
<h2>Size set by the finish ({len(locked)})</h2>
{''.join(row(o, False, LOCKED[o["slug"]]) for o in locked)}
<p class="meta" style="margin-top:20px">No chart yet, so not sized: {html.escape(", ".join(nocells))}.</p>
<p class="meta">Built by tools/ornament_sizes.py. Edges use the tight-edge rule (every design stitch and its neighbors inside the shape, unbroken ring).</p>
<script>
document.getElementById('copy').onclick=async()=>{{
 const v=[...document.querySelectorAll('input:checked')].map(i=>i.value);
 const t=v.length?('Make ornament versions: '+v.join(', ')):'No picks yet';
 try{{await navigator.clipboard.writeText(t);document.getElementById('out').textContent='Copied: '+t}}catch(e){{document.getElementById('out').textContent=t}}
}};
</script></div></body></html>"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-html", default=str(paths.designs_dir() / "curious-george" / "qa" / "ornament_sizes.html"))
    ap.add_argument("--out-json", default=str(paths.designs_dir() / "curious-george" / "qa" / "ornament_sizes.json"))
    a = ap.parse_args()
    rows, locked, notorn, nocells = [], [], [], []
    for p in sorted(paths.designs_dir().iterdir()):
        if not (p / "design.json").exists():
            continue
        try:
            o = analyse(p.name)
        except Exception as e:
            print("skip", p.name, e)
            o = None
        if o is None:
            nocells.append(p.name)
            continue
        (locked if p.name in LOCKED else notorn if p.name in NOT_ORNAMENT else rows).append(o)
        print(f'{p.name:34} {o["shape"]:6} edge {o["edge"]} {o["route"]:8} {o["inches"]}'
              + (f' ring_broken={o.get("ring_broken")} outside={o.get("outside")}' if o.get("ring_broken") or o.get("outside") else ""))
    Path(a.out_html).write_text(page(rows, locked, notorn, nocells))
    js = [{k: v for k, v in o.items() if not k.startswith("_")} for o in rows + notorn + locked]
    Path(a.out_json).write_text(json.dumps(js, indent=1))
    print("wrote", a.out_html)


if __name__ == "__main__":
    main()
