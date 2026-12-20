#!/usr/bin/env python3
"""Gang printing: put 2-3 finished transfers on ONE letter page (sublimation paper is scarce).

    np gang leaf pumpkin-pie ndlpt --out leaf_pie_ndlpt        # -> gang/leaf_pie_ndlpt/
    (underneath: ~/.venvs/needlepoint/bin/python3 -m tools.build_gang_sheet NAME NAME [NAME] --out GANGNAME)

Each NAME is a design slug (its transfer in designs/<slug>/transfer/), `slug:tag` for another transfer file in that
design (transfer/<tag>_transfer.png, e.g. ask-me-hat:hat_askme_frame), or a path to a *_transfer.png.

Each transfer is cropped to its content (design + registration rings + tape color key) and pasted at
EXACT 1:1 pixels (no resampling, so every piece still pinhole-registers to its own canvas once cut).
Simple shelf packing; a whole transfer may be rotated 90 degrees (rings and key turn with it, and
the pink-red bullseye still marks the orientation corner). Stays inside the printer's unprintable
margin, draws thin dashed cut lines, and refuses with a clear message if they don't fit (naming
the combinations that do). All pieces must share one DPI. Print with:  np print <gang name>
Writes gang/<out>/gang_<out>_transfer.png and a GANG.md listing the pieces.
Supersedes build_pair_sheet.py (two-up, top/bottom only).
"""
import argparse
import itertools
import os
import sys

import numpy as np
from PIL import Image, ImageDraw

from tools import paths

MARGIN_IN, PAD_IN, GAP_IN = 0.2, 0.08, 0.2     # printer margin, ring-to-edge pad, space between pieces


def find_transfer(name):
    """slug -> that design's transfer; slug:tag -> transfer/<tag>_transfer.png; or a path to a png."""
    p = os.path.expanduser(name)
    if p.lower().endswith(".png") and os.path.exists(p):
        return p
    slug, _, tag = name.partition(":")
    slug = paths.resolve_slug(slug)
    f = paths.transfer_dir(slug) / f"{tag}_transfer.png" if tag else paths.transfer_path(slug)
    if not f.is_file():
        what = f"transfer/{f.name}" if tag else "a transfer"
        raise paths.PathsError(f"{slug} has no {what} yet. Run `np transfer {slug}` first." if not tag else
                               f"There is no {what} in {slug}.")
    return str(f)


def crop_content(path, pad):
    im = Image.open(path)
    dpi = round(im.info.get("dpi", (300,))[0])
    im = im.convert("RGB")
    ink = np.array(im).min(2) < 248
    r, c = np.where(ink.any(1))[0], np.where(ink.any(0))[0]
    return dpi, im.crop((max(c.min() - pad, 0), max(r.min() - pad, 0),
                         min(c.max() + pad + 1, im.width), min(r.max() + pad + 1, im.height)))


def pack(sizes, aw, ah, gap):
    """Brute-force shelf packing for <=3 pieces. sizes = [(w, h)]. Returns (placements, rotations,
    used_h) for the best fit (fewest rotations, then shortest), or None. placement = (i, rot, x, y)."""
    best = None
    n = len(sizes)
    for perm in itertools.permutations(range(n)):
        for rots in itertools.product((0, 1), repeat=n):
            dims = [(sizes[i][1], sizes[i][0]) if rots[k] else sizes[i] for k, i in enumerate(perm)]
            for breaks in itertools.product((0, 1), repeat=n - 1):     # 1 = start a new shelf
                shelves, cur = [], [0]
                for k in range(1, n):
                    if breaks[k - 1]:
                        shelves.append(cur)
                        cur = [k]
                    else:
                        cur.append(k)
                shelves.append(cur)
                y, place, ok = 0, [], True
                for sh in shelves:
                    wsum = sum(dims[k][0] for k in sh) + gap * (len(sh) - 1)
                    if wsum > aw:
                        ok = False
                        break
                    x = 0
                    for k in sh:
                        place.append((perm[k], rots[k], x, y, dims[k][0], dims[k][1]))
                        x += dims[k][0] + gap
                    y += max(dims[k][1] for k in sh) + gap
                used = y - gap
                if ok and used <= ah:
                    score = (sum(rots), used)
                    if best is None or score < best[0]:
                        best = (score, place, shelves, used)
    return best


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("tags", nargs="+", help="2-3 designs (slug, slug:tag, or a *_transfer.png path)")
    ap.add_argument("--out", required=True, help="gang sheet name (writes gang/<OUT>/gang_<OUT>_transfer.png)")
    a = ap.parse_args()
    if not 2 <= len(a.tags) <= 3:
        sys.exit("ABORT: give 2 or 3 transfers")
    try:
        files = [find_transfer(t) for t in a.tags]
    except paths.PathsError as e:
        sys.exit(f"ABORT: {e}")
    loaded = [crop_content(f, 0) for f in files]
    dpis = {d for d, _ in loaded}
    if len(dpis) != 1:
        sys.exit(f"ABORT: transfers have different DPIs {sorted(dpis)}; mixing would need resampling, which "
                 "would break the 1:1 registration. Gang only transfers built at the same DPI.")
    dpi = dpis.pop()
    pad, gap, mg = round(PAD_IN * dpi), round(GAP_IN * dpi), round(MARGIN_IN * dpi)
    pieces = [crop_content(f, pad)[1] for f in files]
    PW, PH = round(8.5 * dpi), round(11 * dpi)
    aw, ah = PW - 2 * mg, PH - 2 * mg
    sizes = [p.size for p in pieces]
    res = pack(sizes, aw, ah, gap)
    if res is None:
        fits = []
        for k in (3, 2):
            for combo in itertools.combinations(range(len(a.tags)), k):
                if k < len(a.tags) and pack([sizes[i] for i in combo], aw, ah, gap):
                    fits.append(" + ".join(a.tags[i] for i in combo))
        desc = ", ".join(f"{t} {s[0]/dpi:.2f}x{s[1]/dpi:.2f}in" for t, s in zip(a.tags, sizes))
        sys.exit(f"ABORT: {desc} do not fit one letter page ({aw/dpi:.2f}x{ah/dpi:.2f}in printable, "
                 f"{GAP_IN}in between pieces, rotation allowed). "
                 + (f"These DO fit together: {'; '.join(fits)}." if fits else "No smaller combination of these fits either."))
    _, place, shelves, used = res
    page = Image.new("RGB", (PW, PH), "white")
    ox, oy = mg, mg + (ah - used) // 2
    d = ImageDraw.Draw(page)
    grey = (150, 150, 150)
    for i, rot, x, y, w, h in place:
        img = pieces[i].transpose(Image.ROTATE_90) if rot else pieces[i]     # lossless
        page.paste(img, (ox + x, oy + y))
    def dash(p0, p1):
        (x0, y0), (x1, y1) = p0, p1
        n = int(max(abs(x1 - x0), abs(y1 - y0)) // 30)
        for k in range(0, n, 2):
            f0, f1 = k / max(n, 1), min(k + 1, n) / max(n, 1)
            d.line([(x0 + (x1 - x0) * f0, y0 + (y1 - y0) * f0), (x0 + (x1 - x0) * f1, y0 + (y1 - y0) * f1)],
                   fill=grey, width=max(2, dpi // 150))
    by_pos = {k: p for k, p in enumerate(place)}
    pos = 0
    shelf_y = []
    for sh in shelves:
        items = [by_pos[pos + k] for k in range(len(sh))]
        pos += len(sh)
        sy0 = items[0][3]
        sy1 = sy0 + max(it[5] for it in items)
        shelf_y.append((sy0, sy1))
        for left, right in zip(items, items[1:]):             # vertical cut between neighbors
            cx = ox + left[2] + left[4] + gap // 2
            dash((cx, oy + sy0), (cx, oy + sy1))
    for (_, s1), (s0, _) in zip(shelf_y, shelf_y[1:]):          # horizontal cut between shelves
        cy = oy + (s1 + s0) // 2
        dash((mg, cy), (PW - mg, cy))
    gdir = paths.gang_dir(a.out)
    gdir.mkdir(parents=True, exist_ok=True)
    out = str(paths.gang_transfer_path(a.out))
    page.save(out, dpi=(dpi, dpi))
    with open(gdir / "GANG.md", "w") as gf:
        gf.write(f"# gang/{a.out}\n\nGang sheet built {paths.today()} from these transfers:\n\n")
        for t, f in zip(a.tags, files):
            gf.write(f"- {t}: `{f}`\n")
    print(f"saved {out}  ({PW}x{PH} @ {dpi} dpi, exact 1:1, no resampling)")
    for i, rot, x, y, w, h in sorted(place):
        print(f"  {a.tags[i]:<22} {w/dpi:.2f}x{h/dpi:.2f}in{'  ROTATED 90' if rot else ''}")
    print(f"  stack height {used/dpi:.2f}in of {ah/dpi:.2f}in printable. Next: np print {a.out}; "
          "measure each piece's ring diagonal; cut on the dashed lines; pin each piece to its own canvas.")


if __name__ == "__main__":
    main()
