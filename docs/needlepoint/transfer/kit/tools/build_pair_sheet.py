#!/usr/bin/env python3
"""(Superseded 2026-10-10 by build_gang_sheet.py, which does 2-3 pieces at any DPI.) Stack two finished 1:1 transfers onto one
letter sheet with a cut line between them. Each half keeps its exact pixels (no resampling), so each still pinhole-registers
to its own canvas once the sheet is cut.

    ~/.venvs/needlepoint/bin/python3 -m tools.build_pair_sheet TOP_DESIGN BOTTOM_DESIGN OUT_NAME

Designs are slugs (their transfer/), `slug:tag`, or a *_transfer.png path (same as build_gang_sheet). Writes
gang/<OUT_NAME>/gang_<OUT_NAME>_transfer.png.
"""
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from tools import paths
from tools.build_gang_sheet import find_transfer

DPI, PAGE_W, PAGE_H = 600, 5100, 6600
PRINTABLE_MARGIN = int(0.2 * DPI)   # printer can't reach the last ~0.2" of the sheet
PAD = int(0.08 * DPI)


def crop(path):
    im = Image.open(path).convert("RGB")
    m = np.array(im.convert("L")) < 250
    r, c = np.where(m.any(1))[0], np.where(m.any(0))[0]
    return im.crop((c.min() - PAD, r.min() - PAD, c.max() + PAD + 1, r.max() + PAD + 1))


def main(argv):
    if len(argv) != 3:
        sys.exit("usage: build_pair_sheet TOP_DESIGN BOTTOM_DESIGN OUT_NAME")
    top, bot, out = argv
    try:
        a, b = crop(find_transfer(top)), crop(find_transfer(bot))
    except paths.PathsError as e:
        sys.exit(f"ABORT: {e}")
    gap = PAGE_H - 2 * PRINTABLE_MARGIN - a.height - b.height
    if gap < int(0.2 * DPI) or max(a.width, b.width) > PAGE_W - 2 * PRINTABLE_MARGIN:
        raise SystemExit(f"ABORT: halves don't fit the printable area "
                         f"(heights {a.height}+{b.height}px, spare gap {gap}px)")
    page = Image.new("RGB", (PAGE_W, PAGE_H), "white")
    ya = PRINTABLE_MARGIN
    yb = PAGE_H - PRINTABLE_MARGIN - b.height
    page.paste(a, ((PAGE_W - a.width) // 2, ya))
    page.paste(b, ((PAGE_W - b.width) // 2, yb))

    d = ImageDraw.Draw(page)
    ycut = (ya + a.height + yb) // 2
    for x in range(PRINTABLE_MARGIN, PAGE_W - PRINTABLE_MARGIN, 60):
        d.line([(x, ycut), (x + 30, ycut)], fill=(150, 150, 150), width=4)
    try:
        font = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 60)
    except OSError:
        font = ImageFont.load_default()
    d.text((PRINTABLE_MARGIN, ycut - 80), f"CUT  ^ {top}", fill=(150, 150, 150), font=font)
    d.text((PRINTABLE_MARGIN, ycut + 20), f"CUT  v {bot}", fill=(150, 150, 150), font=font)
    paths.gang_dir(out).mkdir(parents=True, exist_ok=True)
    dest = paths.gang_transfer_path(out)
    page.save(dest, dpi=(DPI, DPI))
    print(f"saved {dest}  (top {a.size}, bottom {b.size}, cut at y={ycut}, gap {gap/DPI:.2f}in)")


if __name__ == "__main__":
    main(sys.argv[1:])
