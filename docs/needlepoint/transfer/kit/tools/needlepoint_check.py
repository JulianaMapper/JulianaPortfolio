#!/usr/bin/env python3
# Credit: the idea of a "Needlepoint Check" review step that compares every suggested chart change against the
# ORIGINAL artwork before offering it (stray specks, lost eyes/dark details, colors in odd places, near-duplicate
# shades, low-use colors, thin lines, image detail per stitch, clear color mapping) is inspired by The Stitch Ladi's
# Chart Studio (https://chartstudio.thestitchladi.com/), studied 2026-10-10. Ideas only; we never saw or copied her
# code. All the thresholds, dE2000 matching and source-pixel evidence below are our own.
"""
needlepoint_check.py -- the "Needlepoint Check": a review step that compares a chart to its SOURCE image.

THE RULE (CLAUDE.md, "scan and match up"): every suggestion here traces to source pixels. A finding
never edits anything. It says what it saw, shows the numbers from the source, and PROPOSES (or not).
the maker decides, cell by cell, in the Stitch Studio editor (chart_editor.py).

Input : <name>_cells.json  (+ the source image and the cell -> source-pixel geometry that
        chart_resample.py now records in the JSON under "source")
Output: <name>_check.json next to the cells JSON, plus a console summary.

Geometry for older JSONs that don't carry it: pass --source IMG and, ideally, --box L,T,R,B
(the same box you gave chart_resample, e.g. --box 217,215,916,810), optionally --bow-x/--bow-y.
The cell grid size always comes from the JSON itself (so a 38x32 resize of a 52x44 fit maps onto
the same box). Without --box we FALL BACK to the whole image as the box and say so loudly -- the
findings are then only as good as that guess.

Checks (id = check key):
  image_detail   source px per stitch at the target size/mesh is too low
  wrong_color    a cell's color has poor dE2000 support in its own source core but another palette color matches
  isolated_marks single cells with no same-color 8-neighbor: KEPT if the source supports them (eyes, dots)
  missing_paint  bare/white cell ringed by color whose source core shows paint
  lost_dark      small dark source feature where the chart cell is lighter
  close_colors   touching palette pairs within dE2000 9.0; merge proposed only if the source allows it
  lettering      text-like clusters of 1-stitch-wide strokes on a contrasting background (optional: thicken to 2 or drop)
  tent_gaps      craft rule, NO source needed (2026-11-29, King Arthur ring): tent stitches all slant "/", so two stitches of one
                 color that touch ONLY at a "\" corner (row r col c and row r+1 col c+1, the other two cells another color)
                 do not meet once stitched: the line shows a gap. "/" corner touches are fine. Proposes one connecting
                 stitch per gap (the side cell that is not itself a thin line, else the one in the bigger local color).
                 Checkerboard fields and crossings of two thin lines are skipped.
  thin_lines     1-stitch-wide runs, flagged for comparison (not the lettering strokes: those are counted once, above)
  low_use        colors used by very few stitches; replacement only if it also matches the source
  symmetry       craft rule, NO source needed: off-by-one / off-by-two centering of a feature in its container (a window
                 with 3 stitches of cab on one side and 4 on the other), unequal sibling sizes / gaps / outer margins (two
                 windows, a row of buttons), and stitches that break an otherwise left-right mirror-symmetric figure.
                 Lopsided outlines (2026-11-30, cookie rack): an edge ring around a mirror-symmetric shape that is one
                 stitch fatter on one side (a tent-gap corner stitch added on the "\\" side only). Proposes ADDING the
                 ring stitch on the thin side (never removing one: that reopens the gap). Checked on the ring's silhouette
                 alone, so decorations inside the shape do not hide it.
  mapping        every cell has exactly one valid palette index; palette entries unique

Every finding: id, check, action ("propose" | "review" | "ok"), cells [[r,c]...] (0-based; messages and the
editor count from 1), current (palette indices), proposed (palette indices, null entries = no change; or
null for "no proposal"), evidence {numbers}, message (plain English). A finding may also carry `fixes`: a list of
{id, label, note, cells, proposed} ALTERNATIVE one-click fixes (the lettering check offers "thicken" and "drop"); each has its
own cells (thickening grows into background cells outside the finding's own cells) and nothing is applied by itself.

CLI:
    ~/.venvs/needlepoint/bin/python3 -m tools.needlepoint_check CELLS.json [--source IMG] [--box L,T,R,B]
        [--mesh 13] [--size-in W] [--out FILE] [--quiet]
"""
import sys
import os
import json
import argparse
import datetime
import re
from collections import Counter
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage

from tools.color_metrics import srgb_to_lab, de2000


# ---------------------------------------------------------------------------
# thresholds (tuned on Little Blue Truck, Pumpkin Pie, Hunt Club; see CLAUDE.md "Needlepoint Check")
# ---------------------------------------------------------------------------
CORE_INSET = 0.30          # same core inset chart_resample.py votes on
FULL_INSET = 0.20          # whole-cell view for small dark features (keeps drawn gridlines at the cell edge out)
MIN_PX_PER_STITCH = 8.0    # below this the source can't describe a stitch
LOW_PX_PER_STITCH = 12.0   # "soft" note
SUPPORT_STRONG = 0.60      # fraction of core pixels whose nearest palette color is this color
SUPPORT_WEAK = 0.25
DE_GOOD = 6.0              # dE2000 core-median -> palette: "matches"
DE_POOR = 9.0              # "does not match"
CLOSE_DE = 9.0             # same as chart_resample PALETTE_MERGE_WARN_DE
MERGE_SLACK_DE = 2.5       # merge ok when minority cells match majority within this of their own color
DARK_DROP = 30.0           # L* the feature must sit below its surroundings
DARK_LIGHTER = 18.0        # chart cell must be at least this much lighter (L*) than the dark feature
DARK_MAX_BLOB = 6          # a "small" dark feature is at most this many cells
THIN_MIN_LEN = 5
LOWUSE_MIN = 3
LOWUSE_FRAC = 0.002
GEOM_WARN_SHARE = 0.05
WEAK_KEEP = 0.35
DARK_MIN_MASS = 0.22
BARE_MIN = 245             # all channels >= this = bare canvas (chart_resample whiten_near_white)
# lettering at risk (2026-10-10): clusters of small, mostly 1-stitch-wide strokes on a contrasting background
LETTER_GLYPH_MAX = 14      # a letter / numeral is at most this many stitches tall AND wide (a longer run is a line or a bar)
LETTER_GLYPH_MIN = 3       # ... and at least this many stitches tall or wide (smaller marks are dots, not letters)
LETTER_GAP = 2             # strokes closer than 2*LETTER_GAP stitches belong to the same word / row
LETTER_MIN_GLYPHS = 3      # at least this many separate letter-like marks make "lettering"
LETTER_MIN_THIN = 6        # ... with at least this many 1-wide stitches
LETTER_THIN_SHARE = 0.30   # ... and at least this share of the cluster's stitches 1 wide
LETTER_CONTRAST_DE = 25.0  # the strokes must contrast with every background color around them (dE2000)
LETTER_BG_SHARE = 0.15     # a color is "background" when it holds this share of the ring around the cluster
LETTER_REGION_MIN = 12     # growing into a color is only allowed where that color forms a real area (stitches)
SYM_MIN_AREA = 2           # a "feature" (window, eye, toggle) is a one-color shape of at least this many stitches
SYM_MAX_FEATURE = 0.25     # ... and at most this share of the figure (bigger shapes are the container, not a feature)
SYM_MIN_FILL = 0.75        # ... and fills at least this share of its bounding box (compact: a window, not a blob)
SYM_MIN_SIDE = 2           # a lone feature is centered only when at least this many stitches wide AND tall (1-wide lines are Thin lines')
SYM_MIN_THIN_AREA = 3      # ... but a slim sibling (a toggle, a button bar) counts in a row of siblings from this many stitches
SYM_MIN_ROW_SHARE = 0.60   # a margin is measured only where this share of the feature's rows/columns is enclosed on both sides
SYM_MIN_STEADY = 0.50      # a margin counts only when at least this share of the rows (columns) agree on it (a wedge or blob has no one margin)
SYM_MIN_MARGIN_SHARE = 0.25  # a lone feature must leave margins (both sides together) of at least this share of its own extent: a band
                             # that nearly fills its container (a plank between two posts) is not a feature floating in it
SYM_NOPLAN_MARGIN = 2      # with no safe change to propose, only report a lone feature whose smaller margin is at least this (1 = an outline)
SYM_MAX_DIFF = 2           # left/right (or top/bottom) margins that differ by 1..this are "nearly centered"; bigger = deliberate
SYM_SHADE_DE = 12.0        # the stitches on either side of a feature are one container when their colors are this close (dE2000)
SYM_SIZE_TOL = 2           # sibling features are "similar" when width and height are within this many stitches ...
SYM_SIZE_RATIO = 0.75      # ... and the smaller is at least this share of the bigger (a 1-stitch mouth is not a sibling of a 2-stitch nose)
SYM_THIN_ASPECT = 4        # a slim sibling (min side 1) is at most this many times longer than wide (toggles yes, seam segments no)
SYM_STRAY_MAX = 2          # a sibling's extra edge row/column of at most this many stitches is a stray bump (proposed away)
SYM_MIRROR_MIN = 0.90      # a figure or container this share left-right mirror-symmetric is "meant to be" symmetric
SYM_MIRROR_BREAK_SHARE = 0.05   # ... and the stitches that break the mirror are at most this share of it ...
SYM_MIRROR_BREAK_MAX = 20       # ... and at most this many stitches; more = deliberately asymmetric (a tilted face), skipped
SYM_MIRROR_MIN_AREA = 40   # a container smaller than this (stitches) is too small to call mirror-symmetric
SYM_AXIS_SLACK = 2         # the mirror axis is searched within this many stitches of the region's center
SYM_FIELD_SHARE = 0.15     # OBJECT layer: a "field" (the wall) is a color whose biggest area is at least this share of the figure ...
SYM_FIELD_DE = 10.0        # ... shades this close (dE2000) are ONE field, so a dithered or textured wall still counts as a wall
SYM_FIELD_MIN = 80         # ... and at least this many stitches
SYM_OBJ_MAX_THIN = 0.50    # ... and, from SYM_OBJ_THIN_AREA stitches up, at most this share 1-wide strokes (letters, line art: typography)
SYM_OBJ_THIN_AREA = 20     # (a small outlined lantern is thin by nature, so the rule starts above this size)
SYM_OBJ_MIN_AREA = 10      # an object (window, door, lantern) is a multi-color cluster on the field of at least this many stitches ...
SYM_OBJ_MAX_SHARE = 0.15   # ... and at most this share of the wall (a whole stand-up figure on its panel is not a window)
SYM_OBJ_MAX_ASPECT = 2.5   # ... and no more than this much longer than wide (a plank band between two beams is a texture, not a window)
SYM_OBJ_SLACK = 3          # copies: bounding boxes within this many stitches each way, matched at any offset up to this (deliberate beyond it)
SYM_OBJ_AREA_RATIO = 0.75  # ... smaller area at least this share of the bigger
SYM_OBJ_MAKEUP = 0.70      # ... and the same color makeup (share of cells in common colors)
SYM_OBJ_COPY = 0.80        # ... and at least this share of their cells agree at the best offset (or mirrored)
SYM_MAX_FINDINGS = 40      # cap per chart; the rest are summarized in one line
SYM_PRINT_MAX = 5          # the console summary prints this many symmetry findings in full (say each one to her)
SYM_DRIFT_MIN_ROWS = 10    # AXIS DRIFT: a one-color shape at least this many rows tall (a lamp, a tower, a tree trunk) ...
SYM_DRIFT_MIN_AREA = 20    # ... and this many stitches,
SYM_DRIFT_SHARE = 0.80     # ... whose row centers sit on just two center lines half a stitch apart for this share of its rows,
SYM_DRIFT_MIN_BAND = 3     # ... the minority line holding a run of at least this many CONSECUTIVE rows, is ONE object built on two center lines (Lucy's lamp,
                           # 2026-10-25: a 7-wide lantern on col 16 over a 2-wide post between 16|17; the mirror test skipped it)

CHECKS = [
    ("image_detail", "Image detail"),
    ("wrong_color", "Colors in the wrong place"),
    ("isolated_marks", "Isolated marks"),
    ("missing_paint", "Possible missing paint"),
    ("lost_dark", "Lost dark details"),
    ("close_colors", "Close colors"),
    ("lettering", "Lettering at risk"),
    ("tent_gaps", "Gaps in diagonal lines"),
    ("thin_lines", "Thin lines"),
    ("low_use", "Low-use colors"),
    ("symmetry", "Symmetry & spacing"),
    ("mapping", "Clear mapping"),
]
CHECK_TITLES = dict(CHECKS)


# ---------------------------------------------------------------------------
# geometry: cell -> source pixels
# ---------------------------------------------------------------------------
def make_geometry(box, nc, nr, bow_x=0.0, bow_y=0.0, mode="rigid"):
    L, T, R, B = [float(v) for v in box]
    return {"mode": mode, "box": [L, T, R, B], "nc": int(nc), "nr": int(nr),
            "px": (R - L) / nc, "py": (B - T) / nr,
            "bow_x": float(bow_x), "bow_y": float(bow_y), "core_inset": CORE_INSET}


def cell_edges(geom):
    """(x1, x2, y1, y2) arrays of shape (nr, nc), float source px. Same math as
    chart_resample.cell_edges_bow (identical at bow=0)."""
    nc, nr = geom["nc"], geom["nr"]
    L, T, R, B = geom["box"]
    px, py = (R - L) / nc, (B - T) / nr
    Wc, Hc = nc * px, nr * py
    r = np.arange(nr)
    c = np.arange(nc)
    ty = ((r + 0.5) * py) / Hc - 0.5
    tx = ((c + 0.5) * px) / Wc - 0.5
    x_shift = geom.get("bow_x", 0.0) * ty
    y_shift = geom.get("bow_y", 0.0) * tx
    x0 = L + c[None, :] * px + x_shift[:, None]
    y0 = T + r[:, None] * py + y_shift[None, :]
    return x0, x0 + px, y0, y0 + py


def rectified_source(img, geom, scale=16):
    """Source art re-sampled so cell (r,c) is exactly a scale x scale tile: a nc*scale x nr*scale image
    that lines up 1:1 with the chart grid. Bow-aware (per-cell tiles). Used for the editor's ghost,
    and the ORIGINAL crops in the review panel. img = PIL RGB image."""
    nc, nr = geom["nc"], geom["nr"]
    W, H = img.size
    if not geom.get("bow_x") and not geom.get("bow_y"):
        L, T, R, B = geom["box"]
        L, T, R, B = max(L, 0), max(T, 0), min(R, W), min(B, H)
        return img.resize((nc * scale, nr * scale), Image.LANCZOS, box=(L, T, R, B))
    out = Image.new("RGB", (nc * scale, nr * scale), (255, 255, 255))
    x1a, x2a, y1a, y2a = cell_edges(geom)
    for r in range(nr):
        for c in range(nc):
            bx = (max(0.0, x1a[r, c]), max(0.0, y1a[r, c]), min(W, x2a[r, c]), min(H, y2a[r, c]))
            if bx[2] - bx[0] < 1 or bx[3] - bx[1] < 1:
                continue
            out.paste(img.resize((scale, scale), Image.LANCZOS, box=bx), (c * scale, r * scale))
    return out


def resolve_source(src_rec, json_path, override=None):
    """Find the source image on disk. Returns Path or None."""
    cands = []
    if override:
        cands.append(Path(override).expanduser())
    if src_rec:
        if src_rec.get("abspath"):
            cands.append(Path(src_rec["abspath"]))
        if src_rec.get("path"):
            p = Path(src_rec["path"])
            # the cells JSON lives in designs/<slug>/cells/; the source art in designs/<slug>/source/
            cands += [json_path.parent / p, json_path.parent / p.name,
                      json_path.parent.parent / "source" / p.name, json_path.parent.parent / p]
    for p in cands:
        if p.exists():
            return p
    return None


def parse_box(s):
    parts = [float(x) for x in str(s).split(",")]
    if len(parts) != 4:
        raise ValueError("box must be L,T,R,B")
    return tuple(parts)


def load_chart_with_source(json_path, source=None, box=None, bow=None, mesh=None, say=print):
    """Shared by needlepoint_check.py and chart_editor.py. Returns (data, img_or_None, geom_or_None, how)
    where how is a plain sentence about where the geometry came from (or why there is none)."""
    json_path = Path(json_path)
    data = json.load(open(json_path))
    nc, nr = data["nc"], data["nr"]
    rec = data.get("source")
    src_path = resolve_source(rec, json_path, source)
    if src_path is None:
        return data, None, None, ("no source image found" + (" (recorded path missing)" if rec else
                                  " (older JSON; pass --source IMG --box L,T,R,B)"))
    img = Image.open(src_path).convert("RGB")
    rec_geom = (rec or {}).get("geometry")
    if box is not None:
        b = parse_box(box) if isinstance(box, str) else tuple(box)
        bx, by = (bow or (0.0, 0.0))
        geom = make_geometry(b, nc, nr, bx, by)
        how = f"box {b} given on the command line; grid {nc}x{nr} from the JSON"
    elif rec_geom and rec_geom.get("box"):
        b = rec_geom["box"]
        same = int(rec_geom.get("nc", nc)) == nc and int(rec_geom.get("nr", nr)) == nr
        bx, by = (rec_geom.get("bow_x", 0.0), rec_geom.get("bow_y", 0.0)) if same else (0.0, 0.0)
        geom = make_geometry(b, nc, nr, bx, by, rec_geom.get("mode", "rigid"))
        how = "geometry recorded by chart_resample.py" + ("" if same else
              f" (JSON grid {nc}x{nr} differs from the recorded {rec_geom.get('nc')}x{rec_geom.get('nr')}: "
              f"same box, bow dropped)")
        if rec_geom.get("photo_prepped"):
            how += " [on the photo-prepped image]"
    else:
        # fallback: whole image
        W, H = img.size
        try:
            from tools.chart_resample import detect_chart_box
            b = tuple(float(v) for v in detect_chart_box(np.array(img)))
            how = (f"FALLBACK: no geometry in the JSON and no --box; guessed the chart box {tuple(round(v) for v in b)} "
                   f"with chart_resample.detect_chart_box. Findings are only as good as that guess -- "
                   f"pass --box L,T,R,B to pin it")
        except Exception:
            b = (0.0, 0.0, float(W), float(H))
            how = ("FALLBACK: no geometry in the JSON and no --box; using the whole image as the box. "
                   "Findings are only as good as that guess -- pass --box L,T,R,B to pin it")
        geom = make_geometry(b, nc, nr)
        geom["fallback"] = True
    return data, img, geom, how


# ---------------------------------------------------------------------------
# per-cell source statistics
# ---------------------------------------------------------------------------
def _rect(x1, x2, y1, y2, inset, W, H, min_inset_px):
    w, h = x2 - x1, y2 - y1
    mx = max(min_inset_px, int(round(w * inset)))
    my = max(min_inset_px, int(round(h * inset)))
    xa, xb = int(x1) + mx, max(int(x2) - mx, int(x1) + mx + 1)
    ya, yb = int(y1) + my, max(int(y2) - my, int(y1) + my + 1)
    xa, ya = max(0, min(xa, W - 1)), max(0, min(ya, H - 1))
    xb, yb = max(xa + 1, min(xb, W)), max(ya + 1, min(yb, H))
    return xa, xb, ya, yb


class SourceStats:
    """For every cell: median Lab of its source core, dE2000 core->each palette color, the fraction of core
    pixels whose nearest palette color is each color (the same vote chart_resample classifies on), and
    the whole-cell lowest-quartile L / Lab (for tiny dark details)."""

    def __init__(self, img, geom, palette_rgb):
        arr = np.asarray(img)
        H, W = arr.shape[:2]
        nr, nc = geom["nr"], geom["nc"]
        K = len(palette_rgb)
        self.nr, self.nc, self.K = nr, nc, K
        self.pal_lab = srgb_to_lab(np.asarray(palette_rgb, dtype=float))
        x1a, x2a, y1a, y2a = cell_edges(geom)
        self.med_lab = np.zeros((nr, nc, 3))
        self.core_de = np.zeros((nr, nc, K))
        self.frac = np.zeros((nr, nc, K))
        self.core_px = np.zeros((nr, nc), dtype=int)
        self.dark_L = np.zeros((nr, nc))          # mean L of the darkest tenth of the whole cell
        self.dark_lab = np.zeros((nr, nc, 3))
        self.dark_cover = np.zeros((nr, nc))      # fraction of whole-cell px within 12 L* of dark_L
        self.med_L_full = np.zeros((nr, nc))
        self.L_sorted = [[None] * nc for _ in range(nr)]
        for r in range(nr):
            for c in range(nc):
                fx1, fx2, fy1, fy2 = _rect(x1a[r, c], x2a[r, c], y1a[r, c], y2a[r, c], FULL_INSET, W, H, 0)
                cx1, cx2, cy1, cy2 = _rect(x1a[r, c], x2a[r, c], y1a[r, c], y2a[r, c], CORE_INSET, W, H, 1)
                full = srgb_to_lab(arr[fy1:fy2, fx1:fx2].reshape(-1, 3))
                core = srgb_to_lab(arr[cy1:cy2, cx1:cx2].reshape(-1, 3))
                med = np.median(core, axis=0)
                self.med_lab[r, c] = med
                self.core_px[r, c] = len(core)
                self.core_de[r, c] = de2000(med[None, :], self.pal_lab)
                d = de2000(core[:, None, :], self.pal_lab[None, :, :])
                self.frac[r, c] = np.bincount(d.argmin(axis=1), minlength=K) / len(core)
                order = np.argsort(full[:, 0])
                self.L_sorted[r][c] = np.sort(full[:, 0]).astype(np.float32)
                q = full[order[:max(1, len(full) // 10)]]
                self.dark_lab[r, c] = q.mean(axis=0)
                self.dark_L[r, c] = q[:, 0].mean()
                self.dark_cover[r, c] = float(np.mean(full[:, 0] <= self.dark_L[r, c] + 12))
                self.med_L_full[r, c] = np.median(full[:, 0])


# ---------------------------------------------------------------------------
# helpers on the chart
# ---------------------------------------------------------------------------
def neighbors8(cells):
    nr, nc = cells.shape
    p = np.pad(cells, 1, constant_values=-1)
    out = []
    for dr in (-1, 0, 1):
        for dc in (-1, 0, 1):
            if dr == 0 and dc == 0:
                continue
            out.append(p[1 + dr:1 + dr + nr, 1 + dc:1 + dc + nc])
    return np.stack(out, axis=-1)


def thin_cells(m):
    """Cells of boolean grid m that are NOT part of any 2x2 block of m: the 1-stitch-wide strokes (shared by thin_lines and lettering)."""
    nr, nc = m.shape
    thick = np.zeros_like(m)
    q = np.pad(m, 1)
    blk = q[:-1, :-1] & q[:-1, 1:] & q[1:, :-1] & q[1:, 1:]      # (nr+1, nc+1): block with corner (i,j)
    for dr in (0, 1):
        for dc in (0, 1):
            thick |= blk[dr:dr + nr, dc:dc + nc]
    return m & ~thick


def rc1(r, c):
    return f"row {r + 1}, col {c + 1}"


def region_text(cells_rc):
    rs = [r for r, _ in cells_rc]
    cs = [c for _, c in cells_rc]
    if len(cells_rc) == 1:
        return rc1(rs[0], cs[0])
    return f"rows {min(rs) + 1}-{max(rs) + 1}, cols {min(cs) + 1}-{max(cs) + 1}"


def pct(x):
    return f"{100 * x:.0f}%"


def verdict_for(f):
    """The default decision shown with a finding, in plain English (Chart Studio-style "Keep current" + why)."""
    t, chk, has = f["tier"], f["check"], bool(f.get("proposed")) and any(p is not None for p in f["proposed"])
    if t == "recommended" and chk == "tent_gaps":
        return {"choice": "change", "text": "Recommended: add the connecting stitch.",
                "reason": "Tent stitches all slant /, so two stitches touching only at a \\ corner leave a visible gap once "
                          "stitched (the chart hides it). Nothing changes until you click Apply."}
    if t == "recommended" and chk == "symmetry":
        return {"choice": "change", "text": "Suggested: apply this change to even out the spacing.",
                "reason": "A craft rule, not something the original backs (no source is compared). You decide each one; "
                          "nothing changes until you click Apply."}
    if t == "recommended":
        return {"choice": "change", "text": "Recommended: apply this change.",
                "reason": "The original clearly supports it. Nothing changes until you click Apply."}
    if t == "fine":
        return {"choice": "keep", "text": "Keep current.", "reason": "The original supports it, so it was left as it is."}
    reasons = {
        "close_colors": ("The original does not support replacing either color everywhere. Preview a merge only if the "
                         "whole design still matches the original." if not has else
                         "The original matches either color about equally here, so a merge is optional. Different threads "
                         "may be a deliberate shade."),
        "isolated_marks": "The original does not clearly back a change. Keep a deliberate cheek, eye or accent.",
        "tent_gaps": "Tent stitches slant one way (/), so this corner will stitch as a gap. Keep it only if the gap is meant.",
        "thin_lines": "A thin line can be real. Keep it unless the original shows something else there.",
        "lettering": ("Optional. One-stitch letters can get lost when stitched. Keep them if you like the fine look; or thicken "
                      "them to 2 stitches, or drop the lettering. Nothing changes until you click one."),
        "low_use": "A rarely used color can be a deliberate accent. Preview a merge only if you want fewer threads.",
        "symmetry": "A craft rule, not something the original backs. Off-by-one spacing is what makes hand-painted work look sloppy, "
                    "but it can be deliberate. Keep it if you meant it.",
        "image_detail": "Small details may be soft. Check them against the original.",
        "mapping": "Housekeeping only; nothing in the stitches changes.",
    }
    return {"choice": "keep", "text": "Keep current.",
            "reason": reasons.get(chk, "The original does not clearly contradict the chart here.")}


def _runs(rows):
    """Sorted row numbers -> [(first, last), ...] of consecutive runs."""
    rows, out = sorted(rows), []
    for r in rows:
        if out and r == out[-1][1] + 1:
            out[-1][1] = r
        else:
            out.append([r, r])
    return [tuple(x) for x in out]


class Checker:
    def __init__(self, data, img, geom, mesh=None, size_in=None, how=""):
        self.data = data
        self.palette = data["palette"]
        self.pal_rgb = np.array([p["rgb"] for p in self.palette], dtype=float)
        self.K = len(self.palette)
        self.nc, self.nr = data["nc"], data["nr"]
        self.mesh = mesh or data.get("mesh")
        self.size_in = size_in
        self.geom = geom
        self.how = how
        self.findings = []
        self.confirmed = []
        self.stats = None
        self.pal_lab = srgb_to_lab(self.pal_rgb)
        try:
            self.cells = np.array(data["cells"], dtype=int).reshape(self.nr, self.nc)
            self.cells_ok = True
        except Exception:
            self.cells = None
            self.cells_ok = False
        if img is not None and geom is not None and self.cells_ok:
            self.stats = SourceStats(img, geom, self.pal_rgb)
        self.bare = np.array([bool(np.all(rgb >= BARE_MIN)) for rgb in self.pal_rgb])
        self.counter = {}
        self.claimed = set()
        self.lettering_mask = np.zeros((self.nr, self.nc), bool)
        self.agreement = None

    # -- plumbing ----------------------------------------------------------
    def name(self, i):
        return self.palette[i]["name"]

    def add(self, check, action, cells, proposed, evidence, message, tier=None):
        """tier: "recommended" (the source clearly supports a change: the maker decides each one),
        "inspect" (optional, no source-backed change: browse if curious) or "fine" (checked and left as is).
        Default: ok -> fine, propose -> recommended, review -> inspect."""
        if tier is None:
            tier = {"ok": "fine", "propose": "recommended", "review": "inspect"}[action]
        n = self.counter.get(check, 0) + 1
        self.counter[check] = n
        cells = [(int(r), int(c)) for r, c in cells]
        f = {
            "id": f"{check}-{n:03d}",
            "check": check,
            "check_title": CHECK_TITLES[check],
            "action": action,
            "tier": tier,
            "cells": [[r, c] for r, c in cells],
            "current": [int(self.cells[r, c]) for r, c in cells] if self.cells_ok else [],
            "current_names": [self.name(int(self.cells[r, c])) for r, c in cells] if self.cells_ok else [],
            "proposed": None if proposed is None else [None if p is None else int(p) for p in proposed],
            "proposed_names": None if proposed is None else [None if p is None else self.name(int(p)) for p in proposed],
            "evidence": evidence,
            "message": message,
        }
        f["verdict"] = verdict_for(f)
        if check in ("isolated_marks", "missing_paint", "lost_dark"):
            self.claimed.update(cells)
        (self.confirmed if action == "ok" else self.findings).append(f)
        return f

    def bgname(self, i):
        """A color as a BACKGROUND reads in plain English: bare / white canvas is just 'white'."""
        return "white" if self.bare[i] else self.name(i)

    def src_line(self, r, c, k):
        s = self.stats
        return f"{pct(s.frac[r, c, k])} of its source core reads as {self.name(k)} (dE {s.core_de[r, c, k]:.1f})"

    # -- 1 -----------------------------------------------------------------
    def check_image_detail(self):
        g = self.geom
        if g is None:
            self.add("image_detail", "review", [], None, {},
                     "No source image/geometry, so image detail can't be measured. " + self.how)
            return
        L, T, R, B = g["box"]
        bw, bh = R - L, B - T
        nc, nr = self.nc, self.nr
        tgt_nc, tgt_nr = nc, nr
        if self.size_in and self.mesh:
            tgt_nc = self.size_in * self.mesh
            tgt_nr = tgt_nc * nr / nc
        ppx, ppy = bw / tgt_nc, bh / tgt_nr
        size_w = tgt_nc / self.mesh if self.mesh else None
        ev = {"source_px_per_stitch_x": round(ppx, 2), "source_px_per_stitch_y": round(ppy, 2),
              "target_stitches_wide": round(tgt_nc, 1), "target_stitches_high": round(tgt_nr, 1),
              "box_px": [round(bw, 1), round(bh, 1)], "min_ok": MIN_PX_PER_STITCH, "mesh": self.mesh,
              "target_width_in": None if size_w is None else round(size_w, 2)}
        lo = min(ppx, ppy)
        where = (f"{tgt_nc:.0f}x{tgt_nr:.0f} stitches" + (f" ({size_w:.1f} in on {self.mesh} mesh)" if size_w else ""))
        if lo < MIN_PX_PER_STITCH:
            self.add("image_detail", "review", [], None, ev,
                     f"Only {lo:.1f} source pixels per stitch at {where}; under {MIN_PX_PER_STITCH:.0f} the artwork "
                     f"can't really describe one stitch, so small details (eyes, thin lines) are guesses.", tier="recommended")
        elif lo < LOW_PX_PER_STITCH:
            self.add("image_detail", "review", [], None, ev,
                     f"{lo:.1f} source pixels per stitch at {where}: enough, but tight. Fine details may be soft.")
        else:
            self.add("image_detail", "ok", [], None, ev,
                     f"{lo:.1f} source pixels per stitch at {where}: plenty of detail.")

    # -- 2 -----------------------------------------------------------------
    def check_wrong_color(self):
        s, cells = self.stats, self.cells
        pairs = {}
        for r in range(self.nr):
            for c in range(self.nc):
                if (r, c) in self.claimed:
                    continue
                cur = cells[r, c]
                fr = s.frac[r, c]
                best = int(fr.argmax())
                if best == cur:
                    continue
                if (fr[cur] <= SUPPORT_WEAK and fr[best] >= SUPPORT_STRONG
                        and s.core_de[r, c, cur] >= DE_POOR and s.core_de[r, c, best] <= DE_GOOD):
                    pairs.setdefault((int(cur), best), []).append((r, c))
        for (cur, best), cl in sorted(pairs.items()):
            m = np.zeros((self.nr, self.nc), dtype=bool)
            for r, c in cl:
                m[r, c] = True
            lab, n = ndimage.label(m, structure=np.ones((3, 3)))
            for k in range(1, n + 1):
                comp = [(int(r), int(c)) for r, c in zip(*np.where(lab == k))]
                sup_c = np.array([s.frac[r, c, cur] for r, c in comp])
                sup_b = np.array([s.frac[r, c, best] for r, c in comp])
                de_c = np.array([s.core_de[r, c, cur] for r, c in comp])
                de_b = np.array([s.core_de[r, c, best] for r, c in comp])
                ev = {"support_current_mean": round(float(sup_c.mean()), 3),
                      "support_proposed_mean": round(float(sup_b.mean()), 3),
                      "de_current_mean": round(float(de_c.mean()), 2),
                      "de_proposed_mean": round(float(de_b.mean()), 2), "cells": len(comp)}
                if len(comp) == 1:
                    r, c = comp[0]
                    msg = (f"{rc1(r, c)} is {self.name(cur)} but {pct(sup_b[0])} of its source core reads as "
                           f"{self.name(best)} (dE {de_b[0]:.1f} vs {de_c[0]:.1f} for {self.name(cur)}).")
                else:
                    msg = (f"{len(comp)} stitches ({region_text(comp)}) are {self.name(cur)}, but their source cores "
                           f"read as {self.name(best)} ({pct(float(sup_b.mean()))} on average, dE {de_b.mean():.1f} "
                           f"vs {de_c.mean():.1f} for {self.name(cur)}).")
                self.add("wrong_color", "propose", comp, [best] * len(comp), ev, msg)

    # -- 3 -----------------------------------------------------------------
    def check_isolated(self):
        s, cells = self.stats, self.cells
        nb = neighbors8(cells)
        for r in range(self.nr):
            for c in range(self.nc):
                cur = cells[r, c]
                if (nb[r, c] == cur).any() or (r, c) in self.claimed:
                    continue
                around = nb[r, c][nb[r, c] >= 0]
                if len(around) == 0:
                    continue
                maj = int(np.bincount(around, minlength=self.K).argmax())
                maj_n = int((around == maj).sum())
                ev = {"neighbor_majority": self.name(maj), "neighbors_same_majority": maj_n,
                      "neighbors_total": int(len(around))}
                if s is None:
                    self.add("isolated_marks", "review", [(r, c)], None, ev,
                             f"{rc1(r, c)} is a single {self.name(cur)} stitch with no source to compare against.")
                    continue
                fcur, fmaj = float(s.frac[r, c, cur]), float(s.frac[r, c, maj])
                ev.update({"support_current": round(fcur, 3), "support_neighbor_majority": round(fmaj, 3),
                           "de_current": round(float(s.core_de[r, c, cur]), 2),
                           "de_neighbor_majority": round(float(s.core_de[r, c, maj]), 2)})
                if fcur >= SUPPORT_STRONG and s.core_de[r, c, cur] <= DE_GOOD + 2:
                    ev["strength"] = "strong"
                    self.add("isolated_marks", "ok", [(r, c)], None, ev,
                             f"{rc1(r, c)}: lone {self.name(cur)} stitch KEPT. {pct(fcur)} of its source core is "
                             f"{self.name(cur)}, so it is real (eye, dot, accent), not a speck.")
                elif int(s.frac[r, c].argmax()) == cur and fcur >= WEAK_KEEP:
                    ev["strength"] = "weak"
                    self.add("isolated_marks", "ok", [(r, c)], None, ev,
                             f"{rc1(r, c)}: lone {self.name(cur)} stitch kept (weaker evidence). It is the best match "
                             f"for its source core ({pct(fcur)}), though not a clean one.")
                elif fmaj >= 0.40 and fmaj > fcur:
                    self.add("isolated_marks", "propose", [(r, c)], [maj], ev,
                             f"{rc1(r, c)} is a lone {self.name(cur)} stitch, but only {pct(fcur)} of its source core "
                             f"is {self.name(cur)}; {pct(fmaj)} reads as {self.name(maj)} like most neighbors "
                             f"({maj_n} of {len(around)}).")
                else:
                    self.add("isolated_marks", "review", [(r, c)], None, ev,
                             f"{rc1(r, c)} is a lone {self.name(cur)} stitch and the source does not clearly back it "
                             f"({pct(fcur)} {self.name(cur)}) or its neighbors ({pct(fmaj)} {self.name(maj)}). Look at the original.")

    # -- 4 -----------------------------------------------------------------
    def check_missing_paint(self):
        if not self.bare.any():
            return
        s, cells = self.stats, self.cells
        nb = neighbors8(cells)
        bare_idx = np.where(self.bare)[0]
        for r in range(self.nr):
            for c in range(self.nc):
                cur = cells[r, c]
                if not self.bare[cur]:
                    continue
                around = nb[r, c]
                painted = [int(v) for v in around if v >= 0 and not self.bare[v]]
                if len(painted) < 6:
                    continue
                fr = s.frac[r, c].copy()
                bare_frac = float(fr[bare_idx].sum())
                fr_paint = fr.copy()
                fr_paint[bare_idx] = 0
                best = int(fr_paint.argmax())
                if (bare_frac <= 0.40 and fr[best] >= SUPPORT_STRONG and s.core_de[r, c, best] <= DE_GOOD
                        and s.core_de[r, c, cur] >= DE_POOR):
                    ev = {"bare_support": round(bare_frac, 3), "support_proposed": round(float(fr[best]), 3),
                          "de_current": round(float(s.core_de[r, c, cur]), 2),
                          "de_proposed": round(float(s.core_de[r, c, best]), 2),
                          "painted_neighbors": len(painted)}
                    self.add("missing_paint", "propose", [(r, c)], [best], ev,
                             f"{rc1(r, c)} is bare canvas inside color ({len(painted)} of 8 neighbors painted) but its "
                             f"source core shows {self.name(best)} ({pct(fr[best])}, dE {s.core_de[r, c, best]:.1f}).")

    # -- 5 -----------------------------------------------------------------
    def check_lost_dark(self):
        s, cells = self.stats, self.cells
        nr, nc = self.nr, self.nc
        pal_L = self.pal_lab[:, 0]
        cell_L = pal_L[cells]
        src_L = s.med_L_full
        pm = np.pad(s.dark_L, 1, mode="edge")      # neighbors judged by THEIR darkest pixels, so a drawn
                                                   # gridline or a longer dark line never reads as 'light around'
        # 5x5 ring median of SOURCE cell lightness, excluding the center 3x3
        ring = np.zeros((nr, nc))
        p2 = np.pad(src_L, 2, mode="edge")
        for r in range(nr):
            for c in range(nc):
                blk = p2[r:r + 5, c:c + 5].copy()
                vals = np.concatenate([blk[0], blk[4], blk[1:4, 0], blk[1:4, 4]])
                ring[r, c] = np.median(vals)
        # light 4-neighbors in the source
        light = np.zeros((nr, nc), dtype=int)
        for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            nbr = pm[1 + dr:1 + dr + nr, 1 + dc:1 + dc + nc]
            light += (nbr - s.dark_L >= DARK_DROP * 0.8).astype(int)
        mass = np.zeros((nr, nc))
        for r in range(nr):
            for c in range(nc):
                if ring[r, c] - s.dark_L[r, c] >= DARK_DROP:
                    ls = s.L_sorted[r][c]
                    mass[r, c] = float(np.searchsorted(ls, ring[r, c] - DARK_DROP, side="right")) / len(ls)
        cand = ((ring - s.dark_L >= DARK_DROP) & (cell_L - s.dark_L >= DARK_LIGHTER)
                & (light >= 3) & (mass >= DARK_MIN_MASS))
        for (r, c) in self.claimed:
            cand[r, c] = False
        # A dark patch that merely continues a dark chart cell the source SUPPORTS (the edge of a wheel, the other
        # half of a pupil that straddles two stitches) is not a lost detail: the chart already carries it.
        for r in range(nr):
            for c in range(nc):
                if not cand[r, c]:
                    continue
                for dr in (-1, 0, 1):
                    for dc in (-1, 0, 1):
                        rr, cc = r + dr, c + dc
                        if (dr or dc) and 0 <= rr < nr and 0 <= cc < nc:
                            if (cell_L[rr, cc] <= s.dark_L[r, c] + 15 and s.frac[rr, cc, cells[rr, cc]] >= 0.5):
                                cand[r, c] = False
        lab, n = ndimage.label(cand, structure=np.ones((3, 3)))
        for k in range(1, n + 1):
            rs, cs = np.where(lab == k)
            if len(rs) > DARK_MAX_BLOB:
                continue
            mx = max(mass[r, c] for r, c in zip(rs, cs))
            cl, props = [], []
            for r, c in zip(rs, cs):
                r, c = int(r), int(c)
                if mass[r, c] < max(DARK_MIN_MASS, 0.5 * mx):
                    continue          # the feature mostly sits in a neighbor cell; leave this one
                dl = s.dark_lab[r, c]
                d = de2000(dl[None, :], self.pal_lab)
                ok = np.where(d <= 12.0)[0]
                if len(ok) == 0:
                    continue
                tgt = int(ok[np.argmin(pal_L[ok])])       # darkest supported palette color
                if tgt == cells[r, c] or pal_L[tgt] >= cell_L[r, c] - 3:
                    continue
                cl.append((r, c))
                props.append(tgt)
            if not cl:
                continue
            ev = {"dark_L": [round(float(s.dark_L[r, c]), 1) for r, c in cl],
                  "surround_L": [round(float(ring[r, c]), 1) for r, c in cl],
                  "chart_L": [round(float(cell_L[r, c]), 1) for r, c in cl],
                  "dark_share_of_cell": [round(float(mass[r, c]), 2) for r, c in cl]}
            r0, c0 = cl[0]
            self.add("lost_dark", "propose", cl, props, ev,
                     f"Small dark feature at {region_text(cl)}: the source is dark (L {s.dark_L[r0, c0]:.0f}, "
                     f"{pct(mass[r0, c0])} of the stitch) against surroundings at L {ring[r0, c0]:.0f}, but the chart "
                     f"shows {self.name(cells[r0, c0])} (L {cell_L[r0, c0]:.0f}). Darkest supported color: "
                     f"{self.name(props[0])}.")

    # -- 6 -----------------------------------------------------------------
    def check_close_colors(self):
        """Close colors that touch, one finding per LOCATION (connected area of the minority color that touches
        the other). A merge is proposed only when the source cores there match the majority color about as well
        as their own; it is a RECOMMENDED change only if both colors resolve to the same DMC floss (they would
        stitch as one thread anyway), otherwise an optional inspection. Previews of a whole-design or
        this-area merge are offered by the editor."""
        s, cells = self.stats, self.cells
        counts = np.bincount(cells.ravel(), minlength=self.K)
        touch = set()
        for a, b in ((cells[:, :-1], cells[:, 1:]), (cells[:-1, :], cells[1:, :])):
            m = a != b
            for i, j in zip(a[m].tolist(), b[m].tolist()):
                touch.add((min(i, j), max(i, j)))
        dmc = [((p.get("dmc") or {}).get("num")) for p in self.palette]
        for i in range(self.K):
            for j in range(i + 1, self.K):
                if (i, j) not in touch or counts[i] == 0 or counts[j] == 0:
                    continue
                d = float(de2000(self.pal_lab[i][None, :], self.pal_lab[j][None, :])[0])
                if d >= CLOSE_DE:
                    continue
                mino, majo = (i, j) if counts[i] <= counts[j] else (j, i)
                same_dmc = dmc[i] is not None and dmc[i] == dmc[j]
                tail = f" Both map to DMC {dmc[i]}." if same_dmc else ""
                mmask = cells == mino
                if same_dmc and s is not None:
                    # one thread either way: a single whole-design finding instead of one per location
                    cl = [(int(r), int(c)) for r, c in zip(*np.where(mmask))]
                    de_min = np.array([s.core_de[r, c, mino] for r, c in cl])
                    de_maj = np.array([s.core_de[r, c, majo] for r, c in cl])
                    gap = float(de_maj.mean() - de_min.mean())
                    share = float(np.mean(de_maj <= de_min + MERGE_SLACK_DE))
                    if gap <= MERGE_SLACK_DE and share >= 0.6:
                        ev = {"pair": [self.name(mino), self.name(majo)], "pair_idx": [int(mino), int(majo)],
                              "dE2000": round(d, 2), "whole_design_stitches": [int(counts[mino]), int(counts[majo])],
                              "area_stitches": len(cl), "same_dmc_floss": dmc[i],
                              "mean_de_own": round(float(de_min.mean()), 2),
                              "mean_de_if_merged": round(float(de_maj.mean()), 2),
                              "share_cells_ok_if_merged": round(share, 2)}
                        self.add("close_colors", "propose", cl, [majo] * len(cl), ev,
                                 f"{self.name(mino)} ({counts[mino]} st) and {self.name(majo)} ({counts[majo]} st) touch, "
                                 f"are only dE {d:.1f} apart and both resolve to DMC {dmc[i]}: one thread either way. "
                                 f"The source matches {self.name(majo)} almost as well (mean dE {de_maj.mean():.1f} vs "
                                 f"{de_min.mean():.1f}), so merging {self.name(mino)} into it drops a color for free.",
                                 tier="recommended")
                        continue
                lab, n = ndimage.label(mmask, structure=np.ones((3, 3)))
                jmask = ndimage.binary_dilation(cells == majo, structure=np.array([[0, 1, 0], [1, 1, 1], [0, 1, 0]]))
                kept_cells, kept_areas, de_own_all, de_maj_all = [], 0, [], []
                for k in range(1, n + 1):
                    comp = lab == k
                    if not (comp & jmask).any():
                        continue                       # this blob of the minority color never touches the other
                    cl = [(int(r), int(c)) for r, c in zip(*np.where(comp))]
                    ev = {"pair": [self.name(mino), self.name(majo)], "pair_idx": [int(mino), int(majo)],
                          "dE2000": round(d, 2), "whole_design_stitches": [int(counts[mino]), int(counts[majo])],
                          "area_stitches": len(cl), "same_dmc_floss": dmc[i] if same_dmc else None}
                    where = region_text(cl)
                    if s is None:
                        self.add("close_colors", "review", cl, None, ev,
                                 f"{self.name(mino)} and {self.name(majo)} touch at {where} and are only dE {d:.1f} apart "
                                 f"({counts[mino]} vs {counts[majo]} stitches in the design); no source to compare.{tail}")
                        continue
                    de_min = np.array([s.core_de[r, c, mino] for r, c in cl])
                    de_maj = np.array([s.core_de[r, c, majo] for r, c in cl])
                    gap = float(de_maj.mean() - de_min.mean())
                    share = float(np.mean(de_maj <= de_min + MERGE_SLACK_DE))
                    ev.update({"mean_de_own": round(float(de_min.mean()), 2),
                               "mean_de_if_merged": round(float(de_maj.mean()), 2),
                               "share_cells_ok_if_merged": round(share, 2)})
                    if gap <= MERGE_SLACK_DE and share >= 0.6:
                        self.add("close_colors", "propose", cl, [majo] * len(cl), ev,
                                 f"{len(cl)} {self.name(mino)} stitch(es) at {where} touch {self.name(majo)} (dE {d:.1f}; "
                                 f"{counts[mino]} vs {counts[majo]} in the design). The source matches {self.name(majo)} "
                                 f"almost as well here (mean dE {de_maj.mean():.1f} vs {de_min.mean():.1f}), so a merge "
                                 f"would hold up.{tail}", tier="inspect")
                    else:
                        kept_cells += cl; kept_areas += 1
                        de_own_all += list(de_min); de_maj_all += list(de_maj)
                if kept_cells:
                    # the source clearly shows the difference everywhere else: ONE optional inspection per pair
                    ev = {"pair": [self.name(mino), self.name(majo)], "pair_idx": [int(mino), int(majo)],
                          "dE2000": round(d, 2), "whole_design_stitches": [int(counts[mino]), int(counts[majo])],
                          "touching_areas": kept_areas, "area_stitches": len(kept_cells),
                          "same_dmc_floss": dmc[i] if same_dmc else None,
                          "mean_de_own": round(float(np.mean(de_own_all)), 2),
                          "mean_de_if_merged": round(float(np.mean(de_maj_all)), 2)}
                    self.add("close_colors", "review", kept_cells, None, ev,
                             f"{self.name(mino)} and {self.name(majo)} touch at {kept_areas} place(s) and are only dE {d:.1f} "
                             f"apart, but the source really shows the difference (mean dE {np.mean(de_own_all):.1f} own vs "
                             f"{np.mean(de_maj_all):.1f} if merged). Both are kept.{tail}", tier="inspect")

    # -- 6b ----------------------------------------------------------------
    def check_lettering(self):
        """Text-like clusters of strokes one stitch wide on a contrasting background: the likeliest thing to get lost when
        stitched. A CLUSTER = >= LETTER_MIN_GLYPHS separate letter-sized marks (each a connected run of one palette color,
        at most LETTER_GLYPH_MAX stitches either way: a longer run is an outline or a bar) lying within a few stitches of
        each other, where >= LETTER_THIN_SHARE of the stitches are 1 wide, and every color around the cluster contrasts
        with the strokes (dE2000 >= LETTER_CONTRAST_DE). A row of equal tall 1-wide bars is a barcode, not text.
        It is an OPTIONAL inspection (the source never asks for a thicker letter, so no source-backed change exists) with two
        alternative one-click fixes: (a) thicken to 2 stitches wide, growing into BACKGROUND stitches only (never over another
        feature, never joining two letters); (b) drop the lettering (fill with the surrounding color). Neither is applied by itself.
        The strokes it covers are NOT also listed as thin lines."""
        cells, nr, nc, K = self.cells, self.nr, self.nc, self.K
        s = self.stats
        # background regions big enough to grow into (a color that forms a real area, not another feature)
        region_ok = np.zeros((nr, nc), bool)
        for b in range(K):
            lb, nb_ = ndimage.label(cells == b)
            if nb_:
                size = ndimage.sum(np.ones_like(lb), lb, range(1, nb_ + 1))
                region_ok |= np.isin(lb, 1 + np.nonzero(size >= LETTER_REGION_MIN)[0])
        sq = np.ones((3, 3), bool)
        for k in range(K):
            if self.bare[k]:
                continue
            m = cells == k
            if m.sum() < LETTER_MIN_THIN:
                continue
            thin = thin_cells(m)
            lab, n = ndimage.label(m, structure=sq)
            objs = ndimage.find_objects(lab)
            glyph = np.zeros(n + 1, bool)
            dims, ctr = {}, {}
            for i, sl in enumerate(objs, start=1):
                h, w = sl[0].stop - sl[0].start, sl[1].stop - sl[1].start
                if max(h, w) <= LETTER_GLYPH_MAX and max(h, w) >= LETTER_GLYPH_MIN and (lab[sl] == i).sum() >= 3:
                    glyph[i] = True
                    dims[i] = (h, w)
                    ctr[i] = ((sl[0].start + sl[0].stop - 1) / 2.0, (sl[1].start + sl[1].stop - 1) / 2.0)
            # a BARCODE (a row of tall, narrow bars that start on the same row) is not lettering: its bars never become letters,
            # so the numerals printed under it are judged on their own
            for vertical in (True, False):
                bar = [i for i in dims if (dims[i][0] >= 5 and dims[i][1] <= 2 if vertical else dims[i][1] >= 5 and dims[i][0] <= 2)]
                if len(bar) >= 5:
                    starts = {}
                    for i in bar:
                        sl = objs[i - 1]
                        starts.setdefault(sl[0].start if vertical else sl[1].start, []).append(i)
                    for st in starts:
                        near_st = [i for t in range(st - 1, st + 2) for i in starts.get(t, [])]
                        if len(set(near_st)) >= 5:
                            for i in set(near_st):
                                glyph[i] = False
            if glyph.sum() < LETTER_MIN_GLYPHS:
                continue
            gmask = glyph[lab]
            sizes = np.bincount(lab.ravel(), minlength=n + 1)
            small = (sizes[lab] < 3) & m
            near = ndimage.binary_dilation(gmask, structure=sq, iterations=LETTER_GAP)
            grp, ng = ndimage.label(near, structure=sq)
            for gi in range(1, ng + 1):
                members = np.unique(lab[(grp == gi) & gmask])
                members = [int(i) for i in members if i and glyph[i]]
                if len(members) < LETTER_MIN_GLYPHS:
                    continue
                gcells = np.isin(lab, members)
                gcells |= small & (grp == gi)                  # loose fragments of the same lettering (a 1-2 stitch crumb of a digit)
                thin_g = thin & gcells
                at_risk = thin_g.sum() >= LETTER_MIN_THIN and thin_g.sum() / gcells.sum() >= LETTER_THIN_SHARE
                # text is a ROW (or column) of marks of about one size: centers on a line, sizes alike (a pair of glasses, two ears
                # and a nose in one color are not letters)
                big = np.array([max(dims[i]) for i in members], float)
                medsz = float(np.median(big))
                if np.mean((big >= 0.4 * medsz) & (big <= 2.5 * medsz)) < 0.7:
                    continue
                cy = np.array([ctr[i][0] for i in members])
                cx = np.array([ctr[i][1] for i in members])
                if not (np.abs(cy - np.median(cy)).max() <= 0.6 * medsz or np.abs(cx - np.median(cx)).max() <= 0.6 * medsz):
                    continue
                # contrasting background all round
                ring = ndimage.binary_dilation(gcells, structure=sq, iterations=2) & ~gcells
                rc = cells[ring]
                if rc.size == 0:
                    continue
                share = np.bincount(rc, minlength=K) / rc.size
                bg = [b for b in range(K) if b != k and share[b] >= LETTER_BG_SHARE]
                if not bg or sum(share[b] for b in bg) < 0.70:
                    continue
                if any(float(de2000(self.pal_lab[k], self.pal_lab[b])) < LETTER_CONTRAST_DE for b in bg):
                    continue
                # a word clipped by another dark feature is judged by what is left; strokes already claimed elsewhere are skipped
                gcl = [(int(r), int(c)) for r, c in zip(*np.where(gcells))]
                if any(cc in self.claimed for cc in gcl) and sum(cc in self.claimed for cc in gcl) > 0.5 * len(gcl):
                    continue
                if at_risk:
                    self._lettering_finding(k, gcells, thin_g, lab, members, bg, share, region_ok, dims)
                else:
                    # text-like but sturdy: say so ("checked and left as is") and keep its few thin stitches out of thin_lines
                    self.lettering_mask |= gcells
                    gcl = [(int(r), int(c)) for r, c in zip(*np.where(gcells))]
                    self.add("lettering", "ok", gcl, None,
                             {"color": self.name(k), "letters": len(members), "stroke_stitches": len(gcl),
                              "one_wide_stitches": int(thin_g.sum()), "one_wide_share": round(float(thin_g.sum()) / len(gcl), 3),
                              "background": [self.bgname(b) for b in bg]},
                             f"Lettering checked: {len(members)} letter-like marks in {self.name(k)} ({region_text(gcl)}), only "
                             f"{pct(float(thin_g.sum()) / len(gcl))} of their stitches one stitch wide, so they are sturdy enough to stitch. Left as is.")

    def _lettering_finding(self, k, gcells, thin_g, lab, members, bg, share, region_ok, dims):
        cells, nr, nc, K, s = self.cells, self.nr, self.nc, self.K, self.stats
        self.lettering_mask |= gcells
        gcl = [(int(r), int(c)) for r, c in zip(*np.where(gcells))]
        bgset = set(bg)
        # (a) thicken: every 1-wide stroke stitch grows one stitch sideways (a vertical stroke right, else left; a horizontal one
        # down, else up), only into BACKGROUND stitches of a real area, never next to ANOTHER letter's stroke (no fused letters)
        grown = {}
        cid = np.where(gcells, lab, 0)
        def free(t, src_id):
            r, c = t
            if not (0 <= r < nr and 0 <= c < nc) or gcells[r, c] or t in grown:
                return False
            if int(cells[r, c]) not in bgset or not region_ok[r, c]:
                return False
            for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                rr, cc = r + dr, c + dc
                if not (0 <= rr < nr and 0 <= cc < nc):
                    continue
                if gcells[rr, cc] and cid[rr, cc] != src_id:
                    return False
                if (rr, cc) in grown and grown[(rr, cc)] != src_id:
                    return False
            return True
        for r, c in sorted(zip(*np.where(thin_g))):
            r, c = int(r), int(c)
            def inside(rr, cc):
                return 0 <= rr < nr and 0 <= cc < nc and gcells[rr, cc]
            v = inside(r - 1, c) or inside(r + 1, c)
            h = inside(r, c - 1) or inside(r, c + 1)
            if v and h:
                continue                           # a junction or corner: its neighbors thicken around it
            order = [(r, c + 1), (r, c - 1)] if v else ([(r + 1, c), (r - 1, c)] if h else [(r, c + 1), (r + 1, c), (r, c - 1), (r - 1, c)])
            for t in order:
                if free(t, int(cid[r, c])):
                    grown[t] = int(cid[r, c])
                    break
        thick_cells = sorted(grown)
        thicken = ({"id": "thicken", "label": "Thicken to 2 stitches wide",
                    "note": f"Adds {len(thick_cells)} {self.name(k)} stitch(es) next to the 1-wide strokes, only on background stitches; "
                            f"no other feature is overwritten and no two letters are joined.",
                    "cells": [[r, c] for r, c in thick_cells], "proposed": [int(k)] * len(thick_cells)}
                   if thick_cells else None)
        # (b) drop: fill every stroke stitch with the color around it (neighbor vote, spreading inward)
        fill = {}
        todo = set(gcl)
        bgc = int(max(bg, key=lambda b: share[b]))
        for _ in range(12):
            if not todo:
                break
            new = {}
            for (r, c) in sorted(todo):
                votes = {}
                for dr in (-1, 0, 1):
                    for dc in (-1, 0, 1):
                        rr, cc = r + dr, c + dc
                        if (dr or dc) and 0 <= rr < nr and 0 <= cc < nc:
                            col = fill.get((rr, cc), None if gcells[rr, cc] else int(cells[rr, cc]))
                            if col is not None and col != k:
                                votes[col] = votes.get(col, 0) + (2 if (dr == 0 or dc == 0) else 1)
                if votes:
                    new[(r, c)] = max(votes, key=lambda x: (votes[x], -x))
            fill.update(new)
            todo -= set(new)
        for t in todo:
            fill[t] = bgc
        drop = {"id": "drop", "label": "Drop the lettering",
                "note": f"Fills the {len(gcl)} {self.name(k)} stitches with the color around them ({', '.join(self.bgname(b) for b in bg)}).",
                "cells": [[r, c] for r, c in gcl], "proposed": [int(fill[t]) for t in gcl]}
        fixes = [f for f in (thicken, drop) if f]
        n_thin = int(thin_g.sum())
        ev = {"color": self.name(k), "letters": len(members), "stroke_stitches": len(gcl), "one_wide_stitches": n_thin,
              "one_wide_share": round(n_thin / len(gcl), 3),
              "background": [self.bgname(b) for b in bg],
              "contrast_de_min": round(min(float(de2000(self.pal_lab[k], self.pal_lab[b])) for b in bg), 1),
              "thicken_adds": len(thick_cells)}
        if s is not None and thick_cells:
            ink = float(np.mean([s.frac[r, c, k] for r, c in thick_cells]))
            ev["source_ink_next_to_strokes"] = round(ink, 3)
        msg = (f"Lettering at risk: {len(members)} letter-like marks in {self.name(k)} ({region_text(gcl)}), {pct(n_thin / len(gcl))} of "
               f"their stitches one stitch wide, on {' / '.join(self.bgname(b) for b in bg)}. Strokes one stitch wide are the likeliest "
               f"thing to get lost when stitched. Optional: thicken them to 2 stitches wide"
               + (f" (adds {len(thick_cells)} stitches, background only)" if thick_cells else " (no room to grow without touching other stitches)")
               + " or drop the lettering (fill it with the surrounding color).")
        if "source_ink_next_to_strokes" in ev and ev["source_ink_next_to_strokes"] >= 0.30:
            msg += (f" In the original, {pct(ev['source_ink_next_to_strokes'])} of the stitches beside the strokes also carry some "
                    f"{self.name(k)}, so the real lettering is a little heavier than the chart draws it.")
        f = self.add("lettering", "review", gcl, None, ev, msg, tier="inspect")
        f["fixes"] = fixes
        return f

    # -- tent gaps ---------------------------------------------------------
    def check_tent_gaps(self):
        """Same-color stitches meeting only at a "\\" corner: tent stitch (/) leaves a gap there. Logic: tools/tent_gaps.py."""
        from tools import tent_gaps as TG
        for r, c, (fr, fc), k in TG.find(self.cells, self.bare):
            cl = [(fr, fc), (r, c), (r + 1, c + 1)]
            ev = {"color": self.name(k), "corner": [[r, c], [r + 1, c + 1]], "fill": [fr, fc]}
            self.add("tent_gaps", "propose", cl, [k, None, None], ev,
                     f"{self.name(k)} stitches at {rc1(r, c)} and {rc1(r + 1, c + 1)} touch only at a \\ corner. Tent "
                     f"stitches slant /, so the line breaks there once stitched. Fill {rc1(fr, fc)} with {self.name(k)} "
                     f"to join it.")

    # -- 7 -----------------------------------------------------------------
    def check_thin_lines(self):
        s, cells = self.stats, self.cells
        nr, nc = self.nr, self.nc
        for k in range(self.K):
            if self.bare[k]:
                continue
            m = cells == k
            if m.sum() < THIN_MIN_LEN:
                continue
            thin = thin_cells(m)          # a cell is thick if it belongs to any 2x2 all-k block
            thin &= ~self.lettering_mask  # lettering strokes are one "Lettering at risk" item, never also thin lines
            lab, n = ndimage.label(thin, structure=np.ones((3, 3)))
            for comp in range(1, n + 1):
                rs, cs = np.where(lab == comp)
                if len(rs) < THIN_MIN_LEN:
                    continue
                cl = [(int(r), int(c)) for r, c in zip(rs, cs)]
                h = int(cs.max() - cs.min() + 1)
                v = int(rs.max() - rs.min() + 1)
                ev = {"color": self.name(k), "length_cells": len(cl), "extent_rows": v, "extent_cols": h}
                if s is None:
                    self.add("thin_lines", "review", cl, None, ev,
                             f"1-stitch-wide {self.name(k)} line, {len(cl)} stitches ({region_text(cl)}). "
                             f"No source to compare.")
                    continue
                sup = np.array([s.frac[r, c, k] for r, c in cl])
                des = np.array([s.core_de[r, c, k] for r, c in cl])
                ev.update({"mean_support": round(float(sup.mean()), 3), "mean_de": round(float(des.mean()), 2)})
                bad = [(i, cl[i]) for i in range(len(cl)) if sup[i] < SUPPORT_WEAK and des[i] >= DE_POOR]
                props = [None] * len(cl)
                any_prop = False
                for i, (r, c) in bad:
                    best = int(s.frac[r, c].argmax())
                    if best != k and s.frac[r, c, best] >= SUPPORT_STRONG and s.core_de[r, c, best] <= DE_GOOD:
                        props[i] = best
                        any_prop = True
                if any_prop:
                    ev["cells_source_contradicts"] = sum(p is not None for p in props)
                    self.add("thin_lines", "propose", cl, props, ev,
                             f"1-stitch-wide {self.name(k)} line, {len(cl)} stitches ({region_text(cl)}); "
                             f"{sum(p is not None for p in props)} of them contradict the source (it shows a different color there).", tier="inspect")
                elif sup.mean() >= SUPPORT_STRONG:
                    self.add("thin_lines", "ok", cl, None, ev,
                             f"1-stitch-wide {self.name(k)} line, {len(cl)} stitches ({region_text(cl)}): the source "
                             f"has a real line here ({pct(float(sup.mean()))} support).")
                else:
                    self.add("thin_lines", "review", cl, None, ev,
                             f"1-stitch-wide {self.name(k)} line, {len(cl)} stitches ({region_text(cl)}); only "
                             f"{pct(float(sup.mean()))} source support on average. Compare with the original.")

    # -- 8 -----------------------------------------------------------------
    def check_low_use(self):
        s, cells = self.stats, self.cells
        total = cells.size
        cutoff = max(LOWUSE_MIN, LOWUSE_FRAC * total)
        counts = np.bincount(cells.ravel(), minlength=self.K)
        for k in range(self.K):
            if counts[k] == 0 or counts[k] >= cutoff or self.bare[k]:
                continue
            cl = [(int(r), int(c)) for r, c in zip(*np.where(cells == k))]
            ev = {"count": int(counts[k]), "cutoff": round(float(cutoff), 2), "total_stitches": int(total)}
            if s is None:
                self.add("low_use", "review", cl, None, ev,
                         f"{self.name(k)} is used on only {counts[k]} stitch(es) (cutoff {cutoff:.1f}); an extra "
                         f"skein for a few stitches. No source to compare.")
                continue
            props, repl = [], []
            for r, c in cl:
                d = s.core_de[r, c].copy()
                d[k] = 1e9
                alt = int(d.argmin())
                if d[alt] <= DE_GOOD + 2 and d[alt] <= s.core_de[r, c, k] + 3:
                    props.append(alt)
                    repl.append(self.name(alt))
                else:
                    props.append(None)
            ev["source_de_current"] = [round(float(s.core_de[r, c, k]), 2) for r, c in cl]
            if any(p is not None for p in props):
                n_ok = sum(p is not None for p in props)
                self.add("low_use", "propose", cl, props, ev,
                         f"{self.name(k)} is used on only {counts[k]} stitch(es) (cutoff {cutoff:.1f}). For "
                         f"{n_ok} of them the source also matches {', '.join(sorted(set(repl)))}, so the extra color can go.", tier="inspect")
            else:
                self.add("low_use", "review", cl, None, ev,
                         f"{self.name(k)} is used on only {counts[k]} stitch(es) (cutoff {cutoff:.1f}) and no other "
                         f"palette color matches the source there, so no replacement proposed. Keep it if it is an accent you want.")

    # -- 9 -----------------------------------------------------------------
    def check_mapping(self):
        problems = []
        if not self.cells_ok:
            self.add("mapping", "review", [], None, {}, "The cells matrix could not be read as nr x nc integers.")
            return
        bad = [(int(r), int(c)) for r, c in zip(*np.where((self.cells < 0) | (self.cells >= self.K)))]
        if bad:
            self.add("mapping", "review", bad, None, {"count": len(bad)},
                     f"{len(bad)} cell(s) point at a palette index that does not exist ({region_text(bad)}).", tier="recommended")
        seen = {}
        for i, p in enumerate(self.palette):
            key = tuple(int(v) for v in p["rgb"])
            if any(not (0 <= v <= 255) for v in key):
                self.add("mapping", "review", [], None, {"palette_index": i}, f"{p['name']} has an RGB outside 0-255.")
            if key in seen:
                cnt = int((self.cells == i).sum())
                self.add("mapping", "review", [], None, {"duplicate_of": seen[key], "palette_index": i},
                         f"Palette entries {self.name(seen[key])} and {self.name(i)} are the same color {list(key)} "
                         f"({cnt} stitches use the second). They'd stitch as one thread; merge them.", tier="recommended")
            else:
                seen[key] = i
        names = {}
        for i, p in enumerate(self.palette):
            names.setdefault(p["name"], []).append(i)
        for nm, idxs in names.items():
            if len(idxs) > 1:
                self.add("mapping", "review", [], None, {"palette_indices": idxs},
                         f"Palette name '{nm}' appears {len(idxs)} times; names should be unique.")
        counts = np.bincount(self.cells.clip(0, self.K - 1).ravel(), minlength=self.K)
        unused = [self.name(i) for i in range(self.K) if counts[i] == 0]
        if unused:
            self.add("mapping", "review", [], None, {"unused": unused},
                     f"Palette color(s) used by no stitch: {', '.join(unused)}. They'd still land on a shopping list.")
        if not any(f["check"] == "mapping" for f in self.findings):
            self.add("mapping", "ok", [], None, {"cells": int(self.cells.size), "palette": self.K},
                     f"All {self.cells.size} cells map to exactly one of {self.K} unique palette colors.")

    def link_related(self):
        """An isolated mark proposed away next to a lost-dark proposal is one pair of edits: the dark mark
        belongs one stitch over. Record the link so the editor can say so instead of letting her delete an eye."""
        iso = [f for f in self.findings if f["check"] == "isolated_marks" and f["proposed"]]
        dark = [f for f in self.findings if f["check"] == "lost_dark"]
        for a in iso:
            ar, ac = a["cells"][0]
            for b in dark:
                if any(abs(ar - r) <= 1 and abs(ac - c) <= 1 for r, c in b["cells"]):
                    a.setdefault("related", []).append(b["id"])
                    b.setdefault("related", []).append(a["id"])
                    a["message"] += (f" Linked with {b['id']}: the source's dark mark sits one stitch over, so "
                                     f"apply both to move it rather than lose it.")
                    b["message"] += (f" Linked with {a['id']}: the chart's lone dark stitch next door is not where the "
                                     f"source has it; apply both to move the mark.")

    def check_geometry_sanity(self):
        """If a big share of cells disagree with their own source core, the cell->source mapping (box, nc/nr,
        bow) is probably off, or the chart was resized/redrawn after the fit. Say so BEFORE trusting findings."""
        s, cells = self.stats, self.cells
        idx = cells.clip(0, self.K - 1)
        rr, cc = np.indices(cells.shape)
        bad = (s.frac[rr, cc, idx] <= SUPPORT_WEAK) & (s.core_de[rr, cc, idx] >= DE_POOR)
        share = float(bad.mean())
        self.agreement = 1.0 - share
        ev = {"cells_disagreeing": int(bad.sum()), "share": round(share, 4), "warn_share": GEOM_WARN_SHARE}
        if share >= GEOM_WARN_SHARE:
            self.add("mapping", "review", [], None, ev,
                     f"{pct(share)} of cells ({int(bad.sum())}) disagree with their own source core. If this chart was "
                     f"just fit, the box/grid is off (look at the QA ghost); if it was resized or redrawn since, "
                     f"expect real differences. Treat the findings below with that in mind.", tier="recommended")

    # -- 10 ----------------------------------------------------------------
    # Symmetry & spacing: a craft rule that needs NO source image. Geometry runs on a "view" of the chart: the cells as they
    # are (axis 0: left/right margins) or transposed (axis 1: top/bottom margins), so one set of code covers both directions.
    # A "feature" (window, eye, toggle) is a compact one-color shape; its "container" is the color on either side of it
    # (two colors when they are close shades, e.g. a shaded cab edge). Margins are measured along rows through the container.
    def _sym_label(self, i):
        """A color as the messages name it: the palette name, plus its DMC number (or hex for a generic 'Color 7') when known."""
        if self.bare[i]:
            return "white"
        nm, num = self.palette[i]["name"], (self.palette[i].get("dmc") or {}).get("num")
        if num and str(num) not in nm:
            return f"{nm} (DMC {num})"
        if re.fullmatch(r"Color \d+", nm):
            return f"{nm} (#{''.join(f'{int(v):02X}' for v in self.palette[i]['rgb'])})"
        return nm

    def _sym_de(self, a, b):
        return 0.0 if a == b else float(np.atleast_1d(de2000(self.pal_lab[a], self.pal_lab[b]))[0])

    def _sym_shade(self, a, b):
        return self._sym_de(a, b) <= SYM_SHADE_DE

    @staticmethod
    def _sym_shift(m, d):
        out = np.zeros_like(m)
        if d > 0:
            out[:, d:] = m[:, :-d]
        else:
            out[:, :d] = m[:, -d:]
        return out

    @staticmethod
    def _sym_st(n):
        return f"{n} stitch" + ("" if n == 1 else "es")

    def _sym_walk(self, G, lab, k, comp, r, x, step, S):
        """Walk from cell (r, x) along the row while the color is in the container set S. Returns (distance, stop kind, stop label)
        where the stop is "edge" (chart border), "bare" (canvas), "sib" (another shape of the feature's own color: label) or "other"."""
        nc = G.shape[1]
        d = 0
        while 0 <= x < nc and int(G[r, x]) in S:
            d += 1
            x += step
        if not 0 <= x < nc:
            return d, "edge", -1
        v = int(G[r, x])
        if self.bare[v]:
            return d, "bare", -1
        if v == k and int(lab[r, x]) != comp:
            return d, "sib", int(lab[r, x])
        return d, "other", -1

    def _sym_stats(self, G, lab, cid, k, mask):
        """Margins of one feature along the rows of G, or None when it is not enclosed by one container on both sides."""
        nc = G.shape[1]
        rows = np.where(mask.any(axis=1))[0]
        spans, lnb, rnb = {}, [], []
        for r in rows:
            cs = np.where(mask[r])[0]
            x0, x1 = int(cs.min()), int(cs.max())
            if x0 == 0 or x1 == nc - 1:
                continue
            a, b = int(G[r, x0 - 1]), int(G[r, x1 + 1])
            if self.bare[a] or self.bare[b] or a == k or b == k:
                continue
            spans[int(r)] = (x0, x1)
            lnb.append(a)
            rnb.append(b)
        if not spans or len(spans) < SYM_MIN_ROW_SHARE * len(rows):
            return None
        CL, CR = Counter(lnb).most_common(1)[0][0], Counter(rnb).most_common(1)[0][0]
        if not self._sym_shade(CL, CR):
            return None
        S = {CL, CR}
        dl, dr, sl, sr = [], [], [], []
        for r, (x0, x1) in spans.items():
            d, kind, lb = self._sym_walk(G, lab, k, cid, r, x0 - 1, -1, S)
            dl.append(d)
            sl.append((kind, lb))
            d, kind, lb = self._sym_walk(G, lab, k, cid, r, x1 + 1, 1, S)
            dr.append(d)
            sr.append((kind, lb))
        sl, sr = Counter(sl).most_common(1)[0][0], Counter(sr).most_common(1)[0][0]
        if sl[0] == "edge" or sr[0] == "edge":
            return None
        ml, mr = sorted(dl)[(len(dl) - 1) // 2], sorted(dr)[(len(dr) - 1) // 2]
        steady = (dl.count(ml) >= SYM_MIN_STEADY * len(dl), dr.count(mr) >= SYM_MIN_STEADY * len(dr))
        cols = np.where(mask.any(axis=0))[0]
        return {"cid": cid, "k": k, "mask": mask, "CL": CL, "CR": CR, "S": S, "sl": sl, "sr": sr, "dl": ml, "dr": mr, "steady": steady,
                "r0": int(rows.min()), "r1": int(rows.max()), "c0": int(cols.min()), "c1": int(cols.max()),
                "h": int(rows.max() - rows.min() + 1), "w": int(cols.max() - cols.min() + 1)}

    def _sym_plan(self, G, sts, d, grow):
        """Concrete cell changes (view coords) that move (grow=False) or widen (grow=True) the features by one stitch toward
        direction d. None when a newly covered stitch is not container color (it would hit an outline or another feature)."""
        cells, prop = [], []
        for st in sts:
            m, S = st["mask"], st["S"]
            mv = self._sym_shift(m, d)
            if grow:
                mv = mv | m
            for i, j in zip(*np.where(mv & ~m)):
                if int(G[i, j]) not in S:
                    return None
                cells.append((int(i), int(j)))
                prop.append(st["k"])
            for i, j in zip(*np.where(m & ~mv)):
                b = int(G[i, j - d]) if 0 <= j - d < G.shape[1] else -1
                if b not in S:
                    return None
                cells.append((int(i), int(j)))
                prop.append(b)
        return (cells, prop) if cells else None

    def _sym_stray_plan(self, Gv, st):
        """A sibling that is one stitch bigger only because of a 1-2 stitch bump on one edge column: the bump, set to the
        container color around it. None when it is not exactly one such bump (or has no container color to use)."""
        m, S = st["mask"], st["S"]
        counts = m.sum(axis=0)
        c0, c1 = st["c0"], st["c1"]
        strays = [c for c in (c0, c1) if counts[c] <= SYM_STRAY_MAX]
        if len(strays) != 1 or c0 == c1:
            return None
        c = strays[0]
        cells, prop = [], []
        for i in np.where(m[:, c])[0]:
            near = Counter(int(Gv[a, b]) for a in range(i - 1, i + 2) for b in range(c - 1, c + 2)
                           if 0 <= a < Gv.shape[0] and 0 <= b < Gv.shape[1] and not m[a, b] and int(Gv[a, b]) in S)
            if not near:
                return None
            cells.append((int(i), int(c)))
            prop.append(near.most_common(1)[0][0])
        return cells, prop

    @staticmethod
    def _sym_emit(out, ax, plan, mask, evidence, message):
        """Queue one finding. plan = (view cells, proposed) or None (then the shape's own cells are shown, with no proposal).
        View coordinates are (row, col) for axis 0 and (col, row) for axis 1."""
        def rc(cells):
            return [(int(j), int(i)) if ax else (int(i), int(j)) for i, j in cells]
        if plan:
            out.append((0, "propose", rc(plan[0]), plan[1], evidence, message))
        else:
            out.append((1, "review", rc(zip(*np.where(mask))), None, evidence, message))

    def _sym_axis(self, ax, G, lab, cands, out, seen):
        W = (("left", "right"), ("top", "bottom"))[ax]
        stats = {}
        for cid, cand in cands.items():
            st = self._sym_stats(G, lab, cid, cand["k"], cand["mask"] if ax == 0 else cand["mask"].T)
            if st is not None and (cand["compact"] or max(st["w"], st["h"]) <= SYM_THIN_ASPECT * min(st["w"], st["h"])):
                stats[cid] = st
        # --- 1. one feature centered in its container (both stops are the container's edge, no sibling beside it)
        for cid, st in stats.items():
            L, R = st["dl"], st["dr"]
            diff = abs(L - R)
            if (not cands[cid]["compact"] or not all(st["steady"]) or st["sl"][0] == "sib" or st["sr"][0] == "sib"
                    or min(L, R) < 1 or not 1 <= diff <= SYM_MAX_DIFF or L + R < SYM_MIN_MARGIN_SHARE * st["w"]):
                continue
            d = 1 if R > L else -1
            big, small = (W[1], W[0]) if d > 0 else (W[0], W[1])
            plan = self._sym_plan(G, [st], d, grow=(diff == 1))
            box = [(st["r0"], st["c0"]), (st["r1"], st["c1"])]
            where = region_text([(j, i) if ax else (i, j) for i, j in box])
            cn = self._sym_label(st["CL"])
            if ax == 0:
                head = f"The {self._sym_label(st['k'])} shape ({where}) has {self._sym_st(L)} of {cn} to its left and {R} to its right"
            else:
                head = f"The {self._sym_label(st['k'])} shape ({where}) has {self._sym_st(L)} of {cn} above it and {R} below it"
            if diff == 2:
                move = {(0, 1): "right", (0, -1): "left", (1, 1): "down", (1, -1): "up"}[(ax, d)]
                fix = f"shift it 1 stitch {move} to center it"
            elif ax == 0:
                fix = f"widen it 1 to the {big} to center it (or narrow it 1 on the {small})"
            else:
                fix = f"make it 1 stitch taller on the {big} to center it (or 1 shorter on the {small})"
            if plan is None and min(L, R) < SYM_NOPLAN_MARGIN:
                continue
            tail = "" if plan else " Moving it would run into another shape or outline, so no change is proposed."
            ev = {"axis": "left-right" if ax == 0 else "top-bottom", "margin_" + W[0]: L, "margin_" + W[1]: R,
                  "feature_color": self.name(st["k"]), "container_color": self.name(st["CL"])}
            self._sym_emit(out, ax, plan, st["mask"], ev, f"{head}; {fix}.{tail}")
        # --- 2. siblings: same-color, similar-size shapes in a row (or column) inside one container
        nxt, prv = {}, set()
        for cid, st in stats.items():
            kind, lb = st["sr"]
            o = stats.get(lb)
            if kind != "sib" or o is None or lb in prv or lb == cid or st["dr"] < 1:   # touching shapes are one lump, not siblings
                continue
            ov = min(st["r1"], o["r1"]) - max(st["r0"], o["r0"]) + 1
            if (all(abs(st[a] - o[a]) <= SYM_SIZE_TOL and min(st[a], o[a]) >= SYM_SIZE_RATIO * max(st[a], o[a]) for a in "wh")
                    and ov >= 0.5 * min(st["h"], o["h"])):
                nxt[cid] = lb
                prv.add(lb)
        for start in [c for c in nxt if c not in prv]:
            chain = [start]
            while chain[-1] in nxt and nxt[chain[-1]] not in chain:
                chain.append(nxt[chain[-1]])
            self._sym_chain(ax, G, [stats[c] for c in chain], W, out, seen)

    def _sym_chain(self, ax, G, ms, W, out, seen):
        n = len(ms)
        first, last = ms[0], ms[-1]
        k = first["k"]
        cname, tag = self._sym_label(k), ("in a row", "in a column")[ax]
        union = np.logical_or.reduce([m["mask"] for m in ms])
        box = [(first["r0"], first["c0"]), (last["r1"], last["c1"])]
        where = region_text([(j, i) if ax else (i, j) for i, j in box])
        key = frozenset(m["cid"] for m in ms)
        # (a) sizes that differ by exactly 1 stitch
        for dim, vals in (("width", [m["w"] for m in ms]), ("height", [m["h"] for m in ms])):
            real = dim if ax == 0 else {"width": "height", "height": "width"}[dim]    # a view's width is the chart's height on axis 1
            if max(vals) - min(vals) != 1 or ("size", key, real) in seen:
                continue
            seen.add(("size", key, real))
            big = [m for m, v in zip(ms, vals) if v == max(vals)]
            plan, pax = None, ax
            if len(big) == 1 and dim == "width":
                plan = self._sym_stray_plan(G, big[0])
            elif len(big) == 1:
                b = big[0]
                plan = self._sym_stray_plan(G.T, dict(b, mask=b["mask"].T, c0=b["r0"], c1=b["r1"]))
                pax = 1 - ax
            wide = {"width": "wide", "height": "tall"}[real]
            msg = (f"{n} {cname} shapes {tag} ({where}) are {' and '.join(str(v) for v in vals)} stitches {wide}, first to last (they differ by exactly 1). "
                   + ("The bigger one is only bigger because of a small bump on one edge; removing it makes them match."
                      if plan else "Make them the same size, or clearly different."))
            # no plan = show `union`, which is in THIS view's coords (ax), not the transposed plan's (pax)
            self._sym_emit(out, pax if plan else ax, plan, union, {"dimension": real, "sizes": vals, "color": self.name(k)}, msg)
        # (b) gaps between consecutive siblings that differ by 1-2 stitches
        gaps = [m["dr"] for m in ms[:-1]]
        if n >= 3 and all(m["steady"][1] for m in ms[:-1]) and 1 <= max(gaps) - min(gaps) <= SYM_MAX_DIFF and ("gap", key) not in seen:
            seen.add(("gap", key))
            plan = None
            if n == 3 and abs(gaps[0] - gaps[1]) == 2:
                plan = self._sym_plan(G, [ms[1]], -1 if gaps[0] > gaps[1] else 1, grow=False)
            msg = (f"The gaps between {n} {cname} shapes {tag} ({where}) are {' and '.join(map(str, gaps)) if n == 3 else ', '.join(map(str, gaps))}"
                   f" stitches, not even"
                   + ("; shift the middle one 1 stitch toward the bigger gap to even them." if plan else
                      "; moving one shape 1 stitch (an end one, if the gaps differ by 1) evens them."))
            self._sym_emit(out, ax, plan, union, {"gaps": gaps, "color": self.name(k)}, msg)
        # (c) outer margins: container edge to the first sibling vs the last sibling to the container edge
        lm, rm = first["dl"], last["dr"]
        if first["steady"][0] and last["steady"][1] and first["sl"][0] != "sib" and last["sr"][0] != "sib" and min(lm, rm) >= 1 and 1 <= abs(lm - rm) <= SYM_MAX_DIFF \
                and ("margin", key) not in seen:
            seen.add(("margin", key))
            d = 1 if rm > lm else -1
            plan = self._sym_plan(G, ms, d, grow=False) if abs(lm - rm) == 2 else None
            cn = self._sym_label(first["CL"])
            what = (f"{self._sym_st(lm)} of {cn} to the left of the first and {rm} to the right of the last" if ax == 0 else
                    f"{self._sym_st(lm)} of {cn} above the first and {rm} below the last")
            move = {(0, 1): "right", (0, -1): "left", (1, 1): "down", (1, -1): "up"}[(ax, d)]
            msg = (f"{n} {cname} shapes {tag} ({where}) have {what}. "
                   + (f"Shift all of them 1 stitch {move} to center the group." if plan else
                      "Add or remove a stitch of margin on one side to center the group."))
            self._sym_emit(out, ax, plan, union, {"margin_" + W[0]: lm, "margin_" + W[1]: rm, "color": self.name(k)}, msg)

    # -- 10b ---------------------------------------------------------------
    # OBJECT layer: repeated MULTI-COLOR objects (a window = shutters + frame + panes + box) drawn on a field (the wall). Objects
    # are 4-connected clusters of non-field cells inside a big field color; copies are objects that overlay each other (within
    # SYM_OBJ_SLACK stitches, mirror images allowed) on most cells. For a set of copies: sizes / patterns that differ from the
    # majority version, edges that do not line up in a row or column, uneven gaps and outer margins, and mirror pairs that
    # flank a central object (lanterns around a door) at unequal distances or heights. Proposals only when unambiguous.
    @staticmethod
    def _obj_overlay(P1, P2, dy, dx):
        """Share of the cells (either pattern) on which the two patterns agree, with P2 placed (dy, dx) from P1's top-left."""
        (h1, w1), (h2, w2) = P1.shape, P2.shape
        y0, x0 = min(0, dy), min(0, dx)
        H, W = max(h1, dy + h2) - y0, max(w1, dx + w2) - x0
        A, B = np.full((H, W), -1), np.full((H, W), -1)
        A[-y0:-y0 + h1, -x0:-x0 + w1] = P1
        B[dy - y0:dy - y0 + h2, dx - x0:dx - x0 + w2] = P2
        u = (A >= 0) | (B >= 0)
        return float(((A == B) & (A >= 0)).sum()) / max(1, int(u.sum()))

    def _obj_best(self, P1, P2):
        """Best placements of P2 on P1: (score, [(flip, dy, dx), ...] every placement that ties the best)."""
        best, where = -1.0, []
        for flip in (False, True):
            Q = P2[:, ::-1] if flip else P2
            for dy in range(-SYM_OBJ_SLACK, SYM_OBJ_SLACK + 1):
                for dx in range(-SYM_OBJ_SLACK, SYM_OBJ_SLACK + 1):
                    s = self._obj_overlay(P1, Q, dy, dx)
                    if s > best + 1e-9:
                        best, where = s, [(flip, dy, dx)]
                    elif abs(s - best) < 1e-9:
                        where.append((flip, dy, dx))
        return best, where

    def _obj_fields(self, G, fig):
        """Fields as (set of palette colors, mask of its biggest connected area): close shades merge, so brick laid in two or three
        dithered shades is one wall."""
        parent = list(range(self.K))

        def find(x):
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x
        for i in range(self.K):
            for j in range(i + 1, self.K):
                if not (self.bare[i] or self.bare[j]) and self._sym_de(i, j) <= SYM_FIELD_DE:
                    parent[find(i)] = find(j)
        groups = {}
        for k in range(self.K):
            if not self.bare[k]:
                groups.setdefault(find(k), set()).add(k)
        out = []
        for ks in groups.values():
            m = np.isin(G, list(ks))
            lab, n = ndimage.label(m)
            if n == 0:
                continue
            sizes = ndimage.sum(np.ones(lab.shape), lab, range(1, n + 1))
            big = int(np.argmax(sizes))
            if len(ks) == 1:                       # one flat color: its biggest connected area is the field
                if sizes[big] >= max(SYM_FIELD_MIN, SYM_FIELD_SHARE * fig):
                    out.append((ks, lab == big + 1, int(sizes[big])))
            elif m.sum() >= max(SYM_FIELD_MIN, SYM_FIELD_SHARE * fig):
                # dithered / textured: the shades are cut up by the texture and by the objects on it, so every stitch of them counts
                out.append((ks, m, int(m.sum())))
        return out

    def _obj_find(self, G, fig):
        objs, have = [], set()
        nr, nc = G.shape
        solid = ~self.bare[G]                     # bare canvas is background (white inside a design is the converter's white_as)
        for ks, A, asize in self._obj_fields(G, fig):
            f = Counter(G[A].tolist()).most_common(1)[0][0]
            rowf, colf = np.zeros_like(A), np.zeros_like(A)
            for r in range(nr):
                cs = np.where(A[r])[0]
                if len(cs):
                    rowf[r, cs.min():cs.max() + 1] = True
            for c in range(nc):
                rs = np.where(A[:, c])[0]
                if len(rs):
                    colf[rs.min():rs.max() + 1, c] = True
            span = int((rowf | colf).sum())           # the wall as a whole, objects and texture included
            region = (rowf | colf) & ~A & solid
            ol, on = ndimage.label(region)
            for j in range(1, on + 1):
                m = ol == j
                area = int(m.sum())
                cols = Counter(G[m].tolist())
                if area < SYM_OBJ_MIN_AREA or area > SYM_OBJ_MAX_SHARE * span or len(cols) < 2:
                    continue
                rs, cs = np.where(m)
                r0, r1, c0, c1 = int(rs.min()), int(rs.max()), int(cs.min()), int(cs.max())
                if (r0, r1, c0, c1, area) in have:
                    continue                          # already found from another field
                thin = sum(int(thin_cells(m & (G == k)).sum()) for k in cols)
                if area >= SYM_OBJ_THIN_AREA and thin > SYM_OBJ_MAX_THIN * area:
                    continue
                if (m & self.lettering_mask).sum() >= 0.3 * area:
                    continue                          # lettering found by the Lettering check is not an object
                if max(r1 - r0 + 1, c1 - c0 + 1) > SYM_OBJ_MAX_ASPECT * min(r1 - r0 + 1, c1 - c0 + 1):
                    continue
                have.add((r0, r1, c0, c1, area))
                P = np.where(m[r0:r1 + 1, c0:c1 + 1], G[r0:r1 + 1, c0:c1 + 1], -1)
                objs.append({"id": len(objs), "f": f, "F": ks, "mask": m, "r0": r0, "r1": r1, "c0": c0, "c1": c1, "w": c1 - c0 + 1,
                             "h": r1 - r0 + 1, "area": area, "P": P, "share": {k: v / area for k, v in cols.items()}})
        return objs

    def _obj_groups(self, objs):
        """Groups (lists) of objects that are copies of one another, found by overlaying near-matching pairs."""
        parent = list(range(len(objs)))

        def find(x):
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x
        for a in range(len(objs)):
            for b in range(a + 1, len(objs)):
                o, p = objs[a], objs[b]
                if (o["f"] != p["f"] or abs(o["w"] - p["w"]) > SYM_OBJ_SLACK or abs(o["h"] - p["h"]) > SYM_OBJ_SLACK
                        or min(o["area"], p["area"]) < SYM_OBJ_AREA_RATIO * max(o["area"], p["area"])
                        or sum(min(v, p["share"].get(k, 0)) for k, v in o["share"].items()) < SYM_OBJ_MAKEUP):
                    continue
                if self._obj_best(o["P"], p["P"])[0] >= SYM_OBJ_COPY:
                    parent[find(a)] = find(b)
        groups = {}
        for o in objs:
            groups.setdefault(find(o["id"]), []).append(o)
        return [g for g in groups.values() if len(g) >= 2]

    def _obj_label(self, o):
        top = [k for k, _ in sorted(o["share"].items(), key=lambda t: -t[1])][:2]
        return f"the {' + '.join(self._sym_label(k) for k in top)} object ({region_text([(o['r0'], o['c0']), (o['r1'], o['c1'])])})"

    @staticmethod
    def _obj_lo(o, a):
        return o["c0"] if a == 0 else o["r0"]

    @staticmethod
    def _obj_hi(o, a):
        return o["c1"] if a == 0 else o["r1"]

    def _obj_fill(self, G, o, r, c):
        """The field color a vacated stitch goes back to: the only field color, or (a dithered wall) the most common field shade around it."""
        if len(o["F"]) == 1:
            return o["f"]
        near = Counter(int(G[a, b]) for a in range(r - 1, r + 2) for b in range(c - 1, c + 2)
                       if 0 <= a < G.shape[0] and 0 <= b < G.shape[1] and not o["mask"][a, b] and int(G[a, b]) in o["F"])
        return near.most_common(1)[0][0] if near else o["f"]

    def _obj_plan(self, G, placements):
        """Cell changes that put each (object mask, pattern P, top, left) where it says: cells of the old object that are not
        covered become field color; new cells must currently be field (or the object's own). None on a collision."""
        cells, prop, new = {}, {}, {}
        for o, P, top, left in placements:
            for (i, j), v in np.ndenumerate(P):
                if v >= 0:
                    r, c = top + i, left + j
                    if not (0 <= r < G.shape[0] and 0 <= c < G.shape[1]):
                        return None
                    new[(r, c)] = int(v)
            for r, c in zip(*np.where(o["mask"])):
                new.setdefault((int(r), int(c)), self._obj_fill(G, o, int(r), int(c)))
        own = np.zeros(G.shape, bool)
        for o, *_ in placements:
            own |= o["mask"]
        for (r, c), v in new.items():
            if int(G[r, c]) == v:
                continue
            if not own[r, c] and int(G[r, c]) not in placements[0][0]["F"]:
                return None
            cells[(r, c)] = v
        if not cells:
            return None
        keys = sorted(cells)
        return keys, [cells[k] for k in keys]

    def _obj_move(self, G, objs, d, a):
        """Plan: move each object by d stitches along axis a (0 = columns, 1 = rows)."""
        pl = [(o, o["P"], o["r0"] + (d if a == 1 else 0), o["c0"] + (d if a == 0 else 0)) for o in objs]
        return self._obj_plan(G, pl)

    def _obj_margin(self, G, o, a, step):
        """Stitches of field between the object's bounding-box edge and the container's edge along axis a (median over its
        rows / columns), or None when the line leaves the chart or the margin is not steady."""
        lim = G.shape[1] if a == 0 else G.shape[0]
        lo, hi = (o["c0"], o["c1"]) if a == 0 else (o["r0"], o["r1"])
        ds = []
        for t in (range(o["r0"], o["r1"] + 1) if a == 0 else range(o["c0"], o["c1"] + 1)):
            line = np.where(o["mask"][t, :] if a == 0 else o["mask"][:, t])[0]
            if not len(line):
                continue
            edge = int(line.min() if step < 0 else line.max())
            d, x = (edge - lo) if step < 0 else (hi - edge), edge + step
            while 0 <= x < lim and int(G[t, x] if a == 0 else G[x, t]) in o["F"]:
                d += 1
                x += step
            if not 0 <= x < lim:
                return None
            ds.append(d)
        if not ds:
            return None
        m = sorted(ds)[(len(ds) - 1) // 2]
        return m if ds.count(m) >= SYM_MIN_STEADY * len(ds) else None

    def _obj_layer(self, G, fig, out, seen):
        objs = self._obj_find(G, fig)
        if len(objs) < 2:
            return
        groups = self._obj_groups(objs)
        fixed = set()
        for g in groups:
            self._obj_versions(G, g, out, seen, fixed)
        for gi, g in enumerate(groups):
            for a in (0, 1):
                self._obj_rows(G, g, objs, a, out, seen, fixed)

    def _obj_versions(self, G, g, out, seen, fixed):
        """Sizes / patterns: every copy that is not the majority version is flagged; with a clear majority the fix stamps the majority."""
        n = len(g)
        key = lambda o: min((o["P"].shape, o["P"].tobytes()), (o["P"].shape, o["P"][:, ::-1].tobytes()))
        vers = {}
        for o in g:
            vers.setdefault(key(o), []).append(o)
        if len(vers) == 1:
            return
        counts = sorted(((len(v), k) for k, v in vers.items()), reverse=True)
        clear = counts[0][0] >= 2 and counts[0][0] > n / 2 and (len(counts) == 1 or counts[0][0] > counts[1][0])
        if not clear:
            gs = sorted(g, key=lambda o: (o["r0"], o["c0"]))
            sizes = ", ".join(f"{o['w']}x{o['h']}" for o in gs)
            where = ", ".join(region_text([(o['r0'], o['c0']), (o['r1'], o['c1'])]) for o in gs[:4])
            cells, ndiff = [(int(r), int(c)) for o in g for r, c in zip(*np.where(o["mask"]))], None
            if n == 2:                               # show only the stitches that differ when one is laid over the other
                a, b = gs
                best, where_ = self._obj_best(a["P"], b["P"])
                flip, dy, dx = where_[0]
                Q = b["P"][:, ::-1] if flip else b["P"]
                bl = b["c0"] + (b["w"] - 1 if flip else 0)
                dcells = set()
                for (i, j), v in np.ndenumerate(a["P"]):
                    r, c = a["r0"] + i, a["c0"] + j
                    qi, qj = i - dy, j - dx
                    w = Q[qi, qj] if 0 <= qi < Q.shape[0] and 0 <= qj < Q.shape[1] else -1
                    if v >= 0 and w != v:
                        dcells.add((r, c))
                for (i, j), v in np.ndenumerate(Q):
                    qi, qj = i + dy, j + dx
                    if v >= 0 and not (0 <= qi < a["P"].shape[0] and 0 <= qj < a["P"].shape[1] and a["P"][qi, qj] == v):
                        c = (b["c1"] - j) if flip else (b["c0"] + j)
                        dcells.add((b["r0"] + i, c))
                if dcells:
                    cells, ndiff = sorted(dcells), len(dcells)
            msg = (f"{n} {self._sym_label(max(g[0]['share'], key=g[0]['share'].get))}-type objects that look like copies of one another "
                   f"({where}) are not identical (sizes {sizes} stitches wide x tall"
                   + (f"; {ndiff} stitch{'' if ndiff == 1 else 'es'} differ{'s' if ndiff == 1 else ''} when one is laid over the other" if ndiff else "")
                   + "). Copies should match; there is no majority version, so no change is proposed.")
            out.append((1, "review", cells, None, {"object_copies": n, "sizes": sizes, "layer": "object"}, msg))
            fixed.update(o["id"] for o in g)
            return
        T = vers[counts[0][1]][0]
        ref = vers[counts[0][1]]
        for o in g:
            if o in ref:
                continue
            best, where = self._obj_best(T["P"], o["P"])   # o's pattern placed on the template: invert to place the template on o
            cand = {}
            for flip, dy, dx in where:
                Q = T["P"][:, ::-1] if flip else T["P"]           # the majority version, in o's orientation
                top = o["r0"] - dy
                left = o["c0"] + dx + o["w"] - T["w"] if flip else o["c0"] - dx
                cand[(Q.tobytes(), Q.shape, top, left)] = (Q, top, left)
            # prefer the placement whose edges line up with the other copies
            def lined(c):
                Q, top, left = c
                return sum((left == p["c0"]) + (left + Q.shape[1] - 1 == p["c1"]) + (top == p["r0"]) + (top + Q.shape[0] - 1 == p["r1"])
                           for p in g if p is not o)
            ranked = sorted(cand.values(), key=lined, reverse=True)
            unique = len(ranked) == 1 or lined(ranked[0]) > lined(ranked[1])
            plan = None
            if unique and best >= SYM_OBJ_COPY:
                Q, top, left = ranked[0]
                plan = self._obj_plan(G, [(o, Q, top, left)])
            dw, dh = o["w"] - T["w"], o["h"] - T["h"]
            how = []
            if dw:
                how.append(f"{abs(dw)} stitch{'' if abs(dw) == 1 else 'es'} {'wider' if dw > 0 else 'narrower'}")
            if dh:
                how.append(f"{abs(dh)} stitch{'' if abs(dh) == 1 else 'es'} {'taller' if dh > 0 else 'shorter'}")
            ncell = len(plan[0]) if plan else int(round((1 - best) * max(o["area"], T["area"])))
            what = (" and ".join(how) if how else f"the same size") + (f", with {ncell} stitch{'' if ncell == 1 else 'es'} different" if ncell else "")
            msg = (f"{self._obj_label(o)} is {what} compared with the other {len(ref)} that match each other. "
                   + (f"Copying the matching version over it ({ncell} stitches change) makes them all the same."
                      if plan else "The matching version does not fit unambiguously (it would run into something, or could sit on either "
                                   "side), so no change is proposed."))
            ev = {"layer": "object", "size": f"{o['w']}x{o['h']}", "majority_size": f"{T['w']}x{T['h']}", "copies": n}
            fixed.add(o["id"])                         # spacing findings wait until this copy is settled
            if plan:
                out.append((0, "propose", plan[0], plan[1], ev, msg))
            else:
                out.append((1, "review", [(int(r), int(c)) for r, c in zip(*np.where(o["mask"]))], None, ev, msg))

    def _obj_rows(self, G, g, objs, a, out, seen, fixed):
        """Rows (a = 0) or columns (a = 1) of copies: alignment, gaps, outer margins, and mirror pairs around a central object."""
        b = 1 - a
        ext = lambda o, x: self._obj_hi(o, x) - self._obj_lo(o, x) + 1
        # clusters: copies whose cross-axis ranges overlap by half
        clusters, left = [], list(g)
        while left:
            cl = [left.pop(0)]
            grew = True
            while grew:
                grew = False
                for o in list(left):
                    if any(min(self._obj_hi(o, b), self._obj_hi(p, b)) - max(self._obj_lo(o, b), self._obj_lo(p, b)) + 1
                           >= 0.5 * min(ext(o, b), ext(p, b)) for p in cl):
                        cl.append(o)
                        left.remove(o)
                        grew = True
            if len(cl) >= 2:
                clusters.append(sorted(cl, key=lambda o: self._obj_lo(o, a)))
        side = (("left", "right"), ("top", "bottom"))
        for cl in clusters:
            n, key = len(cl), frozenset(o["id"] for o in cl)
            names = ("in a row", "in a column")[a]
            where = region_text([(min(o["r0"] for o in cl), min(o["c0"] for o in cl)), (max(o["r1"] for o in cl), max(o["c1"] for o in cl))])
            lab = self._sym_label(max(cl[0]["share"], key=cl[0]["share"].get))
            # central object between consecutive copies
            between = []
            for p, q in zip(cl, cl[1:]):
                mid = [o for o in objs if o not in cl and self._obj_lo(o, a) > self._obj_hi(p, a) and self._obj_hi(o, a) < self._obj_lo(q, a)
                       and min(self._obj_hi(o, b), self._obj_hi(p, b)) - max(self._obj_lo(o, b), self._obj_lo(p, b)) + 1 >= 0.5 * ext(p, b)]
                between.append(max(mid, key=lambda o: o["area"]) if mid else None)
            # (3) alignment of the cross-axis edge (only when the copies are equally big across)
            todo = [o for o in cl if o["id"] not in fixed]
            if len({ext(o, b) for o in cl}) == 1 and ("align", key, a) not in seen:
                vals = [self._obj_lo(o, b) for o in cl]
                if 1 <= max(vals) - min(vals) <= SYM_MAX_DIFF:
                    seen.add(("align", key, a))
                    cnt = Counter(vals).most_common()
                    major = cnt[0][0] if len(cl) >= 3 and cnt[0][1] > len(cl) / 2 else None
                    if major is None and n == 2 and between[0] is not None:
                        major = vals[0]                     # flanking a central object: the first is the reference
                    plan = None
                    if major is not None:
                        odd = [o for o in cl if self._obj_lo(o, b) != major]
                        pl = [(o, o["P"], o["r0"] + (major - o["r0"] if b == 1 else 0), o["c0"] + (major - o["c0"] if b == 0 else 0)) for o in odd]
                        plan = self._obj_plan(G, pl) if all(o["id"] not in fixed for o in odd) else None
                    word = "tops" if b == 1 else "left edges"
                    msg = (f"{n} copies of {lab} {names} ({where}) have {word} at {', '.join(str(v + 1) for v in vals)} (they should line up). "
                           + ("Shifting the odd one to match the "
                              + ("others" if len(cl) >= 3 else "first") + " aligns them." if plan else
                              "There is no clear majority (or a shift would run into something), so no change is proposed."))
                    ev = {"layer": "object", "alignment": word, "positions": [v + 1 for v in vals]}
                    if plan:
                        out.append((0, "propose", plan[0], plan[1], ev, msg))
                    else:
                        out.append((1, "review", [(int(r), int(c)) for o in cl for r, c in zip(*np.where(o["mask"]))], None, ev, msg))
            # (5) mirror pair around a central object: equal distance + same height
            for i, (p, q) in enumerate(zip(cl, cl[1:])):
                C = between[i]
                if a != 0 or C is None or ("pair", p["id"], q["id"]) in seen:
                    continue
                seen.add(("pair", p["id"], q["id"]))
                gl = self._obj_lo(C, a) - self._obj_hi(p, a) - 1
                gr = self._obj_lo(q, a) - self._obj_hi(C, a) - 1
                if 1 <= abs(gl - gr) <= SYM_MAX_DIFF and min(gl, gr) >= 1 and p["id"] not in fixed and q["id"] not in fixed:
                    d = abs(gl - gr)
                    far = q if gr > gl else p
                    plan = self._obj_move(G, [far], -d if far is q else d, a)
                    ws = ("left", "right") if a == 0 else ("above", "below")
                    msg = (f"{self._obj_label(p)} and {self._obj_label(q)} flank {self._obj_label(C)} but sit {gl} stitches from it on the "
                           f"{ws[0]} and {gr} on the {ws[1]}. "
                           + (f"Move the {'farther one' } {d} stitch{'' if d == 1 else 'es'} toward the middle one so both sides match."
                              if plan else "A move would run into something, so no change is proposed."))
                    ev = {"layer": "object", "gap_" + ws[0]: gl, "gap_" + ws[1]: gr}
                    if plan:
                        out.append((0, "propose", plan[0], plan[1], ev, msg))
                    else:
                        out.append((1, "review", [(int(r), int(c)) for o in (p, q) for r, c in zip(*np.where(o["mask"]))], None, ev, msg))
            # (4) spacing along the row: gaps between neighbours with nothing between, and the outer margins
            if any(c is not None for c in between) or any(o["id"] in fixed for o in cl):
                continue
            gaps = [self._obj_lo(q, a) - self._obj_hi(p, a) - 1 for p, q in zip(cl, cl[1:])]
            if n >= 3 and 1 <= max(gaps) - min(gaps) <= SYM_MAX_DIFF and ("ogap", key, a) not in seen:
                seen.add(("ogap", key, a))
                plan = None
                if n == 3 and abs(gaps[0] - gaps[1]) == 2 and cl[1]["id"] not in fixed:
                    plan = self._obj_move(G, [cl[1]], -1 if gaps[0] > gaps[1] else 1, a)
                msg = (f"The gaps between {n} copies of {lab} {names} ({where}) are {' and '.join(map(str, gaps)) if n == 3 else ', '.join(map(str, gaps))} "
                       f"stitches, not even"
                       + ("; shift the middle one 1 stitch toward the bigger gap to even them." if plan else
                          "; moving one 1 stitch (an end one, if the gaps differ by 1) evens them."))
                ev = {"layer": "object", "gaps": gaps}
                if plan:
                    out.append((0, "propose", plan[0], plan[1], ev, msg))
                else:
                    out.append((1, "review", [(int(r), int(c)) for o in cl for r, c in zip(*np.where(o["mask"]))], None, ev, msg))
            lm, rm = self._obj_margin(G, cl[0], a, -1), self._obj_margin(G, cl[-1], a, 1)
            if lm is not None and rm is not None and min(lm, rm) >= 1 and 1 <= abs(lm - rm) <= SYM_MAX_DIFF and ("omargin", key, a) not in seen:
                seen.add(("omargin", key, a))
                d = 1 if rm > lm else -1
                plan = self._obj_move(G, cl, d, a) if abs(lm - rm) == 2 and not any(o["id"] in fixed for o in cl) else None
                ws = side[a]
                move = {(0, 1): "right", (0, -1): "left", (1, 1): "down", (1, -1): "up"}[(a, d)]
                msg = (f"{n} copies of {lab} {names} ({where}) have {self._sym_st(lm)} of {self._sym_label(cl[0]['f'])} on the {ws[0]} side "
                       f"and {rm} on the {ws[1]} side. "
                       + (f"Shift all of them 1 stitch {move} to center the group." if plan else
                          "Add or remove a stitch of margin on one side to center the group."))
                ev = {"layer": "object", "margin_" + ws[0]: lm, "margin_" + ws[1]: rm}
                if plan:
                    out.append((0, "propose", plan[0], plan[1], ev, msg))
                else:
                    out.append((1, "review", [(int(r), int(c)) for o in cl for r, c in zip(*np.where(o["mask"]))], None, ev, msg))

    def _sym_mirror_scan(self, G, region):
        """Best left-right mirror axis for the stitches in `region` (boolean grid): (score, axis*2, breakers) with breakers a list of
        ((r, c), partner color, partner (r, c)), one per mismatched pair (the right-hand cell, to take its left partner's color). Axis*2 is odd for a half-integer axis (between two columns)."""
        nr, nc = G.shape
        cols = np.where(region.any(axis=0))[0]
        mid = int(cols.min() + cols.max())
        best, cc = None, np.arange(nc)
        for a2 in range(mid - 2 * SYM_AXIS_SLACK, mid + 2 * SYM_AXIS_SLACK + 1):
            pcc = (a2 - cc).clip(0, nc - 1)
            ok = ((a2 - cc) >= 0) & ((a2 - cc) < nc)
            comp = (region | region[:, pcc]) & ok[None, :]
            n = int(comp.sum())
            if n == 0:
                continue
            bad = comp & (G != G[:, pcc])
            score = 1.0 - bad.sum() / n
            if best is None or score > best[0] + 1e-9 or (abs(score - best[0]) < 1e-9 and abs(a2 - mid) < abs(best[1] - mid)):
                best = (score, a2, bad, pcc)
        if best is None:
            return None
        score, a2, bad, pcc = best

        breakers = []
        for i, j in zip(*np.where(bad)):
            p = int(pcc[j])
            if p > j:                         # one entry per mismatched pair: the right-hand cell takes its left partner's color
                breakers.append(((int(i), p), int(G[i, j]), (int(i), int(j))))
        return score, a2, breakers

    def _sym_mirror(self, G, out):
        fig = ~self.bare[G]
        regions = [("The whole figure", fig)]
        for k in range(self.K):
            if self.bare[k]:
                continue
            lab, cnt = ndimage.label(G == k)
            for i in range(1, cnt + 1):
                m = ndimage.binary_fill_holes(lab == i)
                if SYM_MIRROR_MIN_AREA <= m.sum() < 0.9 * fig.sum():
                    rs = np.where(m.any(axis=1))[0]
                    regions.append((f"The {self._sym_label(k)} area (rows {int(rs.min()) + 1}-{int(rs.max()) + 1})", m))
        used = {tuple(c) for _, act, cells, *_ in out if act == "propose" for c in cells}   # a stitch another finding already fixes
        for name, m in regions:
            res = self._sym_mirror_scan(G, m)
            if res is None:
                continue
            score, a2, br = res
            nb = len(br)
            if score < SYM_MIRROR_MIN or not 1 <= nb <= SYM_MIRROR_BREAK_MAX or nb > SYM_MIRROR_BREAK_SHARE * m.sum():
                continue
            cells = [t for t, _, _ in br]
            if all(t in used or src in used for t, _, src in br):
                continue
            used.update(cells)
            used.update(src for _, _, src in br)
            axis = f"down column {a2 // 2 + 1}" if a2 % 2 == 0 else f"between columns {a2 // 2 + 1} and {a2 // 2 + 2}"
            lst = ", ".join(rc1(r, c) for r, c in sorted(cells)[:6]) + (", ..." if nb > 6 else "")
            msg = (f"{name} is {100 * score:.1f}% left-right mirror-symmetric (axis {axis}), but {nb} mirror pair{'' if nb == 1 else 's'} "
                   f"do{'es' if nb == 1 else ''}n't match. Copying the left side onto the right at {lst} makes it symmetric. "
                   f"Skip this if the difference is deliberate.")
            out.append((0, "propose", cells, [c for _, c, _ in br],
                        {"mirror_score": round(float(score), 4), "breaking_stitches": nb, "region_stitches": int(m.sum()),
                         "axis_times_2": int(a2)}, msg))

    def _sym_outline(self, G, out):
        """Lopsided outlines: a ring of one color around a shape that is mirror-symmetric (the shape inside the ring), where the
        ring is a stitch fatter on one side. Proposes the ring color on the thin side's missing cells (adds only). Nested rings
        (band + edge): the inner one is reported first; re-run after fixing it."""
        nr, nc = G.shape
        cc = np.arange(nc)

        def mirror(m, a2):
            p = a2 - cc; ok = (p >= 0) & (p < nc)
            m2 = np.zeros_like(m); m2[:, ok] = m[:, p[ok]]
            return m2

        used = {tuple(c) for _, act, cells, *_ in out if act == "propose" for c in cells}
        for k in range(self.K):
            if self.bare[k]:
                continue
            lab, cnt = ndimage.label(G == k, structure=np.ones((3, 3)))   # 8-connected: ring steps touch at corners
            for i in range(1, cnt + 1):
                ring = lab == i
                sil = ndimage.binary_fill_holes(ring)
                inner = sil & ~ring
                if inner.sum() < SYM_MIRROR_MIN_AREA:
                    continue                  # not a ring around a shape
                if ndimage.binary_erosion(ring).sum() > 0.1 * ring.sum():
                    continue                  # a wall or field around a feature, not a thin outline (those are the centering checks')
                if ndimage.label(inner)[1] > 1:
                    continue                  # a grid (rack wires, lattice, plaid lines) splits the inside into cells; one shape's outline doesn't
                cols = np.where(inner.any(axis=0))[0]
                mid = int(cols.min() + cols.max())
                score, a2 = max((1 - (inner ^ mirror(inner, a)).sum() / max((inner | mirror(inner, a)).sum(), 1), a)
                                for a in range(mid - 2, mid + 3))
                add = mirror(sil, a2) & ~sil
                nb = int(add.sum())
                if score < 0.98 or not 1 <= nb <= max(SYM_MIRROR_BREAK_MAX, ring.sum() // 4):
                    continue
                cells = [(int(r), int(c)) for r, c in zip(*np.where(add)) if (int(r), int(c)) not in used]
                if not cells:
                    continue
                used.update(cells)
                rs = np.where(sil.any(axis=1))[0]
                lst = ", ".join(rc1(r, c) for r, c in sorted(cells)[:6]) + (", ..." if len(cells) > 6 else "")
                msg = (f"The {self._sym_label(k)} outline (rows {int(rs.min()) + 1}-{int(rs.max()) + 1}) is lopsided: the shape inside is "
                       f"mirror-symmetric but the outline is a stitch fatter on one side at {len(cells)} spot{'' if len(cells) == 1 else 's'}. "
                       f"Adding {self._sym_label(k)} at {lst} makes both sides match (copy the extra edge stitch across; don't remove "
                       f"it, that reopens a tent gap). Re-run after: an outer ring may need the same.")
                out.append((0, "propose", cells, [k] * len(cells),
                            {"inner_mirror_score": round(float(score), 4), "added_stitches": len(cells), "axis_times_2": int(a2)}, msg))

    def _sym_axis_drift(self, G, out):
        """One object, two center lines (the maker 2026-10-25, Lucy's lamppost): a tall one-color shape whose rows are centered on
        two lines exactly half a stitch apart (an odd-width lantern on an even-width post). The mirror test can't see it (no one
        axis fits), so it is reported here: the rows on the minority line are the part to redraw from one half, mirrored."""
        for k in range(self.K):
            if self.bare[k]:
                continue
            lab, cnt = ndimage.label(G == k)
            for i in range(1, cnt + 1):
                m = lab == i
                rows = np.where(m.any(axis=1))[0]
                if len(rows) < SYM_DRIFT_MIN_ROWS or m.sum() < SYM_DRIFT_MIN_AREA:
                    continue
                c2 = {}
                for r in rows:
                    cs = np.where(m[r])[0]
                    c2.setdefault(int(cs.min() + cs.max()), []).append(int(r))
                top = sorted(c2.items(), key=lambda kv: -len(kv[1]))[:2]
                if len(top) < 2 or abs(top[0][0] - top[1][0]) != 1:
                    continue
                (a_main, r_main), (a_off, r_off) = top
                # a PART on the other line = at least SYM_DRIFT_MIN_BAND consecutive rows (a lantern); a 1-2 row bump (a branch
                # stitch on a trunk, a skirt step) only nudges the center and is not a second center line
                if (max(b - a + 1 for a, b in _runs(r_off)) < SYM_DRIFT_MIN_BAND
                        or len(r_main) + len(r_off) < SYM_DRIFT_SHARE * len(rows)):
                    continue
                line = lambda a2: f"down column {a2 // 2 + 1}" if a2 % 2 == 0 else f"between columns {a2 // 2 + 1} and {a2 // 2 + 2}"
                span = lambda rr: ", ".join(f"{a + 1}-{b + 1}" if a != b else f"{a + 1}" for a, b in _runs(rr))
                cells = [(int(r), int(c)) for r in r_off for c in np.where(m[r])[0]]
                msg = (f"The {self._sym_label(k)} shape (rows {int(rows.min()) + 1}-{int(rows.max()) + 1}) is built on two center lines "
                       f"half a stitch apart: rows {span(r_main)} are centered {line(a_main)}, rows {span(r_off)} {line(a_off)}. "
                       f"Parts of one object (a lantern and its post, a roof and its walls) should share one center line: redraw "
                       f"rows {span(r_off)} from one half, mirrored on the main line (an odd-width part on an even-width post "
                       f"becomes one stitch wider or narrower). Skip this if the offset is deliberate.")
                out.append((1, "review", cells, None, {"layer": "axis_drift", "axis_main_times_2": a_main,
                            "axis_off_times_2": a_off, "rows_main": len(r_main), "rows_off": len(r_off)}, msg))

    def check_symmetry(self):
        G = self.cells
        fig = int((~self.bare[G]).sum())
        if fig == 0:
            return
        lab, off, cands = np.zeros(G.shape, int), 0, {}
        for k in range(self.K):
            if self.bare[k]:
                continue
            l, cnt = ndimage.label(G == k)
            lab[l > 0] = l[l > 0] + off
            for i in range(1, cnt + 1):
                m = l == i
                rs, cs = np.where(m)
                area, bbox = int(m.sum()), int((rs.max() - rs.min() + 1) * (cs.max() - cs.min() + 1))
                h, w = int(rs.max() - rs.min() + 1), int(cs.max() - cs.min() + 1)
                if SYM_MIN_AREA <= area <= SYM_MAX_FEATURE * fig and area >= SYM_MIN_FILL * bbox and area >= SYM_MIN_THIN_AREA:
                    cands[off + i] = {"k": k, "mask": m, "compact": min(h, w) >= SYM_MIN_SIDE}
            off += cnt
        out, seen = [], set()
        self._sym_axis(0, G, lab, cands, out, seen)
        self._sym_axis(1, G.T, lab.T, cands, out, seen)
        self._obj_layer(G, fig, out, seen)
        self._sym_mirror(G, out)
        self._sym_outline(G, out)
        self._sym_axis_drift(G, out)
        out.sort(key=lambda t: t[0])         # findings with a concrete proposal first (stable)
        for _, action, cells, proposed, ev, msg in out[:SYM_MAX_FINDINGS]:
            self.add("symmetry", action, cells, proposed, ev, msg)
        if len(out) > SYM_MAX_FINDINGS:
            self.add("symmetry", "review", [], None, {"not_listed": len(out) - SYM_MAX_FINDINGS},
                     f"{len(out) - SYM_MAX_FINDINGS} more spacing differences were found and are not listed here.")

    # -- driver ------------------------------------------------------------
    def run(self):
        self.check_image_detail()
        self.check_mapping()
        if self.cells_ok and self.stats is not None:
            self.check_missing_paint()
            self.check_isolated()
            self.check_lost_dark()
            self.check_wrong_color()
            self.check_close_colors()
            self.check_lettering()
            self.check_tent_gaps()
            self.check_thin_lines()
            self.check_low_use()
            self.check_symmetry()
            self.check_geometry_sanity()
        elif self.cells_ok:
            # no source: the checks that don't need pixels still run
            self.check_isolated()
            self.check_close_colors()
            self.check_lettering()
            self.check_tent_gaps()
            self.check_thin_lines()
            self.check_low_use()
            self.check_symmetry()
        self.link_related()
        order = {k: i for i, (k, _) in enumerate(CHECKS)}
        self.findings.sort(key=lambda f: (order[f["check"]], f["cells"][0] if f["cells"] else [-1, -1]))
        return self


def summarize(findings, confirmed):
    by = {}
    for k, _ in CHECKS:
        by[k] = {"recommended": 0, "inspect": 0, "fine": 0, "with_proposal": 0}
    for f in findings + confirmed:
        by[f["check"]][f["tier"]] += 1
        if f["tier"] != "fine" and f.get("proposed") and any(p is not None for p in f["proposed"]):
            by[f["check"]]["with_proposal"] += 1
    return by


def check_file(cells_json, source=None, box=None, bow=None, mesh=None, size_in=None, out=None, quiet=False):
    """Run the whole Needlepoint Check on a cells JSON. Returns (report_dict, out_path)."""
    cells_json = Path(cells_json)
    data, img, geom, how = load_chart_with_source(cells_json, source=source, box=box, bow=bow, mesh=mesh)
    ck = Checker(data, img, geom, mesh=mesh, size_in=size_in, how=how).run()
    rec = data.get("source") or {}
    report = {
        "name": data.get("name"),
        "generated": datetime.datetime.now().isoformat(timespec="seconds"),
        "cells_file": cells_json.name,
        "grid": {"nc": data["nc"], "nr": data["nr"]},
        "mesh": ck.mesh,
        "size_in": size_in,
        "source": {"path": rec.get("path"), "abspath": rec.get("abspath"), "geometry": geom, "how": how,
                   "usable": img is not None},
        "thresholds": {"core_inset": CORE_INSET, "min_px_per_stitch": MIN_PX_PER_STITCH,
                       "support_strong": SUPPORT_STRONG, "de_good": DE_GOOD, "de_poor": DE_POOR,
                       "close_de": CLOSE_DE, "lowuse_min": LOWUSE_MIN, "lowuse_frac": LOWUSE_FRAC,
                       "thin_min_len": THIN_MIN_LEN, "dark_drop": DARK_DROP,
                       "letter_glyph_max": LETTER_GLYPH_MAX, "letter_min_glyphs": LETTER_MIN_GLYPHS,
                       "letter_thin_share": LETTER_THIN_SHARE, "letter_contrast_de": LETTER_CONTRAST_DE,
                       "sym_max_diff": SYM_MAX_DIFF, "sym_mirror_min": SYM_MIRROR_MIN,
                       "sym_mirror_break_max": SYM_MIRROR_BREAK_MAX, "sym_max_findings": SYM_MAX_FINDINGS},
        "numbering": "cells are [row, col], 0-based in this file; messages and the editor count from 1",
        "summary": {"by_check": summarize(ck.findings, ck.confirmed)},
        "findings": ck.findings,
        "confirmed": ck.confirmed,
    }
    s = report["summary"]
    s["source_agreement"] = None if ck.agreement is None else round(ck.agreement, 4)
    # Symmetry & spacing is a craft question, not a defect (the maker 2026-10-24: "Not everything has to be
    # symmetrical, but we want to think about it"), so it is counted apart and never blocks the 0-recommended gate.
    s["recommended"] = sum(1 for f in ck.findings if f["tier"] == "recommended" and f["check"] != "symmetry")
    s["symmetry_to_consider"] = sum(1 for f in ck.findings if f["check"] == "symmetry" and f["tier"] != "fine")
    s["inspect"] = sum(1 for f in ck.findings if f["tier"] == "inspect")
    s["fine"] = len(ck.confirmed)
    if out is None:
        base = cells_json.stem
        for suf in ("_cells_edited", "_cells"):
            if base.endswith(suf):
                base = base[: -len(suf)]
                break
        out = cells_json.parent / f"{base}_check.json"
    out = Path(out)
    with open(out, "w") as f:
        json.dump(report, f, indent=1)
    if not quiet:
        print_summary(report, out)
    return report, out


def print_summary(report, out):
    print("=" * 78)
    print(f"NEEDLEPOINT CHECK  {report['name']}  {report['grid']['nc']}x{report['grid']['nr']}  "
          f"(vs source; nothing is changed, review in the Stitch Studio editor)")
    print(f"  source: {report['source']['how']}")
    by = report["summary"]["by_check"]
    print(f"  {'':28s} {'RECOMMENDED':>11s} {'inspect':>9s} {'left as is':>11s}")
    for k, title in CHECKS:
        b = by[k]
        print(f"  {title:28s} {b['recommended']:11d} {b['inspect']:9d} {b['fine']:11d}")
    s = report["summary"]
    print(f"  Recommended corrections (you decide each): {s['recommended']}   "
          f"Optional inspections (inspect if needed): {s['inspect']}   Checked and left as is: {s['fine']}")
    if s.get("symmetry_to_consider"):
        print(f"  Symmetry & spacing to consider (her call, not a defect; not in the count above): "
              f"{s['symmetry_to_consider']}")
        # print them, not just the count: a counted-but-unread finding is how Lucy's off-axis lantern got through (2026-10-25)
        sym = [f for f in report["findings"] if f["check"] == "symmetry" and f["tier"] != "fine"]
        for f in sym[:SYM_PRINT_MAX]:
            print(f"    - {f['message']}")
        if len(sym) > SYM_PRINT_MAX:
            print(f"    - ... {len(sym) - SYM_PRINT_MAX} more in the report")
    print(f"  wrote {out}")
    print("=" * 78)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cells_json")
    ap.add_argument("--source", default=None, help="source image (needed only if the JSON doesn't record it)")
    ap.add_argument("--box", default=None, help="L,T,R,B of the chart in the source image (older JSONs)")
    ap.add_argument("--bow-x", type=float, default=0.0)
    ap.add_argument("--bow-y", type=float, default=0.0)
    ap.add_argument("--mesh", type=int, default=None)
    ap.add_argument("--size-in", type=float, default=None, help="target finished width in inches (image-detail check)")
    ap.add_argument("--out", default=None)
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args()
    check_file(a.cells_json, source=a.source, box=a.box, bow=(a.bow_x, a.bow_y), mesh=a.mesh,
               size_in=a.size_in, out=a.out, quiet=a.quiet)


if __name__ == "__main__":
    main()
