#!/usr/bin/env python3
"""Nest TWO finished transfers on one letter page by their actual ink, not their boxes.

build_gang_sheet.py packs each piece as a rectangle (rings + design + key), so a piece whose
pinhole rings sit far out from the design wastes its empty corners. Here each piece is the set of
inked pixels: one piece sits at the top (or left) of the page, the other at the bottom (or right),
and they may slide past each other as long as a STAIRCASE cut (straight lines, square turns) fits
between them with CLEAR_IN of paper on each side. The layout with the fewest turns wins, then the
fewest rotated pieces. All registration rings (4 corners, or the 3 pricks of a blank canvas) and the tape key stay exactly as built (1:1 pixels, lossless
90/180-degree turns only, never a flip).

  np gang a b --nest --out NAME     (a, b = design slugs, slug:tag, or transfer .png paths) -> gang/NAME/
Print with `np print NAME`, then cut on the dashes. Built 2026-11-25 (ticket + cake, cat + Glory: 4 canvases on 2 sheets).
"""
import argparse, itertools, os, sys
import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage as ndi

from tools import paths
from tools.build_gang_sheet import find_transfer

MARGIN_IN, CLEAR_IN, GRID = 0.2, 0.15, 20     # printer margin, paper kept each side of the cut, cells/in
ROTS = {0: None, 90: Image.ROTATE_90, 180: Image.ROTATE_180, 270: Image.ROTATE_270}
BIG = 10 ** 6


def load(path):
    im = Image.open(path)
    dpi = round(im.info.get("dpi", (300,))[0])
    im = im.convert("RGB")
    ink = np.array(im).min(2) < 248
    r, c = np.where(ink.any(1))[0], np.where(ink.any(0))[0]
    return dpi, im.crop((c.min(), r.min(), c.max() + 1, r.max() + 1))


def coarse(img, s):
    ink = np.array(img).min(2) < 248
    h, w = -(-ink.shape[0] // s), -(-ink.shape[1] // s)
    pad = np.zeros((h * s, w * s), bool)
    pad[:ink.shape[0], :ink.shape[1]] = ink
    return pad.reshape(h, s, w, s).any((1, 3))


def disk(r):
    y, x = np.mgrid[-r:r + 1, -r:r + 1]
    return x * x + y * y <= r * r


def staircase(lo, hi):
    """fewest flat runs c (row boundaries) with lo[x] <= c <= hi[x]: [(x0, x1, c)] or None."""
    runs, x0, a, b = [], 0, lo[0], hi[0]
    if a > b:
        return None
    for x in range(1, len(lo)):
        if lo[x] > hi[x]:
            return None
        na, nb = max(a, lo[x]), min(b, hi[x])
        if na > nb:
            runs.append([x0, x, a, b])
            x0, na, nb = x, lo[x], hi[x]
        a, b = na, nb
    runs.append([x0, len(lo), a, b])
    # each run's height: as close to its neighbors as its room allows (short steps, no deep slots),
    # but kept a couple of cells off the ink when there is room for that
    c = [(r[2] + r[3]) / 2 for r in runs]
    for _ in range(30):
        for i, (x0, x1, a, b) in enumerate(runs):
            nb_ = [c[k] for k in (i - 1, i + 1) if 0 <= k < len(runs)]
            m = min(2, (b - a) / 2)
            c[i] = float(np.clip(np.mean(nb_) if nb_ else c[i], a + m, b - m))
    return [(r[0], r[1], int(round(v))) for r, v in zip(runs, c)]


def solve_tb(ma, mb, pw, ph, h):
    """a at the top edge, b at the bottom edge, any x. Best (key, ax, bx, segs) or None."""
    ha, wa = ma.shape
    hb, wb = mb.shape
    if max(wa, wb) > pw or max(ha, hb) > ph:
        return None
    da = ndi.binary_dilation(np.pad(ma, h), disk(h))
    db = ndi.binary_dilation(np.pad(mb, h), disk(h))
    hasa, hasb = da.any(0), db.any(0)
    bot_a = np.where(hasa, da.shape[0] - da[::-1].argmax(0) - h, 0)        # first free row under a
    top_b = np.where(hasb, db.argmax(0) - h + (ph - hb), ph)              # first row of b (page rows)
    best = None
    for ax in sorted({0, pw - wa}):
        for bx in range(0, pw - wb + 1):
            lo = np.zeros(pw + 2 * h, int)
            hi = np.full(pw + 2 * h, ph)
            lo[ax:ax + wa + 2 * h] = bot_a
            hi[bx:bx + wb + 2 * h] = np.minimum(hi[bx:bx + wb + 2 * h], top_b)
            lo, hi = np.clip(lo[h:h + pw], 0, ph), np.clip(hi[h:h + pw], 0, ph)
            segs = staircase(lo, hi)
            if segs is None:
                continue
            key = (len(segs), -int((hi - lo).min()))
            if best is None or key < best[0]:
                best = (key, ax, bx, segs)
    return best


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("a")
    ap.add_argument("b")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    try:
        files = [find_transfer(a.a), find_transfer(a.b)]
    except paths.PathsError as e:
        sys.exit(f"ABORT: {e}")
    (da, ia), (db, ib) = load(files[0]), load(files[1])
    if da != db:
        sys.exit(f"ABORT: different DPIs {da} vs {db}; resampling would break the 1:1 registration.")
    dpi = da
    s = dpi // GRID
    mg = round(MARGIN_IN * dpi)
    PW, PH = round(8.5 * dpi), round(11 * dpi)
    pw, ph = (PW - 2 * mg) // s, (PH - 2 * mg) // s
    h = int(np.ceil(CLEAR_IN * GRID)) + 1
    names = [a.a, a.b]
    imgs = [ia, ib]
    best = None
    for first in (0, 1):
        for r0, r1 in itertools.product(ROTS, ROTS):
            j = [imgs[first].transpose(ROTS[r0]) if r0 else imgs[first],
                 imgs[1 - first].transpose(ROTS[r1]) if r1 else imgs[1 - first]]
            m = [coarse(x, s) for x in j]
            for mode in ("tb", "lr"):
                if mode == "tb":
                    res = solve_tb(m[0], m[1], pw, ph, h)
                else:
                    res = solve_tb(m[0].T, m[1].T, ph, pw, h)
                if res is None:
                    continue
                key = (res[0][0], (r0 > 0) + (r1 > 0), res[0][1])
                if best is None or key < best[0]:
                    best = (key, first, (r0, r1), j, m, mode, res)
    if best is None:
        sys.exit("ABORT: these two don't fit one letter page, even nested with a staircase cut.")
    key, first, rots, j, m, mode, (_, ax, bx, segs) = best
    if mode == "tb":
        pos = [(ax, 0), (bx, ph - m[1].shape[0])]
    else:
        pos = [(0, ax), (pw - m[1].shape[1], bx)]
    page = Image.new("RGB", (PW, PH), "white")
    px = [(mg + x * s, mg + y * s) for x, y in pos]
    for img, p in zip(j, px):
        # ink only: the pieces' boxes overlap when nested, and a plain paste would white out the
        # other piece's ring sitting in this one's empty corner
        ink = Image.fromarray(((np.array(img) != 255).any(2) * 255).astype(np.uint8))
        page.paste(img, p, ink)

    # polyline of the cut, in page pixels, edge to edge of the paper
    pts = []
    for k, (x0, x1, c) in enumerate(segs):
        u0 = 0 if k == 0 else mg + x0 * s
        u1 = (PW if mode == "tb" else PH) if k == len(segs) - 1 else mg + x1 * s
        v = mg + c * s
        pts += [(u0, v), (u1, v)]
    if mode == "lr":
        pts = [(v, u) for u, v in pts]
    d = ImageDraw.Draw(page)
    on, off, w = 0.12 * dpi, 0.07 * dpi, max(3, dpi // 120)
    phase = 0.0
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        L = float(np.hypot(x1 - x0, y1 - y0))
        t = 0.0
        while t < L:
            cyc = (phase + t) % (on + off)
            if cyc < on:
                t1 = min(L, t + on - cyc)
                d.line([(x0 + (x1 - x0) * t / L, y0 + (y1 - y0) * t / L),
                        (x0 + (x1 - x0) * t1 / L, y0 + (y1 - y0) * t1 / L)], fill=(110, 110, 110), width=w)
            else:
                t1 = min(L, t + on + off - cyc)
            t = t1
        phase += L

    # check at full resolution: the two pieces' ink must not touch and must keep paper between them
    f = 6
    masks = []
    for img, p in zip(j, px):
        mm = np.zeros((PH // f + 1, PW // f + 1), bool)
        k = (np.array(img).min(2) < 248)[::f, ::f]
        mm[p[1] // f:p[1] // f + k.shape[0], p[0] // f:p[0] // f + k.shape[1]] = k
        masks.append(mm)
    gap = ndi.distance_transform_edt(~masks[0])[masks[1]].min() * f / dpi
    if gap < 2 * CLEAR_IN - 0.05:
        sys.exit(f"ABORT: pieces only {gap:.2f} in apart after placing; not saved.")
    # every inked pixel of every piece must be on the page exactly (catches a ring lost under a paste)
    arr = np.array(page)
    for n, img, p in zip(names, j, px):
        src = np.array(img)
        sel = (src != 255).any(2)
        got = arr[p[1]:p[1] + src.shape[0], p[0]:p[0] + src.shape[1]]
        bad = (got[sel] != src[sel]).any(1).sum()
        if bad:
            sys.exit(f"ABORT: {bad} pixels of {n} did not survive onto the sheet; not saved.")
    gdir = paths.gang_dir(a.out)
    gdir.mkdir(parents=True, exist_ok=True)
    out = str(paths.gang_transfer_path(a.out))
    page.save(out, dpi=(dpi, dpi))
    with open(gdir / "GANG.md", "w") as gf:
        gf.write(f"# gang/{a.out}\n\nNested sheet built {paths.today()} (`np gang --nest`, all rings kept) from:\n\n")
        for n, f, r in zip([names[first], names[1 - first]], [files[first], files[1 - first]], rots):
            gf.write(f"- {n}: `{f}`" + (f" (turned {r})" if r else "") + "\n")
        gf.write(f"\nCut: {len(segs)} straight run(s), {len(segs) - 1} step(s). Print: `np print {a.out}`.\n")
    print(f"saved {out}  ({PW}x{PH} @ {dpi} dpi, exact 1:1, no resampling)")
    order = [names[first], names[1 - first]]
    for n, img, r, p in zip(order, j, rots, px):
        print(f"  {n:<36} {img.width/dpi:.2f}x{img.height/dpi:.2f}in at ({p[0]/dpi:.2f},{p[1]/dpi:.2f})in"
              + (f"  TURNED {r}" if r else ""))
    print(f"  cut: {len(segs)} straight run(s), {len(segs) - 1} step(s); closest ink across the cut {gap:.2f} in")


if __name__ == "__main__":
    main()
