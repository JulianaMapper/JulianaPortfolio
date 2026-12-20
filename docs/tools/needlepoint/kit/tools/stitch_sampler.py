"""Stitch sampler (2026-10-17): every decorative-stitch background in bg_stitches.py on one self-contained page.

    ~/.venvs/needlepoint/bin/python3 -m tools.stitch_sampler [--design _needle_cells.npy --size 1.5 --mesh 18]
        [--rect W H] [--colors R,G,B R,G,B] [--out NAME]   (2026-10-19, buffalo shirt: rectangle, own 2 colors, own page)

Per stitch: a big plain swatch (46-stitch circle, all its classes in 4 colors) so the structure reads, plus the stitch
in 2 colors behind a design at its real size (default: the Needle, 27 stitches on 18 mesh). Badges say whether the tile
matched an independent stitch reference or was measured from printed canvases only, and how it fares on a mini.
"""
import argparse, base64, io, os, sys
import numpy as np
from PIL import Image, ImageDraw
from tools import paths
from tools.bg_patterns import compose_background, render_with_lines
from tools.bg_stitches import STITCHES, stitches_for

FOUR = [(141, 166, 117), (255, 251, 239), (195, 105, 94), (227, 203, 227)]   # sage, cream, coral, lavender
TWO = [(136, 175, 93), (246, 218, 145)]                                    # Needle's lime + light yellow


def png(cells, px):
    h, w = cells.shape[:2]
    im = Image.fromarray(cells).resize((w * px, h * px), Image.NEAREST); d = ImageDraw.Draw(im)
    for x in range(0, w * px + 1, px): d.line([x, 0, x, h * px], fill=(228, 228, 228))
    for y in range(0, h * px + 1, px): d.line([0, y, w * px, y], fill=(228, 228, 228))
    b = io.BytesIO(); im.save(b, "PNG"); return base64.b64encode(b.getvalue()).decode()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--design", required=True, help="a design slug (its primary cells) or a cells .npy path"); ap.add_argument("--size", type=float, default=1.5)
    ap.add_argument("--mesh", type=float, default=18)
    ap.add_argument("--rect", type=float, nargs=2, metavar=("W", "H"), help="rectangle in inches instead of a circle")
    ap.add_argument("--colors", nargs=2, metavar="R,G,B", help="the 2 background colors behind the design")
    ap.add_argument("--out", default="stitch_sampler", help="page name (written to the design's qa/, or --out-dir)")
    ap.add_argument("--out-dir", help="when --design is a plain .npy path: where the page goes (default scratch/stitch_sampler)")
    ap.add_argument("--use", help='only stitches recommended for this use, e.g. "water" (bg_stitches "uses")')
    ap.add_argument("--keys", nargs="+", help="only these stitch keys (in this order)")
    ap.add_argument("--title", help="page heading")
    a = ap.parse_args()
    cells_path = paths.cells_arg(a.design)
    des = np.load(cells_path); n = round(a.size * a.mesh)
    two = [tuple(int(v) for v in c.split(",")) for c in a.colors] if a.colors else TWO
    shape = {"shape": "rect", "size_in": tuple(a.rect)} if a.rect else {"shape": "circle"}
    bw, bh = (round(a.rect[0] * a.mesh), round(a.rect[1] * a.mesh)) if a.rect else (n, n)
    blank = np.full((1, 1, 3), 255, np.uint8)
    cards = []
    keys = a.keys or (stitches_for(a.use) if a.use else list(STITCHES))
    for key in keys:
        st = STITCHES[key]
        big, _ = compose_background(blank, {"shape": "circle", "pattern": "stitch", "stitch": key, "colors": FOUR}, 46, 46)
        sspec = {**shape, "pattern": "stitch", "stitch": key, "colors": two, "fill_enclosed": True}
        small, srep = compose_background(des, sspec, bw, bh)
        lines = render_with_lines(small, sspec, srep["pattern_mask"], px=10)
        b = io.BytesIO(); lines.save(b, "PNG"); lines_uri = base64.b64encode(b.getvalue()).decode()
        badge = {"reference": '<span class="b ok">matched an independent stitch guide</span>',
                 "card": '<span class="b mid">matched the maker\'s stitch card</span>',
                 "print": '<span class="b warn">from the printed canvas only</span>'}[st["verified"]]
        mini = f'<span class="b">mini: {st["mini"]}</span>'
        uses = "".join(f'<span class="b use">{u}</span>' for u in st.get("uses", {}))
        notes = "".join(f"<p class=n>{t}</p>" for t in (st.get("uses", {}).get(a.use) if a.use else None,
                                                         st.get("approx"), st.get("note")) if t)
        cards.append(f'<figure><div class=pair><img class=big src="data:image/png;base64,{png(big, 6)}">'
                     f'<img class=small src="data:image/png;base64,{lines_uri}"></div><figcaption><h3>{st["label"]}</h3>'
                     f'<code>"stitch": "{key}"</code><div>{badge} {mini} {uses}</div>{notes}</figcaption></figure>')
    slug = None if a.design.endswith(".npy") else paths.resolve_slug(a.design)
    out = os.path.join(paths.work_dirs(slug, a.out_dir, "stitch_sampler")["qa"], f"{a.out}.html")
    where = f"{bw} x {bh} stitches, {a.rect[0]:g} x {a.rect[1]:g} in" if a.rect else f"{n} stitches, {a.size:g} in"
    open(out, "w").write(f"""<!doctype html><html><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>{(a.use or "").title() + " " if a.use else ""}Stitch Sampler</title><style>
body{{font:15px/1.4 -apple-system,system-ui,sans-serif;margin:24px;background:#faf8f5;color:#222}}
.grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(420px,1fr));gap:24px}}
figure{{margin:0;background:#fff;padding:14px;border-radius:10px;box-shadow:0 1px 3px #0002}}
.pair{{display:flex;gap:12px;align-items:center}} .big{{width:62%;image-rendering:pixelated}} .small{{width:34%;image-rendering:pixelated}}
h3{{margin:10px 0 2px}} code{{font-size:12px;color:#666}} .b{{display:inline-block;font-size:12px;padding:2px 8px;border-radius:10px;background:#eee;margin:6px 4px 0 0}}
.ok{{background:#e1f0dc;color:#2d5a1e}} .mid{{background:#fdf3c8;color:#6b5300}} .warn{{background:#fbe7d6;color:#8a4210}} .n{{margin:6px 0 0;font-size:13px;color:#555}} .use{{background:#dceaf5;color:#1d4a6e}}
</style></head><body><h1>{a.title or (f"Stitches for {a.use}" if a.use else "Stitch sampler: decorative-stitch backgrounds")}</h1>{f"<p>{len(keys)} stitches tagged <b>{a.use}</b>; the line under each name says where it fits and who recommends it.</p>" if a.use else ""}
<p>Left: the stitch's layout on a 46-stitch circle, every unit class in its own color. Right: how the TRANSFER prints it,
as stitch lines (each stitch one line over its intersections, so lengths read even in one color), in 2 colors behind {cells_path.name.strip('_').replace('_cells.npy', '')} at its real size ({where} on {a.mesh:g} mesh).
One square = one stitch. Stitches slant / ; any stitch can be reversed with <code>"mirror": true</code>.</p>
<div class=grid>{''.join(cards)}</div></body></html>""")
    print("wrote", out)


if __name__ == "__main__":
    main()
