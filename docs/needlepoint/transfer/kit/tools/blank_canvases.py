"""Numbered blank canvases, scanned ahead of time (the maker, 2026-11-28).

She tapes and pin-pricks a stack of canvas pieces, writes a circled number on each piece's tape, highlights each
pin-prick with a marker (any colour), and circles the ones she wants as orientation marks in RED: once (single) or
twice (double). She scans several pieces at once. This module splits a scan into its pieces, finds every marked
pin-prick on each piece, and files each piece as canvases/<N>/ so a design can take one later
(`np canvas <design> --blank N`).

Why: a transfer only needs THREE pin-pricks, and pricks at mid-edges (not just the 4 corners) let the printed
transfer stop short of the corners, so more transfers fit on a sheet. build_transfer picks the 3 (prick mode).

    np blanks add SCAN --numbers 1,3 [--mesh 13,18]    file the pieces (top to bottom, then left to right)
    np blanks list                                     what's ready, what's used

Detection: a piece = a big bright region on the dark backing (paper-white bands along the scan edges dropped).
A mark = a coloured blob that is not cream tape. The prick = the darkest small compact blob near the mark's centre
(ring ink excluded). A red mark must be a RING (hollow) and not a line (a red-edged tape strip is not a mark); its
ring count is read by walking out from the prick on 16 rays.
"""
import argparse
import json
import shutil
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage

from tools import paths

Image.MAX_IMAGE_PIXELS = None
STANDARD_MESH = (10, 12, 13, 14, 18)


class BlankError(Exception):
    pass


def _hsv(A):
    mx, mn = A.max(2), A.min(2)
    chroma = mx - mn
    r, g, b = A[..., 0], A[..., 1], A[..., 2]
    d = np.maximum(chroma, 1e-6)
    hue = np.where(mx == r, ((g - b) / d) % 6, np.where(mx == g, (b - r) / d + 2, (r - g) / d + 4)) * 60
    return hue, chroma, mx


def _hull_mask(xs, ys, shape):
    from scipy.spatial import ConvexHull
    step = max(1, len(xs) // 200000)
    pts = np.column_stack([xs[::step], ys[::step]])
    hull = pts[ConvexHull(pts).vertices]
    im = Image.new("L", (shape[1], shape[0]), 0)
    ImageDraw.Draw(im).polygon([tuple(map(float, p)) for p in hull], fill=255)
    return np.asarray(im) > 0


def find_pieces(gray, dpi, solid=False):
    """Masks of the canvas pieces on the scan, ordered top to bottom then left to right."""
    bright = gray > 90
    for axis in (0, 1):                      # scanner-lid bands: bright strips the full width/height of the scan
        frac = bright.mean(axis=1 - axis)
        i, j = 0, len(frac)
        while i < j and frac[i] > 0.9:
            i += 1
        while j > i and frac[j - 1] > 0.9:
            j -= 1
        if axis == 0:
            bright[:i] = False; bright[j:] = False
        else:
            bright[:, :i] = False; bright[:, j:] = False
    it = max(1, int(0.06 * dpi))

    def pieces_from(solid):
        er = ndimage.binary_erosion(solid, iterations=it)
        lbl, n = ndimage.label(er)
        sz = ndimage.sum(er, lbl, range(1, n + 1))
        out = []
        for i in range(n):
            if sz[i] < 4 * dpi * dpi:            # a piece is at least ~2 x 2 in
                continue
            m = ndimage.binary_dilation(lbl == i + 1, iterations=it) & bright
            ys, xs = np.where(m)
            m = _hull_mask(xs, ys, m.shape)       # the open mesh + any ink (her labels) inside the piece's outline
            ys, xs = np.where(m)
            out.append((ys.min(), xs.min(), m, (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)))
        return out

    # solid=True (np blanks add --solid, 2026-12-12): open 12/13 mesh on black erodes into slices, so the hull kept only
    # part of the piece (110, 113 lost a third). Fill the holes FIRST; only for one-piece scans or well-spaced pieces.
    out = pieces_from(ndimage.binary_closing(bright, iterations=max(1, int(0.05 * dpi)))) if solid else pieces_from(bright)
    if not out:
        # a big open (frogged / reused) piece: the dark backing shows through every hole, so the raw lattice erodes to
        # broken tape strips. Fill the holes and look again ("cat back", 2026-11-30). Fallback only: filling first
        # merges pieces that sit close together on a multi-piece scan.
        out = pieces_from(ndimage.binary_closing(bright, iterations=max(1, int(0.02 * dpi))))
    if not out:
        # scanned with NO dark backing (white lid, 2026-12-05 "two canvas for ornaments"): the caller turns the white
        # show-through dark first, and its holes are wider than on black paper, so close harder.
        out = pieces_from(ndimage.binary_closing(bright, iterations=max(1, int(0.05 * dpi))))
    rowh = 1.0 * dpi                         # same "row" if tops are within an inch
    out.sort(key=lambda t: (round(t[0] / rowh), t[1]))
    return [(m, bbox) for _, _, m, bbox in out]


def find_pricks(A, gray, mask, dpi):
    """Every marked pin-prick on one piece: [{x, y, red_rings, mark_hue}] in scan pixels."""
    hue, chroma, mx = _hsv(A)
    mark = mask & (chroma > 28) & ~((hue > 25) & (hue < 75) & (chroma < 60)) & (mx > 110)
    mark = ndimage.binary_opening(mark, np.ones((3, 3)))
    ml, mn = ndimage.label(ndimage.binary_closing(mark, np.ones((5, 5))))
    objs = ndimage.find_objects(ml)
    H, W = gray.shape
    marks = []
    for k, sl in enumerate(objs):
        if sl is None:
            continue
        blob = (ml[sl] == k + 1) & mark[sl]
        if blob.sum() < 0.0015 * dpi * dpi:
            continue
        yy, xx = np.where(blob)
        h_med = float(np.median(hue[sl][blob]))
        bh, bw = sl[0].stop - sl[0].start, sl[1].stop - sl[1].start
        # red = a red RING inside this mark (it may touch a green/teal dot drawn inside it, so judge the red pixels alone)
        hs = hue[sl]
        redpx = blob & ((hs < 25) | (hs > 330)) & (chroma[sl] > 50)
        red = redpx.sum() > 0.0008 * dpi * dpi          # a candidate; it counts only if the red SURROUNDS the prick (below)
        mostly_red = redpx.sum() > 0.6 * blob.sum()
        if red and mostly_red:
            ry, rx = np.where(redpx)
            rh, rw = np.ptp(ry) + 1, np.ptp(rx) + 1
            if max(rh, rw) > 2.5 * max(min(rh, rw), 1):
                continue                     # a red LINE (tape edge, pen stroke), not a ring
        if red:
            h_med = float(np.median(hs[redpx]))
        marks.append(dict(cx=xx.mean() + sl[1].start, cy=yy.mean() + sl[0].start, area=int(blob.sum()), hue=h_med, red=red,
                          only_red=red and mostly_red,
                          hl=int((blob & ~((hs < 30) | (hs > 330))).sum())))   # highlight (green/teal/...) pixels
    # concentric rings of one mark come out as separate blobs: keep the biggest, the prick search finds the rest
    marks.sort(key=lambda t: -t["area"])
    kept = []
    for t in marks:
        host = next((u for u in kept if np.hypot(u["cx"] - t["cx"], u["cy"] - t["cy"]) < 0.12 * dpi), None)
        if host is None:
            kept.append(t)
        elif t["red"] and not host["red"]:          # a red ring drawn round a coloured dot: the mark IS red
            host.update(red=True, hue=t["hue"], only_red=False)
        elif host["red"] and t["hl"]:
            host["hl"] += t["hl"]
    R = int(0.14 * dpi)
    pricks = []
    for t in kept:
        cx, cy = int(t["cx"]), int(t["cy"])
        Y0, Y1, X0, X1 = max(cy - R, 0), min(cy + R, H), max(cx - R, 0), min(cx + R, W)
        sub = gray[Y0:Y1, X0:X1].copy()
        sub[chroma[Y0:Y1, X0:X1] > 70] = 255                 # ring ink (a pinhole and a pen dot are neutral)
        sub[~mask[Y0:Y1, X0:X1]] = 255                       # backing beyond the piece edge
        open_ = sub < 255
        med = float(np.median(sub[open_])) if open_.any() else 220.0
        dl, dn = ndimage.label(sub < min(140, med - 70))
        best = None
        for j, s2 in enumerate(ndimage.find_objects(dl), start=1):
            py, px = np.where(dl[s2] == j)
            a = len(py)
            if a < 0.00003 * dpi * dpi or a > 0.012 * dpi * dpi:   # a pinhole up to a black pen dot over the prick
                continue
            if max(np.ptp(py), np.ptp(px)) + 1 > 0.13 * dpi:   # pen strokes, handwriting
                continue
            gx, gy = px.mean() + s2[1].start + X0, py.mean() + s2[0].start + Y0
            dist = np.hypot(gx - t["cx"], gy - t["cy"]) / dpi
            score = sub[s2][py, px].min() + 300 * dist
            if best is None or score < best[0]:
                best = (score, gx, gy)
        if best is None:
            if t["hl"] < 0.0015 * dpi * dpi:
                continue                                    # reddish scrap with no highlight and no prick: not a mark
            pricks.append(dict(x=None, y=None, red_rings=0, mark_hue=round(t["hue"]), mark_xy=[round(t["cx"]), round(t["cy"])]))
            continue
        rings = 0
        if t["red"]:
            # walk out from the prick on 16 rays: a ring she drew crosses (nearly) every ray; a tape edge doesn't
            counts = []
            rr = np.arange(2, int(0.45 * dpi))
            for ang in np.linspace(0, 2 * np.pi, 16, endpoint=False):
                xs_ = np.clip((best[1] + rr * np.cos(ang)).astype(int), 0, W - 1)
                ys_ = np.clip((best[2] + rr * np.sin(ang)).astype(int), 0, H - 1)
                isred = (chroma[ys_, xs_] > 50) & ((hue[ys_, xs_] < 25) | (hue[ys_, xs_] > 330))
                counts.append(int(ndimage.label(ndimage.binary_closing(isred, np.ones(5)))[1]))
            hit = [c for c in counts if c]
            if len(hit) >= 10:
                rings = max(1, int(np.median(hit)))
            elif t["only_red"]:
                continue                                    # red that surrounds nothing: not a mark
        if rings == 0 and t["hl"] < 0.0015 * dpi * dpi:
            continue                                        # no ring round it and no real highlight (pink tape edge)
        pricks.append(dict(x=round(float(best[1]), 1), y=round(float(best[2]), 1), red_rings=rings,
                           mark_hue=round(t["hue"])))
    # solid BLACK pen dots drawn over a prick (her older corner style, scan 2 of 2026-11-28): no colour, so found as
    # filled, round, dark blobs alone on bright tape. Periods in her handwriting are far smaller; strokes are thin.
    dark = mask & (gray < 110) & (chroma < 45)
    dl, dn = ndimage.label(ndimage.binary_closing(dark, np.ones((3, 3))))
    for j, s2 in enumerate(ndimage.find_objects(dl), start=1):
        if s2 is None:
            continue
        blob = dl[s2] == j
        a = int(blob.sum())
        if a < 0.0015 * dpi * dpi or a > 0.02 * dpi * dpi:
            continue
        bh, bw = blob.shape
        if max(bh, bw) / max(min(bh, bw), 1) > 1.6 or a / float(bh * bw) < 0.55:
            continue
        py, px = np.where(blob)
        gx, gy = px.mean() + s2[1].start, py.mean() + s2[0].start
        if any(p["x"] is not None and np.hypot(p["x"] - gx, p["y"] - gy) < 0.15 * dpi for p in pricks):
            continue                                       # the dark centre of a coloured mark, already found
        r0 = max(bh, bw) / 2
        R2 = int(max(r0 * 2.6, 0.16 * dpi))              # past the next mesh hole, so a hole never passes as a dot
        Y0, Y1, X0, X1 = max(int(gy) - R2, 0), min(int(gy) + R2, H), max(int(gx) - R2, 0), min(int(gx) + R2, W)
        yy, xx = np.mgrid[Y0:Y1, X0:X1]
        ring = (np.hypot(xx - gx, yy - gy) > r0 * 1.5) & mask[Y0:Y1, X0:X1]
        if ring.sum() == 0:
            continue
        g_ring = gray[Y0:Y1, X0:X1][ring]
        if g_ring.mean() < 190 or (g_ring < 120).mean() > 0.04:
            continue                                       # not alone on tape (mesh holes, handwriting)
        pricks.append(dict(x=round(float(gx), 1), y=round(float(gy), 1), red_rings=0, mark_hue=None, kind="black dot"))
    edge = 0.08 * dpi                                       # a prick the scan cut through can't be located
    for p in pricks:
        if p["x"] is not None and min(p["x"], p["y"], W - 1 - p["x"], H - 1 - p["y"]) < edge:
            p.update(x=None, y=None, cut_off=True)
    return pricks


def measure_hpi(gray, bbox, dpi):
    """Holes per inch over the middle of the piece (dark holes on the backing). A rough guide, never a correction."""
    from scipy.spatial import cKDTree
    x0, y0, x1, y1 = bbox
    cx, cy, h = (x0 + x1) // 2, (y0 + y1) // 2, int(0.8 * dpi)
    s = gray[cy - h:cy + h, cx - h:cx + h]
    m = s < 80
    l, n = ndimage.label(m)
    if n < 20:
        return None
    sz = ndimage.sum(m, l, range(1, n + 1))
    keep = [i + 1 for i in range(n) if 0.0001 * dpi * dpi < sz[i] < 0.02 * dpi * dpi]
    if len(keep) < 20:
        return None
    c = np.array(ndimage.center_of_mass(m, l, keep))
    d, _ = cKDTree(c).query(c, k=2)
    return round(dpi / float(np.median(d[:, 1])), 1)


def open_mesh_in(img, dpi):
    """(w, h) in of open mesh on the filed piece: the box of its dark holes (a rough fit guide)."""
    g = np.asarray(img.convert("L")).astype(np.float32)
    m = g < 80
    l, n = ndimage.label(m)
    if n < 20:
        return None
    sz = ndimage.sum(m, l, range(1, n + 1))
    keep = [i + 1 for i in range(n) if 0.0001 * dpi * dpi < sz[i] < 0.02 * dpi * dpi]
    c = np.array(ndimage.center_of_mass(m, l, keep))
    if len(c) < 20:
        return None
    lo, hi = np.percentile(c, 0.5, axis=0), np.percentile(c, 99.5, axis=0)
    return [round(float(hi[1] - lo[1]) / dpi, 2), round(float(hi[0] - lo[0]) / dpi, 2)]


def fits_text(info):
    """Largest design with 1 in of open mesh all round, in stitches, when the mesh is known."""
    o, mesh = info.get("open_in"), info.get("mesh")
    if not o:
        return ""
    if not mesh:
        return f"open mesh ~{o[0]:.1f} x {o[1]:.1f} in"
    w, h = int(o[0] * mesh) - 2 * mesh, int(o[1] * mesh) - 2 * mesh
    return f"open mesh ~{o[0]:.1f} x {o[1]:.1f} in; fits a design up to ~{max(w, 0)} x {max(h, 0)} stitches with 1 in all round"


def mesh_from_measure(hpi):
    """Her rule (2026-11-28): don't ask. A canvas measuring ~13-14 holes/in is her 13 mesh (store-bought "13" scans a bit
    over); ~18 is 18. 12 mesh she buys on purpose, so ~12 reads as 12. Anything else stays None and is flagged."""
    if hpi is None:
        return None
    if 16.5 <= hpi <= 19.5:
        return 18
    if 12.6 <= hpi <= 15.0:
        return 13
    if 11.4 <= hpi < 12.6:
        return 12
    return None


def zoom_sheet(img, pricks, title):
    tiles = []
    for i, p in enumerate(pricks):
        C, s = 45, 3
        t = img.crop((int(p["x"]) - C, int(p["y"]) - C, int(p["x"]) + C, int(p["y"]) + C)).resize((2 * C * s,) * 2, Image.NEAREST)
        d = ImageDraw.Draw(t)
        cx, cy = (p["x"] - int(p["x"]) + C) * s, (p["y"] - int(p["y"]) + C) * s
        d.ellipse([cx - 22, cy - 22, cx + 22, cy + 22], outline=(255, 0, 255) if p["red_rings"] else (0, 140, 255), width=2)
        d.text((6, 6), f"{p['name']}" + (f"  red x{p['red_rings']}" if p["red_rings"] else ""), fill=(0, 0, 0))
        tiles.append(t)
    cols = 4
    rows = (len(tiles) + cols - 1) // cols
    m = Image.new("RGB", (cols * 274, rows * 274 + 30), "white")
    ImageDraw.Draw(m).text((8, 8), title, fill=(0, 0, 0))
    for i, t in enumerate(tiles):
        m.paste(t, ((i % cols) * 274, 30 + (i // cols) * 274))
    return m


def overview(img, pricks):
    o = img.copy()
    d = ImageDraw.Draw(o)
    w = max(3, img.width // 400)
    for p in pricks:
        c = (255, 0, 200) if p["red_rings"] else (0, 150, 0)
        R = img.width // 60
        d.ellipse([p["x"] - R, p["y"] - R, p["x"] + R, p["y"] + R], outline=c, width=w)
        d.text((p["x"] + R + 4, p["y"] - R), p["name"], fill=c)
    o.thumbnail((1400, 1400))
    return o


def _name(p, W, H):
    """Plain-English spot of a prick on its piece: top-left, top-middle, left-middle, ..."""
    fx, fy = p["x"] / W, p["y"] / H
    col = "left" if fx < 0.3 else "right" if fx > 0.7 else "middle"
    row = "top" if fy < 0.3 else "bottom" if fy > 0.7 else "middle"
    return "center" if row == col == "middle" else f"{row}-{col}" if row != "middle" else f"{col}-middle"


def pdf_to_png(pdf):
    """Epson Scan 2 saves a PDF holding ONE full-resolution JPEG. Pull it out untouched (pdfimages -j, no re-render)
    and save it as a PNG with the scan's real ppi, kept beside the PDF in canvases/_scans/."""
    import subprocess
    import tempfile
    root = paths.blanks_dir() / "_scans"
    root.mkdir(parents=True, exist_ok=True)
    if not (root / pdf.name).exists():
        shutil.copyfile(pdf, root / pdf.name)
    out = root / (pdf.stem + ".png")
    if out.exists():
        return out
    lst = subprocess.run(["pdfimages", "-list", str(pdf)], capture_output=True, text=True)
    if lst.returncode:
        raise BlankError(f"I can't read {pdf.name} as a scanned PDF (pdfimages: {lst.stderr.strip()}).")
    rows = [r.split() for r in lst.stdout.splitlines()[2:] if r.strip()]
    if not rows:
        raise BlankError(f"{pdf.name} has no scanned image inside.")
    big = max(rows, key=lambda r: int(r[3]) * int(r[4]))
    ppi = int(round(float(big[12])))
    with tempfile.TemporaryDirectory(dir=str(paths.scratch_dir())) as td:
        subprocess.run(["pdfimages", "-j", "-f", big[0], "-l", big[0], str(pdf), f"{td}/img"], check=True)
        imgs = sorted(Path(td).glob("img-*"), key=lambda f: -f.stat().st_size)
        Image.open(imgs[0]).convert("RGB").save(out, dpi=(ppi, ppi))
    print(f"{pdf.name}: pulled the {big[3]}x{big[4]} scan out at {ppi} ppi -> canvases/_scans/{out.name}")
    return out


def add_scan(scan, numbers, meshes=None, labels=None, force=False, turns=None, solid=False):
    scan = Path(scan).expanduser()
    if not scan.is_file():
        raise BlankError(f"I can't find the scan {scan}.")
    if scan.suffix.lower() == ".pdf":
        scan = pdf_to_png(scan)
    im = Image.open(scan)
    dpi = int(round((im.info.get("dpi") or (300, 300))[0] or 300))
    rgb = im.convert("RGB")
    A = np.asarray(rgb).astype(np.float32)
    gray = A.mean(2)
    pieces = find_pieces(gray, dpi, solid=solid)
    if len(pieces) != len(numbers):
        raise BlankError(f"I found {len(pieces)} canvas piece(s) on {scan.name} but you gave {len(numbers)} number(s) "
                         f"({', '.join(map(str, numbers))}). Numbers go top to bottom, then left to right.")
    root = paths.blanks_dir()
    (root / "_scans").mkdir(parents=True, exist_ok=True)
    kept_scan = root / "_scans" / scan.name
    if not kept_scan.exists():
        shutil.copyfile(scan, kept_scan)
    done = []
    for k, ((mask, bbox), num) in enumerate(zip(pieces, numbers)):
        dest = root / str(num)
        if (dest / "canvas.json").exists() and not force:
            raise BlankError(f"Canvas {num} is already filed (canvases/{num}/). I never overwrite a canvas; use --force if this is a rescan.")
        x0, y0, x1, y1 = bbox
        pad = int(0.15 * dpi)
        cx0, cy0 = max(x0 - pad, 0), max(y0 - pad, 0)
        cx1, cy1 = min(x1 + pad, rgb.width), min(y1 + pad, rgb.height)
        pricks = find_pricks(A, gray, mask, dpi)
        missing = [p for p in pricks if p["x"] is None and not p.get("cut_off")]
        cut = [p for p in pricks if p.get("cut_off")]
        pricks = [p for p in pricks if p["x"] is not None]
        crop = rgb.crop((cx0, cy0, cx1, cy1))
        # the piece's own pixels only: anything outside the piece (a neighbour's edge) goes to backing black
        m = Image.fromarray((mask[cy0:cy1, cx0:cx1] * 255).astype(np.uint8))
        m = m.filter(__import__("PIL.ImageFilter", fromlist=["MaxFilter"]).MaxFilter(9))
        clean = Image.new("RGB", crop.size, (20, 20, 20))
        clean.paste(crop, (0, 0), m)
        for p in pricks:
            p["x"] = round(p["x"] - cx0, 1)
            p["y"] = round(p["y"] - cy0, 1)
        Wp, Hp = crop.size
        turn = (turns[k] if turns and k < len(turns) else 0) or 0
        if turn:                              # lossless quarter turns so her written label reads upright
            if turn not in (90, 180, 270):
                raise BlankError(f"--turn takes 90, 180 or 270 (got {turn}).")
            clean = clean.rotate(turn, expand=True)
            for p in pricks:                  # PIL rotates counter-clockwise
                x, y = p["x"], p["y"]
                if turn == 180:
                    p["x"], p["y"] = round(Wp - 1 - x, 1), round(Hp - 1 - y, 1)
                elif turn == 90:
                    p["x"], p["y"] = round(y, 1), round(Wp - 1 - x, 1)
                else:
                    p["x"], p["y"] = round(Hp - 1 - y, 1), round(x, 1)
            Wp, Hp = clean.size
        for p in pricks:
            p["name"] = _name(p, Wp, Hp)
        seen = {}
        for p in pricks:                      # unique names
            seen[p["name"]] = seen.get(p["name"], 0) + 1
            if seen[p["name"]] > 1:
                p["name"] += f"-{seen[p['name']]}"
        hpi = measure_hpi(gray, bbox, dpi)
        mesh = (meshes[k] if meshes and k < len(meshes) else None) or mesh_from_measure(hpi)
        dest.mkdir(parents=True, exist_ok=True)
        fname = f"canvas_{num}.png"
        clean.save(dest / fname, dpi=(dpi, dpi))
        zoom_sheet(clean, pricks, f"Canvas {num}: every pin-prick it found (LOOK: each circle on a real hole)").save(dest / "qa_pricks_zoom.png")
        overview(clean, pricks).save(dest / "qa_pricks.png")
        info = {
            "open_in": open_mesh_in(clean, dpi),
            "number": num, "status": "ready", "used_by": None,
            "mesh": mesh, "measured_holes_per_in": hpi,
            "label": (labels[k] if labels and k < len(labels) else None),
            "size_in": [round((x1 - x0) / dpi, 2), round((y1 - y0) / dpi, 2)][::(-1 if turn in (90, 270) else 1)],
            "scan": fname, "dpi": dpi, "turned": turn, "source_scan": f"_scans/{scan.name}", "source_bbox": [cx0, cy0, cx1, cy1],
            "pricks": pricks, "unread_marks": len(missing), "cut_off_marks": len(cut), "filed": paths.today(),
        }
        paths.write_json_atomic(dest / "canvas.json", info)
        done.append(info)
        reds = [p for p in pricks if p["red_rings"]]
        print(f"Canvas {num}: {info['size_in'][0]} x {info['size_in'][1]} in, "
              f"{'mesh ' + str(mesh) if mesh else 'mesh ? (measured ~' + str(hpi) + ' holes/in)'}; "
              f"{len(pricks)} pin-pricks ({len(reds)} red: "
              + ", ".join(f"{p['name']} x{p['red_rings']}" for p in reds) + ")"
              + (f"; {len(missing)} mark(s) with NO prick found" if missing else "")
              + (f"; {len(cut)} prick(s) cut off by the scan edge, left out" if cut else ""))
        print(f"   LOOK: {dest / 'qa_pricks_zoom.png'}")
        if not reds:
            print("   NOTE: no red-circled prick, so this canvas has no orientation mark yet.")
    build_page()
    return done


def build_page():
    """Blank Canvases.html in the media root (also a Workbench tab): every numbered canvas, its pricks, ready or used."""
    import base64
    import html
    import io
    rows = list_blanks()
    cards = []
    for r in rows:
        d = paths.blanks_dir() / str(r["number"])
        img = ""
        if (d / "qa_pricks.png").is_file():
            t = Image.open(d / "qa_pricks.png").convert("RGB")
            t.thumbnail((520, 520))
            b = io.BytesIO(); t.save(b, "JPEG", quality=82)
            img = f'<img alt="canvas {r["number"]}" src="data:image/jpeg;base64,{base64.b64encode(b.getvalue()).decode()}">'
        pr = "".join(f'<li><span class="dot {"red" if p["red_rings"] else ""}">{"&#9678;" if p["red_rings"] == 2 else "&#9675;" if p["red_rings"] else "&#8226;"}</span>'
                     f'{html.escape(p["name"])}{" &middot; red x" + str(p["red_rings"]) if p["red_rings"] else ""}</li>' for p in r["pricks"])
        used = r.get("status") == "used"
        cards.append(f"""<article class="card{' used' if used else ''}">
  <header><span class="num">{r['number']}</span>
    <span class="st">{'used by ' + html.escape(str(r.get('used_by'))) if used else 'ready'}</span></header>
  {img}
  <p class="meta"><b>{r['mesh'] or '?'} mesh</b>{'' if r['mesh'] else ' (not written; measures ~' + str(r.get('measured_holes_per_in')) + ')'}
     &middot; piece {r['size_in'][0]} x {r['size_in'][1]} in</p>
  <p class="meta">{html.escape(fits_text(r))}</p>
  <ul class="pricks">{pr}</ul>
  <p class="cmd"><code>np canvas &lt;design&gt; --blank {r['number']}</code></p>
  <p class="meta small">filed {r.get('filed')} from {html.escape(r.get('source_scan', ''))}</p>
</article>""")
    ready = sum(1 for r in rows if r.get("status") != "used")
    page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Blank Canvases</title><style>
:root{{--bg:#faf7f2;--card:#fff;--ink:#2b2620;--mute:#7a7066;--line:#e6ded3;--red:#e0004f;--ok:#2f7d4f}}
@media (prefers-color-scheme: dark){{:root{{--bg:#1d1b19;--card:#272421;--ink:#efe9e1;--mute:#a59b90;--line:#3a3530;--red:#ff4d85;--ok:#6cc893}}}}
body{{margin:0;background:var(--bg);color:var(--ink);font:15px/1.45 -apple-system,BlinkMacSystemFont,"Avenir Next",sans-serif;padding:24px 16px}}
h1{{margin:0 0 4px;font-size:26px}} .lede{{color:var(--mute);margin:0 0 20px;max-width:780px}}
.grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:16px}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px}}
.card.used{{opacity:.55}} .card img{{width:100%;border-radius:6px;display:block;margin:8px 0}}
header{{display:flex;align-items:center;gap:10px}} .num{{display:inline-grid;place-items:center;width:36px;height:36px;border:2px solid var(--ink);border-radius:50%;font-weight:700;font-size:18px}}
.st{{color:var(--ok);font-weight:600}} .used .st{{color:var(--mute)}}
.meta{{margin:4px 0;color:var(--ink)}} .small{{font-size:12px;color:var(--mute)}}
.pricks{{list-style:none;padding:0;margin:8px 0;columns:2;font-size:13px}} .dot{{display:inline-block;width:18px;color:var(--ok)}} .dot.red{{color:var(--red)}}
code{{background:var(--bg);border:1px solid var(--line);border-radius:5px;padding:2px 6px;font-size:13px}}
</style></head><body>
<h1>Blank Canvases</h1>
<p class="lede">{ready} ready, {len(rows) - ready} used. Each one is taped, pricked and scanned ahead of time. A transfer uses 3 of its pin-pricks (always one you circled in red) and prints your red circles back as pink rings, single or double, so you line red up with red. It picks the 3 that keep the printed sheet smallest.</p>
<div class="grid">{''.join(cards) or '<p>No canvases filed yet: <code>np blanks add SCAN --numbers 1,2</code></p>'}</div>
</body></html>"""
    out = paths.media_root() / "Blank Canvases.html"
    out.write_text(page)
    return out


def load_blank(num):
    p = paths.blanks_dir() / str(num) / "canvas.json"
    if not p.is_file():
        have = sorted((d.name for d in paths.blanks_dir().glob("*") if (d / "canvas.json").is_file()), key=lambda s: (len(s), s))
        raise BlankError(f"There's no blank canvas {num}. Filed: {', '.join(have) or 'none yet'}.")
    return json.loads(p.read_text())


def list_blanks():
    rows = []
    for d in sorted(paths.blanks_dir().glob("*"), key=lambda p: (len(p.name), p.name)):
        f = d / "canvas.json"
        if f.is_file():
            rows.append(json.loads(f.read_text()))
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser(prog="np blanks")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add")
    a.add_argument("scan")
    a.add_argument("--numbers", required=True, help="the circled numbers, top to bottom then left to right: 1,3")
    a.add_argument("--mesh", help="mesh per piece, same order: 13,18 (blank = unknown)")
    a.add_argument("--turn", help="quarter turns per piece so the label reads upright, same order: ,180")
    a.add_argument("--force", action="store_true")
    a.add_argument("--solid", action="store_true", help="fill the mesh holes before finding pieces (open mesh on black came out sliced)")
    sub.add_parser("list")
    sub.add_parser("page")
    args = ap.parse_args(argv)
    try:
        if args.cmd == "add":
            nums = [int(x) for x in args.numbers.split(",")]
            meshes = [int(x) if x.strip() else None for x in args.mesh.split(",")] if args.mesh else None
            turns = [int(x) if x.strip() else 0 for x in args.turn.split(",")] if args.turn else None
            add_scan(args.scan, nums, meshes, force=args.force, turns=turns, solid=args.solid)
        elif args.cmd == "page":
            print(build_page().as_uri())
        else:
            for r in list_blanks():
                print(f"{r['number']:>3}  {r['status']:<6} {r.get('used_by') or '':<22} mesh {r.get('mesh') or '?':<3} "
                      f"{r['size_in'][0]} x {r['size_in'][1]} in  {len(r['pricks'])} pricks "
                      f"({sum(1 for p in r['pricks'] if p['red_rings'])} red)")
    except BlankError as e:
        print(f"np blanks: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
