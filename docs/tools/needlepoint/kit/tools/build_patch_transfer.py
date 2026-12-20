#!/usr/bin/env python3
"""Sublimation transfer for a BLANK PATCH (no canvas, no pinholes): fit an image to the patch's real shape.

    ~/.venvs/needlepoint/bin/python3 -m tools.build_patch_transfer "Art.png" --design ask-me-hat --tag patch_art
    ~/.venvs/needlepoint/bin/python3 -m tools.build_patch_transfer little-blue-truck --design ask-me-hat --tag patch_truck --fit contain --bg 204,217,177

ART is an image path, a cells .npy path, or a design slug (its primary cells). --design is the design folder the patch
belongs to: the transfer goes to its transfer/, the face-up preview to its qa/, and the patch shape is looked up in its
data/ (then in every other design's data/).

The patch shape comes from <shape>.json in a design's data/ folder (measured from a spatial photo with the spatial-measure
skill; default = the 3.25x2 barrel patch, designs/ask-me-hat/data/barrel_3.25x2_shape.json). The image fills the WHITE area (--fit cover crops the overflow,
--fit contain letterboxes onto --bg) plus BLEED_MM under the dark merrow border so no white gap shows after
pressing. Output = transfer/<TAG>_transfer.png, letter @ 300 DPI, MIRRORED, centered, with 4 small corner
ticks just OUTSIDE the patch for lining it up (they never touch the patch). Gang it with the canvas
transfers: np gang ndlpt little-blue-truck <design>:<TAG> --out NAME. Face-up check image:
qa/<TAG>_patch_preview.png (design on a mock patch, dark border drawn), opened for her.
"""
import argparse
import json
import os
import subprocess

import sys

import numpy as np
from PIL import Image, ImageDraw

from tools import paths

DPI = 300
PAGE_IN = (8.5, 11)
BLEED_MM = 1.5            # past the white edge, under the dark border
TICK_GAP_MM, TICK_MM = 2.0, 4.0
BORDER_RGB = (60, 66, 64)  # mock merrow border for the preview only


def mm2px(mm):
    return mm / 25.4 * DPI


def load_art(path, bg):
    """Image file, or a design cells .npy (H x W x 3, one color per stitch; white = bare)."""
    if path.endswith(".npy"):
        a = np.load(path)
        im = Image.fromarray(a.astype(np.uint8)[..., :3])
        if bg:  # bare canvas OUTSIDE the design (white reachable from the edge) takes the background; white eyes stay
            im = Image.fromarray(np.pad(a.astype(np.uint8)[..., :3], ((1, 1), (1, 1), (0, 0)), constant_values=255))
            ImageDraw.floodfill(im, (0, 0), bg, thresh=0)
            im = im.crop((1, 1, im.width - 1, im.height - 1))
        return im, True
    im = Image.open(path).convert("RGB")
    return im, max(im.size) < 200          # small images are pixel art: keep square pixels


def poly_px(pts, cx, cy):
    return [(cx + mm2px(x), cy + mm2px(y)) for x, y in pts]


def grow(pts, mm):
    """Push each outline point outward from the center by mm (fine for this convex shape)."""
    p = np.array(pts, float)
    r = np.hypot(p[:, 0], p[:, 1])
    return (p * ((r + mm) / r)[:, None]).tolist()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("art", help="image file, design cells .npy, or a design slug (its primary cells)")
    ap.add_argument("--tag", required=True)
    ap.add_argument("--design", required=True, help="the design folder this patch belongs to (e.g. ask-me-hat)")
    ap.add_argument("--shape", default="barrel_3.25x2_shape", help="<shape>.json in a design's data/ folder")
    ap.add_argument("--fit", choices=["cover", "contain"], default="cover")
    ap.add_argument("--bg", default=None, help="r,g,b behind the art (contain) / for bare npy cells")
    ap.add_argument("--shift", default="0,0", help="move the art x,y in mm inside the patch (cover crop)")
    ap.add_argument("--no-open", action="store_true")
    a = ap.parse_args()

    try:
        slug = paths.resolve_slug(a.design)
        shape_files = [paths.design_dir(slug) / "data" / f"{a.shape}.json"] + \
            sorted(paths.designs_dir().glob(f"*/data/{a.shape}.json"))
        shape_file = next((f for f in shape_files if f.is_file()), None)
        if shape_file is None:
            sys.exit(f"ABORT: I can't find {a.shape}.json in any design's data/ folder.")
        art_path = a.art if (a.art.endswith(".npy") or os.path.isfile(a.art)) else str(paths.cells_arg(a.art))
    except paths.PathsError as e:
        sys.exit(f"ABORT: {e}")
    shape = json.load(open(shape_file))
    bg = tuple(int(v) for v in a.bg.split(",")) if a.bg else None
    art, pixel_art = load_art(art_path, bg)
    resample = Image.NEAREST if pixel_art else Image.LANCZOS

    W, H = int(PAGE_IN[0] * DPI), int(PAGE_IN[1] * DPI)
    cx, cy = W / 2, H / 2
    print_poly = poly_px(grow(shape["inner"], BLEED_MM), cx, cy)
    xs, ys = [p[0] for p in print_poly], [p[1] for p in print_poly]
    bw, bh = max(xs) - min(xs), max(ys) - min(ys)

    # scale art to the print area (white + bleed)
    s = max(bw / art.width, bh / art.height) if a.fit == "cover" else min(bw / art.width, bh / art.height)
    if pixel_art and s >= 1:
        s = max(1, int(s)) if a.fit == "contain" else int(np.ceil(s))   # whole pixels per stitch
    art_s = art.resize((round(art.width * s), round(art.height * s)), resample)
    dx, dy = (mm2px(float(v)) for v in a.shift.split(","))
    face = Image.new("RGB", (W, H), bg or (255, 255, 255))
    face.paste(art_s, (round(cx - art_s.width / 2 + dx), round(cy - art_s.height / 2 + dy)))

    mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mask).polygon(print_poly, fill=255)
    page = Image.new("RGB", (W, H), "white")
    page.paste(face, (0, 0), mask)

    # corner ticks outside the patch's outer edge (L shapes at the outer bounding box)
    op = poly_px(shape["outer"], cx, cy)
    x0, x1 = min(p[0] for p in op) - mm2px(TICK_GAP_MM), max(p[0] for p in op) + mm2px(TICK_GAP_MM)
    y0, y1 = min(p[1] for p in op) - mm2px(TICK_GAP_MM), max(p[1] for p in op) + mm2px(TICK_GAP_MM)
    d, t = ImageDraw.Draw(page), mm2px(TICK_MM)
    for (x, sx) in ((x0, 1), (x1, -1)):
        for (y, sy) in ((y0, 1), (y1, -1)):
            d.line([(x, y), (x + sx * t, y)], fill="black", width=3)
            d.line([(x, y), (x, y + sy * t)], fill="black", width=3)

    # face-up preview on a mock patch (border + white edge), cropped
    prev = Image.new("RGB", (W, H), (205, 222, 196))
    ImageDraw.Draw(prev).polygon(poly_px(grow(shape["outer"], 0.4), cx, cy), fill=(235, 235, 230))
    ImageDraw.Draw(prev).polygon(op, fill=BORDER_RGB)
    inner = Image.new("L", (W, H), 0)
    ImageDraw.Draw(inner).polygon(poly_px(shape["inner"], cx, cy), fill=255)
    prev.paste(page, (0, 0), inner)
    pad = int(mm2px(8))
    prev = prev.crop((int(x0) - pad, int(y0) - pad, int(x1) + pad, int(y1) + pad))

    paths.ensure_subdirs(slug, ("transfer", "qa"))
    out = os.path.join(paths.transfer_dir(slug), f"{a.tag}_transfer.png")
    page.transpose(Image.FLIP_LEFT_RIGHT).save(out, dpi=(DPI, DPI))
    pv = os.path.join(paths.qa_dir(slug), f"{a.tag}_patch_preview.png")
    prev.save(pv, dpi=(DPI, DPI))
    ow, oh = shape["outer_mm"]
    iw, ih = shape["inner_white_mm"]
    print(f"patch {ow / 25.4:.2f} x {oh / 25.4:.2f} in (white {iw / 25.4:.2f} x {ih / 25.4:.2f} in); "
          f"art {art.width}x{art.height} -> {art_s.width / DPI:.2f} x {art_s.height / DPI:.2f} in ({a.fit})")
    print(f"wrote {out} (mirrored) + {pv}")
    if not a.no_open:
        subprocess.run(["open", pv])


if __name__ == "__main__":
    main()
