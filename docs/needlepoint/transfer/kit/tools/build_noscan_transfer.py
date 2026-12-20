#!/usr/bin/env python3
"""NO-SCAN transfer: "I'm ready to print this" without scanning a canvas (2026-10-10).

Lays the design on an IDEAL lattice (holes/in x DPI), centered on the letter page, mirrored for
the face-down press, with a center crosshair + edge tick marks (a tick every 10 stitches, longer
at the middle) for aligning by hand, and a printed warning. No pinholes, no crossing detection.
Print it with `np print` exactly like any other transfer (100%, 8.5x11 PNG at its DPI).

    np noscan little-blue-truck --hpi 13.6 [--background '{"shape":"circle","size_in":3.5,...}']
    (underneath: ~/.venvs/needlepoint/bin/python3 -m tools.build_noscan_transfer DESIGN_OR_NPY --hpi 13.6)

DESIGN is a design slug (primary cells; background and mesh come from design.json; the transfer is written to the design's
transfer/ as <tag>_noscan_transfer.png so it never overwrites a real scan-based transfer) or a cells .npy path
(then pass --tag and --out-dir).

--hpi is the canvas's MEASURED holes/inch (last canvases: 13.6-13.9 on nominal 13 = ~5% drift).
No --hpi: the run stops and asks; pass --nominal to accept the stated mesh count (--mesh, default 13).
Best way to get hpi: count the holes across a long span (50+) and divide by its length in inches.
"""
import argparse
import json
import os
import sys
from collections import Counter

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from tools import paths
from tools.bg_patterns import compose_background, normalize_spec

BG, DPI, MARGIN_IN = (255, 255, 255), 300, 0.25


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("design", help="a design slug (its primary cells), or a cells .npy (rows, cols, 3) uint8, white = unpainted")
    ap.add_argument("--tag", help="file tag (default: the design's tag + _noscan; required with a plain .npy)")
    ap.add_argument("--hpi", type=float, help="measured holes per inch of the canvas")
    ap.add_argument("--nominal", action="store_true", help="accept --mesh as the holes/in")
    ap.add_argument("--mesh", type=float, default=None, help="nominal mesh (default: design.json, else 13)")
    ap.add_argument("--background", help="background spec as JSON (default: design.json's background)")
    ap.add_argument("--out-dir", default=None, help="default: the design's transfer/ folder")
    ap.add_argument("--page", choices=("letter", "legal"), default="letter",
                    help="paper: letter 8.5x11 (default) or legal 8.5x14 (2026-12-04, Verdant + car and wagon)")
    a = ap.parse_args()
    slug = None if a.design.endswith(".npy") else paths.resolve_slug(a.design)
    try:
        cells_path = paths.cells_arg(a.design)
    except paths.PathsError as e:
        sys.exit(f"ABORT: {e}")
    d_json = paths.load_design(slug) if slug else {}
    if slug is None and not (a.tag and a.out_dir):
        sys.exit("ABORT: with a plain .npy give --tag and --out-dir.")
    if a.mesh is None:
        a.mesh = float(paths.design_mesh(d_json, 13) or 13)
    a.tag = a.tag or (paths.tag(slug, d_json) + "_noscan")
    a.out_dir = a.out_dir or str(paths.transfer_dir(slug))
    if a.hpi is None and not a.nominal:
        sys.exit("ASK MAKER first: what is this canvas's holes per inch? Last canvases measured 13.6-13.9 "
                 "on a nominal 13 (~5% drift). Count the holes across 50+ and divide by the inches, then pass "
                 "--hpi N. Or pass --nominal to use the stated mesh and accept the drift.")
    hpi = a.hpi or a.mesh
    pitch = DPI / hpi
    design = np.load(cells_path)
    spec = json.loads(a.background) if a.background else d_json.get("background")
    if spec:
        spec = normalize_spec(spec)
        size = spec["size_in"]
        bw_in, bh_in = (size, size) if spec["shape"] in ("circle", "square") else size
        design, _ = compose_background(design, spec, round(bw_in * hpi), round(bh_in * hpi), BG)
    DR, DC = design.shape[:2]
    painted = ~np.all(design == np.array(BG), axis=2)
    PW, PH, m = round(8.5 * DPI), round((14 if a.page == "legal" else 11) * DPI), round(MARGIN_IN * DPI)
    tick = round(0.18 * DPI)
    key_h = round(0.9 * DPI)                       # key + warning strip below the design
    dw, dh = DC * pitch, DR * pitch
    if dw + 2 * (m + tick) > PW or dh + 2 * (m + tick) + key_h > PH:
        sys.exit(f"ABORT: {DC}x{DR} stitches = {dw/DPI:.2f}x{dh/DPI:.2f}in at {hpi} holes/in does not fit the "
                 f"{a.page} page with ticks and key")
    x0, y0 = (PW - dw) / 2, (PH - key_h - dh) / 2
    ex = [round(x0 + i * pitch) for i in range(DC + 1)]      # shared edges: no gaps, no overlaps
    ey = [round(y0 + i * pitch) for i in range(DR + 1)]

    art = Image.new("RGB", (PW, PH), BG)               # drawn in canvas orientation, mirrored below
    d = ImageDraw.Draw(art)
    # field stitches (design.json transfer.field_stitches), same helpers and order as build_transfer: squares except field
    # cells, then the fields (lines / blocks / fill), then squares back on top (2026-11-27, Verdant practice strip)
    fields, skip = [], None
    if slug and (d_json.get("transfer") or {}).get("field_stitches"):
        from tools.field_stitches import load_fields, skip_mask, draw_fields
        prim = np.load(cells_path).shape[:2]
        off = (DR - prim[0]) // 2 + int(((spec or {}).get("offset") or (0, 0))[0]), \
              (DC - prim[1]) // 2 + int(((spec or {}).get("offset") or (0, 0))[1])
        try:
            fields = load_fields(d_json["transfer"]["field_stitches"], paths.design_dir(slug), painted, (DR, DC),
                                 offset=off, primary_shape=prim)
        except (ValueError, KeyError, OSError) as e:
            sys.exit(f"ABORT: transfer.field_stitches: {e}")
        skip = skip_mask(fields, (DR, DC))
        for f in fields:
            print(f"field stitches: {len(f['segs'])} {f['spec'].get('stitch')} ({f['mode']}) over {int(f['mask'].sum())} cells")
    def squares():
        for r in range(DR):
            for c in range(DC):
                if painted[r, c] and not (skip is not None and skip[r, c]):
                    d.rectangle([ex[c], ey[r], ex[c + 1] - 1, ey[r + 1] - 1], fill=tuple(int(v) for v in design[r, c]))
    squares()
    if fields:
        draw_fields(d, fields, design, lambda r, c: ((ex[c] + ex[c + 1]) / 2, (ey[r] + ey[r + 1]) / 2), pitch)
        squares()
    lw = max(2, DPI // 150)
    cx, cy = (ex[0] + ex[-1]) // 2, (ey[0] + ey[-1]) // 2
    ar, arm = round(0.055 * DPI), round(0.1 * DPI)
    d.ellipse([cx - ar, cy - ar, cx + ar, cy + ar], outline=(0, 0, 0), width=lw)
    d.line([cx - arm, cy, cx + arm, cy], fill=(0, 0, 0), width=1)
    d.line([cx, cy - arm, cx, cy + arm], fill=(0, 0, 0), width=1)
    for c in range(0, DC + 1):                           # ticks along top + bottom edges
        if c % 10 == 0 or c == DC // 2 and DC % 2 == 0 or c in (DC // 2, DC - DC // 2) and DC % 2:
            t = tick if c % 10 == 0 else tick // 2
            d.line([ex[c], ey[0] - t, ex[c], ey[0] - 3], fill=(0, 0, 0), width=1)
            d.line([ex[c], ey[-1] + 3, ex[c], ey[-1] + t], fill=(0, 0, 0), width=1)
    for r in range(0, DR + 1):                           # ticks along left + right edges
        if r % 10 == 0 or r in (DR // 2, DR - DR // 2):
            t = tick if r % 10 == 0 else tick // 2
            d.line([ex[0] - t, ey[r], ex[0] - 3, ey[r]], fill=(0, 0, 0), width=1)
            d.line([ex[-1] + 3, ey[r], ex[-1] + t, ey[r]], fill=(0, 0, 0), width=1)
    page = art.transpose(Image.FLIP_LEFT_RIGHT)          # face-down press

    # key + warning below the design: normal-reading, never mirrored, outside the design area
    d = ImageDraw.Draw(page)
    counts = Counter(tuple(int(v) for v in c) for c in design.reshape(-1, 3) if tuple(int(v) for v in c) != BG)
    chip, gap, ky = round(0.22 * DPI), round(0.08 * DPI), ey[-1] + tick + round(0.12 * DPI)
    for i, (rgb, _) in enumerate(counts.most_common()):
        d.rectangle([m + i * (chip + gap), ky, m + i * (chip + gap) + chip, ky + chip], fill=rgb)
    try:
        font = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", round(0.12 * DPI))
    except OSError:
        font = ImageFont.load_default()
    drift = 0.05 * max(DC, DR)
    lines = [f"NO-SCAN PRINT: {DC}x{DR} stitches on an ideal {hpi:g} holes/in grid, NOT a scan of this canvas.",
             f"Colors may drift off the holes (a 5% count error = ~{drift:.1f} stitches at the far edge). Align crosshair + ticks by hand."]
    for i, t in enumerate(lines):
        d.text((m, ky + chip + round(0.1 * DPI) + i * round(0.17 * DPI)), t, fill=(110, 110, 110), font=font)
    os.makedirs(a.out_dir, exist_ok=True)
    out = os.path.join(a.out_dir, f"{a.tag}_transfer.png")
    page.save(out, dpi=(DPI, DPI))
    print(f"saved {out}: {DC}x{DR} stitches = {dw/DPI:.2f}x{dh/DPI:.2f}in at {hpi:g} holes/in, {int(painted.sum())} painted, "
          f"{len(counts)} colors, MIRRORED, {a.page} @ {DPI} dpi. Print with: np print {(slug + ':' + a.tag) if slug else out}")


if __name__ == "__main__":
    main()
