"""Every background stitch behind ONE design, as a circle AND a square, with stitch counts (2026-10-19, buffalo shirt).

    ~/.venvs/needlepoint/bin/python3 -m tools.stitch_options_page --design _buffalo_shirt_57x63_c5_cells.npy \
        --mesh 18 --tonal 54,107,66 --thread "P24 kelly green" --out buffalo_shirt_green_stitches [--circle D] [--square S]

the maker: "I want it as a circle, but I'm not sure ... also just give it as a square. I want a green background.
Can you put on here the stitch counts?" One thread (tonal pair: the lighter shade only shows the units). Circle and
square default to the smallest size that holds the design with a 3-stitch margin (circle: no design stitch past the
edge). Counts = needle in-and-outs, same method as debug/stitch_patterns/speed_rank.py (bg_patterns.stitch_segments);
tent/basketweave = one stitch per background cell. Cards are sorted fastest first (square count).
"""
import argparse, base64, io, os, sys
import numpy as np
from tools import paths
from tools.bg_patterns import compose_background, render_with_lines, stitch_segments, tonal_pair
from tools.bg_stitches import STITCHES

MARGIN = 3


def uri(im):
    b = io.BytesIO(); im.save(b, "PNG"); return base64.b64encode(b.getvalue()).decode()


def render(des, base, n, tonal):
    spec = {**base, "tonal": tonal, "fill_enclosed": False}
    cells, rep = compose_background(des, spec, n, n)
    mask = np.asarray(rep["pattern_mask"]).astype(bool)
    if spec.get("pattern") == "solid":
        count = int(mask.sum())
        from PIL import Image, ImageDraw
        im = Image.fromarray(cells).resize((n * 8, n * 8), Image.NEAREST)
    else:
        count = len(stitch_segments(spec, mask))
        im = render_with_lines(cells, spec, mask, px=8)
    return im, count, int(mask.sum()), rep["outside"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--design", required=True, help="a design slug (its primary cells) or a cells .npy path"); ap.add_argument("--mesh", type=float, default=18)
    ap.add_argument("--tonal", required=True); ap.add_argument("--thread", default="")
    ap.add_argument("--circle", type=float); ap.add_argument("--square", type=float)
    ap.add_argument("--out", required=True, help="page name (written to the design's qa/, or --out-dir)")
    ap.add_argument("--out-dir", help="when --design is a plain .npy path: where the page goes (default scratch/stitch_options)")
    a = ap.parse_args()
    des = np.load(paths.cells_arg(a.design))
    tonal = tuple(int(v) for v in a.tonal.split(","))
    design_st = int((~np.all(des == 255, axis=2)).sum())
    h, w = des.shape[:2]

    sq = round(a.square * a.mesh) if a.square else max(h, w) + 2 * MARGIN
    if a.circle:
        ci = round(a.circle * a.mesh)
    else:                                    # smallest circle with nothing past the edge, then the margin
        ci = max(h, w)
        while compose_background(des, {"shape": "circle", "pattern": "solid", "color": tonal}, ci, ci)[1]["outside"]:
            ci += 1
        ci += 2 * MARGIN
    shapes = [("Circle", {"shape": "circle"}, ci), ("Square", {"shape": "square"}, sq)]

    options = [("Tent / basketweave (plain)", {"pattern": "solid", "color": tonal}, "")]
    skip = {"scotch_3color", "mosaic_3color"}   # same stitches as Scotch / Mosaic; only differ in 3+ colors
    options += [(st["label"], {"pattern": "stitch", "stitch": k}, f'"stitch": "{k}"')
                for k, st in STITCHES.items() if k not in skip]

    cards = []
    for label, base, code in options:
        cols, totals = [], []
        for sname, shape, n in shapes:
            im, count, cells, out = render(des, {**shape, **base}, n, tonal)
            totals.append(count)
            cols.append(f'<div class=sh><img src="data:image/png;base64,{uri(im)}" alt="{label}, {sname}">'
                        f'<p><b>{sname}</b> {n / a.mesh:.2f} in ({n} across)<br>Background: <b>{count:,}</b> stitches'
                        f'{"" if base["pattern"] == "solid" else f" <small>({100 * count / cells:.0f}% of tent)</small>"}'
                        f'<br>With the shirt: <b>{count + design_st:,}</b></p></div>')
        cards.append((totals[1], f'<figure><h3>{label}</h3><code>{code}</code><div class=pair>{"".join(cols)}</div></figure>'))
        print(f"{label:60s} circle {totals[0]:5d}  square {totals[1]:5d}")
    cards.sort(key=lambda c: c[0])

    slug = None if a.design.endswith(".npy") else paths.resolve_slug(a.design)
    out = os.path.join(paths.work_dirs(slug, a.out_dir, "stitch_options")["qa"], f"{a.out}.html")
    open(out, "w").write(f"""<!doctype html><html><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>Green Stitch Options</title><style>
body{{font:15px/1.4 -apple-system,system-ui,sans-serif;margin:24px;background:#faf8f5;color:#222}}
.grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(560px,1fr));gap:24px}}
figure{{margin:0;background:#fff;padding:14px;border-radius:10px;box-shadow:0 1px 3px #0002}}
.pair{{display:flex;gap:14px}} .sh{{flex:1}} .sh img{{width:100%;image-rendering:pixelated}} .sh p{{margin:6px 0 0}}
h3{{margin:0 0 2px}} code{{font-size:12px;color:#888}} small{{color:#666}}</style></head><body>
<h1>Green background stitches: circle and square</h1>
<p>Shirt: {w} x {h} stitches ({w / a.mesh:.1f} x {h / a.mesh:.1f} in on {a.mesh:g} mesh) = <b>{design_st:,} stitches</b>.
Background in ONE thread{f" ({a.thread})" if a.thread else ""}; the lighter green only shows how the stitch units sit.
Circle {ci / a.mesh:.2f} in, square {sq / a.mesh:.2f} in (smallest that hold the shirt with a {MARGIN}-stitch margin).</p>
<p>Stitch count = needle in-and-outs. Tent counts one per square; a long decorative stitch covers several squares, so it is
fewer stitches (faster). <b>Sorted fastest first.</b> Final counts shift slightly once the canvas is scanned.</p>
<div class=grid>{''.join(c for _, c in cards)}</div></body></html>""")
    print("wrote", out, f"| circle {ci} st, square {sq} st, shirt {design_st}")


if __name__ == "__main__":
    main()
