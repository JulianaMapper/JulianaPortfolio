#!/usr/bin/env python3
"""Carrier sheet for DIRECT printing (print the design straight onto the canvas, no transfer, no heat press).

    np carrier                      # make (and print) the carrier sheet
    np carrier --dry-run            # just make it: calibration/carrier/carrier_letter.png
    (underneath: ~/.venvs/needlepoint/bin/python3 -m tools.carrier [--window W H] [--dry-run])

The idea (2026-11-04, after CanvasTrue / HC Align): the printer prints its OWN registration marks. The carrier is a
letter page with a black box in the middle and four solid dots in the white margin (plus one small extra dot to the
right of the top-left dot, which tells top from bottom). the maker tapes the blank canvas inside the black box and scans
the whole sheet (300 DPI, lid closed). The black box shows through the mesh holes exactly like the dark backing
does for a transfer scan, so the crossing finder works unchanged. The four dots give the map from PAGE pixels to
SCAN pixels. Because the same printer printed the dots and will print the design, its feed offset and scale error
are in that map and cancel. Then the design, painted on the canvas's real crossings in scan pixels, is pulled back
into page pixels and the sheet goes through the printer a second time, canvas side up.

find_carrier() is used by build_transfer --direct. It never guesses: fewer or more than 4 dots, no orientation dot,
or a residual over RESID_MAX_MM aborts with a message and a QA image.
"""
import argparse
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage

from tools import paths

DPI = 300                              # the carrier's page resolution; the direct print uses the same
PAGE_IN = (8.5, 11.0)
DOT_R_IN = 0.10                        # corner dot radius
DOT_IN = 0.45                          # dot centers this far in from each page edge
ORIENT_R_IN = 0.05                     # the small extra dot, to the RIGHT of the top-left dot
ORIENT_DX_IN = 0.35
WINDOW_IN = (7.0, 9.4)                 # the black box (w, h), centered
RESID_MAX_MM = 0.35                    # the 4 dots must fit one affine map this well (about 1/4 hole at 18 mesh)
DARK = 150                             # dots and box scan darker than this; plain paper reads ~230+


def label_font(px, path="/System/Library/Fonts/Avenir Next.ttc"):
    """The Mac font, or Pillow's own at the same size (the browser version has no system fonts)."""
    try:
        return ImageFont.truetype(path, int(px), index=0)
    except OSError:
        try:
            return ImageFont.load_default(size=int(px))
        except TypeError:
            return ImageFont.load_default()


def page_dots(dpi=DPI):
    """Page-pixel centers of the four corner dots, TL TR BL BR."""
    w, h = PAGE_IN[0] * dpi, PAGE_IN[1] * dpi
    m = DOT_IN * dpi
    return {"TL": (m, m), "TR": (w - m, m), "BL": (m, h - m), "BR": (w - m, h - m)}


def window_rect(window_in=WINDOW_IN, dpi=DPI):
    w, h = PAGE_IN[0] * dpi, PAGE_IN[1] * dpi
    ww, wh = window_in[0] * dpi, window_in[1] * dpi
    return ((w - ww) / 2, (h - wh) / 2, (w + ww) / 2, (h + wh) / 2)


def make_carrier(window_in=WINDOW_IN, dpi=DPI):
    W, H = round(PAGE_IN[0] * dpi), round(PAGE_IN[1] * dpi)
    if window_in[0] > PAGE_IN[0] - 2 * (DOT_IN + DOT_R_IN + 0.15) + 0.0 and window_in[1] > PAGE_IN[1] - 2 * (DOT_IN + DOT_R_IN + 0.15):
        raise SystemExit(f"ABORT: a {window_in[0]}x{window_in[1]}in box would run into the corner dots.")
    im = Image.new("RGB", (W, H), (255, 255, 255))
    d = ImageDraw.Draw(im)
    d.rectangle(window_rect(window_in, dpi), fill=(0, 0, 0))
    r = DOT_R_IN * dpi
    for x, y in page_dots(dpi).values():
        d.ellipse([x - r, y - r, x + r, y + r], fill=(0, 0, 0))
    tlx, tly = page_dots(dpi)["TL"]
    ro, ox = ORIENT_R_IN * dpi, tlx + ORIENT_DX_IN * dpi
    d.ellipse([ox - ro, tly - ro, ox + ro, tly + ro], fill=(0, 0, 0))
    draw_guides(d, window_in, dpi)
    # instructions in mid gray (never dark enough to read as a dot)
    font = label_font(0.13 * dpi)
    gray = (150, 150, 150)
    x0, y0, x1, y1 = window_rect(window_in, dpi)
    d.text((W / 2, 0.25 * dpi), "TOP  (this edge goes into the printer first)", fill=gray, font=font, anchor="mm")
    d.text((W / 2, H - 0.25 * dpi), "Tape the canvas INSIDE the black box (arrows = center, ticks every 1/2 in). Keep tape off the 4 dots.",
           fill=gray, font=font, anchor="mm")
    return im


GUIDE_RGB = (165, 165, 165)            # placement ruler: light enough that it never reads as dark (DARK = 150)


def draw_guides(d, window_in=WINDOW_IN, dpi=DPI):
    """A ruler round the black box for PLACING the canvas (square, centered, room for the design). Accuracy never
    depends on it: the scan measures the real crossings. Ticks every 0.5 in from the box's center line (long at
    whole inches) on all four sides, and a center arrow on each side. Nothing inside the box: lines there would show
    through the mesh holes."""
    x0, y0, x1, y1 = window_rect(window_in, dpi)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    short, long_, gap, w = 0.08 * dpi, 0.16 * dpi, 0.03 * dpi, max(2, round(dpi / 150))
    for k in range(-20, 21):
        x = cx + k * 0.5 * dpi
        if x0 <= x <= x1:
            L = long_ if k % 2 == 0 else short
            d.line([x, y0 - gap - L, x, y0 - gap], fill=GUIDE_RGB, width=w)
            d.line([x, y1 + gap, x, y1 + gap + L], fill=GUIDE_RGB, width=w)
        y = cy + k * 0.5 * dpi
        if y0 <= y <= y1:
            L = long_ if k % 2 == 0 else short
            d.line([x0 - gap - L, y, x0 - gap, y], fill=GUIDE_RGB, width=w)
            d.line([x1 + gap, y, x1 + gap + L, y], fill=GUIDE_RGB, width=w)
    a = 0.09 * dpi                       # center arrows, pointing at the box
    g = gap + long_ + 0.04 * dpi
    d.polygon([(cx - a, y0 - g - a), (cx + a, y0 - g - a), (cx, y0 - g)], fill=GUIDE_RGB)
    d.polygon([(cx - a, y1 + g + a), (cx + a, y1 + g + a), (cx, y1 + g)], fill=GUIDE_RGB)
    d.polygon([(x0 - g - a, cy - a), (x0 - g - a, cy + a), (x0 - g, cy)], fill=GUIDE_RGB)
    d.polygon([(x1 + g + a, cy - a), (x1 + g + a, cy + a), (x1 + g, cy)], fill=GUIDE_RGB)


CHECK_RING_R_IN = 0.17                 # ring printed around each corner dot on the DESIGN pass


def draw_check_rings(d, dpi=DPI):
    """A thin ring around each corner dot's page position. The dot was printed on the carrier pass, the ring on the
    design pass: an even white gap all the way round = the printer fed the sheet the same both times. A ring
    touching its dot on one side shows which way (and roughly how far: the gap is 0.07 in) the design pass slipped."""
    r, w = CHECK_RING_R_IN * dpi, max(2, round(dpi / 150))
    for x, y in page_dots(dpi).values():
        d.ellipse([x - r, y - r, x + r, y + r], outline=(0, 0, 0), width=w)


# --------------------------------------------------------------------------- detection
def _blobs(dark):
    lbl, n = ndimage.label(dark)
    if n == 0:
        return lbl, []
    idx = range(1, n + 1)
    areas = ndimage.sum(dark, lbl, idx)
    sl = ndimage.find_objects(lbl)
    cents = ndimage.center_of_mass(dark, lbl, idx)
    out = []
    for i, (a, s, c) in enumerate(zip(areas, sl, cents)):
        hh, ww = s[0].stop - s[0].start, s[1].stop - s[1].start
        out.append({"id": i + 1, "area": float(a), "h": hh, "w": ww, "xy": (c[1], c[0]),
                    "fill": float(a) / max(hh * ww, 1)})
    return lbl, out


def _round(b, r_px):
    want = np.pi * r_px ** 2
    return (0.55 * want < b["area"] < 1.6 * want and b["fill"] > 0.6
            and max(b["h"], b["w"]) / max(min(b["h"], b["w"]), 1) < 1.3)


def fit_affine(src, dst):
    """Least-squares 2x3 affine with dst ~ M @ [x, y, 1]."""
    S = np.array([[x, y, 1.0] for x, y in src])
    D = np.array(dst, float)
    M, *_ = np.linalg.lstsq(S, D, rcond=None)
    return M.T                                     # 2x3


def apply_affine(M, pts):
    P = np.array(pts, float)
    return P @ M[:, :2].T + M[:, 2]


def find_corner_dots(gray, scan_dpi, qa_path=None):
    """The 4 corner dots + the orientation dot -> (page->scan affine, {TL..BR: scan xy}, worst residual mm).
    Shared by the carrier and the calibration page. Aborts rather than guess."""
    dark = gray < DARK
    lbl, blobs = _blobs(dark)
    big = [b for b in blobs if _round(b, DOT_R_IN * scan_dpi)]
    small = [b for b in blobs if _round(b, ORIENT_R_IN * scan_dpi)]
    note = (f"{len(big)} corner-dot-sized and {len(small)} orientation-dot-sized round dark blobs")
    if len(big) != 4:
        _qa(gray, big, small, None, qa_path)
        raise SystemExit(f"ABORT: carrier: need exactly 4 corner dots, found {note}. Is the whole sheet in the scan, "
                         f"and are the dots clear of tape? See {qa_path or 'the QA image'}")
    pts = {i: np.array(b["xy"]) for i, b in enumerate(big)}
    near = [(min(np.hypot(*(np.array(s["xy"]) - p)) for p in pts.values()), s) for s in small]
    near = [(dd, s) for dd, s in near if dd < (ORIENT_DX_IN + 0.15) * scan_dpi]
    if len(near) != 1:
        _qa(gray, big, small, None, qa_path)
        raise SystemExit(f"ABORT: carrier: need exactly 1 small orientation dot next to a corner dot, found {len(near)} "
                         f"({note}). See {qa_path or 'the QA image'}")
    o = np.array(near[0][1]["xy"])
    tl_i = min(pts, key=lambda i: np.hypot(*(pts[i] - o)))
    TLp = pts[tl_i]
    rest = [i for i in pts if i != tl_i]
    br_i = max(rest, key=lambda i: np.hypot(*(pts[i] - TLp)))
    a, b = [i for i in rest if i != br_i]
    # page TL->TR is +x and TL->BL is +y, so cross(TR-TL, BL-TL) > 0 in image coords (a scanner never mirrors)
    def cross(u, v):
        return u[0] * v[1] - u[1] * v[0]
    tr_i, bl_i = (a, b) if cross(pts[a] - TLp, pts[b] - TLp) > 0 else (b, a)
    # the orientation dot sits on the TL->TR side: confirm it
    if np.dot(o - TLp, pts[tr_i] - TLp) <= 0:
        raise SystemExit("ABORT: carrier: the orientation dot is not between top-left and top-right; the sheet may be "
                         "a mirror image. Rescan with the printed side facing the glass.")
    scan_pts = {"TL": pts[tl_i], "TR": pts[tr_i], "BL": pts[bl_i], "BR": pts[br_i]}
    pg = page_dots(DPI)
    keys = ("TL", "TR", "BL", "BR")
    M = fit_affine([pg[k] for k in keys], [scan_pts[k] for k in keys])
    resid = np.hypot(*(apply_affine(M, [pg[k] for k in keys]) - np.array([scan_pts[k] for k in keys])).T)
    _qa(gray, big, small, scan_pts, qa_path)
    return M, scan_pts, float(resid.max() / scan_dpi * 25.4)


def find_carrier(gray, scan_dpi, qa_path=None):
    """Find the carrier's 4 dots (+ the orientation dot) and the black box in a scan.

    Returns {"page_to_scan": 2x3 affine (page px at DPI -> scan px), "resid_mm": float,
             "window": bool mask of the black box interior (scan px), "box_level": gray level of the box}."""
    M, scan_pts, resid_mm = find_corner_dots(gray, scan_dpi, qa_path)
    dark = gray < DARK
    # the black box: its page rectangle mapped into the scan (exact, and tape across its edge can't break it),
    # pulled in a little so the box edge itself never counts as canvas
    H_, W_ = gray.shape
    x0, y0, x1, y1 = window_rect(WINDOW_IN, DPI)
    corners = apply_affine(M, [(x0, y0), (x1, y0), (x1, y1), (x0, y1)])
    wimg = Image.new("L", (W_, H_), 0)
    ImageDraw.Draw(wimg).polygon([tuple(c) for c in corners], fill=255)
    window = ndimage.binary_erosion(np.array(wimg) > 0, iterations=max(1, int(0.04 * scan_dpi)))
    if not (dark & window).any():
        raise SystemExit("ABORT: carrier: no black box where the dots say it should be.")
    box_level = float(np.percentile(gray[window & dark], 50))
    print(f"carrier: 4 corner dots + orientation dot found; page->scan scale {np.hypot(*M[:, 0]):.4f}, "
          f"rotation {np.degrees(np.arctan2(M[1, 0], M[0, 0])):+.2f}deg, worst dot residual {resid_mm:.2f}mm "
          f"(limit {RESID_MAX_MM}); black box reads {box_level:.0f}")
    if resid_mm > RESID_MAX_MM:
        raise SystemExit(f"ABORT: carrier: the 4 dots don't fit one flat map ({resid_mm:.2f}mm > {RESID_MAX_MM}mm). "
                         "The sheet is probably buckled or lifted in the scan: flatten it and rescan.")
    return {"page_to_scan": M, "resid_mm": resid_mm, "window": window, "box_level": box_level, "dots": scan_pts}


# --------------------------------------------------------------------------- calibration (the grid test page)
GRID_STEP_IN = 0.5                     # small dots every half inch, all over the page
GRID_R_IN = 0.025                      # small enough never to pass for a corner or orientation dot
PASS2_DX_IN = 0.25                     # pass-2 red dots sit a quarter inch right of each black dot
PASS2_RGB = (230, 0, 0)
GOOD_MM = 0.25                         # 1/6 hole at 18 mesh, 1/8 at 13: lands on the crossing
OK_MM = 0.35                           # 1/4 hole at 18 mesh: still on the crossing, edges a little soft


def grid_points(dpi=DPI):
    """Page-pixel centers of the calibration grid (clear of the corner and orientation dots)."""
    keep_out = list(page_dots(dpi).values())
    tl = page_dots(dpi)["TL"]
    keep_out.append((tl[0] + ORIENT_DX_IN * dpi, tl[1]))
    pts = []
    for y in np.arange(0.75, PAGE_IN[1] - 0.74, GRID_STEP_IN):
        for x in np.arange(0.75, PAGE_IN[0] - 0.74 - PASS2_DX_IN, GRID_STEP_IN):
            p = (x * dpi, y * dpi)
            if all(np.hypot(p[0] - k[0], p[1] - k[1]) > 0.4 * dpi for k in keep_out):
                pts.append(p)
    return np.array(pts)


def make_calibration(pass2=False, dpi=DPI):
    W, H = round(PAGE_IN[0] * dpi), round(PAGE_IN[1] * dpi)
    im = Image.new("RGB", (W, H), (255, 255, 255))
    d = ImageDraw.Draw(im)
    r = GRID_R_IN * dpi
    if pass2:                          # ONLY the red dots: this sheet goes through the printer a second time
        for x, y in grid_points(dpi):
            x += PASS2_DX_IN * dpi
            d.ellipse([x - r, y - r, x + r, y + r], fill=PASS2_RGB)
        return im
    R = DOT_R_IN * dpi
    for x, y in page_dots(dpi).values():
        d.ellipse([x - R, y - R, x + R, y + R], fill=(0, 0, 0))
    tlx, tly = page_dots(dpi)["TL"]
    ro, ox = ORIENT_R_IN * dpi, tlx + ORIENT_DX_IN * dpi
    d.ellipse([ox - ro, tly - ro, ox + ro, tly + ro], fill=(0, 0, 0))
    for x, y in grid_points(dpi):
        d.ellipse([x - r, y - r, x + r, y + r], fill=(0, 0, 0))
    font = label_font(0.11 * dpi)
    d.text((W / 2, 0.45 * dpi), "CALIBRATION  pass 1 of 2.  TOP edge into the printer first.", fill=(150, 150, 150),
           font=font, anchor="mm")
    d.text((W / 2, H - 0.45 * dpi), "Then put THIS sheet back in the same way and print pass 2 on it.",
           fill=(150, 150, 150), font=font, anchor="mm")
    return im


def _quad_terms(P):
    x, y = P[:, 0] / 1000.0, P[:, 1] / 1000.0
    return np.stack([np.ones_like(x), x, y, x * x, x * y, y * y, x ** 3, x * x * y, x * y * y, y ** 3], 1)


def fit_curved(src, dst):
    C, *_ = np.linalg.lstsq(_quad_terms(np.asarray(src, float)), np.asarray(dst, float), rcond=None)
    return C


def apply_curved(C, pts):
    return _quad_terms(np.asarray(pts, float)) @ C


def _small_dots(mask, r_px):
    _, bl = _blobs(mask)
    return np.array([b["xy"] for b in bl if _round(b, r_px)])


def _match(pred, found, tol):
    if len(found) == 0:
        return np.zeros(len(pred), bool), np.zeros_like(pred)
    from scipy.spatial import cKDTree
    dd, ii = cKDTree(found).query(pred)
    ok = dd < tol
    return ok, found[ii] - pred


def measure(rgb, scan_dpi, qa_path=None):
    """Measure a scanned calibration sheet. Returns a dict of mm figures and prints the verdict."""
    A = np.asarray(rgb, float)
    gray = A.mean(2)
    M, _, corner_resid = find_corner_dots(gray, scan_dpi)
    chroma = A.max(2) - A.min(2)
    black = (gray < DARK) & (chroma < 60)
    red = (chroma > 80) & (A[..., 0] > A[..., 1] + 60)
    r_px = GRID_R_IN * scan_dpi
    tol = 0.12 * scan_dpi
    mm = 25.4 / scan_dpi
    G = grid_points(DPI)
    ok1, err_aff = _match(apply_affine(M, G), _small_dots(black, r_px), tol)
    if ok1.mean() < 0.8:
        raise SystemExit(f"ABORT: calibration: only {ok1.sum()}/{len(G)} grid dots found near where the corner dots say. "
                         "Is the whole sheet in the scan, flat, printed side down?")
    e_aff = np.hypot(*err_aff[ok1].T) * mm
    found1 = apply_affine(M, G[ok1]) + err_aff[ok1]
    C = fit_curved(G[ok1], found1)
    e_cur = np.hypot(*(apply_curved(C, G[ok1]) - found1).T) * mm
    out = {"dots": int(ok1.sum()), "corner_resid_mm": corner_resid,
           "four_dot_p95_mm": float(np.percentile(e_aff, 95)), "four_dot_max_mm": float(e_aff.max()),
           "grid_p95_mm": float(np.percentile(e_cur, 95)), "grid_max_mm": float(e_cur.max())}
    G2 = G + [PASS2_DX_IN * DPI, 0]
    reds = _small_dots(red, r_px)
    ok2, err2 = _match(apply_curved(C, G2), reds, tol)
    if len(reds) and ok2.mean() >= 0.5:
        v = err2[ok2]
        out.update({"pass2_dots": int(ok2.sum()), "pass2_shift_mm": float(np.hypot(*v.mean(0)) * mm),
                    "pass2_shift_xy_mm": [round(float(c), 3) for c in v.mean(0) * mm],
                    "pass2_max_mm": float(np.hypot(*v.T).max() * mm),
                    "pass2_spread_mm": float(np.percentile(np.hypot(*(v - v.mean(0)).T), 95) * mm)})
    if qa_path:
        im = Image.fromarray(np.asarray(rgb, np.uint8)).convert("RGB")
        d = ImageDraw.Draw(im)
        k = 25                                               # arrows 25x longer than the real error
        for p, e in zip(apply_affine(M, G[ok1]), err_aff[ok1]):
            d.line([tuple(p), tuple(p + k * e)], fill=(0, 90, 255), width=3)
        if "pass2_dots" in out:
            for p, e in zip(apply_curved(C, G2[ok2]), err2[ok2]):
                d.line([tuple(p), tuple(p + k * e)], fill=(255, 0, 90), width=3)
        Path(qa_path).parent.mkdir(parents=True, exist_ok=True)
        im.thumbnail((1700, 2200))
        im.save(qa_path)
    _verdict(out)
    return out


def _grade(v):
    return "GOOD" if v <= GOOD_MM else ("OK" if v <= OK_MM else "TOO FAR")


def _verdict(o):
    print(f"calibration: {o['dots']} grid dots measured (hole = 1.41 mm at 18 mesh, 1.95 mm at 13)")
    print(f"  4 corner dots only (what np direct uses): 95% of the page within {o['four_dot_p95_mm']:.2f} mm, "
          f"worst {o['four_dot_max_mm']:.2f} mm  -> {_grade(o['four_dot_p95_mm'])}")
    print(f"  full grid, curved map:                   95% within {o['grid_p95_mm']:.2f} mm, "
          f"worst {o['grid_max_mm']:.2f} mm  -> {_grade(o['grid_p95_mm'])}")
    if "pass2_dots" in o:
        print(f"  second pass vs first ({o['pass2_dots']} red dots): shifted {o['pass2_shift_mm']:.2f} mm "
              f"(x {o['pass2_shift_xy_mm'][0]:+.2f}, y {o['pass2_shift_xy_mm'][1]:+.2f}), "
              f"uneven by {o['pass2_spread_mm']:.2f} mm  -> {_grade(o['pass2_shift_mm'] + o['pass2_spread_mm'])}")
    else:
        print("  second pass: no red dots found (run np carrier --pass2 on the same sheet, then rescan)")
    if o["four_dot_p95_mm"] <= OK_MM:
        print("  => 4 dots are enough for this printer's page shape.")
    elif o["grid_p95_mm"] <= OK_MM:
        print("  => this printer bends the page: 4 dots are NOT enough, a dot grid around the box would fix it.")
    else:
        print("  => even a full grid can't model this printer's page: too uneven for direct printing.")


def _qa(gray, big, small, scan_pts, qa_path):
    if not qa_path:
        return
    im = Image.fromarray(gray.astype(np.uint8)).convert("RGB")
    d = ImageDraw.Draw(im)
    s = max(gray.shape) / 3300 * 40
    for b in big:
        x, y = b["xy"]; d.ellipse([x - s, y - s, x + s, y + s], outline=(0, 200, 0), width=6)
    for b in small:
        x, y = b["xy"]; d.ellipse([x - s / 2, y - s / 2, x + s / 2, y + s / 2], outline=(255, 0, 90), width=5)
    if scan_pts:
        for k, (x, y) in scan_pts.items():
            d.text((x + s, y + s), k, fill=(255, 0, 0))
    Path(qa_path).parent.mkdir(parents=True, exist_ok=True)
    im.thumbnail((1700, 2200))
    im.save(qa_path)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Carrier sheet for direct printing, and the grid calibration test.")
    ap.add_argument("--printer", default="HP_ENVY_5000_series",
                    help="CUPS queue of the REGULAR-ink printer that will print the design (default HP_ENVY_5000_series). "
                         "Print the carrier on the same printer as the design: its own feed error then cancels out.")
    ap.add_argument("--calibrate", action="store_true", help="grid test page, pass 1 (black dots)")
    ap.add_argument("--pass2", action="store_true", help="grid test page, pass 2 (red dots) on the SAME sheet")
    ap.add_argument("--measure", metavar="SCAN", help="measure a scan of the finished calibration sheet")
    ap.add_argument("--dry-run", action="store_true", help="make the file, don't print")
    a = ap.parse_args(argv)
    folder = paths.media_root() / "calibration" / "carrier"
    folder.mkdir(parents=True, exist_ok=True)
    if a.measure:
        src = Path(a.measure).expanduser()
        if not src.is_file():
            raise SystemExit(f"ABORT: no such scan: {src}")
        im = Image.open(src)
        sdpi = round(im.info.get("dpi", (300, 300))[0]) or 300
        keep = folder / ("calibration_scan_" + paths.today() + src.suffix.lower())
        if src.resolve() != keep.resolve():
            import shutil
            shutil.copyfile(src, keep)
        res = measure(im.convert("RGB"), sdpi, qa_path=folder / "_qa_calibration.png")
        import json
        (folder / "calibration_result.json").write_text(json.dumps(dict(res, scan=keep.name, date=paths.today()), indent=1))
        print(f"scan kept: {keep}\narrows (25x): {folder / '_qa_calibration.png'}  (blue = 4-dot map error, pink = pass-2 drift)")
        return 0
    if a.calibrate or a.pass2:
        out = folder / ("calibration_pass2.png" if a.pass2 else "calibration_pass1.png")
        make_calibration(pass2=a.pass2).save(out, dpi=(DPI, DPI))
    else:
        out = folder / "carrier_letter.png"
        make_carrier().save(out, dpi=(DPI, DPI))
    print(f"{'calibration page' if (a.calibrate or a.pass2) else 'carrier sheet'}: {out}")
    if a.dry_run:
        return 0
    from tools import print_transfer
    return print_transfer.main([str(out), "--printer", a.printer])


if __name__ == "__main__":
    sys.exit(main())
