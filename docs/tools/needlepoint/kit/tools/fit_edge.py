"""Tight shape + edge ring for a design (2026-11-27).

Her (after forgetting the circle on BA CAT): the Advent Wreath wants "just a tight crop circle", the bear "an oval",
waffle / ride-on car / red wagon "need some sort of edge to them".

Finds the SMALLEST circle or oval (in stitches; "stitches, not inches") whose edge ring of `--ring` stitches (default 1:
a 1-wide line is easy in tent, see memory multi-hole-stitches; bg_patterns.solid_ring, so its stitches meet side to
side and it reads as a line, not dots) clears every painted design stitch, so the ring is
unbroken and hugs the design. Inside the ring stays bare canvas (solid white fill = unpainted); she can still pick a
fill later on the Backgrounds page, the shape and ring stay.

The spec it writes is an ordinary design.json `background`:
    {"shape": "circle"|"oval", "size_in": s | [w, h], "offset": [r, c], "pattern": "solid", "color": [255,255,255],
     "border": {"width": 1, "color": [r, g, b], "solid_line": true}, "edge_st": [w, h]}
size_in = stitches / design mesh, so build_transfer's measured-mesh rounding lands on the same stitch count
(within a stitch on a canvas that measures off 13.0).

Run:  python -m tools.fit_edge <slug> --shape circle|oval --color R,G,B [--ring 1] [--apply]
      writes designs/<slug>/qa/tight_edge.html (Workbench sub-tab "Tight edge") + qa/tight_edge.png
"""
import argparse, base64, html, io, json, sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from tools import paths
from tools.bg_patterns import compose_background, place, shape_edge_dist, solid_ring
from tools.build_design_library import load_cells

WHITE = np.array([255, 255, 255])


def design_mesh(d):
    m = d.get("mesh") or [13]
    return int(m[0] if isinstance(m, list) else m)


def edge_dist_at(shape, bw, bh, gh, gw, rr, cc):
    """shape_edge_dist evaluated only at cells (rr, cc): same formulas as bg_patterns.shape_edge_dist."""
    cy, cx = (gh - 1) / 2, (gw - 1) / 2
    dy, dx = rr - cy, cc - cx
    if shape == "circle":
        return bw / 2 - np.hypot(dy, dx)
    a, b = bw / 2, bh / 2
    rho2 = (dx / a) ** 2 + (dy / b) ** 2
    grad = 2 * np.hypot(dx / a ** 2, dy / b ** 2)
    dd = (1 - rho2) / np.where(grad > 0, grad, 1)
    return np.minimum(np.where(grad > 0, dd, min(a, b)), min(a, b))


def fit(des, shape, ring, max_off=8):
    painted = ~np.all(des == WHITE, axis=2)
    dr, dc = des.shape[:2]
    rr, cc = np.nonzero(painted)
    offs = sorted(((oy, ox) for oy in range(-max_off, max_off + 1) for ox in range(-max_off, max_off + 1)),
                  key=lambda o: (abs(o[0]) + abs(o[1]), o))
    lo = max(dr, dc) // 2 if shape == "circle" else 0
    if shape == "circle":
        sizes = [(s, s) for s in range(max(4, lo), 3 * max(dr, dc))]
    else:
        sizes = sorted(((w, h) for w in range(max(4, dc // 2), 2 * dc + 2 * ring + 10)
                        for h in range(max(4, dr // 2), 2 * dr + 2 * ring + 10)), key=lambda s: (s[0] * s[1], abs(s[0] - s[1])))
    for bw, bh in sizes:
        for oy, ox in offs:
            gh, gw, r0, c0 = place(dr, dc, bw, bh, (oy, ox))
            # every design cell AND its 8 neighbors inside the shape = no design cell on a 1-deep solid ring;
            # deeper rings: the cell must sit `ring` stitches in (the real check runs in main via solid_ring)
            ok = all(edge_dist_at(shape, bw, bh, gh, gw, rr + r0 + ddy, cc + c0 + ddx).min() >= 0
                     for ddy in range(-ring, ring + 1) for ddx in range(-ring, ring + 1))
            if ok:
                return bw, bh, [oy, ox]
    raise SystemExit("no fit found")


def render(cells, ring_mask, px=10):
    h, w = cells.shape[:2]
    img = Image.new("RGB", (w * px + 1, h * px + 1), (255, 255, 255))
    d = ImageDraw.Draw(img)
    for y in range(h):
        for x in range(w):
            c = tuple(int(v) for v in cells[y, x])
            d.rectangle([x * px, y * px, x * px + px, y * px + px], fill=c, outline=(232, 228, 222))
    return img


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("slug")
    ap.add_argument("--shape", choices=["circle", "oval"], required=True)
    ap.add_argument("--color", required=True, help="ring color R,G,B (take it from the design's own palette)")
    ap.add_argument("--dmc", default="", help="DMC number of the ring color, for the page")
    ap.add_argument("--ring", type=int, default=1)
    ap.add_argument("--note", default="")
    ap.add_argument("--apply", action="store_true", help="write it to design.json background + LOG.md")
    a = ap.parse_args()

    slug = paths.resolve_slug(a.slug)
    d = paths.load_design(slug)
    mesh = design_mesh(d)
    des = load_cells(paths.primary_cells(slug, d))
    color = [int(v) for v in a.color.split(",")]
    bw, bh, off = fit(des, a.shape, a.ring)
    spec = {"shape": a.shape, "size_in": round(bw / mesh, 2) if a.shape == "circle" else [round(bw / mesh, 2), round(bh / mesh, 2)],
            "offset": off, "pattern": "solid", "color": [255, 255, 255],
            "border": {"width": a.ring, "color": color, "solid_line": True}, "edge_st": [bw, bh], "note": "tight edge (tools/fit_edge.py)"}
    out, rep = compose_background(des, spec, bw, bh, (255, 255, 255))
    assert rep["outside"] == 0, rep
    # ring must be unbroken: every cell of the shape's outer band is ring color
    gh, gw = out.shape[:2]
    ed = shape_edge_dist(a.shape, bw, bh, gh, gw)
    band = solid_ring(ed >= 0, a.ring)
    broken = int((~np.all(out[band] == np.array(color), axis=1)).sum())
    assert broken == 0, f"{broken} ring cells covered by the design"
    # crop to the shape
    ys, xs = np.nonzero(ed >= 0)
    out = out[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    qa = paths.qa_dir(slug)
    img = render(out, None)
    img.save(qa / "tight_edge.png")
    buf = io.BytesIO(); img.save(buf, "PNG"); b64 = base64.b64encode(buf.getvalue()).decode()
    w_in, h_in = bw / mesh, bh / mesh
    size_txt = (f"{bw} stitches across = {w_in:.2f} in" if a.shape == "circle"
                else f"{bw} x {bh} stitches = {w_in:.2f} x {h_in:.2f} in")
    dr, dc = des.shape[:2]
    page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(d['name'])} tight edge</title>
<style>:root{{--bg:#fffdf9;--ink:#2a2622;--muted:#7a7068;--line:#e3dcd2}}
@media (prefers-color-scheme:dark){{:root:not([data-theme="light"]){{--bg:#262320;--ink:#ece6de;--muted:#a59b90;--line:#3a3530}}}}
body{{background:var(--bg);color:var(--ink);font:14px/1.45 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;margin:0;padding:18px 16px 40px}}
h1{{font-size:18px;margin:0 0 4px}} .sub{{color:var(--muted);margin:0 0 14px}}
.wrap{{display:flex;gap:22px;flex-wrap:wrap;align-items:flex-start}}
img{{max-width:100%;height:auto;image-rendering:pixelated;border:1px solid var(--line);background:#fff}}
ul{{padding-left:18px;margin:6px 0}} li{{margin:3px 0}} .sw{{display:inline-block;width:14px;height:14px;border:1px solid #0003;vertical-align:-2px;margin-right:4px}}
</style></head><body>
<h1>{html.escape(d['name'])}: tight {a.shape} edge</h1>
<p class="sub">{size_txt} on {mesh} mesh &middot; design {dc} x {dr} stitches</p>
<div class="wrap"><img src="data:image/png;base64,{b64}" width="{img.width}" height="{img.height}" alt="{html.escape(d['name'])} inside a tight {a.shape} edge">
<div><ul>
<li><span class="sw" style="background:rgb({color[0]},{color[1]},{color[2]})"></span>Edge ring: {a.ring} stitch wide{(', DMC ' if a.dmc[:1].isdigit() else ', ') + html.escape(a.dmc) if a.dmc else ''} ({rep['border']} stitches)</li>
<li>Smallest {a.shape} where the ring never touches the design, so the ring is unbroken all the way around.</li>
<li>Inside the ring stays bare canvas ({rep['filled'] - rep['border']} stitches) unless you pick a fill on the Backgrounds tab.</li>
<li>The ring prints on the transfer, so it's on the canvas when you press it.</li>
{('<li>' + html.escape(a.note) + '</li>') if a.note else ''}
</ul></div></div></body></html>"""
    (qa / "tight_edge.html").write_text(page)
    print(json.dumps({"slug": slug, "edge_st": [bw, bh], "inches": [round(w_in, 2), round(h_in, 2)], "offset": off,
                      "ring_stitches": rep["border"], "bare_inside": rep["filled"] - rep["border"]}))
    if a.apply:
        prev = d.get("background")
        if prev:
            (paths.edits_dir(slug) / f"background_before_tight_edge_{paths.today()}.json").write_text(json.dumps(prev, indent=1))
        d["background"] = spec
        paths.save_design(slug, d)
        paths.append_log(slug, f"Tight {a.shape} edge (tools/fit_edge.py): {size_txt} on {mesh} mesh, offset {off}, "
                               f"{a.ring}-stitch ring{' DMC ' + a.dmc if a.dmc and a.dmc[0].isdigit() else (' in ' + a.dmc if a.dmc else '')} {tuple(color)}, inside bare. "
                               f"Page qa/tight_edge.html.{(' ' + a.note) if a.note else ''}")


if __name__ == "__main__":
    main()
