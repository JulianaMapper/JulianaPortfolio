#!/usr/bin/env python3
"""Sublimation-on-canvas transfer builder (HappyGrid-style).

Input : a flatbed scan of a blank needlepoint canvas taped over a dark backing, with
        FOUR pin-pricked registration targets on the corner tape, each highlighted with
        WHATEVER COLOR marker the maker had on hand (it changes every time), and ONE of the
        four circled/marked differently to show orientation. Plus a ruler for scale.
        DPI is read from the file. Detection never assumes a specific marker color.
Output: an 8.5x11 MIRRORED transfer sheet that, printed at 100% on the EPSON ET-2800 and
        pinhole-registered to the four canvas pin-pricks, lays each design color onto the
        canvas's REAL thread INTERSECTIONS. The printed marks are always the same: a black
        target ring + crosshair at all four corners and a big pink-red bullseye ring at the
        orientation corner (the maker loves it; do not change). Colour key = solid boxes on
        the tape border, no numbers, no outline (do not change).

Architecture: the design grid is built from the canvas's NEGATIVE SPACE (the dark mesh
holes = "boxes"), NOT interpolated between the dots. The four dots are used only as
pinhole REGISTRATION targets. Because the design (on real crossings) and the rings (on
the real dots) live in the SAME scan coordinate frame and we print 1:1, pinholing the
rings onto the canvas dots lands every color on a true intersection — independent of how
precisely the dots were placed.

Crossing detection (box identification + local graph — the maker's method): detect every
dark hole-box with a LOCAL threshold, link each box to its nearest right/down/left/up
neighbor by geometry (NO global constant-period grid, so weave drift never causes doubled
marks or gaps), index the boxes topologically, and place each crossing at the center of
its 2x2 of neighboring boxes. A tiny systematic offset is auto-corrected to the bright
knuckle center by a deterministic brightness metric (not by eye — 1px is below what a
vision model can resolve). QA is TWO gates: a Haiku vision subagent for STRUCTURE
(doubles / gaps / false marks) and the deterministic metric for CENTERING.

Pipeline:
  1. read DPI; find the canvas (bright region on the dark backing)
  2. detect the 4 dots on the corner tape (dark blob nearest each canvas corner);
     find the coloured orientation mark (any colour, by chroma) -> confirm orientation
  3-5. box-ID the mesh holes -> local neighbor graph -> crossing lattice; deterministic
     centering auto-correct; center the design and place each cell on its real crossing
  6. draw pinhole rings at the 4 targets (black ring + crosshair each; big pink-red
     bullseye ring at the orientation corner)
  7. mirror + place on a letter page; emit the transfer + QA overlays (incl. _qa_crosshatch).
     No _proof.png (retired 2026-10-01, the maker: transfer only)

Run:  np transfer <design>     (underneath: ~/.venvs/needlepoint/bin/python3 -m tools.build_transfer <slug>)
      All settings (scan, cells, background, orientation, pinhole overrides) are read from the design's design.json.
"""
import json
import os
import sys
from collections import Counter
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage
from scipy.signal import find_peaks

import argparse

from tools import paths
from tools.dmc_match import nearest_dmc
from tools.bg_patterns import (compose_background, stitch_segments, draw_stitch_lines, line_cells, wash_cells,
                         wash_color, line_color, unit_edges, draw_unit_edges, print_mode, normalize_spec,
                         tone_color, fence_color, unit_parity, block_tint)
from tools.bg_patterns import contrast_line, line_contrast
from tools.field_stitches import load_fields, skip_mask, draw_fields, paint_squares, load_guide_lines, draw_guide_lines

# ---- config: EVERYTHING per design/canvas comes from designs/<slug>/design.json (no editing this file) ----------
# Run:  np transfer <slug>        (or  python -m tools.build_transfer <slug> [--scan FILE_IN_CANVAS_FOLDER])
# design.json keys read here (each falls back to the module default shown):
#   canvas        a STRING pins the scan file in canvas/; a list (inventory) or nothing = the newest image in canvas/
#   cells.primary the design .npy painted onto the scan; white = bare canvas
#   background    the background spec (see bg_patterns.py), or none. ALWAYS ASK MAKER what background she wants.
#   mesh / transfer.mesh   canvas count (holes/inch); default 18 when design.json lists several
#   scan_config   {"<scan file name>": {"orient": "BL", "dot_override": {"BL": [x, y]}, "peeled": [...]}}: SCAN-SPECIFIC
#                 settings, so they travel with the scan when `np transfer --canvas` moves it to another design
#   transfer      optional block: tag, mark, orient_color, orient_min_area, target_min_area, target_max_area, swatches,
#                 swatch_place, swatch_side, key_letters,
#                 field_stitches [{"mask": "data/x.npy", "stitch": "brick", "rotate": 90?}]: a decorative stitch INSIDE the
#                 design prints as stitch lines (see tools/field_stitches.py)
#                 guide_lines [{"name", "points": [[row, col], ...] 1-based primary cells, "color"?, "width"?}]: thin lines printed
#                 on top to mark stitches worked last (BA CAT whiskers as long straight stitches; tools/field_stitches.py)
_ap = argparse.ArgumentParser(description="Build the registration transfer for one design (np transfer does this).")
_ap.add_argument("slug", help="design folder name under designs/")
_ap.add_argument("--scan", default=None, help="scan file name inside the design's canvas/ folder (default: the newest)")
_ap.add_argument("--direct", action="store_true",
                 help="DIRECT print (np direct): the scan is the canvas taped on the printed carrier sheet "
                      "(tools/carrier.py); output = <tag>_direct.png, printed face up straight onto the canvas")
_ap.add_argument("--allow-offcenter", action="store_true", help="press even when --place center could not center the design (see OFF-CENTER STOP)")
_ap.add_argument("--place", choices=("tl", "tr", "bl", "br", "center"), default=None,
                 help="where the design sits on the open mesh (default: design.json transfer.place, else tl = pushed "
                      "into the top-left corner at the 1 in minimum margin so the leftover canvas is one usable piece)")
_ap.add_argument("--contrast", action="store_true",
                 help="PRINT-ONLY contrast boost: touching colors that would print alike are pushed apart in lightness "
                      "(threads unchanged; tools/print_contrast.py). Same as design.json transfer.contrast: true")
_ap.add_argument("--tight", action="store_true",
                 help="allow less than the 1 in minimum margin on a side (otherwise the build stops)")
_ARGS = _ap.parse_args()
DIRECT = _ARGS.direct
try:
    SLUG = paths.resolve_slug(_ARGS.slug)
    _D = paths.load_design(SLUG)
    _T = _D.get("transfer") or {}
    _scan_path = (paths.canvas_dir(SLUG) / _ARGS.scan) if _ARGS.scan else paths.newest_canvas(SLUG, _D)
    _npy_path = paths.primary_cells(SLUG, _D)
except paths.PathsError as _e:
    raise SystemExit(f"ABORT: {_e}")
if _scan_path is None or not _scan_path.is_file():
    raise SystemExit(f"ABORT: {SLUG} has no canvas scan yet (nothing in {paths.canvas_dir(SLUG)}). "
                     f"File one with `np canvas {SLUG} SCANFILE` first.")
if _npy_path is None or not _npy_path.is_file() or _npy_path.suffix != ".npy":
    raise SystemExit(f"ABORT: {SLUG} has no primary cells file (.npy) yet. Run `np chart {SLUG}` first.")
_SC = paths.scan_config(SLUG, _scan_path.name, _D)

SCAN = str(_scan_path)               # the canvas scan: newest image in the design's canvas/ unless design.json pins one
DESIGN_NPY = str(_npy_path)          # design.json cells.primary; white = bare canvas
BG = (255, 255, 255)
MESH = paths.design_mesh(_D, default=18)   # canvas count (holes/inch)
if MESH is None:
    MESH = 18
MARK = _T.get("mark", "square")      # "square" = full-hole color coverage (default);
                                     # "circle" = round mark on the crossing only
                                     # "dot" = a small dot on each crossing, the threads between left bare (the maker
                                     # 2026-12-02: "show dots at the intersections and don't color the poles")
DOT_FRAC = float(_T.get("dot_frac", 0.55))   # "dot" mark diameter as a fraction of the hole pitch
ORIENT = _SC.get("orient")           # SCAN-SPECIFIC (design.json scan_config). None = auto-detect the orientation mark
                                     # (the normal path: the one mark that is a different
                                     # COLOUR from the rest, any hue). Set a corner
                                     # ("TL"/"TR"/"BL"/"BR") when auto can't tell (all
                                     # marks one colour with an extra ring, filled marks
                                     # + a thin ring, a black/pencil mark, a written label
                                     # in the marker colour) or for a legacy scan with no
                                     # mark (e.g. jj1). Declares the orientation corner and
                                     # skips the mark gate. Leave unset for a new canvas.
ORIENT_COLOR = _T.get("orient_color", "auto")   # colour of the orientation marker. "auto" (default)
                                     # detects ANY coloured pen by CHROMA — use whatever
                                     # marker is to hand. Give a name ("red"/"orange"/
                                     # "yellow"/"green"/"teal"/"cyan"/"blue"/"purple"/
                                     # "magenta") to REQUIRE that hue and abort on a
                                     # mismatch. Ignored when ORIENT is set.
ORIENT_MIN_AREA = _T.get("orient_min_area", 400)    # min marker blob area in px AT 300 DPI (auto-scaled)
TARGET_MIN_AREA = _T.get("target_min_area", 12)     # min registration-target blob area, px AT 300 DPI.
                                     # A PINHOLE is far smaller than a drawn pen dot
                                     # (~0.45mm across = ~23px at 300, ~93px at 600),
                                     # so the floor has to sit below a pinhole, not
                                     # below a dot. What actually rejects mesh holes and
                                     # dust is the isolation test in find_dot (bright,
                                     # dark-free surround), never the area floor.
TARGET_MAX_AREA = _T.get("target_max_area", 3000)   # max target blob area, px AT 300 DPI
TAG = paths.tag(SLUG, _D)            # file tag: transfer.tag, else the slug with dashes as underscores
SWATCHES = _T.get("swatches", True)  # print a DMC color key (see SWATCH_PLACE). If it
                                     # won't fit, the run ABORTS with a clear message
                                     # rather than silently dropping it or the design.
SWATCH_PLACE = _T.get("swatch_place", "tape")   # "tape" = a row of boxes in the design colors (no text)
                                     # pressed onto the canvas's own taped border, hugging
                                     # the outer edge, clear of the design and the rings —
                                     # drawn in the canvas frame so it reads correctly on
                                     # the canvas after the face-down press.
                                     # "below" = stacked key on the paper below the design
                                     # (normal-reading, never lands on the canvas).
KEY_LETTERS = _T.get("key_letters", True)   # under each tape box, a "P" (pearl) or "F" (floss) when
                                     # that box's color IS one of her threads (exact rgb in
                                     # MEDIA/threads/thread_colors_photo.json, i.e. after a color
                                     # swap). No match = no letter. (the maker, 2026-10-10)
SWATCH_SIDE = _T.get("swatch_side", "auto")  # tape band to use: "auto" (roomiest) or
                                     # "top"/"bottom"/"left"/"right"
REG_STYLE = _T.get("reg_style", "target")  # "target" = ring + crosshair (+ red rings); "prick" = just a small
                                          # black dot on each pin-prick (rings go in the stitch guide instead)
KEY_ORDER = _T.get("key_order", "most_used")  # "most_used" or "reading": first appearance, top row left to right, then the next row
BACKGROUND = normalize_spec(_D.get("background")) or None
                                     # design.json "background". None = no background. Else
                                     # {"shape": "circle"|"square"|"rect",
                                     #  "size_in": 3.6  (circle/square) or (w, h) (rect),
                                     #  "color": (196, 164, 128)}   # light brown/tan
                                     # fills every unpainted cell inside the shape,
                                     # centered on the design; the color joins the key.
                                     # Stitch-guide patterns ("stitch", "diagonal_mosaic") print as
                                     # STITCH LINES (one line per stitch over its intersections); box
                                     # units also get a FENCE between boxes ("outline", the maker's pick
                                     # 2026-10-17). "print": "squares" = old full squares.
OUT = str(paths.qa_dir(SLUG))        # QA images (_qa_dots_zoom.png etc.)
if DIRECT:
    OUT = str(paths.qa_dir(SLUG) / "direct")   # direct-print QA never overwrites the transfer's QA
OUT_T = str(paths.transfer_dir(SLUG))   # the transfer itself (+ the face-up layer)
os.makedirs(OUT, exist_ok=True)
os.makedirs(OUT_T, exist_ok=True)

# MANUAL DOT OVERRIDES — per-corner {"TL"/"TR"/"BL"/"BR": (x, y)} in SCAN pixel coords, or
# none (default) to trust find_dot(). Lives in design.json scan_config[<scan>].dot_override because it is
# scan-specific, not a pipeline setting. Needed on Hunt Club (2026-09-14): the BR corner is
# inked with a solid marker blob dark enough in grayscale (~80) to merge with the true
# pinhole under find_dot's `< 150` labeling; the general detector landed anywhere from
# ~0.7 to ~5 holes off the real hole depending on how the ink was masked, verified against
# a directly eyeballed, tightly-cropped true pinhole center. TL/TR/BL matched their
# pinholes correctly (confirmed in _qa_dots_zoom.png) and did not need an override.
DOT_OVERRIDE = {_k: tuple(_v) for _k, _v in (_SC.get("dot_override") or {}).items()}
# PRICK MODE (the maker, 2026-11-28): a numbered blank canvas (`np canvas <design> --blank N`) carries EVERY pin-prick she
# made, wherever it is on the tape (mid-edges too), each with the number of RED rings she drew round it (0 = plain
# highlight, 1 = circled, 2 = double-circled). Three pricks are enough to register, and pricks close to the design let
# the printed transfer stop short of the far corners, so more transfers fit on a sheet. The build picks the 3 (always
# at least one red, so the sheet shows which way it goes) that keep the ink smallest, and the printed rings copy her
# marks: a red prick gets the same number of pink-red rings. scan_config.<scan>.use_pricks = [names] forces the 3.
PRICKS = _SC.get("pricks") or None
USE_PRICKS = _SC.get("use_pricks") or None
if PRICKS is not None and DIRECT:
    raise SystemExit("ABORT: a direct print registers by the carrier sheet, not pin-pricks; this scan has blank-canvas pricks.")
DOT_MAX_CORE = 100                   # a real dot's darkest pixel is below this (0-255)
DOT_SKEW_MAX_IN = 0.10
# Pricks she placed off-rectangle (ticket 2026-11-25: TL 0.38in left of BL) fail the gate even when real.
# Only when ALL 4 corners are hand-verified in dot_override may scan_config.<scan>.skew_max_in raise it.
if set(DOT_OVERRIDE) == {"TL", "TR", "BL", "BR"} and _SC.get("skew_max_in"):
    DOT_SKEW_MAX_IN = float(_SC["skew_max_in"])
COVERED_HOLE_MIN = 110               # a crossing whose diagonal holes are brighter than this
                                     # is under tape (open holes on dark backing read ~20-40)
PEELED = _SC.get("peeled") or []
                                     # [[r0, r1], [c0, c1]] pairs: (rows, cols) under tape she peels before pressing.
                                     # Bonfire v2: the tab at the top middle.

# printed rings. Sizes are INCHES (DPI-scaled; the old fixed px halved them on 600 DPI).
# The orientation corner gets a big, bright outer ring so it's obvious which corner goes
# on the dot she marked differently (the maker, 2026-09-28). The pinhole target itself stays black.
RING_R_IN = 0.055                    # pinhole target ring radius
ORIENT_RING_R_IN = 0.16              # orientation corner's outer ring radius
ORIENT_RING_COLOR = (255, 0, 90)     # bright pink-red
ORIENT_RING_STEP_IN = 0.07           # a double-circled prick (prick mode) gets a second ring this much further out
# per-design overrides (When in Doubt 2026-12-10: "doesn't need to be that obnoxiously large"; she missed the small black targets)
RING_R_IN = float(_T.get("ring_r_in", RING_R_IN))
ORIENT_RING_R_IN = float(_T.get("orient_ring_r_in", ORIENT_RING_R_IN))
ORIENT_RING_STEP_IN = float(_T.get("orient_ring_step_in", ORIENT_RING_STEP_IN))
ORIENT_RING_COLOR = tuple(_T.get("orient_ring_color", ORIENT_RING_COLOR))   # Quidditch 12/11: smaller + plain red
ORIENT_RING_W_IN = _T.get("orient_ring_w_in")        # ring line width in inches (default DPI/40 px)
REG_RING_W_IN = _T.get("reg_ring_w_in")              # black target ring line width in inches (default DPI/150 px)
print(f"design {SLUG}: scan {_scan_path.name}, cells {_npy_path.name}, mesh {MESH}, tag {TAG}"
      + (f", orient {ORIENT}" if ORIENT else ", orient auto")
      + (f", background {BACKGROUND.get('pattern')}" if BACKGROUND else ", no background"))

# ---- load scan; read DPI ------------------------------------------------
im = Image.open(SCAN)
dpi_info = im.info.get("dpi", (300, 300))
DPI = int(round(dpi_info[0])) if dpi_info[0] else 300
scan = im.convert("RGB")
A = np.array(scan)                    # bytes, not float64: a letter-size 600 DPI scan must fit in a browser's memory
H, W = A.shape[:2]
gray = A.mean(2)
smooth = ndimage.gaussian_filter(gray, 0.8 * DPI / 300)
period0 = DPI / MESH
PAGE_W, PAGE_H = round(8.5 * DPI), round(11 * DPI)
print(f"scan {W}x{H} @ {DPI}dpi  (expect {period0:.1f}px/hole for {MESH} mesh)")

# ---- 1. find the canvas (largest bright region on the dark backing) ------
if DIRECT:
    # the "dark backing" is the carrier's printed black box; the white margin and lid are bright too, so only
    # look inside the box, and set "bright" halfway between the box's ink and plain paper (inkjet black on plain
    # paper is not as dark as the felt backing)
    from tools import carrier as _carrier
    CARRIER = _carrier.find_carrier(gray, DPI, qa_path=f"{OUT}/_qa_carrier.png")
    _bright_at = (CARRIER["box_level"] + 230) / 2
    bright = (gray > _bright_at) & CARRIER["window"]
    COVERED_HOLE_MIN = max(COVERED_HOLE_MIN, CARRIER["box_level"] + 50)
    print(f"direct: canvas = bright (> {_bright_at:.0f}) inside the black box; tape test {COVERED_HOLE_MIN:.0f}")
else:
    bright = gray > 90
lbl, n = ndimage.label(bright)
sizes = ndimage.sum(bright, lbl, range(1, n + 1))
canvas = (lbl == (int(np.argmax(sizes)) + 1))
ys, xs = np.where(canvas)
CY0, CY1, CX0, CX1 = ys.min(), ys.max(), xs.min(), xs.max()
print(f"canvas bbox: ({CX0},{CY0}) -> ({CX1},{CY1})")

# ---- 2. detect the 4 dots on the corner tape ----------------------------
bw, bh = CX1 - CX0, CY1 - CY0
mw, mh = int(bw * 0.28), int(bh * 0.28)

# ---- 2a. locate the COLOURED orientation marker (any hue) ---------------
# Do NOT gate on a hardcoded hue. The canvas is cream and the registration dots/pinholes
# are black, so everything on the sheet is near-neutral; the marker is the only strongly
# CHROMATIC thing present. Gating on chroma means any pen works, and it also rejects the
# false positives a fixed hue test picks out of near-neutral scanner noise (a fixed teal
# test fired on 8.6k stray pixels of the 2026-09-09 red-marked scan, which would have
# silently chosen the wrong corner and mirrored the design).
AREA_SCALE = (DPI / 300.0) ** 2      # blob-area thresholds below are quoted at 300 DPI
_HUE_NAMES = {"red": 0, "orange": 30, "yellow": 55, "green": 110, "teal": 175,
              "cyan": 190, "blue": 240, "purple": 275, "magenta": 310}


def _hue_of(rgb):
    mx, mn = float(max(rgb)), float(min(rgb))
    if mx <= mn:
        return 0.0
    r, g, b = [float(v) for v in rgb]
    d = mx - mn
    if mx == r:
        h = ((g - b) / d) % 6
    elif mx == g:
        h = (b - r) / d + 2
    else:
        h = (r - g) / d + 4
    return h * 60.0


def _hue_name(deg):
    return min(_HUE_NAMES.items(),
               key=lambda kv: min(abs(deg - kv[1]), 360 - abs(deg - kv[1])))[0]


def find_orientation_mark():
    """Return (centroid, mask, hue_deg, area) for the coloured marker, or None."""
    chroma = A.max(2) - A.min(2)
    m = (chroma > 60) & (A.max(2) > 90)
    m = ndimage.binary_opening(m, np.ones((5, 5)))
    lm, nm_ = ndimage.label(m)
    if nm_ == 0:
        return None
    sz = ndimage.sum(m, lm, range(1, nm_ + 1))
    ranked = sorted(((sz[i], i + 1) for i in range(nm_)), reverse=True)
    if ranked[0][0] < ORIENT_MIN_AREA * AREA_SCALE:
        return None
    # Other corners may be circled in a DIFFERENT colour (Bonfire v2, 2026-09-29: red on
    # the orientation corner, yellow on the other three). Among the marker-sized blobs,
    # keep the ORIENT_COLOR hue if one is named, else the single odd-colour-out.
    # (only blobs comparable in size to the biggest, i.e. the ones that make it ambiguous)
    big = [(a, i) for a, i in ranked
           if a >= max(ORIENT_MIN_AREA * AREA_SCALE, ranked[0][0] * 0.34)]
    if len(big) > 1:
        hue = {i: _hue_name(_hue_of(A[lm == i].mean(0))) for _, i in big}
        if ORIENT_COLOR not in (None, "auto"):
            pick = [(a, i) for a, i in big if hue[i] == ORIENT_COLOR]
        else:
            names = Counter(hue.values())
            pick = [(a, i) for a, i in big if names[hue[i]] == 1]
        print("coloured marks: " + ", ".join(f"{hue[i]} {int(a)}px" for a, i in big))
        if len(pick) == 1:
            ranked = pick
    # the marker must DOMINATE: a close runner-up means two coloured things on the sheet
    # (a stray pen line, a coloured fibre) and the corner would be a coin flip.
    if len(ranked) > 1 and ranked[1][0] > ranked[0][0] * 0.34:
        raise SystemExit(
            f"ABORT: two comparable coloured blobs ({int(ranked[0][0])} and "
            f"{int(ranked[1][0])} px) — orientation is ambiguous. Remove the stray mark, "
            "or set ORIENT explicitly.")
    mask = (lm == ranked[0][1])
    yy, xx = np.nonzero(mask)
    rgb = A[yy, xx].mean(0)
    return (np.array([xx.mean(), yy.mean()]), mask, _hue_of(rgb), int(ranked[0][0]))


if PRICKS is None:                   # the classic 4 corner pin-pricks (prick mode = numbered blank canvas, below)
    if DIRECT:
        ORIENT = "TL"                    # the carrier's own orientation dot already fixed which way is up
    _mark = None if ORIENT is not None else find_orientation_mark()

    # Blank the marker out of the gray image used for dot detection: the marker itself scans
    # as a big dark-ish blob and would out-compete the real target. Blank ONLY its own pixels
    # — never a dilated version — because the PINHOLE sits inside the marker, and dilating
    # the blank erases the very thing we are hunting (verified: dilated -> 3 of 4 pinholes).
    gray_nt = gray.copy()
    if _mark is not None:
        gray_nt[_mark[1]] = 255
        print(f"orientation marker: {_mark[3]} px at ({_mark[0][0]:.0f},{_mark[0][1]:.0f}), "
              f"hue {_mark[2]:.0f}deg -> {_hue_name(_mark[2])}")
        if ORIENT_COLOR not in (None, "auto"):
            if ORIENT_COLOR not in _HUE_NAMES:
                raise SystemExit(f"ABORT: ORIENT_COLOR={ORIENT_COLOR!r} unknown; use one of "
                                 f"{sorted(_HUE_NAMES)} or 'auto'")
            want = _HUE_NAMES[ORIENT_COLOR]
            off = min(abs(_mark[2] - want), 360 - abs(_mark[2] - want))
            if off > 30:
                raise SystemExit(f"ABORT: marker reads {_hue_name(_mark[2])} "
                                 f"({_mark[2]:.0f}deg) but ORIENT_COLOR={ORIENT_COLOR!r}. "
                                 "Set ORIENT_COLOR='auto' if you changed pens.")


    def find_dot(y0, y1, x0, x1, corner):
        """The dot is a dark blob that is ISOLATED on bright cream tape (its surround is all
        cream), unlike a mesh hole (surrounded by other dark holes). Among such blobs, take
        the one nearest the canvas corner."""
        sub = gray_nt[y0:y1, x0:x1]
        ll, nn = ndimage.label(sub < 150)
        rr = int(period0 * 1.2)
        best, bestd = None, 1e18
        for i in range(1, nn + 1):
            yy, xx = np.where(ll == i)
            area = len(yy)
            # quoted at 300 DPI and scaled: a 600 DPI scan makes every blob 4x the area, so
            # fixed limits would reject real targets (and, once widened, would let the
            # marker blob itself win over the pinhole at its centre).
            if area < TARGET_MIN_AREA * AREA_SCALE or area > TARGET_MAX_AREA * AREA_SCALE:
                continue
            # a pen dot has a truly dark core; a gray scrap of torn tape over the black backing
            # does not (campfire 2026-09-28: BR locked onto a tape scrap, min 114 vs real dots
            # 3-85, and the printed ring landed ~0.4in off the dot)
            if sub[yy, xx].min() > DOT_MAX_CORE:
                continue
            gx, gy = xx.mean() + x0, yy.mean() + y0
            hh = np.ptp(yy) + 1; ww = np.ptp(xx) + 1
            if max(hh, ww) / max(min(hh, ww), 1) > 2.5:
                continue
            y0a, x0a = max(int(gy) - rr, 0), max(int(gx) - rr, 0)
            ann = gray_nt[y0a:int(gy) + rr, x0a:int(gx) + rr].copy()
            # blank the dot's own pixels out of its isolation test — the test is about the
            # SURROUND, and a fat dot on fine mesh must not reject itself
            core = int(max(hh, ww) * 0.7) + 2
            acy, acx = int(gy) - y0a, int(gx) - x0a
            ann[max(acy - core, 0):acy + core, max(acx - core, 0):acx + core] = 255
            # a dot on cream tape: surround almost no dark, very bright; mesh holes fail this
            if ann.size == 0 or (ann < 120).mean() > 0.12 or ann.mean() < 210:
                continue
            d = (gx - corner[0])**2 + (gy - corner[1])**2
            if d < bestd:
                bestd, best = d, (gx, gy)
        return best


    if DIRECT:
        _in = 0.12 * DPI                 # no pinholes in direct printing: the canvas corners stand in, for the key placement only
        DOT_OVERRIDE = {"TL": (CX0 + _in, CY0 + _in), "TR": (CX1 - _in, CY0 + _in),
                        "BL": (CX0 + _in, CY1 - _in), "BR": (CX1 - _in, CY1 - _in)}
    tl = find_dot(CY0, CY0 + mh, CX0, CX0 + mw, (CX0, CY0))
    tr = find_dot(CY0, CY0 + mh, CX1 - mw, CX1, (CX1, CY0))
    bl = find_dot(CY1 - mh, CY1, CX0, CX0 + mw, (CX0, CY1))
    br = find_dot(CY1 - mh, CY1, CX1 - mw, CX1, (CX1, CY1))
    detected = {"TL": tl, "TR": tr, "BL": bl, "BR": br}
    dots = {}
    for k, v in detected.items():
        if k in DOT_OVERRIDE:
            ov = DOT_OVERRIDE[k]
            shown = f"({v[0]:.1f},{v[1]:.1f})" if v is not None else "not found"
            print(f"  {k} manual override: detector said {shown} -> using verified "
                  f"({ov[0]:.1f},{ov[1]:.1f})")
            dots[k] = ov
        else:
            dots[k] = v
    tl, tr, bl, br = dots["TL"], dots["TR"], dots["BL"], dots["BR"]
    for k, v in dots.items():
        if v is None:
            raise SystemExit(f"FAILED to detect dot {k}")
        print(f"dot {k}: ({v[0]:.1f}, {v[1]:.1f})")
    TL, TR = np.array(tl), np.array(tr)
    BL, BR = np.array(bl), np.array(br)
    # HARD GATE: the 4 dots sit near the corners of a rectangle, so the two diagonals must
    # share a midpoint. One wrong target (tape scrap, stray mark) breaks that by far more than
    # hand-placement slop (campfire real dots: 0.04in; with the scrap: 0.19in).
    _skew = float(np.hypot(*((TL + BR) - (TR + BL)) / 2)) / DPI
    print(f"dot geometry: diagonal-midpoint mismatch {_skew:.3f}in (limit {DOT_SKEW_MAX_IN}in)")
    if _skew > DOT_SKEW_MAX_IN:
        raise SystemExit(f"ABORT: the 4 dots don't form a rectangle ({_skew:.2f}in skew) — one "
                         "target is probably not a real dot. Check _qa_dots_zoom.png and set "
                         "DOT_OVERRIDE for the bad corner.")

    # orientation: which target wears the coloured marker?  Assign to the NEAREST detected
    # target rather than by quadrant — the marker is drawn around its target, so proximity is
    # the ground truth and it cannot straddle a quadrant boundary.
    if ORIENT is not None:
        # legacy scan (no coloured mark): orientation is DECLARED in config, not detected.
        if ORIENT not in dots:
            raise SystemExit(f"ABORT: ORIENT={ORIENT!r} is not one of TL/TR/BL/BR")
        orient = ORIENT
        print(f"ORIENT override -> orientation on {orient} (mark gate skipped — legacy scan)")
    elif _mark is None:
        # HARD GATE: with no verified marker, any guess would put a FALSE orientation mark on
        # the sheet — worse than none. Never print that.
        raise SystemExit("ABORT: no coloured orientation marker found — orientation cannot be "
                         "verified. Re-ink the mark (any colour) and rescan, or set ORIENT in "
                         "config for a legacy scan.")
    else:
        mc = _mark[0]
        dist = {k: float(np.hypot(v[0] - mc[0], v[1] - mc[1])) for k, v in dots.items()}
        orient = min(dist, key=dist.get)
        print("marker->target distance: "
              + ", ".join(f"{k} {dist[k]/period0:.1f}h" for k in ("TL", "TR", "BL", "BR"))
              + f" -> orientation on {orient}")
        # the marker is drawn AROUND its own target; if the nearest one is holes away, the
        # marker belongs to nothing we found and the corner is a guess.
        if dist[orient] > 3.0 * period0:
            raise SystemExit(f"ABORT: marker is {dist[orient]/period0:.1f} holes from the "
                             f"nearest target ({orient}) — it does not mark any detected "
                             "registration point. Check the scan.")
        runner = sorted(dist.values())[1]
        if runner < dist[orient] * 3:
            raise SystemExit(f"ABORT: marker is nearly equidistant from two targets "
                             f"({dist[orient]:.0f} vs {runner:.0f} px) — orientation ambiguous.")
    print(f"  orientation CONFIRMED on {orient}"
          + ("" if orient == "TL" else "  (house convention is TL — fine, just be consistent"
                                        " between scan and press)"))
    # The marker identifies the orientation corner ONLY. The printed registration target
    # stays on the target's own dark-blob centroid: at press time the pinhole is dropped onto
    # the PINHOLE/dot, and a hand-drawn marker is not reliably concentric with it (1mm
    # off-center would be ~0.7 hole at 18 mesh at that corner).

# ---- 3-5. BOX IDENTIFICATION -> local-graph crossing lattice ------------
# The reliable feature on a dark-backing scan is the NEGATIVE SPACE: each mesh hole is a
# crisp dark box. We detect every box, then build the crossing lattice from each box's
# LOCALLY-found neighbors (nearest box to the right / below, by geometry) -- NOT a global
# grid. A thread crossing is the center of each 2x2 of neighboring boxes. Because every
# crossing is computed from its own four boxes, the weave can drift/warp freely without
# ever producing the doubled marks or gaps a global constant-period index caused. This is
# the maker's negative-space idea; the local neighbor graph is what makes it drift-proof.
from scipy.spatial import cKDTree

inbox = np.zeros((H, W), bool)
inbox[CY0:CY1, CX0:CX1] = True

# a box is darker than its LOCAL surround (adaptive -> catches boxes in dimmer regions
# where a single global threshold would miss them).
localbg = ndimage.uniform_filter(gray, size=int(period0 * 1.7))
boxmask = (gray < (localbg - 30)) & inbox
boxmask = ndimage.binary_opening(boxmask, structure=np.ones((2, 2)))
blbl, bn = ndimage.label(boxmask)
bsz = ndimage.sum(np.ones_like(blbl), blbl, range(1, bn + 1))
lo, hi = 0.10 * period0**2, 1.1 * period0**2      # hole area ~ (0.5*period)^2, generous
keep = [i + 1 for i, s in enumerate(bsz) if lo < s < hi]
cent = np.array([(x, y) for (y, x) in ndimage.center_of_mass(boxmask, blbl, keep)])
if len(cent) < 50:
    raise SystemExit(f"ABORT: only {len(cent)} boxes detected — check scan/threshold")
tree = cKDTree(cent)
dd, _ = tree.query(cent, k=2)
period = float(np.median(dd[:, 1]))
print(f"boxes detected: {len(cent)}; box spacing {period:.2f}px ({DPI/period:.1f} holes/in)")


def _neighbor(i, ang):
    """Nearest box from box i in direction `ang` (0=right, 90=down), within 0.6-1.5 hole
    and +/-22deg of the target bearing. Purely local: no origin, no assumed spacing."""
    p = cent[i]; best, bd = -1, 1e18
    for j in tree.query_ball_point(p, period * 1.5):
        if j == i:
            continue
        v = cent[j] - p; dist = float(np.hypot(*v))
        if dist < period * 0.6:
            continue
        da = abs((np.degrees(np.arctan2(v[1], v[0])) - ang + 180) % 360 - 180)
        if da < 22 and dist < bd:
            bd, best = dist, j
    return best


RGHT = [_neighbor(i, 0) for i in range(len(cent))]
DOWN = [_neighbor(i, 90) for i in range(len(cent))]
LEFT = [-1] * len(cent); UP = [-1] * len(cent)
for i in range(len(cent)):
    if RGHT[i] != -1:
        LEFT[RGHT[i]] = i
    if DOWN[i] != -1:
        UP[DOWN[i]] = i

# topological grid indices: BFS in all four directions from a well-connected box (ride the
# real local links, so drift never mis-indexes a box). Seed from the most-connected box
# nearest the mesh center, not a corner (a stray corner box may have no neighbors).
deg = [sum(l[i] != -1 for l in (RGHT, DOWN, LEFT, UP)) for i in range(len(cent))]
ctr = cent.mean(0)
cand_start = [i for i in range(len(cent)) if deg[i] == 4] or \
             [i for i in range(len(cent)) if deg[i] >= 2] or list(range(len(cent)))
start = min(cand_start, key=lambda i: np.hypot(*(cent[i] - ctr)))
idx = {start: (0, 0)}; stack = [start]
while stack:
    i = stack.pop(); r, c = idx[i]
    for nb, rc in ((RGHT[i], (r, c + 1)), (DOWN[i], (r + 1, c)),
                   (LEFT[i], (r, c - 1)), (UP[i], (r - 1, c))):
        if nb != -1 and nb not in idx:
            idx[nb] = rc; stack.append(nb)
rs = [v[0] for v in idx.values()]; cs = [v[1] for v in idx.values()]
R0, C0 = min(rs), min(cs)
Rn, Cn = max(rs) - R0 + 1, max(cs) - C0 + 1
node = np.full((Rn, Cn, 2), np.nan); realn = np.zeros((Rn, Cn), bool)
for i, (r, c) in idx.items():
    node[r - R0, c - C0] = cent[i]; realn[r - R0, c - C0] = True
print(f"box lattice {Rn}x{Cn}={Rn*Cn}; indexed {realn.sum()} "
      f"({100*realn.sum()/(Rn*Cn):.0f}% of lattice)")


def _fill(node):
    """Fill un-indexed lattice nodes by linear interpolation along rows, then columns, so
    a missed box never drops the crossings around it (it becomes an interpolated position,
    which the QA flags as lower-confidence)."""
    node = node.copy()
    for r in range(node.shape[0]):
        xs = np.where(~np.isnan(node[r, :, 0]))[0]
        if len(xs) >= 2:
            for c in range(xs.min(), xs.max() + 1):
                if np.isnan(node[r, c, 0]):
                    node[r, c, 0] = np.interp(c, xs, node[r, xs, 0])
                    node[r, c, 1] = np.interp(c, xs, node[r, xs, 1])
    for c in range(node.shape[1]):
        ys = np.where(~np.isnan(node[:, c, 0]))[0]
        if len(ys) >= 2:
            for r in range(ys.min(), ys.max() + 1):
                if np.isnan(node[r, c, 0]):
                    node[r, c, 0] = np.interp(r, ys, node[ys, c, 0])
                    node[r, c, 1] = np.interp(r, ys, node[ys, c, 1])
    return node


node = _fill(node)

# crossing lattice: crossing[r,c] = center of the 2x2 of boxes (r,c),(r,c+1),(r+1,c),(r+1,c+1)
CRn, CCn = Rn - 1, Cn - 1
lat = np.full((CRn, CCn, 2), np.nan)
conf = np.zeros((CRn, CCn), bool)            # True = all 4 boxes were really detected
for r in range(CRn):
    for c in range(CCn):
        q = [(r, c), (r, c + 1), (r + 1, c), (r + 1, c + 1)]
        pts = [node[a, b] for a, b in q]
        if all(not np.isnan(p[0]) for p in pts):
            lat[r, c] = np.mean(pts, 0)
            conf[r, c] = all(realn[a, b] for a, b in q)
lat = _fill(lat)
print(f"crossing lattice {CRn}x{CCn}; high-confidence {conf.sum()}/{CRn*CCn}")

# deterministic centering auto-correction: measure the mean offset from each mark to the
# bright knuckle center (brightness-weighted centroid in a <0.5-hole window) and apply it.
# This is the reliable centering gate -- 1px is below what a vision model can resolve.
rr = int(period * 0.30); offs = []
for (x, y) in lat.reshape(-1, 2):
    if np.isnan(x):
        continue
    xi, yi = int(round(x)), int(round(y))
    if xi - rr < 0 or yi - rr < 0 or xi + rr >= W or yi + rr >= H:
        continue
    patch = smooth[yi - rr:yi + rr + 1, xi - rr:xi + rr + 1]
    w = np.clip(patch - patch.min(), 0, None) ** 2
    if w.sum() == 0:
        continue
    gyv, gxv = np.mgrid[-rr:rr + 1, -rr:rr + 1]
    offs.append(((gxv * w).sum() / w.sum(), (gyv * w).sum() / w.sum()))
offs = np.array(offs)
if len(offs) == 0:
    raise SystemExit("ABORT: no valid windows for centering auto-correct — check lattice")
odx, ody = float(offs[:, 0].mean()), float(offs[:, 1].mean())
lat[..., 0] += odx; lat[..., 1] += ody
print(f"centering auto-correct: +{odx:.2f},{ody:.2f}px "
      f"({np.hypot(odx, ody)/period:.3f} hole) applied to bright-knuckle center")

# crosshatch QA: EVERY detected crossing as a +, colored by confidence (green = all 4
# boxes real, orange = interpolated). Saved BEFORE the structural gate so a failed run
# still leaves the overlay on disk to inspect. This is the visual gate for the vision
# subagent (structure only; feed it the ZOOM at >=18 mesh — the full sheet is too dense).
cross_qa = scan.copy(); dc_ = ImageDraw.Draw(cross_qa); s = 5
for r in range(CRn):
    for c in range(CCn):
        if np.isnan(lat[r, c, 0]):
            continue
        x, y = lat[r, c]
        col = (30, 200, 30) if conf[r, c] else (255, 150, 0)
        dc_.line([x - s, y, x + s, y], fill=col, width=2)
        dc_.line([x, y - s, x, y + s], fill=col, width=2)
cross_qa.save(f"{OUT}/_qa_crosshatch.png")
cx_, cy_ = int(np.nanmean(lat[..., 0])), int(np.nanmean(lat[..., 1]))
cross_qa.crop((cx_ - 260, cy_ - 320, cx_ + 260, cy_ + 320)).resize(
    (780, 960), Image.NEAREST).save(f"{OUT}/_qa_crosshatch_zoom.png")

# deterministic STRUCTURAL gate — the primary doubles/gaps check (at >=18 mesh the
# vision gate false-fails on a full-canvas crosshatch; the math is authoritative here):
#   doubles = two marks within 0.5 hole; skips = neighbor spacing > 1.5 hole.
pts_ = lat.reshape(-1, 2); pts_ = pts_[~np.isnan(pts_[:, 0])]
dmin = cKDTree(pts_).query(pts_, k=2)[0][:, 1]
doubles = int((dmin < 0.5 * period).sum())
row_sp = np.hypot(np.diff(lat[..., 0], axis=1), np.diff(lat[..., 1], axis=1)).ravel()
col_sp = np.hypot(np.diff(lat[..., 0], axis=0), np.diff(lat[..., 1], axis=0)).ravel()
sp = np.concatenate([row_sp[~np.isnan(row_sp)], col_sp[~np.isnan(col_sp)]])
skips = int((sp > 1.5 * period).sum())
unresolved = int(np.isnan(lat[..., 0]).sum())
print(f"STRUCTURAL GATE: doubles={doubles}, spacing skips={skips}, "
      f"unresolved={unresolved}/{CRn*CCn} "
      f"({100*unresolved/(CRn*CCn):.1f}%), spacing {sp.min():.1f}-{sp.max():.1f}px "
      f"(median {np.median(sp):.1f})")
if doubles or skips:
    raise SystemExit("ABORT: structural gate FAILED (doubled or skipped crossings) — "
                     "inspect qa/_qa_crosshatch.png, fix scan/thresholds, rerun")
print("  structural gate PASS (0 doubles, 0 skips)")

# ---- place the design in the crossing lattice ---------------------------
# Only PAINTED cells need a resolved crossing — an unpainted cell prints nothing, so it
# may sit on an unresolvable edge crossing (a round design's blank corners, a blank
# bottom row). Take the placement nearest center where every painted cell lands on a
# resolved crossing. (Bonfire, 2026-09-28: the lattice's top and bottom crossing rows
# were unresolvable edge rows; the 45x44 campfire only fits because its blank corners
# and blank bottom row may overhang them.)
design = np.load(DESIGN_NPY)


def add_background(des):
    """Pad the design to the BACKGROUND shape (in stitches at the MEASURED mesh, so the
    inches are true on this canvas) and fill its unpainted
    cells with the background color. Done before placement, so every gate below (fit,
    resolved crossings, key, overlays) sees the background as ordinary painted cells."""
    shape = BACKGROUND["shape"]
    size = BACKGROUND["size_in"]
    bw_in, bh_in = (size, size) if shape in ("circle", "square") else size
    hpi = DPI / period                       # measured holes/in (Leaf: 13.6, not 13)
    bw, bh = round(bw_in * hpi), round(bh_in * hpi)
    if BACKGROUND.get("edge_st"):            # tight ring from fit_edge: sized in STITCHES, never rescaled
        bw, bh = (int(v) for v in BACKGROUND["edge_st"])   # by the scan's measured holes/in (Railway 12/10: 55 vs 52)
    dr, dc = des.shape[:2]
    if dc > bw or dr > bh:
        print(f"  WARNING: design {dc}x{dr} is bigger than the {bw}x{bh}-stitch background "
              "— the design sticks out past it")
    out, rep = compose_background(des, BACKGROUND, bw, bh, BG)
    global BG_SEGS, BG_LINE_MASK, BG_WASH_MASK, BG_PARITY
    lm = line_cells(BACKGROUND, rep["pattern_mask"])     # decorative-stitch backgrounds print as stitch lines
    if lm.any():
        BG_SEGS = stitch_segments(BACKGROUND, lm)
        if BG_SEGS:
            BG_LINE_MASK = lm
            BG_WASH_MASK = wash_cells(BACKGROUND, rep["pattern_mask"])
            BG_PARITY = unit_parity(BACKGROUND, rep["pattern_mask"].shape) if block_tint(BACKGROUND) > 0 else None
            lens = Counter(len(sg["cells"]) for sg in BG_SEGS if sg["kind"] == "line")
            print(f"stitch lines: {len(BG_SEGS)} stitches ({', '.join(f'{k} over {n}' for n, k in sorted(lens.items()))}"
                  f"{', ' + str(sum(sg['kind'] == 'cross' for sg in BG_SEGS)) + ' crosses' if any(sg['kind'] == 'cross' for sg in BG_SEGS) else ''})")
    if rep["outside"]:
        print(f"  NOTE: {rep['outside']} design stitches sit outside the {shape} edge")
    design_cols = {tuple(int(v) for v in c) for c in des.reshape(-1, 3)}
    used = Counter(t for c in out.reshape(-1, 3)
                   if (t := tuple(int(v) for v in c)) not in design_cols and t != BG)
    print(f"background: {BACKGROUND.get('pattern', 'solid')} {shape} {bw_in}x{bh_in}in = "
          f"{bw}x{bh} stitches at {hpi:.1f} holes/in, {rep['filled']} cells filled"
          f"{', border ' + str(rep['border']) if rep['border'] else ''}")
    for c, k in used.most_common():
        de, num, name, _ = nearest_dmc(c, 1)[0]
        print(f"    {c} x{k} ~ DMC {num} {name} (dE {de:.1f})")
    return out


BG_SEGS, BG_LINE_MASK, BG_WASH_MASK, BG_PARITY = [], None, None, None   # stitch-line background (set by add_background)
_PRIMARY_SHAPE = design.shape[:2]
if BACKGROUND:
    design = add_background(design)
DR, DC = design.shape[:2]
# decorative stitches INSIDE the design (design.json transfer.field_stitches): their cells print as stitch lines, not squares
try:
    FIELDS = load_fields(_T.get("field_stitches"), paths.design_dir(SLUG), ~np.all(design == np.array(BG), axis=2),
                         (DR, DC), offset=((DR - _PRIMARY_SHAPE[0]) // 2 + int(((BACKGROUND or {}).get("offset") or (0, 0))[0]),
                                           (DC - _PRIMARY_SHAPE[1]) // 2 + int(((BACKGROUND or {}).get("offset") or (0, 0))[1])),
                         primary_shape=_PRIMARY_SHAPE)
except (ValueError, KeyError, OSError) as _e:
    raise SystemExit(f"ABORT: transfer.field_stitches: {_e}")
FIELD_SKIP = skip_mask(FIELDS, (DR, DC))
# PRINT-ONLY CONTRAST BOOST (the maker, 2026-12-12: painted canvases exaggerate neighbors so each area reads). Off by default.
# Remaps the colors PRINTED (design array below), never the cells or threads; PRINT_ORIG maps a printed color back to its
# thread color so the key's P/F letters and the DMC strip still name the real thread.
CONTRAST = _ARGS.contrast or _T.get("contrast")
PRINT_ORIG = {}
if CONTRAST:
    from tools import print_contrast as _pc
    _cmap, _crep = _pc.boost(design, cfg=CONTRAST)
    for _ln in _pc.report_lines(_crep):
        print(_ln)
    if _cmap:
        design = _pc.apply(design, _cmap)
        PRINT_ORIG = {tuple(v): tuple(k) for k, v in _cmap.items()}
try:
    GUIDES = load_guide_lines(_T.get("guide_lines"), _PRIMARY_SHAPE,
                              offset=((DR - _PRIMARY_SHAPE[0]) // 2 + int(((BACKGROUND or {}).get("offset") or (0, 0))[0]),
                                      (DC - _PRIMARY_SHAPE[1]) // 2 + int(((BACKGROUND or {}).get("offset") or (0, 0))[1])))
except (ValueError, TypeError) as _e:
    raise SystemExit(f"ABORT: transfer.guide_lines: {_e}")
for _g in GUIDES:
    print(f"guide line: {_g['name']} ({len(_g['cells'])} points)")
for _f in FIELDS:
    print(f"field stitch lines: {len(_f['segs'])} {_f['spec'].get('stitch')} stitches over {int(_f['mask'].sum())} cells")
if DC > CCn or DR > CRn:
    raise SystemExit(f"ABORT: design {DC}x{DR} larger than crossing lattice "
                     f"{CCn}x{CRn} — shrink the design or rescan a bigger mesh")
painted_mask = ~np.all(design == np.array(BG), axis=2)
resolved = ~np.isnan(lat[..., 0])
# TAPE over the open mesh (Bonfire v2, 2026-09-29: a tab at the top middle): the lattice
# interpolates crossings under it, but ink pressed there lands on the tape. A crossing
# whose 4 diagonal holes read BRIGHT (no dark hole showing) is covered, so paint none there.
_hd = period / 2.0
_diag = np.stack([lat + [_hd, _hd], lat + [_hd, -_hd], lat + [-_hd, _hd], lat + [-_hd, -_hd]])
_dx = np.clip(np.nan_to_num(_diag[..., 0]).astype(int), 0, W - 1)
_dy = np.clip(np.nan_to_num(_diag[..., 1]).astype(int), 0, H - 1)
covered = resolved & (smooth[_dy, _dx].mean(0) > COVERED_HOLE_MIN)
for (_r0, _r1), (_c0, _c1) in PEELED:      # tape the maker peels before pressing
    covered[_r0:_r1, _c0:_c1] = False
# A marked registration hole (pink dot, its pink/green ring) scans bright and used to read as TAPE, so the
# design was steered away from its own dot (Arthur, 2026-12-02: 6 rows off center). Crossings beside a prick are mesh.
for _p in (PRICKS or []):
    _d = np.hypot(np.nan_to_num(lat[..., 0], nan=-1e9) - _p["x"], np.nan_to_num(lat[..., 1], nan=-1e9) - _p["y"])
    covered[_d < 1.6 * period] = False
if covered.any():
    print(f"tape over the mesh: {int(covered.sum())} crossings covered (holes brighter "
          f"than {COVERED_HOLE_MIN}); no painted stitch may land on them")
resolved &= ~covered
cc0, cr0 = (CCn - DC) / 2, (CRn - DR) / 2
fits = [(i, j) for i in range(CRn - DR + 1) for j in range(CCn - DC + 1)
        if resolved[i:i + DR, j:j + DC][painted_mask].all()]
if not fits:
    raise SystemExit(f"ABORT: no placement puts every painted cell of the {DC}x{DR} design "
                     f"on a resolved crossing of the {CCn}x{CRn} lattice — shrink the design "
                     "or free more mesh (move the tape) and rescan")
pr, pc = np.where(painted_mask)
res_r, res_c = np.where(resolved.any(axis=1))[0], np.where(resolved.any(axis=0))[0]


def _margins(i, j):
    """holes of open mesh from the outermost painted stitch to the last resolved crossing: top, bottom, left, right"""
    return (int(i + pr.min() - res_r.min()), int(res_r.max() - (i + pr.max())),
            int(j + pc.min() - res_c.min()), int(res_c.max() - (j + pc.max())))


# PLACEMENT RULE (the maker, 2026-11-28): at least 1 in of open mesh on every side of the design, and when the canvas
# is bigger than that, push the design into one corner (at exactly the 1 in minimum) so the leftover canvas is one
# big usable piece for a future design instead of a thin ring all the way around. An axis is pushed only when the
# leftover strip would be at least 1 in itself; otherwise that axis stays centered.
MIN_MARGIN_IN = 1.0
HPI = DPI / period                                  # measured holes/in on THIS canvas
NEED = int(np.ceil(MIN_MARGIN_IN * HPI - 1e-6))     # holes = 1 in
PLACE = _ARGS.place or _T.get("place", "tl")
if PLACE not in ("tl", "tr", "bl", "br", "center"):
    raise SystemExit(f"ABORT: design.json transfer.place={PLACE!r}; use tl, tr, bl, br or center")
roomy = [ij for ij in fits if min(_margins(*ij)) >= NEED]
if not roomy:
    _ph, _pw = int(pr.max() - pr.min() + 1), int(pc.max() - pc.min() + 1)
    _oh, _ow = int(res_r.max() - res_r.min() + 1), int(res_c.max() - res_c.min() + 1)
    _msg = (f"the {_pw}x{_ph}-stitch design needs {_pw + 2 * NEED}x{_ph + 2 * NEED} holes of open mesh for 1 in "
            f"({NEED} holes at {HPI:.1f} holes/in) on every side; this canvas has {_ow}x{_oh}. Largest design with "
            f"1 in all round: {_ow - 2 * NEED}x{_oh - 2 * NEED} stitches "
            f"({(_ow - 2 * NEED) / HPI:.1f} x {(_oh - 2 * NEED) / HPI:.1f} in)")
    if not _ARGS.tight:
        raise SystemExit(f"ABORT: less than 1 in of canvas on a side: {_msg}. Use a bigger canvas, shrink the "
                         "design, or rerun with --tight (np transfer ... --tight) to press it anyway.")
    print(f"  WARNING (--tight): {_msg}. Centering it instead.")
    PLACE = "center"
    pool = fits
else:
    pool = roomy
def _place(PLACE, pool):
    if PLACE == "center":
        ci0, cj0 = min(pool, key=lambda ij: (ij[0] - cr0) ** 2 + (ij[1] - cc0) ** 2)
        return ci0, cj0, ("centered" if (ci0, cj0) == (int(cr0), int(cc0)) else "nearest-center fit")
    _rs, _cs = [i for i, _ in pool], [j for _, j in pool]
    _push_r = (max(_rs) - min(_rs)) >= NEED         # leftover strip top/bottom would be >= 1 in
    _push_c = (max(_cs) - min(_cs)) >= NEED
    _tr = (min(_rs) if PLACE[0] == "t" else max(_rs)) if _push_r else cr0
    _tc = (min(_cs) if PLACE[1] == "l" else max(_cs)) if _push_c else cc0
    ci0, cj0 = min(pool, key=lambda ij: (ij[0] - _tr) ** 2 + (ij[1] - _tc) ** 2)
    _sides = ([{"t": "top", "b": "bottom"}[PLACE[0]]] if _push_r else []) + \
             ([{"l": "left", "r": "right"}[PLACE[1]]] if _push_c else [])
    return ci0, cj0, (f"pushed {'-'.join(_sides)} at the 1 in minimum, leftover canvas kept in one piece" if _sides
                      else "centered: not enough spare canvas for a usable leftover strip")


PRICK_MIN_SIDE_IN = 1.0                             # 3 pricks must span at least an inch each way ...
PRICK_MIN_ANGLE = 20.0                              # ... and not sit nearly in a line


def _ring_reach(p):
    """how far a printed prick target reaches (in px): the crosshair, or the outermost pink-red ring"""
    return max(RING_R_IN * 1.4, ORIENT_RING_R_IN + ORIENT_RING_STEP_IN * (int(p["red_rings"]) - 1)
               if p["red_rings"] else 0) * DPI + 4


def _choose_pricks(ci0, cj0):
    """The 3 pricks (>= 1 red) whose printed targets + the design make the smallest inked box. None if no 3 qualify."""
    from itertools import combinations
    cells = lat[ci0:ci0 + DR, cj0:cj0 + DC][painted_mask]
    dx0, dy0 = np.nanmin(cells[:, 0]) - period, np.nanmin(cells[:, 1]) - period
    dx1, dy1 = np.nanmax(cells[:, 0]) + period, np.nanmax(cells[:, 1]) + period
    pool_ = [p for p in PRICKS if not USE_PRICKS or p["name"] in USE_PRICKS]
    best = None
    for tri in combinations(pool_, 3):
        if not any(p["red_rings"] for p in tri):
            continue
        P = np.array([[p["x"], p["y"]] for p in tri], float)
        sides_ = [np.hypot(*(P[a] - P[b])) for a, b in ((0, 1), (1, 2), (0, 2))]
        if min(sides_) < PRICK_MIN_SIDE_IN * DPI:
            continue
        angs = []
        for k in range(3):
            u, v = P[(k + 1) % 3] - P[k], P[(k + 2) % 3] - P[k]
            angs.append(np.degrees(np.arccos(np.clip(u @ v / (np.hypot(*u) * np.hypot(*v)), -1, 1))))
        if min(angs) < PRICK_MIN_ANGLE:
            continue
        x0 = min(dx0, *(p["x"] - _ring_reach(p) for p in tri)); x1 = max(dx1, *(p["x"] + _ring_reach(p) for p in tri))
        y0 = min(dy0, *(p["y"] - _ring_reach(p) for p in tri)); y1 = max(dy1, *(p["y"] + _ring_reach(p) for p in tri))
        area = (x1 - x0) * (y1 - y0) / DPI ** 2
        key = (round(area, 2), -sum(sides_))          # smallest ink; tie -> the bigger (steadier) triangle
        if best is None or key < best[0]:
            best = (key, list(tri), (x0, y0, x1, y1))
    return best


if PRICKS is None:
    ci0, cj0, _how = _place(PLACE, pool)
else:
    if len(PRICKS) < 3 or not any(p["red_rings"] for p in PRICKS):
        raise SystemExit(f"ABORT: this canvas has {len(PRICKS)} pin-pricks and {sum(1 for p in PRICKS if p['red_rings'])} "
                         "red-circled; a transfer needs 3 with at least one circled in red.")
    if USE_PRICKS and len(USE_PRICKS) != 3:
        raise SystemExit(f"ABORT: scan_config use_pricks needs exactly 3 names (got {USE_PRICKS}).")
    _corners = [PLACE] if (_ARGS.place or _T.get("place") or PLACE == "center") else ["tl", "tr", "bl", "br"]
    _opts = []
    for _c in _corners:
        _i, _j, _h = _place(_c, pool)
        _b = _choose_pricks(_i, _j)
        if _b:
            _opts.append((_b[0], _c, _i, _j, _h, _b))
    if not _opts:
        raise SystemExit("ABORT: no 3 pin-pricks (with a red one) are spread enough to register: they must be "
                         f">= {PRICK_MIN_SIDE_IN} in apart and not in a line. Check qa/_qa_dots_zoom.png / canvas.json.")
    _opts.sort(key=lambda t: t[0])
    _sc, _corner, ci0, cj0, _how, (_, REG_PRICKS, INK_BOX) = _opts[0]
    if len(_corners) > 1:
        _how += f"; corner {_corner} picked for the smallest transfer"
        for _o in _opts:
            print(f"  corner {_o[1]}: pricks {', '.join(p['name'] for p in _o[5][1])} -> inked area {_o[0][0]:.1f} sq in")
    print(f"pin-pricks used (3 of {len(PRICKS)}): "
          + ", ".join(p["name"] + (f" (red x{p['red_rings']})" if p["red_rings"] else "") for p in REG_PRICKS)
          + f"; inked area {(INK_BOX[2] - INK_BOX[0]) / DPI:.2f} x {(INK_BOX[3] - INK_BOX[1]) / DPI:.2f} in")
# OFF-CENTER STOP (the maker, 2026-12-02): Arthur's library card printed ~6 rows high (row 1 of 51) because a few
# unreadable / "taped" crossings blocked the centered spot and "nearest-center fit" quietly moved it. With pink-dot
# registration the dots line up fine and the design is still off center. Never move it silently.
if PLACE == "center":
    _off_r, _off_c = ci0 - cr0, cj0 - cc0
    if abs(_off_r) > 1 or abs(_off_c) > 1:
        _ir, _jc = int(round(cr0)), int(round(cc0))
        _blk = []
        if 0 <= _ir <= CRn - DR and 0 <= _jc <= CCn - DC:
            _win = resolved[_ir:_ir + DR, _jc:_jc + DC]
            _bad = painted_mask & ~_win
            _blk = [(int(r) + _ir, int(c) + _jc, "tape/bright holes" if covered[int(r) + _ir, int(c) + _jc] else "crossing not found in scan")
                    for r, c in zip(*np.where(_bad))]
        _dir = ", ".join(x for x in ((f"{abs(_off_r):.0f} rows {'down' if _off_r > 0 else 'up'}" if abs(_off_r) > 1 else ""),
                                     (f"{abs(_off_c):.0f} cols {'right' if _off_c > 0 else 'left'}" if abs(_off_c) > 1 else "")) if x)
        _msg = (f"OFF CENTER: could not center the design; nearest fit is {_dir} of center "
                f"(~{max(abs(_off_r), abs(_off_c)) / HPI:.2f} in). Blocking crossings at the centered spot: {len(_blk)}"
                + ("".join(f"\n    row {r}, col {c}: {why}" for r, c, why in _blk[:12])) +
                "\n  Usually a blurry streak or glare in the scan, or tape. Rescan flat, peel/move the tape, or mark the spots "
                "as peeled (scan_config peeled), then rebuild. --allow-offcenter presses it where it is.")
        if not _ARGS.allow_offcenter:
            raise SystemExit("ABORT: " + _msg)
        print("  WARNING (--allow-offcenter): " + _msg)
_mt, _mb, _ml, _mr = _margins(ci0, cj0)
margin = min(_mt, _mb, _ml, _mr)
print(f"placing design {DC}x{DR} at row {ci0}, col {cj0} of the {CCn}x{CRn} crossing lattice ({_how})")
print(f"  open mesh around the design: top {_mt} ({_mt / HPI:.1f} in), bottom {_mb} ({_mb / HPI:.1f} in), "
      f"left {_ml} ({_ml / HPI:.1f} in), right {_mr} ({_mr / HPI:.1f} in); 1 in = {NEED} holes")
_left = [f"{n} {v - NEED} x {w} holes ({(v - NEED) / HPI:.1f} x {w / HPI:.1f} in)"
         for n, v, w in (("right strip", _mr, len(res_r)), ("left strip", _ml, len(res_r)),
                         ("bottom strip", _mb, len(res_c)), ("top strip", _mt, len(res_c))) if v - NEED >= NEED]
if _left and PLACE != "center":
    print("  spare canvas past the 1 in margin: " + "; ".join(_left))
if margin < 2:
    print("  WARNING: <2 holes margin — painted stitches reach the edge of the open mesh")
holes = lat[ci0:ci0 + DR, cj0:cj0 + DC].copy()
holes[~painted_mask] = np.nan
# the printed registration targets: (name, (x, y), number of pink-red rings)
if PRICKS is None:
    REG = [(k, v, 1 if k == orient else 0) for k, v in (("TL", TL), ("TR", TR), ("BL", BL), ("BR", BR))]
else:
    # scan_config.print_all_pricks (the maker 2026-12-02, pink dots INSIDE the design): print a ring on EVERY prick, not
    # just the 3 chosen; inside the design they cost no paper, and a 4th ring is a cross-check when lining up.
    _shown = PRICKS if _SC.get("print_all_pricks") else REG_PRICKS
    REG = [(p["name"], np.array([p["x"], p["y"]], float), int(p["red_rings"])) for p in _shown]

# validation: are we on real crossings? (bright thread vs dark diagonal holes)
h = period / 2.0
hp = holes[painted_mask]
diag = np.stack([hp + [h, h], hp + [h, -h], hp + [-h, h], hp + [-h, -h]])


def bright_at(p):
    return smooth[np.clip(p[..., 1].astype(int), 0, H - 1),
                  np.clip(p[..., 0].astype(int), 0, W - 1)]


bc, bh_ = bright_at(hp).mean(), np.mean([bright_at(d) for d in diag])
print(f"VALIDATION: brightness on crossings {bc:.0f} vs diagonal holes {bh_:.0f} "
      f"(gap {bc-bh_:.0f}; big gap = truly on intersections)")

# ---- 6. paint + registration rings --------------------------------------
side = period
half = side / 2.0


def paint(arr):
    img2 = Image.fromarray(arr); d = ImageDraw.Draw(img2); np_ = 0
    for r in range(DR):
        for c in range(DC):
            col = tuple(int(v) for v in design[r, c])
            if col == BG:
                continue
            if FIELD_SKIP is not None and FIELD_SKIP[r, c]:
                np_ += 1
                continue                         # a field stitch: drawn below as stitch lines in this cell's color
            if BG_LINE_MASK is not None and BG_LINE_MASK[r, c]:
                np_ += 1
                if BG_WASH_MASK is not None and BG_WASH_MASK[r, c]:   # pale wash under this unit's lines
                    x, y = holes[r, c]
                    d.rectangle([x - half, y - half, x + half, y + half], fill=wash_color(col, BACKGROUND))
                continue                         # drawn below as part of its stitch line
            x, y = holes[r, c]
            if MARK == "circle":
                d.ellipse([x - half, y - half, x + half, y + half], fill=col)
            elif MARK == "dot":
                rr = half * DOT_FRAC
                d.ellipse([x - rr, y - rr, x + rr, y + rr], fill=col)
            else:
                d.rectangle([x - half, y - half, x + half, y + half], fill=col)
            np_ += 1
    if BG_SEGS and print_mode(BACKGROUND) == "outline":   # fence of ticks between units, under the stitch lines
        draw_unit_edges(d, unit_edges(BACKGROUND, BG_LINE_MASK), lambda r, c: tuple(holes[r, c]),
                        fence_color(design, BACKGROUND, tint=None if BG_PARITY is not None else 0), period)
    if BG_SEGS:
        _bgcol = tone_color(design, BACKGROUND, parity=BG_PARITY, tint=None if BG_PARITY is not None else 0)
        _gap = line_contrast(BACKGROUND)          # lines print >= gap L* darker than bare canvas (the maker 2026-12-14)
        if _gap > 0:
            _bgcol = (lambda r, c, f=_bgcol: contrast_line(f(r, c), (255, 255, 255), _gap))
        draw_stitch_lines(d, BG_SEGS, lambda r, c: tuple(holes[r, c]), _bgcol, period, BACKGROUND.get("line_width"))
    if FIELDS:
        draw_fields(d, FIELDS, design, lambda r, c: tuple(holes[r, c]), period)
    if BG_SEGS or FIELDS:
        # Design squares go back ON TOP: a straight stitch lies between two threads, so next to the design its line sits
        # on the square boundary and half of it covered the design's edge (NDLPT Bargello over the letters, 2026-10-17).
        skip = BG_LINE_MASK if FIELD_SKIP is None else (FIELD_SKIP if BG_LINE_MASK is None else BG_LINE_MASK | FIELD_SKIP)
        paint_squares(d, design, holes, half, MARK, BG, skip, dot_frac=DOT_FRAC)
    if GUIDES:                                   # on top of everything; points may sit on bare canvas, so use the lattice
        try:
            draw_guide_lines(d, GUIDES, lambda r, c: tuple(lat[ci0 + r, cj0 + c]), period)
        except (ValueError, IndexError) as e:
            raise SystemExit(f"ABORT: transfer.guide_lines: {e}")
    return img2, np_


def draw_regs(d):
    r, arm = RING_R_IN * DPI, RING_R_IN * DPI * 1.4
    lw, fine = max(2, round(DPI / 150)), max(1, round(DPI / 300))
    if REG_RING_W_IN:
        lw = max(2, round(float(REG_RING_W_IN) * DPI))
    if REG_STYLE == "prick":
        pr = max(3, round(DPI * 0.022))
        first = tuple(_SC.get("first_dot_color", (0, 0, 0)))   # the dot she marked "line up first" (green box / pink ring)
        for name, (x, y), reds in REG:
            d.ellipse([x - pr, y - pr, x + pr, y + pr], fill=first if reds else (0, 0, 0))
        return
    for name, (x, y), reds in REG:
        for k in range(reds):            # her red marks, copied: one ring for a circled prick, two for double-circled
            ro = (ORIENT_RING_R_IN + ORIENT_RING_STEP_IN * k) * DPI
            d.ellipse([x - ro, y - ro, x + ro, y + ro], outline=ORIENT_RING_COLOR,
                      width=max(2, round(float(ORIENT_RING_W_IN) * DPI)) if ORIENT_RING_W_IN else max(4, round(DPI / 40)))
        d.ellipse([x - r, y - r, x + r, y + r], outline=(0, 0, 0), width=lw)
        d.line([x - arm, y, x + arm, y], fill=(0, 0, 0), width=fine)
        d.line([x, y - arm, x, y + arm], fill=(0, 0, 0), width=fine)
        d.ellipse([x - fine, y - fine, x + fine, y + fine], fill=(0, 0, 0))


base = np.full((H, W, 3), 255, np.uint8)
sheet, painted = paint(base)
sheet.save(f'{OUT_T}/{TAG}_direct_faceup_layer.png' if DIRECT else f'{OUT_T}/{TAG}_faceup_layer.png')   # face-up print layer in SCAN coords: for the pressed-canvas preview (debug/stitch_patterns/simulate_press.py)
if not DIRECT:                       # direct prints register by the carrier, so no pinhole rings
    draw_regs(ImageDraw.Draw(sheet))
print(f"painted {painted} colored stitches on real intersections")


# ---- 6a. DMC key pressed onto the canvas's taped border -----------------
def _key_rows():
    counts = Counter(tuple(int(v) for v in c) for c in design.reshape(-1, design.shape[-1])
                     if tuple(int(v) for v in c) != BG)
    if KEY_ORDER == "reading":
        first = {}
        for idx, c in enumerate(design.reshape(-1, design.shape[-1])):
            t = tuple(int(v) for v in c)
            if t != BG and t not in first:
                first[t] = idx
        return sorted(first, key=first.get)
    return [rgb for rgb, _ in sorted(counts.items(), key=lambda kv: -kv[1])]


def _thread_letters():
    """rgb -> "P"/"F" for every thread she owns (hidden ones skipped). A key box gets a
    letter only when its color is exactly a thread's color, which is what a color swap
    writes, so an unswapped design color never gets a guessed letter."""
    if not KEY_LETTERS:
        return {}
    path = str(paths.threads_json())
    try:
        with open(path) as f:
            threads = json.load(f)
    except (OSError, ValueError):
        return {}
    out = {}
    for t in threads:
        kind = t.get("kind", "")
        letter = "P" if "pearl" in kind else "F" if "floss" in kind else None
        if letter and t.get("rgb") and not t.get("hidden"):
            out.setdefault(tuple(t["rgb"]), letter)
    return out


KEY_LETTER_OF = _thread_letters()


def _tape_row(rows, chip):
    """One horizontal row of solid boxes in the PRINTED design colors, most-used first.
    No numbers, no outline (the maker, 2026-09-28). Since 2026-10-10 a P (pearl) or F
    (floss) sits centered under a box whose color is one of her threads."""
    gap = int(chip * 0.35)
    labels = [KEY_LETTER_OF.get(PRINT_ORIG.get(tuple(rgb), tuple(rgb))) for rgb in rows]
    lh = int(chip * 0.8) if any(labels) else 0
    img = Image.new("RGB", (len(rows) * chip + (len(rows) - 1) * gap, chip + 1 + lh), (255, 255, 255))
    d = ImageDraw.Draw(img)
    font = ImageFont.truetype("/System/Library/Fonts/Avenir Next.ttc", max(8, int(chip * 0.62)),
                              index=2) if lh else None   # Avenir Next Demi Bold
    for i, rgb in enumerate(rows):
        x = i * (chip + gap)
        d.rectangle([x, 0, x + chip, chip], fill=rgb)
        if labels[i]:
            d.text((x + chip / 2, chip + 1 + lh * 0.5), labels[i], fill=(0, 0, 0), font=font, anchor="mm")
    return img


def place_key_on_tape(img):
    """Lay the key along the line joining one side's two registration targets. The
    targets sit on the corner tape, so that line runs down the tape band and follows the
    canvas's real rotation in the scan. Slide it across the band until every key pixel is
    on solid bright tape and clear of the design zone, keeping both rings clear; take the
    side that fits the biggest chips. Aborts rather than overlap anything."""
    rows = _key_rows()
    if not rows:
        return None
    ring_clear = (max(RING_R_IN, ORIENT_RING_R_IN) + 0.05) * DPI
    # keep-out = every painted stitch grown by a hole (the design's corner cells may be
    # blank and have no crossing, so the zone is built from the stitches themselves)
    grow = half + period
    zone_img = Image.new("L", (W, H), 0)
    zd = ImageDraw.Draw(zone_img)
    for x, y in hp:
        zd.rectangle([x - grow, y - grow, x + grow, y + grow], fill=255)
    for _n, (x, y), _reds in REG:            # every printed target and its rings
        rc = ring_clear + ORIENT_RING_STEP_IN * DPI * max(_reds - 1, 0)
        zd.ellipse([x - rc, y - rc, x + rc, y + rc], fill=255)
    zone = np.array(zone_img) > 0
    if PRICKS is None:
        sides = {"bottom": (BL, BR), "top": (TL, TR), "left": (BL, TL), "right": (TR, BR)}
    else:
        # the key runs along the tape between two pricks: the 3 in use first (keeps the ink small), then any pair
        _all = [(p["name"], np.array([p["x"], p["y"]], float)) for p in PRICKS]
        _use = {n for n, _, _ in REG}
        sides = {}
        for _a in range(len(_all)):
            for _b in range(_a + 1, len(_all)):
                (na, pa), (nb, pb) = _all[_a], _all[_b]
                if pa[0] > pb[0] or (pa[0] == pb[0] and pa[1] > pb[1]):
                    (na, pa), (nb, pb) = (nb, pb), (na, pa)   # left to right so the key reads correctly
                sides[f"{na}~{nb}"] = (pa, pb)
        sides = dict(sorted(sides.items(), key=lambda kv: -sum(n in _use for n in kv[0].split("~"))))
    if SWATCH_SIDE != "auto" and SWATCH_SIDE not in sides:
        raise SystemExit(f"ABORT: SWATCH_SIDE={SWATCH_SIDE!r}; use 'auto' or one of {list(sides)}")
    reach, step = 0.35 * DPI, max(1, DPI // 60)
    offsets = sorted(np.arange(-reach, reach + 1, step), key=abs)
    best = None
    for side in (list(sides) if SWATCH_SIDE == "auto" else [SWATCH_SIDE]):
        a, b = sides[side]
        v = b - a
        L = float(np.hypot(*v))
        nrm = np.array([-v[1], v[0]]) / L
        ang = float(np.degrees(np.arctan2(v[1], v[0])))
        for chip in range(int(0.22 * DPI), int(0.07 * DPI) - 1, -max(1, DPI // 100)):
            row = _tape_row(rows, chip)
            if row.width > L - 2 * ring_clear:
                continue
            rot = row.rotate(-ang, expand=True, resample=Image.BICUBIC,
                             fillcolor=(255, 255, 255))
            m = np.array(Image.new("L", row.size, 255).rotate(-ang, expand=True)) > 127
            h, w = m.shape
            spot = None
            for d in offsets:
                c = (a + b) / 2 + nrm * d
                x, y = int(round(c[0] - w / 2)), int(round(c[1] - h / 2))
                if x < 0 or y < 0 or x + w > W or y + h > H:
                    continue
                # solid bright tape only: open mesh (dark holes) or the backing fails this
                if canvas[y:y + h, x:x + w][m].mean() < 0.97 or zone[y:y + h, x:x + w][m].any():
                    continue
                spot = (x, y, d)
                break
            if spot:
                if PRICKS is None:
                    if best is None or chip > best[0]:
                        best = (chip, side, rot, m, spot)
                else:                        # prick mode: the spot that grows the inked area least, then the bigger chips
                    x, y = spot[0], spot[1]
                    bx = (min(INK_BOX[0], x), min(INK_BOX[1], y), max(INK_BOX[2], x + w), max(INK_BOX[3], y + h))
                    grow_ = (bx[2] - bx[0]) * (bx[3] - bx[1])
                    if best is None or (grow_, -chip) < best[5]:
                        best = (chip, side, rot, m, spot, (grow_, -chip))
                break
    if best is None:
        raise SystemExit("ABORT: the DMC key doesn't fit on solid tape on any side without "
                         "touching the design or a registration ring — set "
                         "SWATCH_PLACE='below' (key on the paper) or SWATCHES=False.")
    chip, side, rot, m, (x, y, d) = best[:5]
    img.paste(rot, (x, y), Image.fromarray((m * 255).astype(np.uint8)))
    print(f"DMC key on the {side} tape band at ({x},{y}), {d/DPI:+.2f}in off the ring line: "
          f"{len(rows)} colors, {chip/DPI:.2f}in chips — reads correctly on the canvas")
    return (x, y, x + rot.width, y + rot.height)


if SWATCH_PLACE not in ("tape", "below"):
    raise SystemExit(f"ABORT: SWATCH_PLACE={SWATCH_PLACE!r}; use 'tape' or 'below'")
key_rect = place_key_on_tape(sheet) if SWATCHES and SWATCH_PLACE == "tape" else None

# ---- 6a'. canvas number beside the design (the maker, 2026-12-12: "right outside the circle or whatever the box is should be a
# printed number, it can be small and not stitch matched ... that will say what canvas number"). PRICK MODE only (a numbered
# blank); on by default, design.json transfer.canvas_label: false turns it off. Plain dark gray ~9.5 pt "#N" on BARE open mesh
# just outside the design's outer edge (its background ring/circle is part of the design here), clear of the targets, their
# rings and the key, at the spot that grows the inked area least. Drawn face up on the sheet like everything else, so the
# mirrored print reads the right way round on the pressed canvas. The 4-corner path never gets one.
CANVAS_LABEL = _T.get("canvas_label", True)
CANVAS_LABEL_PT = float(_T.get("canvas_label_pt", 9.5))
CANVAS_LABEL_COLOR = (70, 70, 70)


def place_canvas_label(img, num):
    try:
        font = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", max(8, round(CANVAS_LABEL_PT / 72 * DPI)))
    except OSError:
        font = ImageFont.load_default()
    text = f"#{num}"
    l, t, r, b = ImageDraw.Draw(img).textbbox((0, 0), text, font=font)
    tw, th = r - l, b - t
    pad = max(2, round(0.02 * DPI))                     # bare margin kept round the text itself
    gap = max(round(0.06 * DPI), round(half))           # bare canvas between the design's edge and the label
    dx0, dy0 = np.nanmin(hp[:, 0]) - half, np.nanmin(hp[:, 1]) - half
    dx1, dy1 = np.nanmax(hp[:, 0]) + half, np.nanmax(hp[:, 1]) + half
    # open mesh = squares round every resolved, untaped crossing (tape and the backing are not open mesh)
    om = Image.new("L", (W, H), 0)
    od = ImageDraw.Draw(om)
    for x, y in lat[resolved]:
        od.rectangle([x - period * 0.75, y - period * 0.75, x + period * 0.75, y + period * 0.75], fill=255)
    openm = np.array(om) > 0
    ko = Image.new("L", (W, H), 0)
    kd = ImageDraw.Draw(ko)
    kd.rectangle([dx0 - gap + 1, dy0 - gap + 1, dx1 + gap - 1, dy1 + gap - 1], fill=255)
    for _n, (x, y), _reds in REG:
        rc = (max(RING_R_IN * 1.4, (ORIENT_RING_R_IN + ORIENT_RING_STEP_IN * max(_reds - 1, 0)) if _reds else 0) + 0.06) * DPI
        kd.ellipse([x - rc, y - rc, x + rc, y + rc], fill=255)
    if key_rect is not None:
        g = 0.06 * DPI
        kd.rectangle([key_rect[0] - g, key_rect[1] - g, key_rect[2] + g, key_rect[3] + g], fill=255)
    keep = np.array(ko) > 0
    bw, bh = tw + 2 * pad, th + 2 * pad
    cands = []
    for side in ("bottom", "right", "top", "left"):
        for al in (1.0, 0.5, 0.0):
            if side in ("top", "bottom"):
                x = dx0 + al * (dx1 - dx0 - bw)
                y = dy1 + gap if side == "bottom" else dy0 - gap - bh
            else:
                y = dy0 + al * (dy1 - dy0 - bh)
                x = dx1 + gap if side == "right" else dx0 - gap - bw
            cands.append((side, al, int(round(x)), int(round(y))))
    ib = INK_BOX if key_rect is None else (min(INK_BOX[0], key_rect[0]), min(INK_BOX[1], key_rect[1]),
                                           max(INK_BOX[2], key_rect[2]), max(INK_BOX[3], key_rect[3]))
    best = None
    for side, al, x, y in cands:
        if x < 0 or y < 0 or x + bw > W or y + bh > H:
            continue
        if not openm[y:y + bh, x:x + bw].all() or keep[y:y + bh, x:x + bw].any():
            continue
        bx = (min(ib[0], x), min(ib[1], y), max(ib[2], x + bw), max(ib[3], y + bh))
        score = ((bx[2] - bx[0]) * (bx[3] - bx[1]), al != 1.0)
        if best is None or score < best[0]:
            best = (score, side, al, x, y)
    if best is None:
        print(f"  NOTE: no bare open mesh beside the design for the canvas number {text}; left off (non-blocking)")
        return None
    _, side, al, x, y = best
    ImageDraw.Draw(img).text((x + pad - l, y + pad - t), text, fill=CANVAS_LABEL_COLOR, font=font)
    print(f"canvas number {text} printed {side} of the design ({CANVAS_LABEL_PT:g} pt, dark gray, reads right on the pressed canvas)")
    return (x, y, x + bw, y + bh)


label_rect = None
if PRICKS is not None and not DIRECT and CANVAS_LABEL and _SC.get("blank") is not None:
    label_rect = place_canvas_label(sheet, _SC.get("blank"))


# ---- 6b. stacked DMC swatch key (normal-reading, never mirrored) --------
def build_swatch_strip(max_width):
    """A vertically stacked swatch + DMC-code key for every color actually painted,
    most-used first. Returns None unless SWATCHES is on with SWATCH_PLACE='below'."""
    if not SWATCHES or SWATCH_PLACE != "below":
        return None
    flat = design.reshape(-1, design.shape[-1])
    counts = Counter(tuple(int(v) for v in c) for c in flat if tuple(int(v) for v in c) != BG)
    if not counts:
        return None
    ordered = sorted(counts.items(), key=lambda kv: -kv[1])

    sw = int(0.32 * DPI)                 # swatch square side
    pad = int(0.08 * DPI)
    fsize = int(0.15 * DPI)
    try:
        font = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", fsize)
    except OSError:
        font = ImageFont.load_default()

    rows = []
    tmp = Image.new("RGB", (10, 10))
    td = ImageDraw.Draw(tmp)
    text_w = 0
    for rgb, cnt in ordered:
        de, num, name, drgb = nearest_dmc(PRINT_ORIG.get(rgb, rgb), 1)[0]
        label = f"DMC {num}"
        text_w = max(text_w, int(td.textlength(label, font=font)))
        rows.append((tuple(int(v) for v in drgb), label))

    row_h = sw + pad
    strip_w = min(max_width, sw + pad + text_w + pad)
    strip_h = row_h * len(rows) + pad
    strip = Image.new("RGB", (strip_w, strip_h), (255, 255, 255))
    d = ImageDraw.Draw(strip)
    for i, (drgb, label) in enumerate(rows):
        y = pad + i * row_h
        d.rectangle([0, y, sw, y + sw], fill=drgb, outline=(0, 0, 0))
        d.text((sw + pad, y + sw // 2 - fsize // 2), label, fill=(0, 0, 0), font=font)
    return strip


swatch_strip = build_swatch_strip(PAGE_W - int(0.6 * DPI))
if swatch_strip is not None:
    print(f"swatch key built: {swatch_strip.width}x{swatch_strip.height}px")


# ---- 7. mirrored transfer on letter (no proof: retired 2026-10-01) -------
def on_page(img):
    total_h = img.height + (swatch_strip.height + int(0.15 * DPI) if swatch_strip else 0)
    if img.width > PAGE_W or total_h > PAGE_H:
        extra = f" + swatch key {swatch_strip.height}px" if swatch_strip else ""
        raise SystemExit(
            f"ABORT: design {img.width}x{img.height}{extra} -> {img.width}x{total_h} "
            f"exceeds the letter page {PAGE_W}x{PAGE_H} at {DPI}dpi — a centered paste "
            f"would silently crop it. Crop the scan/design margin, print the swatch key "
            f"separately, or set SWATCHES = False for this run.")
    p = Image.new("RGB", (PAGE_W, PAGE_H), (255, 255, 255))
    x0, y0 = (PAGE_W - img.width) // 2, (PAGE_H - total_h) // 2
    p.paste(img, (x0, y0))
    if swatch_strip is not None:
        sx = (PAGE_W - swatch_strip.width) // 2
        sy = y0 + img.height + int(0.15 * DPI)
        p.paste(swatch_strip, (sx, sy))
    return p


if DIRECT:
    # pull the face-up sheet (scan pixels) back into PAGE pixels through the carrier map: page pixel q prints at the
    # spot the scan saw as M @ q, so sample the sheet there. NEAREST keeps every square a solid color.
    if swatch_strip is not None:
        print("  NOTE: swatch_place 'below' has no room on a direct print; the key is left off")
    _M = CARRIER["page_to_scan"]
    _pw, _ph = round(_carrier.PAGE_IN[0] * _carrier.DPI), round(_carrier.PAGE_IN[1] * _carrier.DPI)
    _page = sheet.transform((_pw, _ph), Image.AFFINE, data=tuple(_M.ravel()), resample=Image.NEAREST,
                            fillcolor=(255, 255, 255))
    _carrier.draw_check_rings(ImageDraw.Draw(_page))   # rings around the carrier dots: centered = this pass fed like the first
    _page.save(f"{OUT_T}/{TAG}_direct.png", dpi=(_carrier.DPI, _carrier.DPI))
    # QA: the page mapped forward onto the scan must sit on the design ghost exactly (same squares, same places)
    _inv = np.linalg.inv(np.vstack([_M, [0, 0, 1]]))[:2]
    _back = np.array(_page.transform((W, H), Image.AFFINE, data=tuple(_inv.ravel()), resample=Image.NEAREST,
                                     fillcolor=(255, 255, 255)))
    _ink = np.any(_back < 250, axis=2)
    _qa_dp = A.copy(); _qa_dp[_ink] = 0.45 * _qa_dp[_ink] + 0.55 * _back[_ink]
    Image.fromarray(_qa_dp.astype(np.uint8)).save(f"{OUT}/_qa_direct_on_scan.png")
    _sheet_ink = np.any(np.array(sheet) < 250, axis=2)
    _agree = (_ink & _sheet_ink).sum() / max(_sheet_ink.sum(), 1)
    print(f"saved DIRECT print (face up, not mirrored; letter {_pw}x{_ph} @ {_carrier.DPI}dpi). "
          f"Round trip: {100 * _agree:.1f}% of the inked pixels land back on themselves")
    if _agree < 0.97:
        raise SystemExit("ABORT: the page doesn't map back onto the canvas cleanly; see qa/direct/_qa_direct_on_scan.png")
else:
    on_page(sheet.transpose(Image.FLIP_LEFT_RIGHT)).save(
        f"{OUT_T}/{TAG}_transfer.png", dpi=(DPI, DPI))
    print(f"saved MIRRORED transfer (letter {PAGE_W}x{PAGE_H} @ {DPI}dpi)"
          + (", swatch key un-mirrored below the design" if swatch_strip is not None else ""))

# ---- QA overlays --------------------------------------------------------
ghost = A.copy()
for r in range(DR):
    for c in range(DC):
        col = np.array([int(v) for v in design[r, c]])
        if tuple(col) == BG:
            continue
        x, y = holes[r, c]
        y0, y1 = int(y - half), int(y + half); x0, x1 = int(x - half), int(x + half)
        ghost[y0:y1, x0:x1] = 0.35 * ghost[y0:y1, x0:x1] + 0.65 * col
Image.fromarray(ghost.astype(np.uint8)).save(f"{OUT}/_qa_ghost.png")

# design overlay: the design SUPERIMPOSED on the scan as smaller filled circles centered
# on each target crossing — unlike _qa_ghost (full squares hide the crossing), the mesh
# stays visible between marks, so a vision gate can confirm every colored mark rides a
# real intersection and design rows follow the real weave rows
overlay = scan.copy(); dv = ImageDraw.Draw(overlay)
rado = period * 0.32
for r in range(DR):
    for c in range(DC):
        col = tuple(int(v) for v in design[r, c])
        if col == BG:
            continue
        x, y = holes[r, c]
        dv.ellipse([x - rado, y - rado, x + rado, y + rado], fill=col)
overlay.save(f"{OUT}/_qa_design_overlay.png")
ox0 = int(np.nanmin(holes[..., 0]) - period); ox1 = int(np.nanmax(holes[..., 0]) + period)
oy0 = int(np.nanmin(holes[..., 1]) - period); oy1 = int(np.nanmax(holes[..., 1]) + period)
oz = overlay.crop((max(ox0, 0), max(oy0, 0), min(ox1, W), min(oy1, H)))
zf = max(1, round(2000 / max(oz.width, oz.height)))
oz.resize((oz.width * zf, oz.height * zf), Image.NEAREST).save(
    f"{OUT}/_qa_design_overlay_zoom.png")

holemap = scan.copy(); dh = ImageDraw.Draw(holemap)
for r in range(DR):
    for c in range(DC):
        x, y = holes[r, c]
        if np.isnan(x):
            continue
        dh.line([x - 3, y, x + 3, y], fill=(0, 255, 255), width=1)
        dh.line([x, y - 3, x, y + 3], fill=(0, 255, 255), width=1)
for name, (x, y), _reds in REG:
    color = (255, 0, 255) if _reds else (0, 200, 0)
    dh.ellipse([x - 18, y - 18, x + 18, y + 18], outline=color, width=3)
holemap.save(f"{OUT}/_qa_holemap.png")

# dot-zoom montage: 3x zoom of each corner dot with its drawn circle, for the vision
# gate to confirm each circle is centered on the DOT itself (this is what caught the
# marker-ring-arc mis-lock at TL on 2026-07-01)
if not DIRECT:                       # no pinholes on a direct print
    Z, CW = 3, 100
    mont = Image.new("RGB", (2 * CW * 2 * Z, 2 * CW * 2 * Z), (255, 255, 255))
    dm = ImageDraw.Draw(mont)
    for k, (name, (x, y), _reds) in enumerate(REG):
        tile = holemap.crop((int(x) - CW, int(y) - CW, int(x) + CW, int(y) + CW)).resize(
            (2 * CW * Z, 2 * CW * Z), Image.NEAREST)
        px, py = (k % 2) * 2 * CW * Z, (k // 2) * 2 * CW * Z
        mont.paste(tile, (px, py))
        dm.text((px + 10, py + 10), name, fill=(255, 0, 0))
    mont.save(f"{OUT}/_qa_dots_zoom.png")

print("saved QA: _qa_ghost.png, _qa_holemap.png, _qa_crosshatch.png "
      "(green/orange + = all detected crossings by confidence), "
      "_qa_design_overlay(_zoom).png (design circles superimposed on the scan)")

# ---- design.json: record this build (best effort: a bookkeeping problem must never break a transfer) ----
try:
    _d2 = paths.load_design(SLUG)
    _d2["mesh"] = [int(MESH)]
    _t2 = _d2.setdefault("transfer", {})
    _kind, _file = ("direct_built", f"transfer/{TAG}_direct.png") if DIRECT else ("built", f"transfer/{TAG}_transfer.png")
    _t2[_kind] = {"file": _file, "scan": _scan_path.name, "cells": _npy_path.name,
                  "mesh": int(MESH), "date": paths.today()}
    if PRINT_ORIG:
        _t2[_kind]["contrast_boost"] = {"%02x%02x%02x" % k: "%02x%02x%02x" % v for v, k in PRINT_ORIG.items()}
    if DIRECT:
        _t2[_kind]["carrier_resid_mm"] = round(CARRIER["resid_mm"], 3)
    paths.save_design(SLUG, _d2)
    paths.append_log(SLUG, f"Built {_file} from canvas/{_scan_path.name} + cells/{_npy_path.name} "
                           f"(mesh {MESH}, {DR}x{DC} stitches placed{', direct print on the carrier sheet' if DIRECT else ''}).")
except Exception as _e:
    print(f"[design.json] not updated ({_e})")
