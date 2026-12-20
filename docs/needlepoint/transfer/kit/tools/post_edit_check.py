#!/usr/bin/env python3
"""
post_edit_check.py -- the POST-EDIT CHECK: after the maker hand-edits a design in the Stitch Studio editor, compare
BEFORE vs AFTER and write ONE self-contained local HTML report (images embedded as base64 PNG, no CDN, no server;
double-click it, it works from file://). It never changes a design and opens nothing itself: the caller opens the page.

Read it like a stitcher, not a programmer: rows and columns count from 1 on the page (the JSON findings are 0-based).
White (255,255,255) = BARE CANVAS, never stitched or printed; it is excluded by CLASS (palette entry), never by
"is this RGB close to white". Every color judgment is dE2000 from color_metrics.py (never RGB distance).

Page sections
  1. Before / after picture + every changed stitch outlined ("N stitches changed")
  2. Color checks: colors too close to tell apart (dE2000 < 9.0 or the same DMC floss), colors the edit ADDED or REMOVED,
     tiny colors (< max(3, 0.2% of stitches)), NEW stray single stitches (strays the original had are left alone)
  3. Design against the background (only with a background): edge stitches that blend into it, white cells that leave a
     bare gap in the background
  4. Tape key: how many boxes the key needs (an approximation of build_transfer.py's key; flags > 12)
  5. Floss list + "Do you want to color swap?": nearest DMC and the closest thread the maker OWNS per color, a checkbox per
     color (pre-checked when dE <= 6), a live "Preview with my threads" picture, and a "Copy for Claude" button.
Every finding defaults to "Keep as is". NOTHING is ever applied by this report.

Her threads (threads/thread_colors_photo.json): every color there is a PHOTO ESTIMATE, never exact. Filters: a thread whose
`mesh` list exists and lacks this canvas mesh is dropped (Artiste = 18 only); `mesh: null` = "mesh fit not confirmed" (kept,
tagged); variegated threads and anything "metallic" are never used for matching. Order = PRIORITY (she prefers pearl).
Per design color the pick is tiered: the first PRIORITY kind with a thread within dE 3, else within 6, else within 10.

Python API
    run_post_edit_check(before, after, mesh, background=None, out_html=None, threads_json=THREADS_JSON) -> dict
        before/after = cells JSON path; before may also be a design .npy (RGB (h,w,3), or class indices (h,w) with the
        palette taken from `after`). Writes out_html (default <after stem>_post_edit_check.html) and a sibling .json.
    apply_swaps(after_json, swaps, out_json, threads_json=THREADS_JSON) -> path (a str with a .warnings list)
        swaps = {palette index (0-based int), "#N" (1-based), or palette name: thread id}. Writes a NEW cells JSON.
    write_stash(out_json, mesh, threads_json=THREADS_JSON) -> path   (image_to_chart.py --stash format)

CLI
    post_edit_check.py AFTER.json --before BEFORE.json|.npy --mesh 13
        [--background-json '{"shape":"circle","size_in":3.5,"pattern":"solid","color":[204,217,177]}'] [--out OUT.html]
    post_edit_check.py --apply-swaps "Truck Blue=P07;Tan=F18" --after X.json --out Y.json
    post_edit_check.py --write-stash OUT.json --mesh 13
"""
import argparse
import base64
import html as _html
import io
import json
import sys
import warnings
from collections import Counter
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage

from tools import paths
from tools.color_metrics import de2000_matrix, rgb_de2000
from tools.dmc_match import nearest_dmc

THREADS_JSON = None       # None = the stash in MEDIA (paths.threads_json()), resolved when a function runs

# ---- thresholds (all dE2000) ---------------------------------------------------------------------------------------
CLOSE_DE = 9.0            # same as chart_resample.PALETTE_MERGE_WARN_DE
EDGE_DE = 10.0            # design edge vs background color
OWN_SAME, OWN_CLOSE, OWN_MAX = 3.0, 6.0, 10.0
TINY_MIN, TINY_FRAC = 3, 0.002
KEY_ROOM = 12             # tape key: flag above this (approximation of build_transfer.py's tape fit)

# the maker prefers pearl. loops_threads has no data yet; it stays first so it wins the day it gets some.
PRIORITY = ["loops_threads", "iris_pearl", "artiste_pearl", "iris_floss"]
KIND_LABEL = {"loops_threads": "Loops & Threads", "iris_pearl": "Iris pearl", "artiste_pearl": "Artiste pearl",
              "iris_floss": "Iris floss"}
BARE = (255, 255, 255)
SENTINEL = (254, 1, 253)  # internal "unfilled" marker for the background composition
MAGENTA = (255, 0, 170)


# =====================================================================================================================
# loading
# =====================================================================================================================
class Design:
    """cls = palette-index matrix, rgb = per-cell color, bare = per-cell bare-canvas mask (by CLASS)."""

    def __init__(self, name, mesh, cls, palette):
        self.name, self.mesh, self.cls, self.palette = name, mesh, np.asarray(cls, int), palette
        self.nr, self.nc = self.cls.shape
        prgb = np.array([p["rgb"] for p in palette], dtype=np.uint8)
        self.rgb = prgb[self.cls]
        bare_cls = np.array([tuple(int(v) for v in p["rgb"]) == BARE for p in palette], dtype=bool)
        self.bare = bare_cls[self.cls]

    def color_counts(self):
        """{rgb tuple: stitches} for stitched (non-bare) cells."""
        c = Counter(tuple(int(v) for v in x) for x in self.rgb[~self.bare])
        return dict(c)

    def name_of(self, rgb):
        for p in self.palette:
            if tuple(int(v) for v in p["rgb"]) == tuple(rgb):
                return p.get("name") or hexof(rgb)
        return hexof(rgb)


def hexof(rgb):
    return "#%02x%02x%02x" % tuple(int(v) for v in rgb)


def load_design(path, palette_from=None, mesh=None):
    path = Path(path)
    if path.suffix.lower() == ".npy":
        arr = np.load(path)
        if arr.ndim == 3:
            flat = arr.reshape(-1, 3).astype(np.uint8)
            uniq = {}
            pal = []
            names = {tuple(int(v) for v in p["rgb"]): p.get("name") for p in (palette_from or [])}
            # keep the AFTER palette order for colors it knows, then any extra colors
            for p in (palette_from or []):
                t = tuple(int(v) for v in p["rgb"])
                uniq[t] = len(pal)
                pal.append({"name": p.get("name"), "rgb": list(t)})
            cls = np.zeros(arr.shape[:2], int)
            for r in range(arr.shape[0]):
                for c in range(arr.shape[1]):
                    t = tuple(int(v) for v in arr[r, c])
                    if t not in uniq:
                        uniq[t] = len(pal)
                        pal.append({"name": names.get(t) or hexof(t), "rgb": list(t)})
                    cls[r, c] = uniq[t]
            return Design(path.stem, mesh, cls, pal)
        if palette_from is None:
            raise ValueError("a 2-D class-index .npy needs the palette from the AFTER file")
        return Design(path.stem, mesh, arr.astype(int), palette_from)
    data = json.loads(path.read_text())
    cls = np.array(data["cells"], dtype=int).reshape(data["nr"], data["nc"])
    return Design(data.get("name") or path.stem, data.get("mesh") or mesh, cls, data["palette"])


# =====================================================================================================================
# her threads
# =====================================================================================================================
def load_owned(threads_json, mesh):
    """Owned SOLID threads usable on this mesh, in PRIORITY order. Variegated and metallic never appear."""
    raw = json.loads(Path(threads_json or paths.threads_json()).read_text())
    out = []
    for t in raw:
        kind = str(t.get("kind", ""))
        if t.get("hidden"):
            continue                                # duplicates she crossed out: not owned
        if t.get("variegated") or "metallic" in kind.lower():
            continue
        m = t.get("mesh")
        if isinstance(m, (list, tuple)) and mesh not in m:
            continue                                # e.g. Artiste = 18 only
        out.append({"id": t["id"], "kind": kind, "name": t.get("name") or "", "rgb": [int(v) for v in t["rgb"]],
                    "hex": t.get("hex") or hexof(t["rgb"]), "source": t.get("source", "photo estimate"),
                    "mesh_confirmed": isinstance(m, (list, tuple)), "label": t.get("label")})
    # unknown kinds (e.g. loops_pearl, dmc_pearl) are owned solid threads placed after the PRIORITY list
    rank = {k: i for i, k in enumerate(PRIORITY)}
    out.sort(key=lambda t: (rank.get(t["kind"], len(PRIORITY)), t["id"]))
    return out


def kind_label(kind):
    return KIND_LABEL.get(kind, kind.replace("_", " ").title())


def thread_label(t):
    return f'{t["id"]} {t["name"]}'.strip()


def match_owned(rgbs, owned):
    """For each design color: best owned thread per kind (PRIORITY order) and the tiered pick."""
    if not owned or not rgbs:
        return [{"per_kind": [], "pick": None} for _ in rgbs]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        D = de2000_matrix(np.array(rgbs, float), np.array([t["rgb"] for t in owned], float))
    kinds = []
    for t in owned:
        if t["kind"] not in kinds:
            kinds.append(t["kind"])
    res = []
    for i in range(len(rgbs)):
        per_kind = []
        for k in kinds:
            idx = [j for j, t in enumerate(owned) if t["kind"] == k]
            j = min(idx, key=lambda j: D[i, j])
            per_kind.append({"kind": k, "thread": owned[j], "de": float(D[i, j])})
        pick = None
        for tier in (OWN_SAME, OWN_CLOSE, OWN_MAX):
            for pk in per_kind:
                if pk["de"] <= tier:
                    pick = pk
                    break
            if pick:
                break
        res.append({"per_kind": per_kind, "pick": pick})
    return res


def verdict_for(pick, dmc):
    """the maker's lean-toward-my-threads rule. Suggestion only, never applied."""
    dnum = f'DMC {dmc[1]} {dmc[2]}'
    if pick is None:
        return {"level": "buy", "text": f"Need to buy: DMC {dmc[1]} {dmc[2]} (pearl if available)", "de": None}
    t, de = pick["thread"], pick["de"]
    lab = f"{thread_label(t)} ({kind_label(t['kind'])})"
    if de <= OWN_SAME:
        return {"level": "same", "text": f"Use your {lab} — looks the same", "de": de}
    if de <= OWN_CLOSE:
        return {"level": "slight", "text": f"Use your {lab}? slightly different", "de": de}
    return {"level": "change", "de": de,
            "text": f"Your closest is {lab} — it would change the look a bit; or buy {dnum}"}


# =====================================================================================================================
# analysis helpers
# =====================================================================================================================
def strays(rgb, bare):
    """Stitched cells with no 4-neighbor of the same color."""
    H, W = bare.shape
    has = np.zeros((H, W), bool)
    eq = np.all(rgb[1:] == rgb[:-1], axis=-1) & ~bare[1:] & ~bare[:-1]
    has[1:] |= eq
    has[:-1] |= eq
    eq = np.all(rgb[:, 1:] == rgb[:, :-1], axis=-1) & ~bare[:, 1:] & ~bare[:, :-1]
    has[:, 1:] |= eq
    has[:, :-1] |= eq
    return ~bare & ~has


def neighbors4(r, c, H, W):
    for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        rr, cc = r + dr, c + dc
        if 0 <= rr < H and 0 <= cc < W:
            yield rr, cc


def touching_cells(rgb, bare, ca, cb):
    """Cells of color ca that have a 4-neighbor of color cb (and vice versa), as a list of (r, c)."""
    H, W = bare.shape
    ma = np.all(rgb == np.array(ca), axis=-1) & ~bare
    mb = np.all(rgb == np.array(cb), axis=-1) & ~bare
    out = set()
    for r, c in zip(*np.nonzero(ma)):
        if any(mb[rr, cc] for rr, cc in neighbors4(r, c, H, W)):
            out.add((int(r), int(c)))
    for r, c in zip(*np.nonzero(mb)):
        if any(ma[rr, cc] for rr, cc in neighbors4(r, c, H, W)):
            out.add((int(r), int(c)))
    return sorted(out)


def analyze_background(after, spec, mesh):
    """Compose the background exactly the way build_transfer.py does, then judge the design edge.
    Works on a sentinel instead of white so a white pattern color can never be mistaken for bare canvas."""
    from tools.bg_patterns import compose_background
    shape = spec["shape"]
    size = spec["size_in"]
    bw_in, bh_in = (size, size) if shape in ("circle", "square") else size
    bw, bh = round(bw_in * mesh), round(bh_in * mesh)
    des = after.rgb.copy()
    des[after.bare] = SENTINEL
    out, rep = compose_background(des, spec, bw, bh, SENTINEL)
    dr, dc = after.nr, after.nc
    from tools.bg_patterns import place
    gh, gw, r0, c0 = place(dr, dc, bw, bh, spec.get("offset"))
    padbare = np.ones((gh, gw), bool)
    padbare[r0:r0 + dr, c0:c0 + dc] = after.bare
    is_s = np.all(out == np.array(SENTINEL), axis=-1)
    filled = padbare & ~is_s                         # bare cells that became background
    from tools.bg_patterns import shape_edge_dist
    yy, xx = np.mgrid[0:gh, 0:gw]
    edge_dist = shape_edge_dist(shape, bw, bh, gh, gw, spec.get("radius", 0))
    inside = edge_dist >= 0
    region = np.zeros((gh, gw), bool)
    region[r0:r0 + dr, c0:c0 + dc] = True

    # 1. design-edge cells that blend into the background
    groups = {}
    for r, c in zip(*np.nonzero(region & ~padbare)):
        best = None
        for rr, cc in neighbors4(r, c, gh, gw):
            if filled[rr, cc]:
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore", RuntimeWarning)
                    de = float(rgb_de2000(out[r, c].astype(float), out[rr, cc].astype(float)))
                if best is None or de < best[0]:
                    best = (de, tuple(int(v) for v in out[rr, cc]))
        if best and best[0] < EDGE_DE:
            key = (tuple(int(v) for v in out[r, c]), best[1])
            g = groups.setdefault(key, {"cells": [], "de": best[0]})
            g["cells"].append((int(r - r0), int(c - c0)))
            g["de"] = min(g["de"], best[0])
    edge_close = [{"color": list(k[0]), "bg_color": list(k[1]), "de": v["de"], "cells": sorted(v["cells"])}
                  for k, v in groups.items()]
    edge_close.sort(key=lambda g: g["de"])

    # 2. bare (white) cells that stay unpainted yet sit on the design's outer edge -> a bare gap in the background
    near_fill = ndimage.binary_dilation(filled, structure=np.ones((3, 3), bool))
    unfilled_bare = padbare & is_s & inside & region
    gap = unfilled_bare & near_fill
    enclosed = unfilled_bare & ~near_fill
    white_gaps = sorted((int(r - r0), int(c - c0)) for r, c in zip(*np.nonzero(gap)))
    n_enclosed = int(enclosed.sum())

    # key colors after composition (what the tape key would need)
    cnt = Counter(tuple(int(v) for v in x) for x in out.reshape(-1, 3) if tuple(int(v) for v in x) != SENTINEL)
    return {"edge_close": edge_close, "white_gaps": white_gaps, "enclosed_bare": n_enclosed,
            "outside": int(rep["outside"]), "filled": int(rep["filled"]), "size_stitches": [bw, bh],
            "composed_counts": cnt, "bg_color_counts": {k: v for k, v in cnt.items()
                                                         if k not in after.color_counts()}}


# =====================================================================================================================
# drawing
# =====================================================================================================================
HATCH_A, HATCH_B = (246, 246, 246), (221, 226, 233)


def _font(size):
    try:
        return ImageFont.load_default(size=size)
    except Exception:
        return ImageFont.load_default()


def render_cells(rgb, bare, scale, dots=None):
    """One solid square per cell, nearest-neighbor; bare canvas = pale diagonal hatch. dots = bool mask of cells that
    get a small center dot (used by the thread preview to mark 'stays as designed')."""
    H, W = bare.shape
    big = np.repeat(np.repeat(rgb, scale, 0), scale, 1).astype(np.uint8)
    yy, xx = np.mgrid[0:H * scale, 0:W * scale]
    hatch = np.where((((xx + yy) // 4) % 2 == 0)[..., None], np.array(HATCH_A), np.array(HATCH_B)).astype(np.uint8)
    bb = np.repeat(np.repeat(bare, scale, 0), scale, 1)
    big[bb] = hatch[bb]
    img = Image.fromarray(big)
    if dots is not None and dots.any():
        d = ImageDraw.Draw(img)
        rad = max(1.0, scale * 0.09)
        for r, c in zip(*np.nonzero(dots)):
            cx, cy = c * scale + scale / 2, r * scale + scale / 2
            d.ellipse([cx - rad - 1, cy - rad - 1, cx + rad + 1, cy + rad + 1], fill=(255, 255, 255))
            d.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], fill=(40, 40, 40))
    return img


def with_rulers(img, nc, nr, scale):
    """Add row/column numbers (counted from 1; every 5th, plus 1) around the picture."""
    f = _font(max(9, min(13, scale)))
    mx, my = 30, 20
    canvas = Image.new("RGB", (img.width + mx + 6, img.height + my + 6), (255, 255, 255))
    canvas.paste(img, (mx, my))
    d = ImageDraw.Draw(canvas)
    for c in range(nc):
        n = c + 1
        if n == 1 or n % 5 == 0:
            x = mx + c * scale + scale // 2
            d.line([x, my - 4, x, my - 1], fill=(120, 120, 120))
            d.text((x, my - 6), str(n), fill=(70, 70, 70), font=f, anchor="ms")
    for r in range(nr):
        n = r + 1
        if n == 1 or n % 5 == 0:
            y = my + r * scale + scale // 2
            d.line([mx - 4, y, mx - 1, y], fill=(120, 120, 120))
            d.text((mx - 6, y), str(n), fill=(70, 70, 70), font=f, anchor="rm")
    return canvas, mx, my


def outline_cells(img, cells, scale, mx, my):
    d = ImageDraw.Draw(img)
    for r, c in cells:
        x0, y0 = mx + c * scale, my + r * scale
        d.rectangle([x0 - 2, y0 - 2, x0 + scale + 1, y0 + scale + 1], outline=(0, 0, 0), width=1)
        d.rectangle([x0 - 1, y0 - 1, x0 + scale, y0 + scale], outline=MAGENTA, width=2)
    return img


def b64png(img):
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def pick_scale(nc, nr, target=470):
    return int(max(4, min(18, target // max(nc, nr))))


def crop_img(design, targets, center, radius=4, scale=18):
    """Zoomed crop around `center`, with every target cell in view outlined."""
    r, c = center
    r0, r1 = max(0, r - radius), min(design.nr, r + radius + 1)
    c0, c1 = max(0, c - radius), min(design.nc, c + radius + 1)
    sub = render_cells(design.rgb[r0:r1, c0:c1], design.bare[r0:r1, c0:c1], scale)
    d = ImageDraw.Draw(sub)
    for (tr, tc) in targets:
        if r0 <= tr < r1 and c0 <= tc < c1:
            x0, y0 = (tc - c0) * scale, (tr - r0) * scale
            d.rectangle([x0, y0, x0 + scale - 1, y0 + scale - 1], outline=(0, 0, 0), width=4)
            d.rectangle([x0 + 1, y0 + 1, x0 + scale - 2, y0 + scale - 2], outline=MAGENTA, width=2)
    return sub


# =====================================================================================================================
# the check
# =====================================================================================================================
def _rc(cell):
    return f"row {cell[0] + 1}, col {cell[1] + 1}"


def fmt_cells(cells, limit=10):
    s = "; ".join(_rc(c) for c in cells[:limit])
    return s + (f" … and {len(cells) - limit} more" if len(cells) > limit else "")


def run_post_edit_check(before, after, mesh, background=None, out_html=None, threads_json=THREADS_JSON):
    after_p = Path(after)
    aft = load_design(after_p, mesh=mesh)
    bef = load_design(before, palette_from=aft.palette, mesh=mesh)
    if (bef.nr, bef.nc) != (aft.nr, aft.nc):
        raise ValueError(f"BEFORE is {bef.nc}x{bef.nr} but AFTER is {aft.nc}x{aft.nr}: the edit changed the grid size")
    mesh = int(mesh)
    out_html = Path(out_html) if out_html else after_p.with_name(after_p.stem + "_post_edit_check.html")
    out_json = out_html.with_suffix(".json")
    H, W = aft.nr, aft.nc

    # ---- changes ----
    diff = np.any(bef.rgb != aft.rgb, axis=-1)
    changed = [(int(r), int(c)) for r, c in zip(*np.nonzero(diff))]
    n_stitches = int((~aft.bare).sum())

    ca, cb = aft.color_counts(), bef.color_counts()
    colors = sorted(ca, key=lambda k: -ca[k])
    labels = {k: aft.name_of(k) for k in colors}
    dmc = {k: nearest_dmc(k, 1)[0] for k in colors}          # (dE, num, name, rgb)

    F = {"name": aft.name, "mesh": mesh, "grid": [aft.nc, aft.nr], "stitches": n_stitches,
         "cells_are": "0-based [row, col] in this JSON; the page counts from 1",
         "changed": {"count": len(changed), "cells": [list(c) for c in changed]}}

    # ---- 2a close colors ----
    close = []
    for i in range(len(colors)):
        for j in range(i + 1, len(colors)):
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", RuntimeWarning)
                de = float(rgb_de2000(np.array(colors[i], float), np.array(colors[j], float)))
            same = dmc[colors[i]][1] == dmc[colors[j]][1]
            if de < CLOSE_DE or same:
                touch = touching_cells(aft.rgb, aft.bare, colors[i], colors[j])
                already = (colors[i] in cb and colors[j] in cb)
                close.append({"a": list(colors[i]), "b": list(colors[j]), "a_name": labels[colors[i]],
                              "b_name": labels[colors[j]], "a_count": ca[colors[i]], "b_count": ca[colors[j]],
                              "de": de, "same_dmc": same, "dmc": dmc[colors[i]][1] if same else None,
                              "touch": [list(t) for t in touch], "already_in_original": already})
    close.sort(key=lambda p: p["de"])

    # ---- 2b added / removed ----
    added, removed = [], []
    for k in colors:
        if k not in cb:
            cells = [(int(r), int(c)) for r, c in zip(*np.nonzero(np.all(aft.rgb == np.array(k), -1) & ~aft.bare))]
            others = [o for o in colors if o != k]
            near = None
            if others:
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore", RuntimeWarning)
                    d = de2000_matrix(np.array([k], float), np.array(others, float))[0]
                j = int(d.argmin())
                near = {"name": labels[others[j]], "rgb": list(others[j]), "de": float(d[j])}
            added.append({"name": labels[k], "rgb": list(k), "count": ca[k], "cells": [list(c) for c in cells],
                          "nearest_existing": near})
    for k in sorted(cb, key=lambda k: -cb[k]):
        if k not in ca:
            cells = [(int(r), int(c)) for r, c in zip(*np.nonzero(np.all(bef.rgb == np.array(k), -1) & ~bef.bare))]
            removed.append({"name": bef.name_of(k), "rgb": list(k), "count": cb[k], "cells": [list(c) for c in cells]})

    # ---- 2c tiny ----
    thr = max(TINY_MIN, TINY_FRAC * n_stitches)
    tiny = []
    for k in colors:
        if ca[k] < thr:
            cells = [(int(r), int(c)) for r, c in zip(*np.nonzero(np.all(aft.rgb == np.array(k), -1) & ~aft.bare))]
            tiny.append({"name": labels[k], "rgb": list(k), "count": ca[k], "cells": [list(c) for c in cells],
                         "new_with_edit": k not in cb})

    # ---- 2d new strays ----
    sa, sb = strays(aft.rgb, aft.bare), strays(bef.rgb, bef.bare)
    same_color = np.all(aft.rgb == bef.rgb, axis=-1)
    new_strays = []
    for r, c in zip(*np.nonzero(sa)):
        if sb[r, c] and same_color[r, c]:
            continue                                         # the original already had this one (pupils etc.)
        nb = Counter(tuple(int(v) for v in aft.rgb[rr, cc]) for rr, cc in neighbors4(r, c, H, W)
                     if not aft.bare[rr, cc])
        majority = nb.most_common(1)[0][0] if nb else None
        new_strays.append({"cell": [int(r), int(c)], "rgb": [int(v) for v in aft.rgb[r, c]],
                           "name": labels.get(tuple(int(v) for v in aft.rgb[r, c]), hexof(aft.rgb[r, c])),
                           "neighbor_majority": list(majority) if majority else None,
                           "neighbor_majority_name": labels.get(majority) if majority else None,
                           "changed_by_edit": bool(diff[r, c])})
    F["color_checks"] = {"close": close, "added": added, "removed": removed, "tiny": tiny,
                         "tiny_threshold": thr, "new_strays": new_strays}

    # ---- 3 background ----
    bg_info = None
    if background:
        spec = dict(background)
        bg_info = analyze_background(aft, spec, mesh)
    F["background"] = None if bg_info is None else {k: v for k, v in bg_info.items()
                                                    if k not in ("composed_counts", "bg_color_counts")}

    # ---- 4 tape key (approximation of build_transfer.py: one box per distinct painted color, bg included) ----
    key_counts = bg_info["composed_counts"] if bg_info else ca
    key_n = len(key_counts)
    F["tape_key"] = {"colors": key_n, "flag": key_n > KEY_ROOM, "room_limit": KEY_ROOM,
                     "approximation": "counts distinct painted colors (design + background + border); the real fit "
                                      "depends on the taped band, so build_transfer.py has the final say"}

    # ---- 5 floss list / threads ----
    owned = load_owned(threads_json, mesh)
    bg_colors = sorted(bg_info["bg_color_counts"], key=lambda k: -bg_info["bg_color_counts"][k]) if bg_info else []
    all_rgbs = colors + bg_colors
    matches = match_owned([list(c) for c in all_rgbs], owned)
    pal_idx = {}
    for i, p in enumerate(aft.palette):
        pal_idx.setdefault(tuple(int(v) for v in p["rgb"]), i)
    rows = []
    for n, k in enumerate(all_rgbs):
        is_bg = n >= len(colors)
        m = matches[n]
        d = nearest_dmc(k, 1)[0] if is_bg else dmc[k]
        v = verdict_for(m["pick"], d)
        pick = m["pick"]
        rows.append({"role": "background" if is_bg else "design",
                     "name": labels.get(k) if not is_bg else "background color",
                     "palette_index": pal_idx.get(k), "rgb": list(k),
                     "count": (key_counts.get(k, 0) if is_bg else ca[k]),
                     "dmc": {"num": d[1], "name": d[2], "de": float(d[0]), "rgb": list(d[3])},
                     "per_kind": [{"kind": pk["kind"], "thread": pk["thread"], "de": pk["de"]} for pk in m["per_kind"]],
                     "pick": None if pick is None else {"thread": pick["thread"], "de": pick["de"]},
                     "verdict": v, "default_checked": bool(pick and pick["de"] <= OWN_CLOSE and not is_bg)})
    drows = [r for r in rows if r["role"] == "design"]
    have = sum(1 for r in drows if r["pick"] is not None)
    # two design colors that would use the same thread
    by_thread = {}
    for r in drows:
        if r["pick"]:
            by_thread.setdefault(r["pick"]["thread"]["id"], []).append(r["name"])
    collisions = {t: n for t, n in by_thread.items() if len(n) > 1}
    F["floss"] = {"owned_threads_considered": len(owned), "rows": rows, "using_your_threads": have,
                  "design_colors": len(drows), "need_buying": len(drows) - have,
                  "summary": f"Using your threads: {have} of {len(drows)} colors ({len(drows) - have} need buying)",
                  "same_thread_collisions": collisions}

    # ---- 2c printed contrast (non-blocking; tools/print_check.py: do touching colors still READ after pressing?) ----
    try:
        from tools import print_check
        pc = print_check.analyze(np.where(aft.bare[..., None], np.array(BARE, np.uint8), aft.rgb),
                                 {k: v for k, v in labels.items()})
        F["print_contrast"] = {"warning": print_check.summary_line(pc), "flagged": len(pc["important"]), "tiny": len(pc["low_priority"])}
    except Exception as ex:                       # noqa: BLE001 - an advisory line must never break the check
        F["print_contrast"] = {"warning": f"[print-check] skipped ({type(ex).__name__}: {ex})", "flagged": None, "tiny": None}

    html_text = build_html(aft, bef, F, changed, diff, owned, background, rows, labels)
    out_html.write_text(html_text, encoding="utf-8")
    out_json.write_text(json.dumps(F, indent=1, default=_json_default), encoding="utf-8")
    F["_out_html"], F["_out_json"] = str(out_html), str(out_json)
    return F


def _json_default(o):
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return float(o)
    if isinstance(o, np.ndarray):
        return o.tolist()
    if isinstance(o, tuple):
        return list(o)
    raise TypeError(type(o))


# =====================================================================================================================
# HTML
# =====================================================================================================================
CSS = """
:root{--bg:#f6f4ef;--card:#fff;--ink:#23272b;--mute:#5d666e;--line:#e1ddd3;--ok:#2d6a4f;--warn:#b4530a;--hl:#c2188f}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",Helvetica,Arial,sans-serif}
main{max-width:1180px;margin:0 auto;padding:28px 24px 80px}
h1{font-size:28px;margin:0 0 4px} h2{font-size:21px;margin:44px 0 6px;padding-top:6px;border-top:2px solid var(--line)}
h3{font-size:17px;margin:26px 0 8px} p{margin:6px 0 10px} .lead{color:var(--mute);margin-top:0}
.pills{display:flex;flex-wrap:wrap;gap:8px;margin:14px 0}
.pill{background:var(--card);border:1px solid var(--line);border-radius:999px;padding:4px 14px;font-size:15px}
.pill b{font-size:17px}
.pics{display:flex;flex-wrap:wrap;gap:26px;align-items:flex-start;margin-top:12px}
.pics figure{margin:0} .pics img{display:block;max-width:100%;height:auto;image-rendering:pixelated;border:1px solid var(--line);background:#fff}
figcaption{font-size:14px;color:var(--mute);margin-top:6px}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 18px;margin:12px 0}
.card.flag{border-left:5px solid var(--warn)} .card.good{border-left:5px solid var(--ok)}
.sw{display:inline-block;width:22px;height:22px;border-radius:4px;border:1px solid rgba(0,0,0,.35);vertical-align:-6px;margin-right:6px}
.sw.big{width:34px;height:34px;vertical-align:middle}
.fix{color:var(--ink);margin:8px 0 2px} .fix b{color:var(--ok)}
.def{font-size:14px;color:var(--mute)} .nothing{color:var(--ok)}
.crops{display:flex;flex-wrap:wrap;gap:12px;margin:10px 0 2px} .crops figure{margin:0;text-align:center}
.crops img{display:block;border:1px solid var(--line);image-rendering:pixelated}
.note{font-size:14px;color:var(--mute)} .tag{font-size:12px;background:#efe9da;border-radius:4px;padding:1px 7px;color:#5b4a1f;white-space:nowrap}
table{border-collapse:collapse;width:100%;background:var(--card);border:1px solid var(--line);border-radius:10px;overflow:hidden}
th,td{padding:9px 10px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top;font-size:15px} th{background:#efece4;font-size:13px;text-transform:none;color:var(--mute)}
td.chk{width:38px;text-align:center} td.chk input{width:20px;height:20px}
.v-same{color:var(--ok)} .v-slight{color:#6a6a1a} .v-change{color:var(--warn)} .v-buy{color:#8a2a2a}
.btn{background:#23272b;color:#fff;border:0;border-radius:8px;padding:10px 20px;font-size:16px;cursor:pointer}
.btn:hover{background:#3b4248}
textarea.out{width:100%;min-height:54px;margin-top:10px;font:14px/1.4 ui-monospace,Menlo,monospace;padding:8px;border:1px solid var(--line);border-radius:8px}
.banner{background:#fff7e0;border:1px solid #ecd9a0;border-radius:10px;padding:12px 16px;margin:12px 0}
.small-sw{display:inline-block;width:14px;height:14px;border:1px solid rgba(0,0,0,.35);border-radius:3px;vertical-align:-2px}
"""

JS = """
const D=window.PREVIEW;
function drawPreview(){
  const s=D.scale,W=D.nc*s,H=D.nr*s;
  const cv=document.createElement('canvas');cv.width=W;cv.height=H;const ctx=cv.getContext('2d');
  const im=ctx.createImageData(W,H);
  const use=D.colors.map(c=>{const cb=document.querySelector('input.swap[data-ci="'+c.ci+'"]');
     return (cb&&cb.checked&&c.thread)?c.thread:c.orig;});
  const swapped=D.colors.map(c=>{const cb=document.querySelector('input.swap[data-ci="'+c.ci+'"]');return !!(cb&&cb.checked&&c.thread);});
  for(let y=0;y<H;y++){for(let x=0;x<W;x++){
    const k=D.cells[Math.floor(y/s)*D.nc+Math.floor(x/s)];const o=(y*W+x)*4;let col;
    if(k<0){col=(((x+y)>>2)%2===0)?[246,246,246]:[221,226,233];}else col=use[k];
    im.data[o]=col[0];im.data[o+1]=col[1];im.data[o+2]=col[2];im.data[o+3]=255;}}
  ctx.putImageData(im,0,0);
  const rad=Math.max(1.0,s*0.09);
  for(let r=0;r<D.nr;r++)for(let c=0;c<D.nc;c++){const k=D.cells[r*D.nc+c];
    if(k>=0&&!swapped[k]){ctx.beginPath();ctx.arc(c*s+s/2,r*s+s/2,rad+1,0,6.2832);ctx.fillStyle='#fff';ctx.fill();ctx.beginPath();ctx.arc(c*s+s/2,r*s+s/2,rad,0,6.2832);ctx.fillStyle='#282828';ctx.fill();}}
  document.getElementById('preview').src=cv.toDataURL('image/png');
  const n=document.querySelectorAll('input.swap:checked').length;
  document.getElementById('nchecked').textContent=n;
}
function swapLine(){
  const parts=[];document.querySelectorAll('input.swap:checked').forEach(cb=>parts.push(cb.dataset.line));
  return parts.length?('Color swap '+D.tag+': '+parts.join('; ')):'';
}
function copyText(txt,msg){
  const out=document.getElementById('copyout'),st=document.getElementById('copystatus');
  out.value=txt;
  const done=()=>{st.textContent=msg;};
  const fallback=()=>{out.focus();out.select();try{document.execCommand('copy');done();}catch(e){st.textContent='Select the text below and copy it (Cmd+C).';}};
  try{ if(navigator.clipboard&&navigator.clipboard.writeText){navigator.clipboard.writeText(txt).then(done,fallback);}else fallback(); }catch(e){fallback();}
}
document.querySelectorAll('input.swap').forEach(cb=>cb.addEventListener('change',()=>{drawPreview();document.getElementById('copyout').value=swapLine();document.getElementById('copystatus').textContent='';}));
function setAll(v){document.querySelectorAll('input.swap').forEach(cb=>cb.checked=v);drawPreview();document.getElementById('copyout').value=swapLine();document.getElementById('copystatus').textContent='';}
document.getElementById('allbtn').addEventListener('click',()=>setAll(true));
document.getElementById('nonebtn').addEventListener('click',()=>setAll(false));
document.getElementById('copybtn').addEventListener('click',()=>{const t=swapLine();
  if(!t){document.getElementById('copystatus').textContent='Nothing is checked, so there is nothing to swap.';document.getElementById('copyout').value='';return;}
  copyText(t,'Copied. Paste it to Claude.');});
drawPreview();document.getElementById('copyout').value=swapLine();
"""


def e(s):
    return _html.escape(str(s))


def sw(rgb, big=False):
    return f'<span class="sw{" big" if big else ""}" style="background:rgb({rgb[0]},{rgb[1]},{rgb[2]})"></span>'


def crops_html(design, cells, targets=None, limit=6, label=None):
    """Zoomed crops around up to `limit` spots (nearby spots share a crop)."""
    cells = [tuple(c) for c in cells]
    targets = [tuple(t) for t in (targets if targets is not None else cells)]
    shown, figs = [], []
    for c in cells:
        if any(abs(c[0] - s[0]) <= 3 and abs(c[1] - s[1]) <= 3 for s in shown):
            continue
        if len(shown) >= limit:
            break
        shown.append(c)
        figs.append(f'<figure><img alt="" src="{b64png(crop_img(design, targets, c))}">'
                    f'<figcaption>{_rc(c)}</figcaption></figure>')
    more = ""
    if len(cells) > len(shown) and len(shown) >= limit:
        more = f'<p class="note">Showing {len(shown)} spots. All locations: {e(fmt_cells(sorted(cells), 40))}</p>'
    return f'<div class="crops">{"".join(figs)}</div>{more}' if figs else ""


def card(inner, cls=""):
    return f'<div class="card {cls}">{inner}</div>'


DEFAULT_NOTE = '<div class="def">Default: Keep as is. Nothing is changed unless you decide to.</div>'


def build_html(aft, bef, F, changed, diff, owned, background, rows, labels):
    name = aft.name
    tag = name.strip().lower().replace(" ", "_")
    scale = pick_scale(aft.nc, aft.nr)
    cc = F["color_checks"]
    parts = []
    nfind = (len(cc["close"]) + len(cc["added"]) + len(cc["removed"]) + len(cc["tiny"]) + len(cc["new_strays"]))
    if F["background"]:
        nfind += len(F["background"]["edge_close"]) + (1 if F["background"]["white_gaps"] else 0)
    fl = F["floss"]
    parts.append(f'<h1>Post-edit check: {e(name)}</h1>'
                 f'<p class="lead">What your edit changed, and what to look at before this goes on a transfer. '
                 f'{aft.nc} x {aft.nr} stitches on {F["mesh"]} mesh. Rows and columns count from 1. '
                 f'This page only points things out; nothing is changed for you.</p>')
    parts.append(f'<div class="pills"><span class="pill"><b>{len(changed)}</b> stitches changed</span>'
                 f'<span class="pill"><b>{nfind}</b> things to look at</span>'
                 f'<span class="pill">{e(fl["summary"])}</span></div>')

    # ---- 1 pictures ----
    ib = render_cells(bef.rgb, bef.bare, scale)
    ia = render_cells(aft.rgb, aft.bare, scale)
    pb, _, _ = with_rulers(ib, aft.nc, aft.nr, scale)
    pa, mx, my = with_rulers(ia, aft.nc, aft.nr, scale)
    po, mx, my = with_rulers(ia, aft.nc, aft.nr, scale)
    outline_cells(po, changed, scale, mx, my)
    parts.append('<h2>1. Before and after</h2>')
    parts.append(f'<p><b>{len(changed)} stitches changed.</b> '
                 f'{("Each one is circled in pink on the right-hand picture." if changed else "The two designs are identical.")} '
                 f'The pale hatch is bare canvas (never stitched).</p>')
    parts.append('<div class="pics">'
                 f'<figure><img src="{b64png(pb)}" alt="before"><figcaption>Before</figcaption></figure>'
                 f'<figure><img src="{b64png(pa)}" alt="after"><figcaption>After</figcaption></figure>'
                 f'<figure><img src="{b64png(po)}" alt="after, changes circled"><figcaption>After, every changed stitch circled</figcaption></figure>'
                 '</div>')
    if changed:
        parts.append(f'<p class="note">Changed stitches: {e(fmt_cells(changed, 30))}</p>')

    # ---- 2 color checks ----
    parts.append('<h2>2. Color checks</h2>')
    parts.append('<p class="lead">Each item says what, where, and a suggestion. All default to Keep as is.</p>')

    parts.append('<h3>Colors too close to tell apart once stitched</h3>')
    if not cc["close"]:
        parts.append('<p class="nothing">Nothing found. Every pair of colors is clearly different.</p>')
    for p in cc["close"]:
        why = []
        if p["de"] < CLOSE_DE:
            why.append(f'very similar (dE2000 {p["de"]:.1f}, anything under {CLOSE_DE:g} is hard to tell apart)')
        if p["same_dmc"]:
            why.append(f'both match the same DMC floss, {e(p["dmc"])}, so they would be the same skein')
        small, big = (p["a_name"], p["b_name"]) if p["a_count"] <= p["b_count"] else (p["b_name"], p["a_name"])
        smallc = min(p["a_count"], p["b_count"])
        old = ' <span class="tag">already in the original</span>' if p["already_in_original"] else ' <span class="tag">new with this edit</span>'
        inner = (f'<div>{sw(p["a"], True)}<b>{e(p["a_name"])}</b> ({p["a_count"]} stitches) &nbsp;and&nbsp; '
                 f'{sw(p["b"], True)}<b>{e(p["b_name"])}</b> ({p["b_count"]} stitches){old}</div>'
                 f'<p>These two are {" and ".join(why)}.</p>'
                 f'<p class="fix"><b>Suggested fix:</b> if you do not need both, paint the {smallc} {e(small)} stitches '
                 f'with {e(big)}, which also drops a floss to buy. Keep both if the difference matters to the picture.</p>'
                 + DEFAULT_NOTE)
        if p["touch"]:
            inner += (f'<p class="note">They touch each other in {len(p["touch"])} places, for example '
                      f'{e(fmt_cells([tuple(t) for t in p["touch"]], 4))}.</p>')
            inner += crops_html(aft, [tuple(t) for t in p["touch"]], limit=3)
        parts.append(card(inner, "flag"))

    parts.append('<h3>Colors your edit added or removed</h3>')
    if not cc["added"] and not cc["removed"]:
        parts.append('<p class="nothing">No colors were added or removed. The color list is the same as before.</p>')
    for a in cc["added"]:
        near = a["nearest_existing"]
        fix = (f'If this was a misclick, repaint {"it" if a["count"] == 1 else "them"} with a color you already use; '
               f'the closest is {e(near["name"])} (dE {near["de"]:.1f}). Otherwise it is one more floss to buy.') if near else ""
        inner = (f'<div>{sw(a["rgb"], True)}<b>{e(a["name"])}</b> is a NEW color: {a["count"]} stitches. '
                 f'It was not in the original, so it adds a box to the tape key.</div>'
                 f'<p class="note">Where: {e(fmt_cells([tuple(c) for c in a["cells"]], 8))}</p>'
                 f'<p class="fix"><b>Suggested fix:</b> {fix}</p>' + DEFAULT_NOTE
                 + crops_html(aft, [tuple(c) for c in a["cells"]], limit=4))
        parts.append(card(inner, "flag"))
    for r in cc["removed"]:
        inner = (f'<div>{sw(r["rgb"], True)}<b>{e(r["name"])}</b> is GONE: it had {r["count"]} stitches in the original and '
                 f'now none. Its box disappears from the tape key and there is one less floss to buy.</div>'
                 f'<p class="note">Where it was: {e(fmt_cells([tuple(c) for c in r["cells"]], 8))}</p>'
                 f'<p class="fix"><b>Suggested fix:</b> nothing, if you meant to retire it. If not, paint it back.</p>'
                 + DEFAULT_NOTE + crops_html(bef, [tuple(c) for c in r["cells"]], limit=4))
        parts.append(card(inner, "flag"))

    parts.append('<h3>Tiny colors</h3>')
    parts.append(f'<p class="note">A color used for fewer than {cc["tiny_threshold"]:g} stitches (3, or 0.2% of all stitches, '
                 f'whichever is more) is often a misclick, and it is still a floss to buy.</p>')
    if not cc["tiny"]:
        parts.append('<p class="nothing">Nothing found. No color is used for only a handful of stitches.</p>')
    for t in cc["tiny"]:
        tg = ' <span class="tag">new with this edit</span>' if t["new_with_edit"] else ""
        inner = (f'<div>{sw(t["rgb"], True)}<b>{e(t["name"])}</b>: only {t["count"]} stitch{"" if t["count"] == 1 else "es"}{tg}</div>'
                 f'<p class="note">Where: {e(fmt_cells([tuple(c) for c in t["cells"]], 8))}</p>'
                 f'<p class="fix"><b>Suggested fix:</b> if it is not a deliberate detail, paint '
                 f'{"it" if t["count"] == 1 else "them"} with the color around {"it" if t["count"] == 1 else "them"} '
                 f'and save buying a whole skein.</p>' + DEFAULT_NOTE
                 + crops_html(aft, [tuple(c) for c in t["cells"]], limit=4))
        parts.append(card(inner, "flag"))

    parts.append('<h3>New stray stitches</h3>')
    parts.append('<p class="note">A stray is a single stitch with no same-color stitch above, below, left or right. '
                 'Only strays that are NEW with this edit are listed; strays the original already had (like pupils) are left alone.</p>')
    if not cc["new_strays"]:
        parts.append('<p class="nothing">Nothing found. Your edit did not leave any lone stitches.</p>')
    for s in cc["new_strays"]:
        cell = tuple(s["cell"])
        fix = (f'paint it {e(s["neighbor_majority_name"])}, the color most of its neighbors are, or leave it if it is meant '
               f'to be a dot.') if s["neighbor_majority_name"] else "paint it back to bare canvas, or join it to a neighbor."
        why = "you painted it" if s["changed_by_edit"] else "the edit changed a neighbor and left it alone"
        inner = (f'<div>{sw(s["rgb"])}<b>{e(s["name"])}</b> at {_rc(cell)}: a lone stitch ({why}).</div>'
                 f'<p class="fix"><b>Suggested fix:</b> {fix}</p>' + DEFAULT_NOTE + crops_html(aft, [cell], limit=1))
        parts.append(card(inner, "flag"))

    # ---- 3 background ----
    parts.append('<h2>3. Design against the background</h2>')
    bg = F["background"]
    if not background:
        parts.append('<p class="note">No background was given, so this check was skipped.</p>')
    else:
        bs = background
        parts.append(f'<p class="lead">Background: {e(bs.get("pattern", "solid"))} {e(bs["shape"])}, {e(bs["size_in"])} in '
                     f'({bg["size_stitches"][0]} x {bg["size_stitches"][1]} stitches at {F["mesh"]} mesh). '
                     f'{bg["filled"]} bare cells get filled with it.</p>')
        if bg["outside"]:
            parts.append(card(f'<b>{bg["outside"]} design stitches sit outside the background shape.</b> '
                              f'They would poke past its edge. Suggested fix: use a bigger background. {DEFAULT_NOTE}', "flag"))
        parts.append('<h3>Design edge that blends into the background</h3>')
        if not bg["edge_close"]:
            parts.append(f'<p class="nothing">Nothing found. Every edge stitch is clearly different from the background (dE2000 {EDGE_DE:g} or more).</p>')
        for g in bg["edge_close"]:
            cells = [tuple(c) for c in g["cells"]]
            inner = (f'<div>{sw(g["color"], True)}<b>{e(aft.name_of(tuple(g["color"])))}</b> next to background '
                     f'{sw(g["bg_color"], True)}<b>{hexof(g["bg_color"])}</b>: only dE {g["de"]:.1f} apart, '
                     f'{len(cells)} edge stitches.</div>'
                     f'<p>On the finished piece these edge stitches may melt into the background and the outline will look '
                     f'broken there.</p>'
                     f'<p class="note">Where: {e(fmt_cells(cells, 8))}</p>'
                     f'<p class="fix"><b>Suggested fix:</b> pick a background shade that is farther from {e(aft.name_of(tuple(g["color"])))}, '
                     f'or outline the design with a darker color.</p>' + DEFAULT_NOTE + crops_html(aft, cells, limit=4))
            parts.append(card(inner, "flag"))
        parts.append('<h3>White cells on the design edge</h3>')
        parts.append('<p class="note">White means bare canvas: the background is not stitched there, so a white cell on the '
                     'design\'s outer edge that the background cannot reach leaves a bare gap.</p>')
        if not bg["white_gaps"]:
            parts.append('<p class="nothing">Nothing found. No white cell on the outer edge leaves a gap.</p>')
        else:
            cells = [tuple(c) for c in bg["white_gaps"]]
            inner = (f'<div><b>{len(cells)} white cell{"" if len(cells) == 1 else "s"} on the outer edge</b> would stay bare: '
                     f'{e(fmt_cells(cells, 10))}.</div>'
                     f'<p class="fix"><b>Suggested fix:</b> paint {"it" if len(cells) == 1 else "them"} the background color '
                     f'(or the design color next to {"it" if len(cells) == 1 else "them"}) unless a bare gap is what you want.</p>'
                     + DEFAULT_NOTE + crops_html(aft, cells, limit=6))
            parts.append(card(inner, "flag"))
        if bg["enclosed_bare"]:
            parts.append(f'<p class="note">For information: {bg["enclosed_bare"]} white cells are fully enclosed inside the '
                         f'design (highlights, windows). They stay bare canvas on purpose.</p>')

    # ---- 4 tape key ----
    parts.append('<h2>4. Tape key</h2>')
    tk = F["tape_key"]
    msg = (f'The key needs <b>{tk["colors"]} color boxes</b>' + (' (design plus background)' if background else '') + '. ')
    if tk["flag"]:
        parts.append(card(msg + f'That is more than {tk["room_limit"]}: <b>check the key fits</b> on the taped border '
                          f'before you print.' + f'<div class="note">This is an approximation of build_transfer.py\'s key; '
                          f'that script has the final say on whether the boxes fit.</div>', "flag"))
    else:
        parts.append(card(msg + f'That should fit (the warning starts above {tk["room_limit"]}).'
                          f'<div class="note">An approximation of build_transfer.py\'s key; the real fit depends on the taped band.</div>', "good"))

    # ---- 5 floss ----
    parts.append('<h2>5. Floss list and your threads</h2>')
    parts.append('<div class="banner"><b>Please read once:</b> every thread color here is a <b>photo estimate</b> (taken from '
                 'store product photos, not your actual skeins), so treat a match as a good first guess. Nothing is ever swapped '
                 'for you.</div>')
    n_own = F["floss"]["owned_threads_considered"]
    parts.append(f'<p>Threads checked for this canvas: {n_own} (mesh {F["mesh"]}; metallic and variegated are never used for '
                 f'matching). Order of preference: ' + ", then ".join(kind_label(k) for k in PRIORITY if k != "loops_threads")
                 + ' (Loops &amp; Threads first, once its colors are added).</p>')
    parts.append(f'<p><b>{e(fl["summary"])}</b></p>')
    if fl["same_thread_collisions"]:
        txt = "; ".join(f'{", ".join(n)} would all use {t}' for t, n in fl["same_thread_collisions"].items())
        parts.append(f'<p class="note">Heads up: {e(txt)}. Swapping both would merge those colors into one.</p>')

    parts.append('<h3>Do you want to color swap?</h3>')
    parts.append('<p>Checked colors are the ones to swap to your thread (pre-checked when the thread is close, dE 6 or less). '
                 'Un-check any you want to keep as designed. The picture updates as you click.</p>')
    body = []
    for i, r in enumerate(rows):
        pick = r["pick"]
        dm = r["dmc"]
        alts = "".join(
            f'<div class="note"><span class="small-sw" style="background:rgb({pk["thread"]["rgb"][0]},{pk["thread"]["rgb"][1]},{pk["thread"]["rgb"][2]})"></span> '
            f'{e(kind_label(pk["kind"]))}: {e(thread_label(pk["thread"]))}, dE {pk["de"]:.1f}'
            f'</div>'
            for pk in r["per_kind"])
        v = r["verdict"]
        if pick and r["role"] == "design":
            pal_name = r["name"]
            dup = sum(1 for x in rows if x["role"] == "design" and x["name"] == pal_name) > 1
            ref = f'#{r["palette_index"] + 1}' if dup and r["palette_index"] is not None else pal_name
            line = f'{ref} -> {thread_label(pick["thread"])}'
            chk = (f'<input type="checkbox" class="swap" data-ci="{i}" data-line="{e(line)}"'
                   f'{" checked" if r["default_checked"] else ""} aria-label="swap {e(pal_name)}">')
        else:
            chk = ""
        tag_unconf = ""
        if pick and not pick["thread"]["mesh_confirmed"]:
            tag_unconf = ' <span class="tag">mesh fit not confirmed</span>'
        thsw = sw(pick["thread"]["rgb"], True) if pick else '<span class="note">none within dE 10</span>'
        body.append(
            f'<tr><td class="chk">{chk}</td>'
            f'<td>{sw(r["rgb"], True)}<b>{e(r["name"])}</b>'
            f'{" <span class=tag>background</span>" if r["role"] == "background" else ""}<br>'
            f'<span class="note">{r["count"]} stitches &middot; {hexof(r["rgb"])}</span></td>'
            f'<td>DMC <b>{e(dm["num"])}</b> {e(dm["name"])}<br><span class="note">dE {dm["de"]:.1f}</span></td>'
            f'<td>{thsw}{alts}</td>'
            f'<td class="v-{v["level"]}">{e(v["text"])}{tag_unconf}</td></tr>')
    parts.append('<table><thead><tr><th></th><th>Design color</th><th>Nearest DMC</th>'
                 '<th>Closest threads you own (best of each kind)</th><th>Suggestion</th></tr></thead><tbody>'
                 + "".join(body) + '</tbody></table>')

    # preview
    dcolors = [r for r in rows if r["role"] == "design"]
    ci_of = {tuple(r["rgb"]): i for i, r in enumerate(rows) if r["role"] == "design"}
    cells_idx = np.full((aft.nr, aft.nc), -1, int)
    for r_ in range(aft.nr):
        for c_ in range(aft.nc):
            if not aft.bare[r_, c_]:
                cells_idx[r_, c_] = ci_of[tuple(int(v) for v in aft.rgb[r_, c_])]
    pscale = pick_scale(aft.nc, aft.nr, 440)
    defaults = {i: rows[i] for i in ci_of.values()}
    prgb = aft.rgb.copy()
    dots = np.zeros(aft.bare.shape, bool)
    for r_, c_ in zip(*np.nonzero(~aft.bare)):
        rw = defaults[cells_idx[r_, c_]]
        if rw["default_checked"]:
            prgb[r_, c_] = rw["pick"]["thread"]["rgb"]
        else:
            dots[r_, c_] = True
    pv = render_cells(prgb, aft.bare, pscale, dots)
    ia2 = render_cells(aft.rgb, aft.bare, pscale)
    pdata = {"scale": pscale, "nc": aft.nc, "nr": aft.nr, "tag": tag,
             "cells": cells_idx.ravel().tolist(),
             "colors": [{"ci": i, "orig": r["rgb"], "thread": (r["pick"]["thread"]["rgb"] if r["pick"] else None)}
                        for i, r in enumerate(rows) if r["role"] == "design"]}
    parts.append('<h3>Preview with my threads</h3>')
    parts.append('<p><button class="btn" id="allbtn" type="button">Try all my closest threads</button> '
                 '<button class="btn" id="nonebtn" type="button" style="background:#6b747b">Clear all</button></p>')
    parts.append(f'<p class="note">Left: your edited design as it is. Right: every checked color re-drawn in the closest thread you '
                 f'own (photo estimate colors). A tiny dot marks stitches that stay as designed (no thread you own is close '
                 f'enough, or you un-checked it). <span id="nchecked">0</span> colors checked.</p>')
    parts.append('<div class="pics">'
                 f'<figure><img src="{b64png(ia2)}" alt="as designed"><figcaption>As designed</figcaption></figure>'
                 f'<figure><img id="preview" src="{b64png(pv)}" alt="with my threads"><figcaption>With my threads</figcaption></figure>'
                 '</div>')
    parts.append('<h3>Tell Claude</h3><p>This page cannot save files, so copy the line below and paste it to Claude. '
                 'It only lists the colors you left checked.</p>'
                 '<button class="btn" id="copybtn" type="button">Copy for Claude</button> '
                 '<span class="note" id="copystatus"></span>'
                 '<textarea class="out" id="copyout" readonly></textarea>')
    script = ("<script>window.PREVIEW=" + json.dumps(pdata) + ";" + JS + "</script>")
    return ('<!doctype html><html lang="en"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>Post-edit check: {e(name)}</title><style>{CSS}</style></head><body><main>'
            + "".join(parts) + '</main>' + script + '</body></html>')


# =====================================================================================================================
# apply_swaps / write_stash
# =====================================================================================================================
class SwapResult(str):
    """The path of the written JSON (a plain str), plus `.warnings`."""
    warnings = ()


def _thread_by_id(threads_json):
    return {t["id"]: t for t in json.loads(Path(threads_json or paths.threads_json()).read_text())}


def apply_swaps(after_json, swaps, out_json, threads_json=THREADS_JSON):
    """Write a NEW cells JSON with the swapped palette entries recolored to her thread. Cells are untouched; the input
    file is never modified. swaps = {palette index (0-based int) | "#N" (1-based) | palette name: thread id}."""
    src, dst = Path(after_json).resolve(), Path(out_json).resolve()
    if src == dst:
        raise ValueError("apply_swaps never overwrites its input; give a different out_json")
    data = json.loads(Path(after_json).read_text())
    pal = data["palette"]
    threads = _thread_by_id(threads_json)
    mesh = data.get("mesh")
    warns, chosen = [], {}
    for key, tid in swaps.items():
        if isinstance(key, (int, np.integer)):
            idx = int(key)
        elif isinstance(key, str) and key.startswith("#") and key[1:].isdigit():
            idx = int(key[1:]) - 1
        else:
            hits = [i for i, p in enumerate(pal) if (p.get("name") or "").strip().lower() == str(key).strip().lower()]
            if not hits:
                raise ValueError(f"no palette color named {key!r}")
            if len(hits) > 1:
                raise ValueError(f"{key!r} matches {len(hits)} palette colors; use its index or '#N'")
            idx = hits[0]
        if not (0 <= idx < len(pal)):
            raise ValueError(f"palette index {idx} out of range (0..{len(pal) - 1})")
        if tuple(int(v) for v in pal[idx]["rgb"]) == BARE:
            raise ValueError("white is bare canvas; it is never swapped to a thread")
        if tid not in threads:
            raise ValueError(f"unknown thread id {tid!r}")
        t = threads[tid]
        if t.get("variegated") or "metallic" in str(t.get("kind", "")).lower():
            raise ValueError(f"{tid} is variegated/metallic and never used for color matching")
        tm = t.get("mesh")
        if isinstance(tm, list) and mesh is not None and mesh not in tm:
            warns.append(f"{tid} is only good on mesh {tm}, but this design is {mesh} mesh")
        elif tm is None:
            warns.append(f"{tid}: mesh fit not confirmed")
        chosen[idx] = t
    by_thread = {}
    for idx, t in chosen.items():
        by_thread.setdefault(t["id"], []).append(idx)
    for tid, idxs in by_thread.items():
        if len(idxs) > 1:
            names = ", ".join(pal[i].get("name") or f"#{i + 1}" for i in idxs)
            warns.append(f"{tid} is used for {len(idxs)} palette colors ({names}); they stay separate entries "
                         f"but will look the same")
    for idx, t in chosen.items():
        old = pal[idx]
        new_rgb = [int(v) for v in t["rgb"]]
        d = nearest_dmc(tuple(new_rgb), 1)[0]
        pal[idx] = {**{k: v for k, v in old.items() if k not in ("name", "rgb", "dmc", "thread")},
                    "name": f'{t["id"]} {t["name"]}'.strip(), "rgb": new_rgb,
                    "dmc": {"num": d[1], "dmc_name": d[2], "rgb": list(d[3]), "de": float(d[0])},
                    "thread": {"id": t["id"], "kind": t["kind"], "hex": t.get("hex") or hexof(new_rgb),
                               "source": t.get("source", "photo estimate")}}
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(json.dumps(data))
    res = SwapResult(str(dst))
    res.warnings = list(dict.fromkeys(warns))
    return res


def write_stash(out_json, mesh, threads_json=THREADS_JSON):
    """Her owned SOLID threads for this mesh in image_to_chart.py's --stash format (priority-ordered; no variegated or
    metallic). `num` = our thread id (Iris numbers are not DMC numbers)."""
    owned = load_owned(threads_json, int(mesh))
    doc = {"name": f"the maker's threads ({mesh} mesh, photo estimates)",
           "threads": [{"num": t["id"], "name": f'{t["name"]} ({kind_label(t["kind"])})'.strip(), "rgb": t["rgb"]}
                       for t in owned]}
    Path(out_json).write_text(json.dumps(doc, indent=1))
    return str(out_json)


def parse_swaps(s):
    out = {}
    for part in s.split(";"):
        part = part.strip()
        if not part:
            continue
        k, _, v = part.rpartition("=")
        if not k:
            raise ValueError(f"bad swap {part!r}; use 'Palette name=THREADID'")
        out[k.strip()] = v.strip()
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("after", nargs="?", help="AFTER cells JSON")
    ap.add_argument("--before", help="BEFORE cells JSON or design .npy")
    ap.add_argument("--mesh", type=int)
    ap.add_argument("--background-json", help="BACKGROUND spec as JSON")
    ap.add_argument("--out", help="output .html (or the new cells JSON with --apply-swaps)")
    ap.add_argument("--threads-json", default=None, help="default: threads/thread_colors_photo.json in the media folder")
    ap.add_argument("--apply-swaps", help='"Truck Blue=P07;Tan=F18" -> write a NEW cells JSON (needs --after, --out)')
    ap.add_argument("--after", dest="after_opt", help="AFTER cells JSON (for --apply-swaps)")
    ap.add_argument("--write-stash", metavar="OUT.json", help="write her owned threads as an image_to_chart --stash file (needs --mesh)")
    a = ap.parse_args(argv)
    if a.write_stash:
        if not a.mesh:
            ap.error("--write-stash needs --mesh")
        p = write_stash(a.write_stash, a.mesh, a.threads_json)
        n = len(json.loads(Path(p).read_text())["threads"])
        print(f"[stash] {n} threads for {a.mesh} mesh -> {p}")
        return 0
    if a.apply_swaps:
        src = a.after_opt or a.after
        if not (src and a.out):
            ap.error("--apply-swaps needs --after X.json and --out Y.json")
        res = apply_swaps(src, parse_swaps(a.apply_swaps), a.out, a.threads_json)
        print(f"[swaps] wrote {res}")
        for w in res.warnings:
            print(f"  WARNING: {w}")
        return 0
    if not (a.after and a.before and a.mesh):
        ap.error("need AFTER.json --before BEFORE --mesh N")
    bg = json.loads(a.background_json) if a.background_json else None
    F = run_post_edit_check(a.before, a.after, a.mesh, background=bg, out_html=a.out, threads_json=a.threads_json)
    cc = F["color_checks"]
    print(f"[post-edit] {F['changed']['count']} stitches changed; close pairs {len(cc['close'])}, added {len(cc['added'])}, "
          f"removed {len(cc['removed'])}, tiny {len(cc['tiny'])}, new strays {len(cc['new_strays'])}")
    if F["background"]:
        print(f"[post-edit] background: {len(F['background']['edge_close'])} edge groups blend in, "
              f"{len(F['background']['white_gaps'])} white gap cells")
    print(f"[post-edit] tape key: {F['tape_key']['colors']} colors{' (CHECK IT FITS)' if F['tape_key']['flag'] else ''}")
    print(f"[post-edit] {F['floss']['summary']}")
    print(F["print_contrast"]["warning"])
    print(f"[post-edit] report: {F['_out_html']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
