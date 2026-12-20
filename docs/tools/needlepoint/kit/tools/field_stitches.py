"""Per-field stitch lines: a decorative stitch INSIDE a design (a robe, a map field) prints as stitch lines, like a
BACKGROUND stitch does (build_transfer.py reads design.json transfer.field_stitches; see CLAUDE.md "Stitch lines").

    "transfer": {"field_stitches": [
        {"mask": "data/robe_mask.npy",            # bool .npy, path relative to the design folder, H x W of the PRIMARY cells
         "stitch": "brick",                       # a STITCHES key, or a full spec {"stitch": "brick", "print": "outline", "line_width": 0.3, "origin": [r, c]}
         "rotate": 90}]}                          # optional: the canvas grid is the figure turned 90 deg CLOCKWISE (np.rot90(fig, k=-1))

Two-tone blocks (2026-10-24): in "outline" mode, box-unit stitches (Wicker, Scotch, ...) print every OTHER unit in a shifted shade of the
cell's color (`"block_tint": 0.5` lightens toward white; very light colors darken instead); `"block_tint": 0` = the old one-shade print.
See bg_patterns.block_tint. The parity is computed in the figure frame and turned with `rotate`, like the segments.

The mask is in PRIMARY-cell coordinates. build_transfer pads the design when a background is set, so it passes `offset` = where
the primary cells landed in the padded grid. Only cells that are painted (not bare canvas) are used. Stitches are the same
`stitch_segments(spec, mask)` a background uses; `origin` (row, col in the padded grid) is where the stitch tile's cell (0, 0) lands,
default = the center of the whole design grid, exactly like a background.

"rotate": 90 keeps a stitch upright relative to the FIGURE when the design was turned clockwise to fit a portrait canvas
(Caspar's pair): the stitches are worked in the unrotated figure frame, then turned with the grid, so an upright Brick becomes
a horizontal one on the canvas. With rotate, `origin` is in the figure frame (of the padded grid when a background is set).
Only 90 is supported (straight stitches sit between threads, so other turns need a per-stitch half-cell shift).
"""
import numpy as np

from tools.bg_patterns import (block_tint, contrast_line, darker_L, draw_stitch_lines, line_contrast, draw_unit_edges, fence_color, line_cells, normalize_spec,
                               print_mode, stitch_segments, tint_color, tone_color, unit_edges, unit_parity)


def field_spec(stitch):
    """A field's "stitch" value -> the spec dict stitch_segments/line_cells expect (a bare name = that STITCHES entry)."""
    if isinstance(stitch, str):
        stitch = {"stitch": stitch}
    if not isinstance(stitch, dict) or not stitch.get("stitch"):
        raise ValueError(f"field stitch must be a stitch name or a dict with a 'stitch' key, got {stitch!r}")
    spec = normalize_spec(dict(stitch))
    spec.setdefault("pattern", "stitch")
    if "origin" in spec:
        spec["origin"] = tuple(int(v) for v in spec["origin"])
    from tools.bg_stitches import STITCHES
    if spec["pattern"] == "stitch" and spec["stitch"] not in STITCHES:
        raise ValueError(f"unknown stitch {spec['stitch']!r} (see tools/bg_stitches.py STITCHES)")
    return spec


def _turn_segments(segs, fig_shape):
    """Segments computed on the figure grid (fig_shape) -> the same stitches on the grid turned 90 deg clockwise.
    Cell (y, x) -> (x, H-1-y). A straight stitch keeps its meaning: upright "|" (between two columns) becomes "-" (between two
    rows); "/" and "\\" swap. Compound units get their new top-left origin."""
    H = fig_shape[0]
    flip = {"|": "-", "-": "|", "/": "\\", "\\": "/"}
    out = []
    for sg in segs:
        n = dict(sg)
        n["cells"] = [(x, H - 1 - y) for y, x in sg["cells"]]
        if "slant" in sg:
            n["slant"] = flip[sg["slant"]]
        if "origin" in sg:
            n["origin"] = (min(r for r, _ in n["cells"]), min(c for _, c in n["cells"]))
        out.append(n)
    return out


def _turn_edges(edges, fig_shape):
    """unit_edges (r, c, "h"|"v") on the figure grid -> on the grid turned 90 deg clockwise."""
    H = fig_shape[0]
    out = []
    for r, c, k in edges:
        out.append((c, H - 1 - r, "v") if k == "h" else (c, H - 2 - r, "h"))
    return out


def load_fields(specs, design_dir, painted, shape, offset=(0, 0), primary_shape=None):
    """Read design.json transfer.field_stitches into drawable fields.

    specs: the list from design.json; design_dir: the design folder (mask paths are relative to it); painted: bool grid of
    the cells that carry color (padded grid, `shape`); offset: (row, col) of the primary cells inside `shape`.
    Returns [{"spec", "mask" (cells printed as lines, in `shape`), "segs", "mode", "edges", "parity"}] ("parity" = bool grid
    in the canvas frame of the cells that get the alternate shade, None when two-tone is off), empty fields dropped with a note."""
    out = []
    for i, f in enumerate(specs or []):
        spec = field_spec(f["stitch"])
        mpath = design_dir / f["mask"]
        if not mpath.is_file():
            raise ValueError(f"field_stitches[{i}]: mask file not found: {mpath}")
        m = np.load(mpath)
        if m.dtype != bool:
            raise ValueError(f"field_stitches[{i}]: {f['mask']} must be a bool array, got {m.dtype}")
        if primary_shape is not None and m.shape != tuple(primary_shape):
            raise ValueError(f"field_stitches[{i}]: {f['mask']} is {m.shape[1]}x{m.shape[0]} but the primary cells are "
                             f"{primary_shape[1]}x{primary_shape[0]} (mask must be the same H x W)")
        full = np.zeros(shape, bool)
        r0, c0 = offset
        full[r0:r0 + m.shape[0], c0:c0 + m.shape[1]] = m
        bare = int((full & ~painted).sum())
        full &= painted
        if bare:
            print(f"  field_stitches[{i}]: {bare} mask cells are bare canvas, left out")
        rot = int(f.get("rotate", 0)) % 360
        if rot not in (0, 90):
            raise ValueError(f"field_stitches[{i}]: rotate must be 0 or 90 (clockwise), got {f.get('rotate')}")
        if rot and spec.get("stitch") == "knitting":
            raise ValueError(f"field_stitches[{i}]: the Knitting stitch can't be turned (rotate 90 would make it sideways)")
        if rot == 0 and "origin" in spec:       # origin is given in PRIMARY coordinates; move it with the padding
            spec["origin"] = (spec["origin"][0] + r0, spec["origin"][1] + c0)
        work = np.rot90(full, 1) if rot else full          # rot90 k=+1 undoes the clockwise turn: the figure frame
        lm = line_cells(spec, work)             # "print": "squares" -> none; "alternate" -> every other unit
        segs = stitch_segments(spec, lm) if lm.any() else []
        edges = unit_edges(spec, lm) if segs and print_mode(spec) == "outline" else []
        par = unit_parity(spec, work.shape) if block_tint(spec) > 0 else None   # two-tone: which units get the alternate shade
        if rot:
            segs, edges = _turn_segments(segs, work.shape), _turn_edges(edges, work.shape)
            lm = np.rot90(lm, -1)
            par = None if par is None else np.rot90(par, -1)
        if not segs:
            print(f"  field_stitches[{i}]: no stitch lines for {f['stitch']!r} (mask empty or print=squares); printed as squares")
            continue
        out.append({"spec": spec, "mask": lm, "segs": segs, "mode": print_mode(spec), "edges": edges,
                    "parity": par})
    return out


def skip_mask(fields, shape):
    """Cells that are drawn as stitch lines (not squares) by some field, or None when there are no fields."""
    if not fields:
        return None
    sk = np.zeros(shape, bool)
    for f in fields:
        sk |= f["mask"]
    return sk


BLOCK_SHADE = 0.42     # "blocks": how far the alternate stitch's shade moves (toward white, or toward black for light colors)
FILL_LIFT = 0.5        # "fill": true: the pale field color printed under the stitch lines


_STEP = {"-": (0, 1), "|": (1, 0), "/": (-1, 1), "\\": (1, 1)}   # (dr, dc) from a stitch's first cell toward its last


def block_shades(segs):
    """Shade 0/1 per stitch so stitches that meet END TO END (the next stitch along the same line) always differ: that is
    what shows where one stitch stops and the next starts. Side-by-side rows may repeat a shade (a brick wall can't be
    two-colored everywhere: three bricks meet in a triangle). Each line starts on its row parity, so rows read as bricks."""
    owner = {}
    for i, sg in enumerate(segs):
        for rc in sg["cells"]:
            owner[tuple(rc)] = i
    def step(sg):
        return _STEP.get(sg.get("slant", "/"), (-1, 1))
    def along(i):                                    # position along the stitch direction: process predecessors first
        (r, c), (dr, dc) = segs[i]["cells"][0], step(segs[i])
        return r * dr + c * dc
    shade = [None] * len(segs)
    if segs and all(sg.get("kind") == "knit" for sg in segs):   # Knitting stitch: they overlap, alternate down each column
        return [sg["seq"] % 2 for sg in segs]
    for i in sorted(range(len(segs)), key=along):
        sg = segs[i]; (r, c), (dr, dc) = sg["cells"][0], step(sg)
        prev = owner.get((r - dr, c - dc))           # the stitch ending just before this one starts, on the same line
        if prev is not None and prev != i and shade[prev] is not None:
            shade[i] = 1 - shade[prev]
        else:
            shade[i] = (r + c) % 2 if dr and dc else (r if dc else c) % 2
    return shade


def draw_blocks(d, segs, design, pos, period, spec):
    """"print": "blocks": every stitch = solid squares on the cells (threads) it covers, alternate stitches in the shifted
    shade of the cell's design color. No lines (the maker 2026-11-27: simpler reads better)."""
    t = float(spec.get("block_shade", BLOCK_SHADE)); half = period / 2
    for sg, sh in zip(segs, block_shades(segs)):
        for r, c in sg["cells"]:
            col = tuple(int(v) for v in design[r, c])
            if sh:
                col = tint_color(col, t)
            x, y = pos(r, c)
            d.rectangle([x - half, y - half, x + half, y + half], fill=col)


def draw_fill(d, mask, design, pos, period, spec):
    """"fill": true: a pale square of the field color under every field cell, so no white canvas shows between stitch lines."""
    lift = float(spec.get("fill_lift", FILL_LIFT)); half = period / 2
    for r, c in zip(*np.nonzero(mask)):
        col = tuple(int(round(v + (255 - v) * lift)) for v in design[r, c])
        x, y = pos(r, c)
        d.rectangle([x - half, y - half, x + half, y + half], fill=col)


def draw_fields(d, fields, design, pos, period):
    """Fence (outline mode) and stitch lines for every field, each cell in ITS design color; with two-tone on
    (`bg_patterns.block_tint`), alternate units take the shifted shade. "print": "blocks" fields print as two-shade stitch
    blocks instead; "fill": true puts the pale field color under the lines."""
    for f in fields:
        if f["mode"] == "blocks":
            draw_blocks(d, f["segs"], design, pos, period, f["spec"])
            continue
        if f["spec"].get("fill"):
            draw_fill(d, f["mask"], design, pos, period, f["spec"])
    for f in fields:
        if f["mode"] == "blocks":
            continue
        spec, par = f["spec"], f.get("parity")
        t = block_tint(spec) if par is not None else 0
        col = tone_color(design, spec, parity=par, tint=t)
        gap = line_contrast(spec)
        if gap > 0:                              # lines print >= gap L* darker than the fill (or bare canvas) under them
            lift = float(spec.get("fill_lift", FILL_LIFT)) if spec.get("fill") else 1.0
            base = col
            col = lambda r, c, base=base, lift=lift: contrast_line(
                base(r, c), tuple(int(round(v + (255 - v) * lift)) for v in design[r, c]), gap)
            fence = fence_color(design, spec, tint=t)
            fcol = lambda r, c, fence=fence, lift=lift: contrast_line(
                fence(r, c), tuple(int(round(v + (255 - v) * lift)) for v in design[r, c]), gap)
        else:
            fcol = fence_color(design, spec, tint=t)
        if f["edges"]:
            draw_unit_edges(d, f["edges"], pos, fcol, period)
        if spec.get("shade_stitches"):           # alternate stitches along a line in two shades (end-to-end lengths show)
            sh = block_shades(f["segs"]); t = float(spec.get("block_shade", BLOCK_SHADE))
            if gap > 0:                          # contrast on: the alternate stitch goes DARKER still (lighter would sink into the fill)
                alt = lambda r, c: darker_L(col(r, c))
            else:
                alt = lambda r, c: tint_color(col(r, c), t)
            for sg, k in zip(f["segs"], sh):
                draw_stitch_lines(d, [sg], pos, (lambda r, c, k=k: alt(r, c) if k else col(r, c)), period,
                                  spec.get("line_width"))
            continue
        draw_stitch_lines(d, f["segs"], pos, col, period, f["spec"].get("line_width"))


def paint_squares(d, design, holes, half, mark, bg, skip=None, dot_frac=0.55):
    """Full squares (or circles, mark="circle") for every painted cell not in `skip`. Returns how many it drew."""
    n = 0
    for r in range(design.shape[0]):
        for c in range(design.shape[1]):
            col = tuple(int(v) for v in design[r, c])
            if col == bg or (skip is not None and skip[r, c]):
                continue
            x, y = holes[r, c]
            if mark == "circle":
                d.ellipse([x - half, y - half, x + half, y + half], fill=col)
            elif mark == "dot":                  # small dot on the crossing, threads left bare
                rr = half * dot_frac
                d.ellipse([x - rr, y - rr, x + rr, y + rr], fill=col)
            else:
                d.rectangle([x - half, y - half, x + half, y + half], fill=col)
            n += 1
    return n


# ---- GUIDE LINES (BA CAT whiskers, 2026-11-16) -------------------------------------------------------------------
# design.json transfer.guide_lines: thin lines printed ON TOP of the squares to mark stitches worked last, on top of
# the tent stitching (whiskers as long straight stitches). Points are (row, col) in PRIMARY cells, 1-based like
# Stitch Studio; a point may sit on bare canvas (a whisker running off the cheek).
#     "guide_lines": [{"name": "left top", "points": [[42, 18], [42, 11], [44, 7]],
#                      "color": [80, 80, 85], "width": 0.12}]           # color/width optional; width in pitch
GUIDE_COLOR, GUIDE_WIDTH = (80, 80, 85), 0.12


def load_guide_lines(spec, primary_shape, offset=(0, 0)):
    """design.json guide_lines -> [{"name", "cells": [(r, c) 0-based in the padded grid], "color", "width"}]."""
    out = []
    H, W = primary_shape
    for i, g in enumerate(spec or []):
        if not isinstance(g, dict) or "points" not in g:
            raise ValueError(f"guide line {i}: needs a 'points' list of [row, col]")
        pts = [tuple(int(v) for v in p) for p in g["points"]]
        if len(pts) < 2:
            raise ValueError(f"guide line {g.get('name', i)}: needs at least 2 points")
        for r, c in pts:
            if not (1 <= r <= H and 1 <= c <= W):
                raise ValueError(f"guide line {g.get('name', i)}: point ({r}, {c}) is outside the {W}x{H} design (1-based)")
        out.append({"name": g.get("name", str(i)),
                    "cells": [(r - 1 + offset[0], c - 1 + offset[1]) for r, c in pts],
                    "color": tuple(int(v) for v in g.get("color", GUIDE_COLOR)),
                    "width": float(g.get("width", GUIDE_WIDTH)),
                    "dash": g.get("dash"), "marker": g.get("marker")})
    return out


def draw_guide_lines(d, guides, pos, period):
    """pos(r, c) -> (x, y) of that cell's crossing (any cell, painted or not). Raises if a point has no crossing."""
    for g in guides:
        pts = [tuple(float(v) for v in pos(r, c)) for r, c in g["cells"]]
        if not all(np.all(np.isfinite(p)) for p in pts):
            raise ValueError(f"guide line {g['name']}: a point has no resolved crossing on this scan")
        wpx = max(1, round(g["width"] * period))
        if g.get("dash"):                         # basketweave carry across a motif (tools/basketweave_guides.py): dashed
            on, off = (float(v) * period for v in g["dash"])
            for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
                L = float(np.hypot(x1 - x0, y1 - y0)); t = 0.0
                while t < L:
                    t1 = min(L, t + on)
                    d.line([(x0 + (x1 - x0) * t / L, y0 + (y1 - y0) * t / L), (x0 + (x1 - x0) * t1 / L, y0 + (y1 - y0) * t1 / L)],
                           fill=g["color"], width=wpx)
                    t = t1 + off
        else:
            d.line(pts, fill=g["color"], width=wpx, joint="curve")
        if g.get("marker") == "start":            # basketweave patch start: a ring around the first point
            x, y = pts[0]; rr = 0.42 * period
            d.ellipse([x - rr, y - rr, x + rr, y + rr], outline=g["color"], width=max(2, wpx))
