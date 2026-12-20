#!/usr/bin/env python3
# Credit: the palette merge guard (flag close colors, merge only on request) and the size/mesh/color-count-first workflow are likely inspired by The Stitch Ladi's Chart Studio (https://chartstudio.thestitchladi.com/), studied 2026-09-15. Ideas only; no code was copied.
# Credit (2026-10-10): the automatic Needlepoint Check at the end of a run (needlepoint_check.py: compare the chart to the original before suggesting any change) and the source geometry saved in the cells JSON are inspired by the same Chart Studio. Ideas only; no code was copied.
"""
chart_resample.py -- "source chart image -> measured stitch cells" pipeline
(July 2026). Its only product is the design .npy that
tools/build_transfer.py (np transfer) turns into the 4-dot pinhole transfer. It no
longer renders a printable chart (no alignment box, no _clean.png, no
_chart_with_swatches.png) -- retired 2026-09-28, the transfer is the deliverable.

THE RULE (see CLAUDE.md, "scan and match up. Never a black box."):
    This tool MEASURES a chart; it never regenerates one. The lattice is fit
    to the real pixels, every cell is a majority vote over real pixels, the
    fit is written out as QA artifacts that a human must look at, and when a
    stage cannot find what it is looking for it says so and stops rather than
    substituting a plausible guess. Do not add a stage that outputs finished
    pixels instead of a measurement. A wrong cell here gets physically
    stitched.

Generalizes the E House / BA CAT / Praise God one-off scripts into one
reusable tool. Read the docstring of archive/_ehouse_resample.py first -- it documents
the core trap this tool exists to avoid:

    AI-generated chart mimics PRINT a caption / axis labels claiming a stitch
    count ("Grid size: 80 x 80"). THAT NUMBER IS NOT TRUSTWORTHY. The only
    reliable signal is the artwork's own drawn lattice, recovered by fitting
    column count (NC) and row count (NR) INDEPENDENTLY to minimize within-cell
    color variance. Square pitch is an OUTPUT you check afterward, never an
    input assumption -- forcing square pitch is what produced a wrong 80x80
    fit (var 11.80) when the real answer was 68x74 (var 2.30).

Pipeline stages (each a standalone function so future one-offs can import
just the piece they need):
    1. detect_chart_box   -- find the drawn chart border
    2. fit_lattice        -- brute-force NC, NR independently + local refine
    3. qa artifacts        -- tick overlay, ghost compare, residual report
    4. get_palette         -- legend autodetect -> greedy peak-pick -> file
    5. classify_cells      -- per-cell majority vote to nearest palette color
    6. export_design       -- <design>/cells/_<name>_cells.npy (white = unpainted)

CLI:
    ~/.venvs/needlepoint/bin/python3 -m tools.chart_resample "IMAGE.png" --mesh 13 \\
        [--name "E House"] [--box L,T,R,B] [--nc N --nr N] \\
        [--palette palette.json] [--out-dir DIR] [--no-legend]
"""
import sys
import json
import argparse
from pathlib import Path
from collections import deque

import numpy as np
from PIL import Image, ImageDraw

from tools.needlepoint_cleaner import auto_detect_colors, quantize_colors
from tools.color_metrics import srgb_to_lab, de2000, rgb_de2000, de2000_matrix

# ---------------------------------------------------------------------------
# module-level constants
# ---------------------------------------------------------------------------
INSET = 0.30            # core-inset fraction per side when sampling/scoring a cell
MIN_PITCH_PX = 6.0       # smallest plausible stitch pitch, in source pixels
MAX_PITCH_PX = 40.0      # largest plausible stitch pitch, in source pixels
DARK_THRESH = 120.0      # gray value below which a pixel counts as "dark" (border line)
RESID_BAD = 40.0         # per-cell residual above this = "bad cell"
RESID_P90_WARN = 35.0    # warn if p90 residual exceeds this
BAD_FRACTION_WARN = 0.02  # warn if more than this fraction of cells are "bad"
# --- perceptual color thresholds (CIEDE2000), calibrated 2026-09-15 ---------
# These replaced raw-RGB distances (45.0 merge-warn / 40.0 greedy suppression).
# Calibration set: every palette in this folder's cells JSONs -- E House (14),
# Hunt Club (19), Hunt Club v2 (20), Engagement Pixel (16) = 754 palette pairs.
# The old RGB rule was wrong in BOTH directions on that set:
#   FALSE ALARMS  Green (97,116,58) vs Dark Brown (115,87,59) -- RGB 34.1 but
#                 dE00 21.5. Olive vs brown; --merge-close would have folded
#                 two obviously different threads together.
#                 Also Dark Green/Black (RGB 40.4, dE00 17.0).
#   MISSED MERGES Hunt Club v2 white (252,252,252) vs (220,220,220) -- RGB 55.4
#                 so never flagged, yet dE00 6.8 and they read as one thread.
#                 Also Hunt Club yellows (RGB 51.2, dE00 5.6).
# ANCHOR: E House Brick Red (155,73,48) / Dark Brick (120,61,41) is the pair
# CLAUDE.md records as swapping 400+ cells between identical runs. It measures
# dE00 8.04, so the warn threshold has to sit above that.
PALETTE_MERGE_WARN_DE = 9.0   # dE2000 below which palette pairs get flagged
# Deliberately above the "2-5 = good match" band in dmc_match.py's reading
# guide: what this guard targets is CLASSIFICATION INSTABILITY, not visual
# identity. Two colors 8 dE apart are distinguishable side by side, and still
# trade hundreds of cells run-to-run when both sit near a cell's mean color.
# It only ever warns; folding still requires an explicit --merge-close.
PALETTE_SUPPRESS_DE = 6.0     # dE2000 below which a greedy candidate is a dupe
# Lower than the warn threshold on purpose. Over-collecting during discovery is
# cheap (the min-cell-count filter and then the merge guard both prune), while
# suppressing a real thread color loses it for good.
DMC_WEAK_DE = 10.0            # nearest-floss dE2000 above this = flag it, don't trust it
GRIDLESS_K_MIN, GRIDLESS_K_MAX = 8, 16  # auto color-count clamp for --gridless (cf. BA CAT)


def crop_to_box(img, L, T, R, B):
    """Shared helper: crop an image array to a (L,T,R,B) box, clamped in-bounds."""
    H, W = img.shape[:2]
    l, r, t, b = int(round(L)), int(round(R)), int(round(T)), int(round(B))
    l, t = max(l, 0), max(t, 0)
    r, b = min(r, W), min(b, H)
    return img[t:b, l:r, :]


# =============================================================================
# STAGE 1: chart-box detection
# =============================================================================

def detect_chart_box(img):
    """Find the drawn chart border: the longest near-full-width horizontal
    dark line (top/bottom) and near-full-height vertical dark line (left/
    right). Falls back to the dark-content bounding box (with a loud warning)
    if no convincing border lines are found.

    Returns (L, T, R, B) as floats.
    """
    H, W = img.shape[:2]
    gray = img.mean(axis=2)
    dark = gray < DARK_THRESH

    # longest contiguous dark run per row / per column
    def longest_run(bool_row):
        best = cur = 0
        for v in bool_row:
            cur = cur + 1 if v else 0
            best = max(best, cur)
        return best

    row_run = np.array([longest_run(dark[y, :]) for y in range(H)])
    col_run = np.array([longest_run(dark[:, x]) for x in range(W)])

    row_thresh = 0.5 * W
    col_thresh = 0.5 * H

    row_candidates = np.where(row_run > row_thresh)[0]
    col_candidates = np.where(col_run > col_thresh)[0]

    MIN_BOX_AREA_FRAC = 0.15
    if len(row_candidates) >= 2 and len(col_candidates) >= 2:
        T = float(row_candidates.min())
        B = float(row_candidates.max())
        L = float(col_candidates.min())
        R = float(col_candidates.max())
        area_frac = ((R - L) * (B - T)) / (W * H)
        if area_frac >= MIN_BOX_AREA_FRAC:
            print(f"[box] detected border lines: L={L:.0f} T={T:.0f} R={R:.0f} B={B:.0f}  "
                  f"(row runs>{row_thresh:.0f}px: {len(row_candidates)}, "
                  f"col runs>{col_thresh:.0f}px: {len(col_candidates)})")
            return L, T, R, B
        print(f"*** WARNING: candidate border lines found but the box they imply is only "
              f"{100*area_frac:.1f}% of the image area -- almost certainly decorative ruler "
              f"lines / a repeating fine grid, not the true chart border (cf. the Praise God "
              f"'decorative rulers can lie' trap in CLAUDE.md). Discarding and falling back. ***")

    print("*** WARNING: no convincing full-length border lines found. ***")
    print("*** Falling back to dark-content bounding box -- VERIFY --box manually. ***")
    return _dark_content_bbox(img)


def _dark_content_bbox(img):
    """Fallback box: bounding box of the LARGEST CONNECTED blob of "real
    content" (colorful OR dark pixels), not the union bbox of all such
    pixels. A plain union bbox gets dragged out to the far corners by
    unrelated scattered content -- a legend block, a logo/watermark -- that
    happens to also be colorful/dark; the design itself is the one big
    connected blob.

    Uses a STRICTER darkness cutoff than DARK_THRESH (border-line detection):
    thin decorative/graph-paper gridlines commonly sit around gray~100-119,
    just under DARK_THRESH=120, which is fine for finding long straight
    lines but would bridge the whole page into one blob once dilated for
    connected-component search. FALLBACK_DARK_THRESH stays clear of that."""
    from scipy import ndimage
    FALLBACK_DARK_THRESH = 80
    H, W = img.shape[:2]
    gray = img.mean(axis=2).astype(float)
    sat = img.max(axis=2).astype(float) - img.min(axis=2).astype(float)
    mask = (sat > 25) | (gray < FALLBACK_DARK_THRESH)
    if not mask.any():
        raise RuntimeError("detect_chart_box: no dark/colorful content found at all; "
                            "pass --box explicitly")
    mask_d = ndimage.binary_dilation(mask, iterations=4)
    lbl, n = ndimage.label(mask_d)
    sizes = ndimage.sum(mask_d, lbl, range(1, n + 1))
    best = int(np.argmax(sizes)) + 1
    ys, xs = np.where(lbl == best)
    L, R, T, B = float(xs.min()), float(xs.max()), float(ys.min()), float(ys.max())
    print(f"[box] fallback: largest connected content blob ({n} candidates found) "
          f"bbox: L={L:.0f} T={T:.0f} R={R:.0f} B={B:.0f}")
    return L, T, R, B


# =============================================================================
# STAGE 2: lattice fit (the core)
# =============================================================================

def _axis_scores(cum, cum2, n_other, length, counts, inset=INSET):
    """Score every candidate cell-count in `counts` for a single axis.

    cum / cum2: cumulative sum / sum-of-squares along the SCORED axis, kept
    PER-ROW-OR-COLUMN of the orthogonal axis (shape (n_other, length+1, 3)) --
    NOT pooled across the orthogonal axis first. This matters: the chart
    content varies a lot along the orthogonal axis (e.g. roof vs. wall vs.
    door for a house chart), so pooling all rows together before computing
    variance washes out the horizontal periodicity signal in a sea of
    unrelated vertical color variation. Instead we compute each row's own
    within-cell-core variance for the candidate pitch, then average across
    rows -- this is what actually discriminates the true pitch.

    Returns dict {count: score} (mean per-cell-core variance, summed over
    channels, averaged over cells and over the orthogonal axis).
    """
    scores = {}
    for n in counts:
        pitch = length / n
        edges = np.arange(n + 1) * pitch
        x1 = edges[:-1] + pitch * inset
        x2 = edges[1:] - pitch * inset
        x1i = np.clip(np.floor(x1).astype(int), 0, length)
        x2i = np.clip(np.ceil(x2).astype(int), 0, length)
        # x2i = max(x2i, x1i+1) can push x2i to length+1 (one past the valid
        # cum[] index if x1i was already clipped to length) -- clamp back.
        x2i = np.minimum(np.maximum(x2i, x1i + 1), length)
        x1i = np.minimum(x1i, x2i - 1)
        s = cum[:, x2i, :] - cum[:, x1i, :]      # (n_other, n, 3)
        sq = cum2[:, x2i, :] - cum2[:, x1i, :]    # (n_other, n, 3)
        cnt = (x2i - x1i).astype(np.float64)[None, :, None]
        mean = s / cnt
        var = sq / cnt - mean ** 2
        scores[n] = float(var.sum(axis=2).mean())
    return scores


def _build_cum_x(img_box):
    """Row-wise cumulative sum/sumsq along x (for x-axis / NC scoring).
    Returns (cum, cum2, n_other, length) with cum shape (Ry, Rx+1, 3)."""
    Ry, Rx = img_box.shape[:2]
    cum = np.zeros((Ry, Rx + 1, 3))
    cum2 = np.zeros((Ry, Rx + 1, 3))
    np.cumsum(img_box, axis=1, out=cum[:, 1:, :])
    np.cumsum(img_box ** 2, axis=1, out=cum2[:, 1:, :])
    return cum, cum2, Ry, Rx


def _build_cum_y(img_box):
    """Column-wise cumulative sum/sumsq along y (for y-axis / NR scoring).
    Transposes to (Rx, Ry+1, 3) so the same _axis_scores() works unchanged."""
    Ry, Rx = img_box.shape[:2]
    box_t = np.transpose(img_box, (1, 0, 2))  # (Rx, Ry, 3)
    cum = np.zeros((Rx, Ry + 1, 3))
    cum2 = np.zeros((Rx, Ry + 1, 3))
    np.cumsum(box_t, axis=1, out=cum[:, 1:, :])
    np.cumsum(box_t ** 2, axis=1, out=cum2[:, 1:, :])
    return cum, cum2, Rx, Ry


def _print_top5(label, scores):
    ordered = sorted(scores.items(), key=lambda kv: kv[1])[:5]
    print(f"  top-5 {label} candidates (count : variance):")
    for n, v in ordered:
        print(f"    {n:4d}  var {v:9.2f}")
    return ordered


# --- harmonic-lock guard -----------------------------------------------------
# Variance minimization is monotonically biased toward MORE, SMALLER cells: a
# finer partition of a true (coarser) cell can never have higher internal
# variance than its parent, since it's sampling a subset of the same content.
# So the search in fit_lattice() can silently converge on an exact harmonic
# (2x, 3x, ...) of the true pitch instead of the true pitch itself, WITH A
# GOOD-LOOKING RESIDUAL (the classification/residual stage downstream doesn't
# know either) -- this is exactly what happened on Miss Rumphius v4 (160x108
# picked over the true-ish 93x64, with EXCELLENT residuals both ways). This
# guard cross-checks plausible coarser lattices and warns loudly instead of
# silently trusting the minimum.

HARMONIC_TIE_FRAC = 0.20   # a coarser candidate within this fraction of the
                           # winner's score is "plausible", not just noise
HARMONIC_INT_TOL = 0.02    # nc/k must be within this fraction of an integer
SUSPICIOUS_PITCH_PX = 8.0  # warn if fitted pitch is finer than this


def _build_2d_integral(img_box):
    """2-D cumulative sum / sum-of-squares (per channel) for the whole box,
    used to score arbitrary (nc, nr) candidate lattices cheaply.

    Defensively casts to float64 first -- callers have passed raw uint8
    crops here before (crop_to_box doesn't cast), and img_box ** 2 on uint8
    silently wraps mod 256, corrupting the integral image with no visible
    error (it surfaced as a nonsensical NEGATIVE "variance" during --bow
    development)."""
    img_box = np.asarray(img_box, dtype=np.float64)
    Hc, Wc = img_box.shape[:2]
    I1 = np.zeros((Hc + 1, Wc + 1, 3))
    I2 = np.zeros((Hc + 1, Wc + 1, 3))
    I1[1:, 1:] = np.cumsum(np.cumsum(img_box, axis=0), axis=1)
    I2[1:, 1:] = np.cumsum(np.cumsum(img_box ** 2, axis=0), axis=1)
    return I1, I2


def _rect(I, y1, y2, x1, x2):
    return I[y2, x2] - I[y1, x2] - I[y2, x1] + I[y1, x1]


def grid_variance_2d(I1, I2, Wc, Hc, nc, nr, inset=INSET):
    """Full 2-D within-cell-core variance for a specific (nc, nr) lattice on
    the box the integral images were built from. Same scale/units as the
    per-axis _axis_scores values, comparable across candidates."""
    px, py = Wc / nc, Hc / nr
    Wc_i, Hc_i = int(Wc), int(Hc)
    xs = np.arange(nc) * px
    ys = np.arange(nr) * py
    x1 = np.clip((xs + px * inset).astype(int), 0, Wc_i)
    x2 = np.clip((xs + px * (1 - inset)).astype(int), 0, Wc_i)
    # clamp the x1+1 fallback back into range -- otherwise a cell whose x1
    # got clipped to Wc_i pushes x2 to Wc_i+1, one past the valid I[] index
    x2 = np.minimum(np.maximum(x2, x1 + 1), Wc_i)
    x1 = np.minimum(x1, x2 - 1)
    y1 = np.clip((ys + py * inset).astype(int), 0, Hc_i)
    y2 = np.clip((ys + py * (1 - inset)).astype(int), 0, Hc_i)
    y2 = np.minimum(np.maximum(y2, y1 + 1), Hc_i)
    y1 = np.minimum(y1, y2 - 1)
    X1, Y1 = np.meshgrid(x1, y1)
    X2, Y2 = np.meshgrid(x2, y2)
    s = _rect(I1, Y1, Y2, X1, X2)
    sq = _rect(I2, Y1, Y2, X1, X2)
    area = np.maximum((Y2 - Y1) * (X2 - X1), 1)[..., None].astype(np.float64)
    mean = s / area
    var = sq / area - mean ** 2
    return float(var.sum(axis=2).mean())


# --- optional bow support (--bow) -------------------------------------------
# Some AI chart mimics draw a bowed/wobbly grid (archive/_hiking_resample.py: up to
# 7px over 1008px) even though the underlying stitch lattice is a straight
# grid the artwork just isn't quite aligned to. --bow generalizes that
# script's per-axis linear offset: after the rigid fit, optimize a small
# linear "shear" coefficient per axis (px of column-grid shift from top to
# bottom row, and row-grid shift from left to right column) that minimizes
# the same 2-D within-cell variance. Off by default -- most sources don't
# need it, and it adds search time + a second thing to sanity-check.

def grid_variance_2d_bow(I1, I2, Wc, Hc, nc, nr, bow_x=0.0, bow_y=0.0, inset=INSET):
    """Like grid_variance_2d, but the column-grid may shift linearly with row
    (bow_x, px of total shift top-to-bottom) and/or the row-grid may shift
    linearly with column (bow_y). At bow_x=bow_y=0 this equals grid_variance_2d."""
    Wc_i, Hc_i = int(Wc), int(Hc)
    px, py = Wc / nc, Hc / nr
    r = np.arange(nr)
    c = np.arange(nc)
    ty = ((r + 0.5) * py) / Hc - 0.5
    tx = ((c + 0.5) * px) / Wc - 0.5
    x_shift = bow_x * ty   # (nr,)
    y_shift = bow_y * tx   # (nc,)

    x0 = c[None, :] * px + x_shift[:, None]         # (nr, nc)
    y0 = r[:, None] * py + y_shift[None, :]         # (nr, nc)
    x1 = np.clip((x0 + px * inset).astype(int), 0, Wc_i)
    x2 = np.clip((x0 + px * (1 - inset)).astype(int), 0, Wc_i)
    x2 = np.minimum(np.maximum(x2, x1 + 1), Wc_i)
    x1 = np.minimum(x1, x2 - 1)
    y1 = np.clip((y0 + py * inset).astype(int), 0, Hc_i)
    y2 = np.clip((y0 + py * (1 - inset)).astype(int), 0, Hc_i)
    y2 = np.minimum(np.maximum(y2, y1 + 1), Hc_i)
    y1 = np.minimum(y1, y2 - 1)

    s = _rect(I1, y1, y2, x1, x2)
    sq = _rect(I2, y1, y2, x1, x2)
    area = np.maximum((y2 - y1) * (x2 - x1), 1)[..., None].astype(np.float64)
    mean = s / area
    var = sq / area - mean ** 2
    return float(var.sum(axis=2).mean())


def fit_bow(img_box, nc, nr, search_range=15.0, coarse_step=1.0, fine_range=1.0, fine_step=0.1):
    """Coarse-to-fine joint search over (bow_x, bow_y) minimizing 2-D
    within-cell variance on the rigid box already fitted for (nc, nr).
    Returns (bow_x, bow_y, var_with_bow, var_rigid)."""
    Hc, Wc = img_box.shape[:2]
    I1, I2 = _build_2d_integral(img_box)
    var_rigid = grid_variance_2d(I1, I2, Wc, Hc, nc, nr)

    best = (var_rigid, 0.0, 0.0)
    for bx in np.arange(-search_range, search_range + 1e-9, coarse_step):
        for by in np.arange(-search_range, search_range + 1e-9, coarse_step):
            v = grid_variance_2d_bow(I1, I2, Wc, Hc, nc, nr, bx, by)
            if v < best[0]:
                best = (v, bx, by)
    _, bx0, by0 = best
    for bx in np.arange(bx0 - fine_range, bx0 + fine_range + 1e-9, fine_step):
        for by in np.arange(by0 - fine_range, by0 + fine_range + 1e-9, fine_step):
            v = grid_variance_2d_bow(I1, I2, Wc, Hc, nc, nr, bx, by)
            if v < best[0]:
                best = (v, bx, by)
    var_bow, bow_x, bow_y = best
    return bow_x, bow_y, var_bow, var_rigid


def check_harmonic_lock(img_box, nc, nr, nc_scores, nr_scores):
    """Look for plausible COARSER lattices the fit might be a harmonic of.

    1. 2-D check: for k in {2, 3}, if nc/k and/or nr/k round to an integer
       within HARMONIC_INT_TOL, score the resulting (nc', nr') lattice with
       the same 2-D variance metric as the winner; flag it if its score is
       within HARMONIC_TIE_FRAC of the winner's.
    2. 1-D check: per axis, any candidate count SMALLER than the winner whose
       already-computed 1-D score is within HARMONIC_TIE_FRAC of the winner's
       is flagged too (a coarser count that's nearly as good as the winner on
       its own axis is the classic harmonic signature).

    Returns a list of dicts describing plausible alternatives (empty if none).
    """
    Hc, Wc = img_box.shape[:2]
    I1, I2 = _build_2d_integral(img_box)
    winner_var = grid_variance_2d(I1, I2, Wc, Hc, nc, nr)

    alts = []
    seen = set()

    def add(nc_c, nr_c, var_c, source):
        key = (nc_c, nr_c)
        if key in seen or key == (nc, nr):
            return
        seen.add(key)
        alts.append({
            "nc": nc_c, "nr": nr_c, "var": var_c,
            "px": Wc / nc_c, "py": Hc / nr_c,
            "ratio_to_winner": var_c / winner_var if winner_var > 0 else float("inf"),
            "source": source,
        })

    # --- 2-D harmonic check (k = 2, 3) --------------------------------------
    for k in (2, 3):
        nc_f, nr_f = nc / k, nr / k
        nc_ok = nc_f >= 2 and abs(nc_f - round(nc_f)) / max(round(nc_f), 1) <= HARMONIC_INT_TOL
        nr_ok = nr_f >= 2 and abs(nr_f - round(nr_f)) / max(round(nr_f), 1) <= HARMONIC_INT_TOL
        if not (nc_ok or nr_ok):
            continue
        nc_c = int(round(nc_f)) if nc_ok else nc
        nr_c = int(round(nr_f)) if nr_ok else nr
        var_c = grid_variance_2d(I1, I2, Wc, Hc, nc_c, nr_c)
        if var_c <= winner_var * (1 + HARMONIC_TIE_FRAC):
            add(nc_c, nr_c, var_c, f"2-D 1/{k} harmonic")

    # --- 1-D near-tie scan on each axis's own score curve -------------------
    def scan_axis(scores, winner_n, other_n, axis_is_nc):
        if not scores or winner_n not in scores:
            return
        winner_score = scores[winner_n]
        for n, v in scores.items():
            if n < winner_n and v <= winner_score * (1 + HARMONIC_TIE_FRAC):
                nc_c, nr_c = (n, other_n) if axis_is_nc else (other_n, n)
                var_c = grid_variance_2d(I1, I2, Wc, Hc, nc_c, nr_c)
                add(nc_c, nr_c, var_c, f"1-D axis near-tie ({'NC' if axis_is_nc else 'NR'}={n})")

    scan_axis(nc_scores, nc, nr, True)
    scan_axis(nr_scores, nr, nc, False)

    alts.sort(key=lambda a: a["var"])
    return alts, winner_var


def print_harmonic_warning(alts, winner_var, nc, nr, px, py):
    if not alts:
        return
    print("!" * 70)
    print("! WARNING: possible HARMONIC LOCK -- one or more coarser lattices")
    print(f"! score nearly as well as the fitted {nc}x{nr} (winner var "
          f"{winner_var:.2f}). Variance minimization can NEVER prefer a")
    print("! coarser cell over an exact finer subdivision of it, so a close")
    print("! coarser alternative is a strong sign the winner is a harmonic,")
    print("! not the true stitch lattice (cf. Miss Rumphius v4, July 2026).")
    print("! Inspect the *_qa_ticks.png image and consider --nc/--nr to pin")
    print("! the count yourself. Plausible coarser alternatives:")
    for a in alts[:6]:
        print(f"!   {a['nc']:4d} x {a['nr']:<4d}  pitch {a['px']:5.2f} x {a['py']:5.2f} px  "
              f"var {a['var']:9.2f}  ({a['ratio_to_winner']*100:.0f}% of winner)  "
              f"[{a['source']}]")
    print("!" * 70)


def fit_lattice(img, box, nc=None, nr=None, refine=True):
    """Fit NC (columns) and NR (rows) independently by minimizing 1-D
    within-strip variance on inset cell cores, using integral sums (fast).
    Then do a small local refinement of the box edges (jitter +/-3px),
    unless refine=False (an explicit --box is trusted verbatim).

    Returns dict with keys: L, T, R, B, nc, nr, px, py.
    """
    L, T, R, B = box
    H, W = img.shape[:2]
    img64 = img.astype(np.float64)

    def crop(l, r, t, b):
        l, r, t, b = int(round(l)), int(round(r)), int(round(t)), int(round(b))
        l, t = max(l, 0), max(t, 0)
        r, b = min(r, W), min(b, H)
        return img64[t:b, l:r, :]

    def build_x_strip(l, r, t, b):
        return _build_cum_x(crop(l, r, t, b))

    def build_y_strip(l, r, t, b):
        return _build_cum_y(crop(l, r, t, b))

    Wc, Hc = R - L, B - T
    nc_scores, nr_scores = None, None

    if nc is None:
        cs, csq, n_other, length = build_x_strip(L, R, T, B)
        lo = max(2, int(Wc / MAX_PITCH_PX))
        hi = max(lo + 1, int(Wc / MIN_PITCH_PX))
        counts = list(range(lo, hi + 1))
        nc_scores = _axis_scores(cs, csq, n_other, length, counts)
        top = _print_top5("column (NC)", nc_scores)
        nc = top[0][0]
    else:
        print(f"  NC overridden to {nc}")

    if nr is None:
        cs, csq, n_other, length = build_y_strip(L, R, T, B)
        lo = max(2, int(Hc / MAX_PITCH_PX))
        hi = max(lo + 1, int(Hc / MIN_PITCH_PX))
        counts = list(range(lo, hi + 1))
        nr_scores = _axis_scores(cs, csq, n_other, length, counts)
        top = _print_top5("row (NR)", nr_scores)
        nr = top[0][0]
    else:
        print(f"  NR overridden to {nr}")

    px, py = Wc / nc, Hc / nr
    print(f"[lattice] initial fit: {nc} x {nr}  pitch {px:.2f} x {py:.2f} px")

    # --- local refinement of box edges: stage 1, per-axis +/-3px jitter ----
    def best_x_edges(L0, R0):
        best = (1e18, 0, 0)
        for dL in range(-3, 4):
            for dR in range(-3, 4):
                l, r = L0 + dL, R0 + dR
                if r - l < nc * MIN_PITCH_PX:
                    continue
                cs, csq, n_other, length = build_x_strip(l, r, T, B)
                sc = _axis_scores(cs, csq, n_other, length, [nc])[nc]
                if sc < best[0]:
                    best = (sc, dL, dR)
        return best

    def best_y_edges(T0, B0):
        best = (1e18, 0, 0)
        for dT in range(-3, 4):
            for dB in range(-3, 4):
                t, b = T0 + dT, B0 + dB
                if b - t < nr * MIN_PITCH_PX:
                    continue
                cs, csq, n_other, length = build_y_strip(L, R, t, b)
                sc = _axis_scores(cs, csq, n_other, length, [nr])[nr]
                if sc < best[0]:
                    best = (sc, dT, dB)
        return best

    if refine:
        _, dL, dR = best_x_edges(L, R)
        _, dT, dB = best_y_edges(T, B)
        L, R, T, B = L + dL, R + dR, T + dT, B + dB
        print(f"[lattice] edge refine: dL={dL} dR={dR} dT={dT} dB={dB}")
    else:
        print("[lattice] edge refine skipped (--box given: trusted verbatim)")

    # Clamp the refined box to the image bounds. +/-3px jitter (or a manual
    # --box near an edge) can push L/T negative or R/B past the image size;
    # downstream code indexes img[y1:y2, x1:x2] directly in these coordinates,
    # and a negative index is valid Python (wraps from the end of the array)
    # instead of raising -- it silently produces empty/nonsense slices
    # (surfaced as NaN cell means and a PIL "tile cannot extend outside
    # image" crash during --bow development on Hiking.png).
    if L < 0 or T < 0 or R > W or B > H:
        print(f"*** WARNING: refined box ({L:.1f},{T:.1f},{R:.1f},{B:.1f}) extended past "
              f"the {W}x{H} image -- clamping to bounds. ***")
        L, T, R, B = max(L, 0), max(T, 0), min(R, W), min(B, H)

    px, py = (R - L) / nc, (B - T) / nr
    ratio = px / py
    print(f"[lattice] FINAL: {nc} x {nr} cells, box L={L:.1f} T={T:.1f} R={R:.1f} B={B:.1f}, "
          f"pitch {px:.2f} x {py:.2f} px")
    if abs(ratio - 1) > 0.08:
        print(f"*** WARNING: pitch is non-square (px/py={ratio:.3f}). "
              f"Not fatal, but inspect the QA ticks image before trusting this fit. ***")

    if px < SUSPICIOUS_PITCH_PX or py < SUSPICIOUS_PITCH_PX:
        print(f"*** WARNING: fitted pitch ({px:.2f} x {py:.2f} px) is suspiciously fine "
              f"(<{SUSPICIOUS_PITCH_PX:.0f}px) -- designs are rarely stitched this dense; "
              f"this may be a harmonic of the true pitch. ***")

    alts, winner_var = check_harmonic_lock(crop(L, R, T, B), nc, nr, nc_scores, nr_scores)
    print_harmonic_warning(alts, winner_var, nc, nr, px, py)

    return {"L": L, "T": T, "R": R, "B": B, "nc": nc, "nr": nr, "px": px, "py": py}


# =============================================================================
# STAGE 3: QA artifacts
# =============================================================================

def cell_edges(fit):
    """Return x-edges (nc+1,) and y-edges (nr+1,) float arrays for the fit.
    Only valid for a RIGID (non-bowed) fit -- bow=0 is the common case."""
    xs = fit["L"] + np.arange(fit["nc"] + 1) * fit["px"]
    ys = fit["T"] + np.arange(fit["nr"] + 1) * fit["py"]
    return xs, ys


def cell_edges_bow(fit):
    """Return per-cell (nr, nc) float x1,x2,y1,y2 arrays honoring an optional
    linear bow (fit['bow_x'] / fit['bow_y'], px -- see --bow). At bow=0 this
    is numerically identical to the rigid cell_edges() grid, so it's safe to
    use unconditionally (classify_cells / QA ghost both do)."""
    nc, nr = fit["nc"], fit["nr"]
    px, py = fit["px"], fit["py"]
    L, T = fit["L"], fit["T"]
    Wc, Hc = nc * px, nr * py
    bow_x = fit.get("bow_x", 0.0)
    bow_y = fit.get("bow_y", 0.0)
    r = np.arange(nr)
    c = np.arange(nc)
    ty = ((r + 0.5) * py) / Hc - 0.5      # -0.5..+0.5 across rows
    tx = ((c + 0.5) * px) / Wc - 0.5      # -0.5..+0.5 across columns
    x_shift = bow_x * ty                  # (nr,) -- column-grid offset per row
    y_shift = bow_y * tx                  # (nc,) -- row-grid offset per column
    x0 = L + c[None, :] * px + x_shift[:, None]   # (nr, nc)
    y0 = T + r[:, None] * py + y_shift[None, :]   # (nr, nc)
    return x0, x0 + px, y0, y0 + py


def save_qa_ticks(img, fit, out_path, corner="tl", zoom=4, crop_cells=14):
    """NEAREST-upscaled crop of a corner region with the fitted lattice drawn
    as red tick marks, so a human can verify ticks sit on real gridlines.
    Draws straight ticks when the fit is rigid; bowed polylines (following
    the per-row/per-column shift) when fit['bow_x']/['bow_y'] are nonzero."""
    nc, nr = fit["nc"], fit["nr"]
    bow_x, bow_y = fit.get("bow_x", 0.0), fit.get("bow_y", 0.0)
    xs, ys = cell_edges(fit)
    cc = min(crop_cells, nc, nr)
    if corner == "tl":
        x0, x1 = xs[0], xs[cc]
        y0, y1 = ys[0], ys[cc]
        rr = np.arange(0, cc + 1)
        cc_idx = np.arange(0, cc + 1)
    else:
        x0, x1 = xs[-cc - 1], xs[-1]
        y0, y1 = ys[-cc - 1], ys[-1]
        rr = np.arange(nr - cc, nr + 1)
        cc_idx = np.arange(nc - cc, nc + 1)
    x0i, x1i, y0i, y1i = int(x0), int(x1) + 1, int(y0), int(y1) + 1
    crop = Image.fromarray(img[y0i:y1i, x0i:x1i].astype(np.uint8))
    big = crop.resize((crop.width * zoom, crop.height * zoom), Image.NEAREST)
    d = ImageDraw.Draw(big)

    if bow_x == 0.0 and bow_y == 0.0:
        for x in xs:
            if x0 <= x <= x1:
                xp = (x - x0) * zoom
                d.line([(xp, 0), (xp, big.height)], fill=(255, 0, 0), width=1)
        for y in ys:
            if y0 <= y <= y1:
                yp = (y - y0) * zoom
                d.line([(0, yp), (big.width, yp)], fill=(255, 0, 0), width=1)
    else:
        # bowed grid: vertical lines follow the per-row x-shift, horizontal
        # lines follow the per-column y-shift -- draw as polylines
        px, py = fit["px"], fit["py"]
        Wc, Hc = nc * px, nr * py
        r_full = np.arange(nr + 1)
        c_full = np.arange(nc + 1)
        ty_full = (r_full * py) / Hc - 0.5
        tx_full = (c_full * px) / Wc - 0.5
        for ci in cc_idx:
            xline = fit["L"] + ci * px + bow_x * ty_full[rr]
            yline = fit["T"] + rr * py
            pts = [((xv - x0) * zoom, (yv - y0) * zoom) for xv, yv in zip(xline, yline)]
            d.line(pts, fill=(255, 0, 0), width=1)
        for ri in rr:
            yline = fit["T"] + ri * py + bow_y * tx_full[cc_idx]
            xline = fit["L"] + cc_idx * px
            pts = [((xv - x0) * zoom, (yv - y0) * zoom) for xv, yv in zip(xline, yline)]
            d.line(pts, fill=(255, 0, 0), width=1)

    big.save(out_path)
    print(f"[qa] saved {out_path}")


def save_qa_ghost(img, fit, cells_rgb, out_path, alpha=0.55):
    """Ghost the reconstructed cell colors back over the source at `alpha`
    blend -- content mismatches (misaligned lattice) jump out visually.
    Bow-aware via cell_edges_bow (identical to the rigid grid at bow=0)."""
    x1a, x2a, y1a, y2a = cell_edges_bow(fit)
    ghost = img.astype(np.float64).copy()
    nc, nr = fit["nc"], fit["nr"]
    for r in range(nr):
        for c in range(nc):
            y1, y2 = int(y1a[r, c]), int(y2a[r, c])
            x1, x2 = int(x1a[r, c]), int(x2a[r, c])
            ghost[y1:y2, x1:x2] = (1 - alpha) * ghost[y1:y2, x1:x2] + alpha * cells_rgb[r, c]
    Image.fromarray(np.clip(ghost, 0, 255).astype(np.uint8)).save(out_path)
    print(f"[qa] saved {out_path}")


def compute_residuals(mean_colors, assigned_colors):
    """Per-cell distance from cell-core mean color to assigned palette color.
    Returns (resid array, mean, p90, bad_count, bad_fraction)."""
    resid = np.sqrt(((mean_colors - assigned_colors) ** 2).sum(axis=-1))
    mean = float(resid.mean())
    p90 = float(np.percentile(resid, 90))
    bad = int((resid > RESID_BAD).sum())
    frac = bad / resid.size
    return resid, mean, p90, bad, frac


def print_residual_report(resid, mean, p90, bad, frac, total):
    print(f"[residual] mean {mean:.1f}  p90 {p90:.1f}  cells>{RESID_BAD:.0f}: {bad} of {total} "
          f"({100*frac:.1f}%)")
    if p90 > RESID_P90_WARN or frac > BAD_FRACTION_WARN:
        print("!" * 70)
        print("! WARNING: fit residuals are elevated -- this lattice/palette fit")
        print("! is SUSPECT. Inspect the *_qa_ticks.png and *_qa_ghost.png images")
        print("! before printing this chart.")
        print("!" * 70)


# =============================================================================
# STAGE 4: palette extraction
# =============================================================================

def whiten_near_white(rgb, thresh=245):
    """Near-white palette entries (all channels >= thresh) become pure
    (255,255,255), which build_transfer.py reads as unpainted bare canvas."""
    rgb = np.array(rgb, dtype=float)
    if np.all(rgb >= thresh):
        return (255, 255, 255)
    return tuple(int(v) for v in rgb)


def _scan_legend_column(img, x0, x1, min_h, max_h, edge_trim=0.25):
    """Scan one vertical strip [x0:x1) for runs of rows whose color is
    internally consistent (a solid swatch fill) and distinct from a plain
    white/page background. Returns list of (y0, y1, rgb).

    The sampled color for each run is the CORE only (edge_trim fraction
    trimmed off each end, in both x and y) -- swatches are usually outlined,
    and including border/AA rows in the average systematically darkens the
    sampled color enough to shift classification on near-duplicate palette
    colors (e.g. Dark Brick vs Brick Red)."""
    H = img.shape[0]
    strip = img[:, x0:x1, :].astype(float)
    row_mean = strip.mean(axis=1)
    row_std = strip.std(axis=1).mean(axis=1)
    uniform = row_std < 6.0

    runs = []
    y = 0
    while y < H:
        if uniform[y]:
            y0 = y
            base = row_mean[y0]
            while y < H and uniform[y] and np.all(np.abs(row_mean[y] - base) < 10):
                y += 1
            runs.append((y0, y))
        else:
            y += 1

    xw = x1 - x0
    xt0, xt1 = x0 + int(xw * edge_trim), x1 - int(xw * edge_trim)
    xt1 = max(xt1, xt0 + 1)

    swatches = []
    for y0, y1 in runs:
        h = y1 - y0
        if h < min_h or h > max_h:
            continue
        yt0, yt1 = y0 + int(h * edge_trim), y1 - int(h * edge_trim)
        yt1 = max(yt1, yt0 + 1)
        core = img[yt0:yt1, xt0:xt1, :].reshape(-1, 3).astype(float)
        color = tuple(int(v) for v in np.median(core, axis=0))
        swatches.append((y0, y1, color))
    return swatches


def detect_legend_swatches(img, box, min_h=14, max_h=90, strip_w=40,
                            x_search_step=14, max_search_px=350):
    """Look RIGHT of the chart box for rows of solid-color swatch rectangles;
    sample each swatch's center color. The swatch column is not necessarily
    flush against the box border (there's often a blank gap first), so slide
    a narrow probe strip rightward and keep whichever x-offset yields the
    most/cleanest swatch runs."""
    H, W = img.shape[:2]
    L, T, R, B = box
    best = []
    best_x = None
    x0 = int(R) + 4
    while x0 + strip_w <= min(W, int(R) + max_search_px):
        swatches = _scan_legend_column(img, x0, x0 + strip_w, min_h, max_h)
        # prefer columns with more distinct, non-near-duplicate swatches
        if len(swatches) >= 3:
            colors = np.array([s[2] for s in swatches], dtype=float)
            distinct = 0
            kept = []
            for c in colors:
                if all(np.linalg.norm(c - np.array(k)) > 15 for k in kept):
                    kept.append(c)
                    distinct += 1
            if distinct > len(best):
                best = swatches
                best_x = (x0, x0 + strip_w)
        x0 += x_search_step

    if not best:
        print(f"[legend] scanned x={int(R)+4}-{min(W, int(R)+max_search_px)}, "
              f"no swatch column found")
        return []

    print(f"[legend] best swatch column x={best_x[0]}-{best_x[1]}, "
          f"found {len(best)} candidate swatch rows")
    swatches = [c for (_, _, c) in best]
    return swatches


def get_palette_from_legend(img, box, name_prefix="Color"):
    swatches = detect_legend_swatches(img, box)
    if len(swatches) < 3:
        return None
    palette = []
    for i, rgb in enumerate(swatches):
        palette.append({"name": f"{name_prefix} {i+1}", "rgb": list(rgb)})
    print(f"[legend] using {len(palette)} legend swatches:")
    for p in palette:
        print(f"    {p['name']:12s} {p['rgb']}")
    return palette


def get_palette_greedy(img, fit, min_win_frac=0.002, min_count=6, quant_step=8,
                        min_dist=PALETTE_SUPPRESS_DE):
    """Fallback: greedy quantize-and-peak-pick from cell-core colors, like
    archive/_praise_resample.py. Quantizes cell-core median colors, keeps colors that
    win at least max(min_count, min_win_frac * n_cells) cells."""
    xs, ys = cell_edges(fit)
    nc, nr = fit["nc"], fit["nr"]
    cores = np.zeros((nr, nc, 3))
    for r in range(nr):
        y1, y2 = int(ys[r]), int(ys[r + 1])
        my = max(1, int(round((y2 - y1) * INSET)))
        for c in range(nc):
            x1, x2 = int(xs[c]), int(xs[c + 1])
            mx = max(1, int(round((x2 - x1) * INSET)))
            block = img[y1 + my:max(y2 - my, y1 + my + 1), x1 + mx:max(x2 - mx, x1 + mx + 1)]
            cores[r, c] = np.median(block.reshape(-1, 3), axis=0)

    q = (cores.reshape(-1, 3) // quant_step * quant_step + quant_step // 2)
    cols, counts = np.unique(q, axis=0, return_counts=True)
    order = np.argsort(-counts)
    n_cells = nr * nc
    min_n = max(min_count, min_win_frac * n_cells)

    # Suppression and winner-assignment both run in dE2000, not RGB -- an RGB
    # radius is far too tight in saturated darks (it merged Green into Dark
    # Brown on E House) and far too loose among near-whites (it kept two
    # indistinguishable Hunt Club whites apart).
    palette_rgb = []
    for i in order:
        cnd = cols[i].astype(float)
        if all(float(rgb_de2000(cnd, p)) > min_dist for p in palette_rgb):
            palette_rgb.append(cnd)

    # keep only entries that actually win >= min_n cells among all pixels
    palette_rgb = np.array(palette_rgb)
    d = de2000_matrix(q, palette_rgb)
    win = d.argmin(axis=1)
    keep = [k for k in range(len(palette_rgb)) if (win == k).sum() >= min_n]
    palette_rgb = palette_rgb[keep]

    d2 = de2000_matrix(q, palette_rgb)
    win_final = d2.argmin(axis=1)
    print(f"[palette-greedy] {len(palette_rgb)} colors kept (of {len(cols)} quantized peaks):")
    palette = []
    for i, rgb in enumerate(palette_rgb):
        n = int((win_final == i).sum())
        rgb_t = tuple(int(v) for v in rgb)
        print(f"    Color {i+1:2d}  {rgb_t}  ~{n} cells")
        palette.append({"name": f"Color {i+1}", "rgb": list(rgb_t)})
    return palette, cores


def load_palette_file(path):
    with open(path) as f:
        data = json.load(f)
    print(f"[palette-file] loaded {len(data)} colors from {path}")
    for p in data:
        print(f"    {p['name']:12s} {p['rgb']}")
    return data


def get_palette(img, fit, palette_file=None, no_legend=False, name_prefix="Color"):
    """Palette extraction, in priority order: explicit file > legend
    autodetect > greedy peak-pick fallback."""
    if palette_file:
        return load_palette_file(palette_file), None
    if not no_legend:
        legend = get_palette_from_legend(img, fit_to_box(fit), name_prefix=name_prefix)
        if legend is not None:
            return legend, None
        print("[palette] no legend found, falling back to greedy peak-pick")
    palette, cores = get_palette_greedy(img, fit)
    return palette, cores


def fit_to_box(fit):
    return fit["L"], fit["T"], fit["R"], fit["B"]


# --- palette merge guard -----------------------------------------------------
# Two palette colors that are genuinely close in RGB (e.g. Brick Red vs Dark
# Brick, distance ~40 on E House) are usually indistinguishable in real
# thread, and cell-level classification between them is UNSTABLE -- a tiny
# change in legend sampling or box refinement can swap hundreds of cells
# from one to the other with no visible effect on the finished piece (seen
# on E House: Brick Red/Dark Brick counts moved by 400+ stitches across two
# otherwise-identical runs). Surface this so the human can decide whether
# to keep them separate (real, deliberate shading) or merge them.

def find_close_palette_pairs(palette, cls, dist_thresh=PALETTE_MERGE_WARN_DE):
    """All palette index pairs (i, j) with dE2000 < dist_thresh, plus how many
    cells each currently won (from `cls`, the classification result against the
    UNMERGED palette). Returns list of dicts, closest first.

    NOTE the unit change (2026-09-15): dist_thresh is now a dE2000 value
    (~9), not an RGB distance (~45). A stale RGB number passed in here would
    flag essentially every pair in the palette."""
    pal_rgb = np.array([p["rgb"] for p in palette], dtype=float)
    n = len(palette)
    counts = np.bincount(cls.ravel(), minlength=n)
    pairs = []
    for i in range(n):
        for j in range(i + 1, n):
            d = float(rgb_de2000(pal_rgb[i], pal_rgb[j]))
            if d < dist_thresh:
                pairs.append({"i": i, "j": j, "dist": d,
                              "count_i": int(counts[i]), "count_j": int(counts[j])})
    pairs.sort(key=lambda p: p["dist"])
    return pairs


def print_palette_merge_warning(pairs, palette):
    if not pairs:
        return
    print("!" * 70)
    print("! WARNING: close palette colors found (dE2000 < "
          f"{PALETTE_MERGE_WARN_DE:.1f}). These often swap cells unstably")
    print("! between runs and read as the same thread in real needlepoint.")
    print("! Consider --merge-close to fold each pair into its higher-count member:")
    for p in pairs:
        ni, nj = palette[p["i"]]["name"], palette[p["j"]]["name"]
        ri, rj = palette[p["i"]]["rgb"], palette[p["j"]]["rgb"]
        print(f"!   {ni:12s} {ri}  vs  {nj:12s} {rj}   dE00 {p['dist']:.1f}   "
              f"cells: {p['count_i']} vs {p['count_j']}")
    print("!" * 70)


def merge_close_palette(palette, cls, pairs):
    """Union-find merge: each close pair collapses into whichever member has
    the higher cell count (ties keep the lower index). Handles transitive
    chains (A~B~C) automatically. Returns (new_palette, new_cls, merges) where
    merges is a list of (absorbed_name, survivor_name) for reporting."""
    n = len(palette)
    counts = np.bincount(cls.ravel(), minlength=n)
    parent = list(range(n))

    def find(x):
        while parent[x] != x:
            x = parent[x]
        return x

    merges = []
    for p in pairs:
        ri, rj = find(p["i"]), find(p["j"])
        if ri == rj:
            continue
        if counts[ri] >= counts[rj]:
            survivor, absorbed = ri, rj
        else:
            survivor, absorbed = rj, ri
        parent[absorbed] = survivor
        merges.append((palette[absorbed]["name"], palette[survivor]["name"]))

    roots = sorted(set(find(i) for i in range(n)))
    root_to_new = {r: k for k, r in enumerate(roots)}
    new_palette = [palette[r] for r in roots]
    remap = np.array([root_to_new[find(i)] for i in range(n)])
    new_cls = remap[cls]
    return new_palette, new_cls, merges


# =============================================================================
# STAGE 5: cell classification
# =============================================================================

def classify_cells(img, fit, palette):
    """Per-pixel nearest-palette label within the inset core, majority vote
    per cell. Loops rows x cols (a few thousand cells) with vectorized inner
    distance ops -- fast enough (seconds) at chart resolution. Bow-aware via
    cell_edges_bow (identical to the rigid grid when bow_x=bow_y=0).

    Nearest-palette runs in dE2000 (2026-09-15, was squared RGB). This is the
    site that decides what every stitch actually IS, so it matters most: under
    squared RGB a pixel sitting between two dark reds went to whichever was
    closer in a space where that gap is compressed, which is how E House traded
    400+ cells between Brick Red and Dark Brick across identical runs.

    mean_colors stays in RGB -- compute_residuals and the recorded QA baselines
    in CLAUDE.md are RGB-unit, and residuals validate the lattice, not thread
    choice."""
    x1a, x2a, y1a, y2a = cell_edges_bow(fit)
    nc, nr = fit["nc"], fit["nr"]
    px, py = fit["px"], fit["py"]
    pal_rgb = np.array([p["rgb"] for p in palette], dtype=float)
    K = len(pal_rgb)

    # Convert the source once (H*W*3) rather than per cell -- dE2000 is far
    # heavier than a squared difference, and the cell cores together cover a
    # large fraction of the image anyway.
    img_lab = srgb_to_lab(np.asarray(img, dtype=float))
    pal_lab = srgb_to_lab(pal_rgb)

    cls = np.zeros((nr, nc), dtype=int)
    mean_colors = np.zeros((nr, nc, 3))

    for r in range(nr):
        for c in range(nc):
            y1, y2 = int(y1a[r, c]), int(y2a[r, c])
            my = max(1, int(round((y2 - y1) * INSET)))
            yy1, yy2 = y1 + my, max(y2 - my, y1 + my + 1)
            x1, x2 = int(x1a[r, c]), int(x2a[r, c])
            mx = max(1, int(round((x2 - x1) * INSET)))
            xx1, xx2 = x1 + mx, max(x2 - mx, x1 + mx + 1)
            blk = img[yy1:yy2, xx1:xx2].reshape(-1, 3).astype(float)
            mean_colors[r, c] = blk.mean(axis=0)
            blk_lab = img_lab[yy1:yy2, xx1:xx2].reshape(-1, 3)
            d = de2000(blk_lab[:, None, :], pal_lab[None, :, :])
            labels = d.argmin(axis=1)
            cls[r, c] = np.bincount(labels, minlength=K).argmax()

    assigned = pal_rgb[cls]
    return cls, mean_colors, assigned


# =============================================================================
# STAGE 6: export the design for the 4-dot transfer
# =============================================================================

def build_dmc_map(order, out_hex_map):
    """name -> nearest DMC floss, via dmc_match.nearest_dmc (Lab + dE2000).

    Imported lazily so chart_resample keeps working if dmc_match.py is absent.
    ACCURACY CAVEAT, carried over verbatim from dmc_match.py: published DMC RGB
    charts disagree badly (921 Copper is listed with blue=24 and blue=91 by two
    reputable charts). Treat this as a shopping shortlist to confirm against a
    physical color card, never as a settled palette."""
    try:
        from tools.dmc_match import nearest_dmc
    except Exception as e:
        print(f"[dmc] skipped -- could not import dmc_match ({e})")
        return None
    dmc_map, weak = {}, []
    for nm, _n in order:
        de, num, dname, drgb = nearest_dmc(tuple(out_hex_map[nm]), 1)[0]
        dmc_map[nm] = {"num": num, "dmc_name": dname,
                       "rgb": [int(v) for v in drgb], "de": float(de)}
        if de > DMC_WEAK_DE:
            weak.append((nm, num, float(de)))
    print(f"[dmc] matched {len(dmc_map)} colors to DMC floss "
          f"(dE2000; <2 same, 2-5 good, 5-10 visible, >10 no real match)")
    for nm, _n in order:
        i = dmc_map[nm]
        flag = "   <-- WEAK" if i["de"] > DMC_WEAK_DE else ""
        print(f"    {nm:14s} -> DMC {i['num']:>6}  {i['dmc_name']:<24} dE {i['de']:5.1f}{flag}")
    if weak:
        print(f"[dmc] {len(weak)} color(s) have no close floss (dE > {DMC_WEAK_DE:g}) -- "
              f"check these against a physical card before buying")

    # COLLISIONS: two design colors whose nearest floss is the SAME skein. Buy
    # off that list and the two stop being different threads on the canvas --
    # exactly the distinction the palette merge guard exists to protect. Caught
    # on E House, where Green (dE 1.9) and Dark Green (dE 11.9) both resolved to
    # DMC 937: the second is really "no match in the table", not a shade of 937.
    by_num = {}
    for nm, _n in order:
        by_num.setdefault(dmc_map[nm]["num"], []).append(nm)
    clashes = {k: v for k, v in by_num.items() if len(v) > 1}
    if clashes:
        print(f"[dmc] !! {len(clashes)} floss number(s) claimed by more than one "
              f"design color -- they would stitch as ONE thread:")
        for num, names in clashes.items():
            detail = ", ".join(f"{nm} (dE {dmc_map[nm]['de']:.1f})" for nm in names)
            print(f"        DMC {num}: {detail}")
        print("        -> pick a different floss for the weaker one, or merge "
              "them deliberately in the chart")
    return dmc_map


def export_design(cls, palette, name, dmc=True, out_dir=None, out_path=None):
    """cells -> <out_dir>/_<name>_cells.npy, the (rows, cols, 3) uint8 design
    that build_transfer.py paints onto the scanned canvas (a design's cells/ folder). White =
    unpainted bare canvas. Deliberately no alignment box and no printed chart:
    the 4-dot pinhole registration replaces both.
    out_path: write exactly this .npy instead (apply_edits rewrites the design's primary file in place)."""
    from scipy import ndimage
    nr, nc = cls.shape
    pal_names = [p["name"] for p in palette]
    pal_render = [whiten_near_white(p["rgb"]) for p in palette]
    out_map = dict(zip(pal_names, pal_render))
    design = np.array(pal_render, dtype=np.uint8)[cls]

    counts = np.bincount(cls.ravel(), minlength=len(palette))
    order = [(pal_names[i], int(counts[i])) for i in np.argsort(-counts) if counts[i] > 0]
    print(f"[export] {len(order)} colors, {nc}x{nr}={nc*nr} cells:")
    for nm, n in order:
        print(f"    {nm:14s} {out_map[nm]}  {n:5d}  {100*n/(nc*nr):4.1f}%")

    dmc_map = build_dmc_map(order, out_map) if dmc else None

    # White stitches INSIDE the design would print as nothing, indistinguishable
    # from bare canvas (see WHITE_GUIDE in docs/PROCESS-RUNBOOK.md).
    white = np.all(design == 255, axis=2)
    lab, _ = ndimage.label(white)
    edge = set(np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))) - {0}
    interior = white & ~np.isin(lab, list(edge))
    if interior.any():
        print(f"*** WARNING: {int(interior.sum())} white cells sit inside the design and "
              f"will print as bare canvas -- give them a WHITE_GUIDE color if they are "
              f"real white stitches ***")

    if out_path:
        path = Path(out_path)
    else:
        path = Path(out_dir or ".") / f"_{name.replace(' ', '_').lower()}_cells.npy"
    path.parent.mkdir(parents=True, exist_ok=True)
    np.save(path, design)
    print(f"[export] saved {path} ({int((~white).sum())} painted cells) -- `np transfer <design>` paints it "
          f"onto the canvas scan")
    return path, dmc_map


# =============================================================================
# GRIDLESS MODE (--gridless --stitches W[xH])
# =============================================================================
# For smooth/no-grid art (a "gridless design-tool export" -- cf. Miss Rumphius
# v4 in CLAUDE.md) there's no per-cell texture for the lattice-fit/harmonic
# machinery to lock onto at all, so don't try: crop to the largest connected
# content blob (the same fallback detect_chart_box() already uses), divide it
# into a caller-specified WxH cell count, and quantize colors directly --
# same approach as archive/_bacat_resample.py's k-means step, generalized off a fixed
# grid instead of BA CAT's own fitted one.

def parse_stitches(s):
    """'46' -> (46, None); '46x30' -> (46, 30)."""
    s = s.lower().replace(" ", "")
    if "x" in s:
        w, h = s.split("x", 1)
        return int(w), int(h)
    return int(s), None


def gridless_palette_and_cells(img, box, nc, nr, k_min=GRIDLESS_K_MIN, k_max=GRIDLESS_K_MAX):
    """Divide the box into nc x nr cells (no lattice fit -- just a uniform
    grid over the given content bbox), take the median of each cell's inset
    core, then auto_detect_colors/quantize_colors (needlepoint_cleaner.py,
    clamped 8-16 like BA CAT) for a flat palette. Returns (cls, palette,
    fit_like) where fit_like is a plain rigid fit dict so save_qa_ghost works
    unchanged."""
    L, T, R, B = box
    crop = crop_to_box(img, L, T, R, B).astype(np.float64)
    Hc, Wc = crop.shape[:2]
    px, py = Wc / nc, Hc / nr

    cores = np.zeros((nr, nc, 3))
    for r in range(nr):
        y1 = int(r * py + py * INSET)
        y2 = max(int((r + 1) * py - py * INSET), y1 + 1)
        for c in range(nc):
            x1 = int(c * px + px * INSET)
            x2 = max(int((c + 1) * px - px * INSET), x1 + 1)
            block = crop[y1:y2, x1:x2].reshape(-1, 3)
            cores[r, c] = np.median(block, axis=0)

    k = auto_detect_colors(cores.reshape(-1, 3), min_k=k_min, max_k=k_max)
    print(f"[gridless] auto color count: {k} (clamped {k_min}-{k_max})")
    quant = quantize_colors(cores, k)

    uniq, inv = np.unique(quant.reshape(-1, 3), axis=0, return_inverse=True)
    cls = inv.reshape(nr, nc)
    palette = [{"name": f"Color {i+1}", "rgb": [int(v) for v in c]} for i, c in enumerate(uniq)]
    print(f"[gridless] {len(palette)} flat colors after quantization:")
    for i, p in enumerate(palette):
        n = int((cls == i).sum())
        print(f"    {p['name']:10s} {p['rgb']}  {n} cells")

    fit_like = {"L": L, "T": T, "R": R, "B": B, "nc": nc, "nr": nr,
                "px": px, "py": py, "bow_x": 0.0, "bow_y": 0.0}
    return cls, palette, fit_like


# =============================================================================
# CLI
# =============================================================================

def parse_box(s):
    parts = [float(x) for x in s.split(",")]
    if len(parts) != 4:
        raise argparse.ArgumentTypeError("--box must be L,T,R,B")
    return tuple(parts)


# =============================================================================
# CELLS JSON EXPORT / --from-cells ROUND TRIP (for chart_editor.py)
# =============================================================================

def save_cells_json(path, name, mesh, cls, palette, source=None):
    """Always-on export after classification: {name, mesh, nc, nr, palette,
    cells} (cells = row-major palette-index matrix). This is the data
    chart_editor.py loads/edits and the file --from-cells reads back in --
    the round trip that lets the maker hand-edit cells in a browser without
    ever touching the source image / lattice fit again."""
    nr, nc = cls.shape
    data = {
        "name": name,
        "mesh": mesh,
        "nc": int(nc),
        "nr": int(nr),
        "palette": [{"name": p["name"], "rgb": [int(v) for v in p["rgb"]]} for p in palette],
        "cells": cls.astype(int).tolist(),
    }
    if source:
        # additive (2026-10-10): where the cells came from, so needlepoint_check.py and chart_editor.py can map
        # any cell back to its source pixels. Older readers (--from-cells, the editor) ignore it.
        data["source"] = source
    with open(path, "w") as f:
        json.dump(data, f)
    print(f"[export] saved {path}")
    return path


def source_record(image_path, fit, out_dir, mode="rigid", photo_prepped_img=None, safe_name=None, rel_to=None):
    """The `source` block saved in <name>_cells.json: the image, and the geometry that maps cell (r,c) to source
    pixels: box L,T,R,B, nc/nr, pitch, bow (rigid mode), or the gridless crop box. If --photo changed the image,
    the prepped image is saved next to the JSON and recorded instead, because the geometry is in ITS pixels."""
    import os
    path = Path(image_path)
    photo = photo_prepped_img is not None
    if photo:
        prepped = Path(out_dir) / f"{safe_name}_source_prepped.png"
        Image.fromarray(photo_prepped_img).save(prepped)
        path = prepped
    absp = str(path.resolve())
    try:
        rel = os.path.relpath(absp, str(Path(rel_to or out_dir).resolve()))
    except ValueError:
        rel = absp
    geom = {"mode": mode, "box": [float(fit["L"]), float(fit["T"]), float(fit["R"]), float(fit["B"])],
            "nc": int(fit["nc"]), "nr": int(fit["nr"]), "px": float(fit["px"]), "py": float(fit["py"]),
            "bow_x": float(fit.get("bow_x", 0.0)), "bow_y": float(fit.get("bow_y", 0.0)),
            "core_inset": INSET, "photo_prepped": photo}
    return {"path": rel, "abspath": absp, "geometry": geom}


def run_needlepoint_check(cells_json, mesh, out=None):
    """Automatic Needlepoint Check at the end of a run (2026-10-10). Compares the chart to the source and writes
    <name>_check.json; review it in the Stitch Studio editor. Best effort: it must NEVER break the pipeline."""
    try:
        from tools.needlepoint_check import check_file
        check_file(cells_json, mesh=mesh, out=out)
    except Exception as e:
        print(f"[check] Needlepoint Check skipped ({type(e).__name__}: {e}) -- chart files are unaffected")


def attach_dmc_to_cells_json(path, dmc_map, palette):
    """Fold the nearest-DMC result into an already-written cells JSON, as
    palette[i]["dmc"] = {num, name, rgb, de}.

    Written as a second pass rather than a save_cells_json argument because the
    match is computed during render (it needs the whitened render colors, which
    is what you actually stitch), while the JSON is written before render so it
    survives a crash in the render tail. chart_editor.py ignores unknown keys,
    and --from-cells reads only name/rgb, so this is additive."""
    if not dmc_map:
        return
    try:
        with open(path) as f:
            data = json.load(f)
        for entry, p in zip(data["palette"], palette):
            info = dmc_map.get(p["name"])
            if info:
                entry["dmc"] = info
        with open(path, "w") as f:
            json.dump(data, f)
        print(f"[dmc] wrote floss matches into {path}")
    except Exception as e:
        print(f"[dmc] could not annotate cells JSON ({e}) -- chart files are unaffected")


def npy_to_cells_json(npy_path, out_json, name, mesh):
    """Editor-ready cells JSON from a design .npy (the editor needs palette + class indices; the .npy is plain RGB).
    White (255,255,255) is palette entry 0 = bare canvas; the others are named 'Color N', most-used first, each with its
    nearest DMC floss. Deterministic, so re-running on the same .npy gives the same file."""
    design = np.load(npy_path)
    nr, nc = design.shape[:2]
    flat = design.reshape(-1, 3)
    uniq, inv, counts = np.unique(flat, axis=0, return_inverse=True, return_counts=True)
    inv = inv.reshape(-1)
    order = [i for i in np.argsort(-counts, kind="stable") if tuple(int(v) for v in uniq[i]) != (255, 255, 255)]
    pal_rgb = [(255, 255, 255)] + [tuple(int(v) for v in uniq[i]) for i in order]
    remap = {}
    white_idx = [i for i in range(len(uniq)) if tuple(int(v) for v in uniq[i]) == (255, 255, 255)]
    for i in white_idx:
        remap[i] = 0
    for k, i in enumerate(order, start=1):
        remap[i] = k
    cls = np.array([remap[i] for i in inv], dtype=int).reshape(nr, nc)
    palette = [{"name": "White / background", "rgb": list(pal_rgb[0])}] + \
              [{"name": f"Color {k}", "rgb": list(pal_rgb[k])} for k in range(1, len(pal_rgb))]
    path = save_cells_json(Path(out_json), name, mesh, cls, palette, source=None)
    dmc_map = build_dmc_map([(p["name"], 0) for p in palette], {p["name"]: tuple(p["rgb"]) for p in palette})
    attach_dmc_to_cells_json(path, dmc_map, palette)
    return path


def load_cells_json(path):
    with open(path) as f:
        data = json.load(f)
    nc, nr = data["nc"], data["nr"]
    palette = data["palette"]
    cls = np.array(data["cells"], dtype=int).reshape(nr, nc)
    return data.get("name"), data.get("mesh"), cls, palette


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                  formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("image", nargs="?", default=None,
                     help="source chart image (not needed with --from-cells)")
    ap.add_argument("--from-cells", default=None,
                     help="skip detection/fit/classify entirely and just export the "
                          "transfer design .npy from a <name>_cells.json -- the round "
                          "trip for chart_editor.py edits")
    ap.add_argument("--mesh", type=int, required=True,
                     help="canvas count, recorded in the cells JSON")
    ap.add_argument("--name", default=None)
    ap.add_argument("--box", type=parse_box, default=None, help="L,T,R,B override")
    ap.add_argument("--nc", type=int, default=None)
    ap.add_argument("--nr", type=int, default=None)
    ap.add_argument("--palette", default=None, help="JSON file: [{name,rgb},...]")
    ap.add_argument("--no-legend", action="store_true")
    ap.add_argument("--out-dir", default=".", help="QA images, the Needlepoint Check report and (unless --cells-dir) the cells files")
    ap.add_argument("--cells-dir", default=None, help="where <name>_cells.json and _<name>_cells.npy go (default: --out-dir); np chart uses the design's cells/")
    ap.add_argument("--out-npy", default=None, help="with --from-cells: write exactly this .npy (apply_edits rewrites the design's primary cells)")
    ap.add_argument("--merge-close", type=float, nargs="?",
                     const=PALETTE_MERGE_WARN_DE, default=None,
                     help=f"auto-merge palette pairs closer than DE (dE2000, "
                          f"default {PALETTE_MERGE_WARN_DE:g}) into the "
                          f"higher-count member. NOTE: this is a dE2000 value "
                          f"now, not the old RGB distance -- passing 45 here "
                          f"would merge the entire palette into one color")
    ap.add_argument("--photo", action="store_true",
                     help="source is a PHOTO or SCAN: run photo_prep first "
                          "(perspective unwarp, illumination flattening, descreen). "
                          "Writes <name>_photo_quad.png -- LOOK AT IT before trusting "
                          "the chart; a wrong quad yields a confidently wrong result")
    ap.add_argument("--no-unwarp", action="store_true",
                     help="with --photo, skip the perspective unwarp only")
    ap.add_argument("--quad", default=None,
                     help="with --photo, force corners x1,y1,...,x4,y4 (TL,TR,BR,BL)")
    ap.add_argument("--flatten", type=float, default=1.0,
                     help="with --photo, illumination flattening strength 0-1")
    ap.add_argument("--screen-sigma", type=float, default=1.2,
                     help="with --photo, descreen blur sigma (0 disables)")
    ap.add_argument("--no-dmc", action="store_true",
                     help="skip nearest-DMC-floss matching in the report and cells "
                          "JSON (on by default)")
    ap.add_argument("--bow", action="store_true",
                     help="fit a small per-axis linear bow after the rigid lattice fit")
    ap.add_argument("--gridless", action="store_true",
                     help="smooth/no-grid art: skip lattice fit, divide the largest "
                          "connected content blob into --stitches WxH cells directly")
    ap.add_argument("--stitches", default=None,
                     help="W or WxH cell count, required with --gridless")
    args = ap.parse_args()

    import time
    t0 = time.time()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    cells_dir = Path(args.cells_dir) if args.cells_dir else out_dir
    cells_dir.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------
    # --from-cells: no image/detection/fit/classify at all. This is the
    # other half of the chart_editor.py round trip -- she edits cells in
    # the browser, downloads *_cells_edited.json, and this exports it
    # straight to the transfer design .npy.
    # ------------------------------------------------------------------
    if args.from_cells:
        json_name, json_mesh, cls, palette = load_cells_json(args.from_cells)
        name = args.name or json_name or Path(args.from_cells).stem
        print(f"=== {name} -> transfer design (from-cells: {args.from_cells}) ===")
        print(f"[from-cells] loaded {cls.shape[1]}x{cls.shape[0]} cells, "
              f"{len(palette)} palette colors (JSON recorded mesh={json_mesh})")
        npy_path, _ = export_design(cls, palette, name, dmc=not args.no_dmc, out_dir=cells_dir, out_path=args.out_npy)
        elapsed = time.time() - t0
        print(f"[done] {name}: runtime {elapsed:.1f}s")
        return

    if not args.image:
        print("ERROR: IMAGE is required unless --from-cells is given")
        sys.exit(1)

    src_path = args.image
    name = args.name or Path(src_path).stem
    print(f"=== {name} -> {args.mesh}-mesh stitch cells ===")
    print(f"[load] {src_path}")
    img = np.array(Image.open(src_path).convert("RGB")).astype(np.uint8)

    # --photo: perspective / lighting / screen cleanup BEFORE anything tries to
    # find a chart box or fit a lattice. Off by default -- every stage resamples
    # or blurs, which is exactly wrong for a clean digital source.
    if args.photo:
        from tools.photo_prep import prep_photo
        quad = None
        if args.quad:
            quad = np.array([float(x) for x in args.quad.split(",")], float).reshape(4, 2)
        img = prep_photo(img, out_dir=out_dir, name=name.replace(" ", "_"),
                         do_unwarp=not args.no_unwarp, quad=quad,
                         flatten=args.flatten, screen_sigma=args.screen_sigma
                         ).astype(np.uint8)
    print(f"[load] image size {img.shape[1]}x{img.shape[0]}")

    safe_name = name.replace(" ", "_")

    # ------------------------------------------------------------------
    # GRIDLESS MODE: no lattice fit, no legend/greedy palette, no ticks/
    # residual -- just a uniform WxH grid + quantized palette + ghost QA.
    # ------------------------------------------------------------------
    if args.gridless:
        if not args.stitches:
            print("ERROR: --gridless requires --stitches W (or WxH)")
            sys.exit(1)
        w, h = parse_stitches(args.stitches)
        box = args.box if args.box else _dark_content_bbox(img)
        if h is None:
            L, T, R, B = box
            aspect = (B - T) / (R - L)
            h = max(1, int(round(w * aspect)))
            print(f"[gridless] --stitches gave width only; keeping aspect -> {w}x{h}")
        cls, palette, fit_like = gridless_palette_and_cells(img, box, w, h)

        cells_preview = np.array([p["rgb"] for p in palette], dtype=float)[cls]
        save_qa_ghost(img, fit_like, cells_preview, out_dir / f"{safe_name}_qa_ghost.png")
        print("[gridless] ticks/residual don't apply in gridless mode (no lattice fit) -- skipped")

        src_rec = source_record(args.image, fit_like, out_dir, mode="gridless",
                                photo_prepped_img=img if args.photo else None, safe_name=safe_name, rel_to=cells_dir)
        cells_json = save_cells_json(cells_dir / f"{safe_name}_cells.json", name, args.mesh, cls, palette, source=src_rec)
        npy_path, dmc_map = export_design(cls, palette, name, dmc=not args.no_dmc, out_dir=cells_dir)
        attach_dmc_to_cells_json(cells_json, dmc_map, palette)
        run_needlepoint_check(cells_json, args.mesh, out=out_dir / f"{safe_name}_check.json")

        elapsed = time.time() - t0
        print(f"[done] {name}: runtime {elapsed:.1f}s")
        return

    # ------------------------------------------------------------------
    # RIGID (default) MODE
    # ------------------------------------------------------------------
    box = args.box if args.box else detect_chart_box(img)
    fit = fit_lattice(img, box, nc=args.nc, nr=args.nr,
                      refine=not bool(args.box))
    fit.setdefault("bow_x", 0.0)
    fit.setdefault("bow_y", 0.0)

    if args.bow:
        box_img = crop_to_box(img, fit["L"], fit["T"], fit["R"], fit["B"])
        bow_x, bow_y, var_bow, var_rigid = fit_bow(box_img, fit["nc"], fit["nr"])
        fit["bow_x"], fit["bow_y"] = bow_x, bow_y
        print(f"[bow] fitted bow_x={bow_x:.2f}px bow_y={bow_y:.2f}px  "
              f"(2-D variance {var_rigid:.2f} rigid -> {var_bow:.2f} with bow)")
        if abs(bow_x) < 0.5 and abs(bow_y) < 0.5:
            print("[bow] negligible -- effectively a rigid (unbowed) grid")

    palette, _ = get_palette(img, fit, palette_file=args.palette,
                              no_legend=args.no_legend)
    if not palette:
        print("ERROR: no palette could be determined (legend not found, greedy "
              "pick empty, and no --palette file given). Aborting.")
        sys.exit(1)

    cls, mean_colors, assigned = classify_cells(img, fit, palette)
    pal_rgb = np.array([p["rgb"] for p in palette], dtype=float)
    resid, rmean, p90, bad, frac = compute_residuals(mean_colors, assigned)
    print_residual_report(resid, rmean, p90, bad, frac, cls.size)

    # --- palette merge guard: always warn, optionally auto-merge -----------
    warn_pairs = find_close_palette_pairs(palette, cls, PALETTE_MERGE_WARN_DE)
    print_palette_merge_warning(warn_pairs, palette)
    if args.merge_close is not None:
        merge_pairs = find_close_palette_pairs(palette, cls, args.merge_close)
        if merge_pairs:
            palette, cls, merges = merge_close_palette(palette, cls, merge_pairs)
            print(f"[merge] auto-merged {len(merges)} pair(s) at dE00 < {args.merge_close:g}:")
            for absorbed, survivor in merges:
                print(f"    {absorbed} -> {survivor}")
            pal_rgb = np.array([p["rgb"] for p in palette], dtype=float)
            assigned = pal_rgb[cls]
            resid, rmean, p90, bad, frac = compute_residuals(mean_colors, assigned)
            print("[merge] residuals after merge:")
            print_residual_report(resid, rmean, p90, bad, frac, cls.size)
        else:
            print(f"[merge] --merge-close {args.merge_close:g} given but no pairs that close")

    # QA artifacts (mandatory)
    cells_preview = pal_rgb[cls]
    save_qa_ticks(img, fit, out_dir / f"{safe_name}_qa_ticks.png", corner="tl")
    save_qa_ghost(img, fit, cells_preview, out_dir / f"{safe_name}_qa_ghost.png")

    src_rec = source_record(args.image, fit, out_dir, mode="rigid",
                            photo_prepped_img=img if args.photo else None, safe_name=safe_name, rel_to=cells_dir)
    cells_json = save_cells_json(cells_dir / f"{safe_name}_cells.json", name, args.mesh, cls, palette, source=src_rec)
    npy_path, dmc_map = export_design(cls, palette, name, dmc=not args.no_dmc, out_dir=cells_dir)
    attach_dmc_to_cells_json(cells_json, dmc_map, palette)
    run_needlepoint_check(cells_json, args.mesh, out=out_dir / f"{safe_name}_check.json")

    elapsed = time.time() - t0
    print(f"[done] {name}: runtime {elapsed:.1f}s")


if __name__ == "__main__":
    main()
