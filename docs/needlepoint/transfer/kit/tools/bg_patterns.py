"""Background pattern generator for build_transfer.py's BACKGROUND (2026-10-09).

Every pattern is a stitch-cell grid: one color per canvas hole, nothing sub-stitch,
so whatever it draws is exactly what gets stitched. compose_background() is the one
place a design is padded + filled; build_transfer.py and preview_backgrounds.py both
call it, so the preview she picks from is the transfer she gets.

BACKGROUND spec keys:
    "shape": "circle" | "oval" | "square" | "rect",  "size_in": 3.5 or (w, h) (oval and rect take (w, h))
    "fill_enclosed_min": 20         fill enclosed bare holes of at least this many cells (a mug handle), keep small ones (pearls)
    "radius":  4                    square/rect only: rounded corners, radius in stitches (default 0 = sharp)
    "offset":  [rows, cols]         move the design off center in the shape (negative = up / left); fit_oval() picks it
    "pattern": "solid" | "gingham" | "stripes" | "checker" | "dots" | "plaid" | "confetti" |
               "diagonal_mosaic" | "stitch"
    "color":   (r,g,b)              solid fill (also the base when "colors" is absent)
    "colors":  [base, accent, ...]  per-pattern, see below
    "width":   3                    band / check / dot spacing in stitches (gingham defaults by
                                    piece size: < 30 stitches across -> 2, < 45 -> 4, else 5)
    "gap", "direction"              stripes: base-band width; vertical | horizontal |
                                    diagonal | antidiagonal
    "sett":    [(rgb, n), ...]      plaid: stripe sequence repeated across AND down
    "birthday": "4/8/1"             plaid shortcut (birthday plaid): digits = stripe
                                    widths, "colors" cycled in order; zeros skipped
    "scale":   0.5                      plaid: multiply every stripe width (rounds half
                                    up, min 1): 7/2/8 at 0.5 -> 4/1/4
    "weave":   "twill" | "blend"    plaid crossings: twill = alternate the two threads
                                    stitch by stitch (no new colors, reads as woven);
                                    blend = 50/50 mix (adds a thread per crossing pair)
    "density": 0.08, "seed": 1      confetti: fraction of cells that get a sprinkle;
                                    colors[1:] are the sprinkle colors; sprinkles never
                                    touch (not even corners)
    "border":  {"width": 2, "color": (r,g,b)}   solid ring just inside the shape edge,
                                    drawn over the pattern but never over the design
    "fill_enclosed": False          True also fills white cells enclosed by the design
    "tonal":   (r,g,b)              TONAL PAIR: replaces "colors" with [lighter shade, that color] ("tonal_lift"
                                    0.4 = how far toward white); stitch it all in one thread, the shades guide
    "line_width": 0.42              stitch-line thickness in canvas pitches (default LINE_WIDTH 0.42)
    "box_stitch": "scotch"          gingham / checker: each check is worked as ONE Scotch box (n x n, stitches
                                    over 1..n..1), so it prints as stitch lines too (Pumpkin Pie, 2026-10-17)
    "print": "outline" | "lines" | "alternate" | "wash" | "squares" | "blocks"   default: "outline" for box units, else "lines"
                                    "blocks" (field stitches, 2026-11-27) = each STITCH prints as a solid block over the threads it
                                    covers, neighboring stitches in two shades, no lines (straight-stitch ends fall in holes, so
                                    their lines can't show where a stitch starts or stops; blocks do)
                                    ("alternate" = every other unit filled, the rest lines;
                                    "wash" = lines in every unit + a pale wash ("wash_lift" 0.55) under every other
                                    unit; "outline" = lines in every unit + a fence of ticks on the thread between units;
                                    "line_darken" 0.15 = lines a shade darker than the thread color)
                                    stitch-guide patterns ("stitch", "diagonal_mosaic", box_stitch) print each stitch as
                                    one line over its intersections by default (the maker 2026-10-17: stitch
                                    lines make length and position clear, even in one color); "squares" =
                                    the old full-square cells. Other patterns always print squares.
    diagonal_mosaic: the guide print for the DIAGONAL MOSAIC stitch (stitches slant /, over 1
                                    then 2 intersections; rows run top-left to bottom-right).
                                    One stitch row covers exactly 3 diagonal lines of cells (long
                                    = lines d and d+2, short = d+1), so each printed band is 3
                                    wide and = one row; "colors" cycle row by row (one color =
                                    solid, texture only). "mirror": True flips it (stitches \\,
                                    rows run top-right to bottom-left). Width is fixed by the stitch.
    "origin":  (0, 0)               stitch tiles: cell (row, col) where the tile's top-left lands (default = centered)
    stitch: {"pattern": "stitch", "stitch": "moorish", "colors": [...]}: a decorative-stitch guide from
                                    bg_stitches.STITCHES (15 stitches: diagonal_cashmere, diagonal_scotch,
                                    corduroy, diagonal_milanese, woven_trellis, cushion, souffle,
                                    byzantine_scotch, double_scotch, moorish, scotch, mosaic,
                                    diagonal_mosaic, byzantine, mosaic_square). "colors" map the tile's
                                    classes A, B, C, D in order and cycle if shorter (or follow the
                                    stitch's "fold2" for 2 colors; "M" = a 50/50 mix, a real
                                    extra thread like gingham's); "mirror": True = reverse.

Gingham the classic way: base everywhere, accent at half strength where ONE band
crosses, full accent where BOTH cross. The half-strength color is a 50/50 RGB mix;
check it against DMC (the run prints nearest floss) since it is a real thread.
"""
import numpy as np


def _mix(a, b, t=0.5):
    return tuple(int(round(x * (1 - t) + y * t)) for x, y in zip(a, b))


def birthday_sett(date, colors):
    """Birthday plaid: each digit of the date is a stripe width, colors cycled in order.
    "4/8" with [lt green, dk green, cream] -> 4 lt green, 8 dk green; "4/8/1" adds 1 cream.
    Zeros are skipped (a 0-wide stripe), so 10/20/2015 -> 1,2,2,1,5."""
    digits = [int(ch) for ch in str(date) if ch.isdigit() and ch != "0"]
    if not digits:
        raise ValueError(f"birthday {date!r} has no nonzero digits")
    return [(colors[i % len(colors)], d) for i, d in enumerate(digits)]


def _sett_index(n, sett):
    """Map each of n positions (center-anchored) to its sett color."""
    seq = [tuple(c) for c, k in sett for _ in range(int(k))]
    off = len(seq) // 2 - n // 2
    return [seq[(i + off) % len(seq)] for i in range(n)]


def _confetti(h, w, spec, out):
    cols = [tuple(c) for c in spec["colors"]]
    sprinkles = cols[1:]
    rng = np.random.default_rng(spec.get("seed", 1))
    want = int(spec.get("density", 0.08) * h * w)
    taken = np.zeros((h + 2, w + 2), bool)          # padded: neighbor test without bounds checks
    placed = 0
    for idx in rng.permutation(h * w):
        if placed >= want:
            break
        y, x = divmod(int(idx), w)
        if taken[y:y + 3, x:x + 3].any():
            continue
        taken[y + 1, x + 1] = True
        out[y, x] = sprinkles[placed % len(sprinkles)]
        placed += 1


def _gingham_width(across):
    """Default gingham check size scales with the piece (the maker 2026-10-17): big checks on big
    pieces, small on minis. 2 and 4 are even, so checks hold whole 2x2 mosaic units."""
    return 2 if across < 30 else 4 if across < 45 else 5


def tonal_pair(rgb, lift=0.4):
    """[lighter shade, the color]: the lighter one is the color mixed `lift` of the way to white. Stitch the whole area in
    the ONE thread; the two shades only show the unit structure (the maker 2026-10-17)."""
    rgb = tuple(int(v) for v in rgb)
    return [tuple(int(round(c + (255 - c) * lift)) for c in rgb), rgb]


def _diag_mosaic_rows(h, w, spec):
    yy, xx = np.mgrid[0:h, 0:w]
    t = (xx - w // 2) + (yy - h // 2) if spec.get("mirror") else (xx - w // 2) - (yy - h // 2)
    return (t + 1) // 3


def pattern_classes(h, w, spec):
    """Unit-class grid (ints) for the stitch-guide patterns, or None for plain patterns. Classes come from the stitch
    structure, never from the colors, so a 1- or 2-color print still knows which cells are which stitch."""
    pat = spec.get("pattern", "solid")
    if pat == "diagonal_mosaic":
        return _diag_mosaic_rows(h, w, spec) % 2
    if pat in ("gingham", "checker") and spec.get("box_stitch") == "scotch":
        # each check is one Scotch box (n x n, stitches 1..n..1): neighbors always differ in class
        n = int(spec.get("width", _gingham_width(max(h, w)) if pat == "gingham" else 3))
        yy, xx = np.mgrid[0:h, 0:w]
        ry, rx = (yy - h // 2 + n // 2) // n, (xx - w // 2 + n // 2) // n
        return 2 * (ry % 2) + (rx % 2)
    if pat != "stitch":
        return None
    from tools.bg_stitches import tile_rows
    rows = tile_rows(spec["stitch"])
    letters = sorted({ch for r in rows for ch in r})
    t = np.array([[letters.index(ch) for ch in r] for r in rows])
    if spec.get("mirror"):
        t = t[:, ::-1]
    th, tw = t.shape
    yy, xx = np.mgrid[0:h, 0:w]
    oy, ox = spec.get("origin", (h // 2, w // 2))      # where tile cell (0, 0) lands; default = centered (stitch_map_sampler uses (0, 0))
    return t[(yy - oy) % th, (xx - ox) % tw]


def pattern_cells(h, w, spec):
    """Return an (h, w, 3) uint8 grid of background colors, anchored at the center so
    the pattern sits symmetrically in the circle/square."""
    pat = spec.get("pattern", "solid")
    cols = [tuple(c) for c in spec.get("colors", [])]
    if spec.get("tonal"):                       # TONAL PAIR: one thread color + a lighter guide shade of it
        cols = tonal_pair(spec["tonal"], spec.get("tonal_lift", 0.4))
    base = cols[0] if cols else tuple(spec.get("color", (255, 255, 255)))
    acc = cols[1] if len(cols) > 1 else None
    n = int(spec.get("width", _gingham_width(max(h, w)) if pat == "gingham" else 3))
    yy, xx = np.mgrid[0:h, 0:w]
    # center-anchored band index: the middle stitch row/col sits in the middle of a band
    ry = (yy - h // 2 + n // 2) // n
    rx = (xx - w // 2 + n // 2) // n
    out = np.empty((h, w, 3), np.uint8)
    out[:] = base
    if pat == "plaid":
        sett = spec.get("sett") or birthday_sett(spec["birthday"], cols)
        if spec.get("scale", 1) != 1:     # shrink/grow every stripe, never below 1 stitch
            sett = [(c, max(1, int(k * spec["scale"] + 0.5))) for c, k in sett]
        across, down = _sett_index(w, sett), _sett_index(h, sett)
        weave = spec.get("weave", "twill")
        for y in range(h):
            for x in range(w):
                a, b = across[x], down[y]
                if a == b:
                    out[y, x] = a
                elif weave == "blend":
                    out[y, x] = _mix(a, b)
                else:
                    out[y, x] = a if (x + y) % 2 == 0 else b
        return out
    if pat == "stitch":
        from tools.bg_stitches import STITCHES, tile_rows
        st = STITCHES[spec["stitch"]]
        letters = sorted({ch for r in tile_rows(spec["stitch"]) for ch in r})
        pal = cols or [base]
        fold = st.get("fold2") if len(pal) == 2 else None
        two = list(pal) + [_mix(pal[0], pal[-1])]          # "M" = 50/50 mix (an accent that stays visible)
        # "." = bare canvas (openwork stitches: T, Skipped Tent, Woven Pattern): left unpainted, colors count only stitched letters
        stitched = [L for L in letters if L != "."]
        lut = np.array([(255, 255, 255) if L == "." else
                        (two["ABM".index(fold[stitched.index(L)])] if fold else pal[stitched.index(L) % len(pal)])
                        for L in letters], np.uint8)
        return lut[pattern_classes(h, w, spec)]
    if pat == "diagonal_mosaic":
        # one 3-cell band per stitch row, center-anchored so the middle stitch sits mid-row
        row = _diag_mosaic_rows(h, w, spec)
        for i, c in enumerate(cols or [base]):
            out[row % len(cols or [base]) == i] = c
        return out
    if pat == "confetti":
        _confetti(h, w, spec, out)
        return out
    if pat == "solid" or acc is None:
        return out
    if pat == "gingham":
        mid = cols[2] if len(cols) > 2 else _mix(base, acc)
        a, b = (ry % 2 == 0), (rx % 2 == 0)
        out[a ^ b] = mid
        out[a & b] = acc
    elif pat == "stripes":
        gap = int(spec.get("gap") or n)
        d = spec.get("direction", "vertical")
        t = {"vertical": xx - w // 2, "horizontal": yy - h // 2,
             "diagonal": (xx - w // 2) + (yy - h // 2),
             "antidiagonal": (xx - w // 2) - (yy - h // 2)}[d]
        out[(t + n // 2) % (n + gap) < n] = acc
    elif pat == "checker":
        out[(ry + rx) % 2 == 0] = acc
    elif pat == "dots":
        # single-stitch dots on a staggered (half-drop) grid
        sy, sx = (yy - h // 2) % n == 0, (xx - w // 2) % (2 * n)
        row = ((yy - h // 2) // n) % 2
        out[sy & (sx == np.where(row == 0, 0, n))] = acc
    else:
        raise ValueError(f"unknown background pattern {pat!r}")
    return out


def outside_blank(blank):
    """Blank cells connected to the grid edge = true background. Enclosed blanks (white
    whipped cream inside an outline, a window in a house) stay unpainted. Without this,
    a background fill colors every white design area too."""
    from scipy import ndimage
    lab, _ = ndimage.label(blank)
    edge = set(np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]])))
    edge.discard(0)
    return np.isin(lab, list(edge))


SHAPES = ("circle", "oval", "square", "rect")    # oval + rect take size_in (w, h); circle + square take one number


def shape_wh_in(spec):
    """(width, height) in inches of a background spec."""
    size = spec["size_in"]
    return (size, size) if spec["shape"] in ("circle", "square") else tuple(size)


def shape_edge_dist(shape, bw, bh, gh, gw, radius=0):
    """Distance in stitches from each cell center (on a gh x gw grid, shape centered) to the shape edge: >= 0 inside.
    oval (BA CAT, 2026-11-15): an ellipse bw x bh stitches across; first-order distance (1 - rho^2) / |grad rho^2|,
    exact on the axes and close enough near the edge for a border ring."""
    yy, xx = np.mgrid[0:gh, 0:gw]
    cy, cx = (gh - 1) / 2, (gw - 1) / 2
    if shape == "circle":
        return bw / 2 - np.hypot(yy - cy, xx - cx)
    if shape == "oval":
        a, b = bw / 2, bh / 2
        dx, dy = xx - cx, yy - cy
        rho2 = (dx / a) ** 2 + (dy / b) ** 2
        grad = 2 * np.hypot(dx / a ** 2, dy / b ** 2)
        d = (1 - rho2) / np.where(grad > 0, grad, 1)
        return np.minimum(np.where(grad > 0, d, min(a, b)), min(a, b))
    if radius and radius > 0:                                 # rounded square/rect (spec "radius" in stitches; mug 2026-12-11)
        r = min(float(radius), bw / 2, bh / 2)
        qx = np.abs(xx - cx) - (bw / 2 - r)
        qy = np.abs(yy - cy) - (bh / 2 - r)
        outside = np.hypot(np.maximum(qx, 0), np.maximum(qy, 0)) + np.minimum(np.maximum(qx, qy), 0) - r
        return -outside
    return np.minimum(bh / 2 - np.abs(yy - cy), bw / 2 - np.abs(xx - cx))


def place(dr, dc, bw, bh, offset=None):
    """Grid size and the design's top-left cell when a dr x dc design sits in a bw x bh shape: centered, then moved
    by `offset` = [rows, cols] (negative = up / left; spec key "offset"). The grid grows so the design always fits."""
    oy, ox = (int(v) for v in (offset or (0, 0)))
    gh, gw = max(dr + 2 * abs(oy), bh), max(dc + 2 * abs(ox), bw)
    return gh, gw, (gh - dr) // 2 + oy, (gw - dc) // 2 + ox


def fit_oval(des, margin=2, bg=(255, 255, 255), max_offset=(8, 4)):
    """Smallest-area oval that holds every painted cell of `des` with `margin` stitches of background past each cell's
    outer corner. Returns (w, h, [rows, cols]): the oval in stitches + the "offset" that moves the design off center
    (BA CAT 2026-11-15: the ears are in the top corners, so the cat sits a few rows high in a smaller oval).
    Portrait designs get a portrait (or round) oval, landscape ones a landscape oval."""
    painted = ~np.all(des == np.array(bg), axis=2)
    dr, dc = des.shape[:2]
    rr, cc = np.nonzero(painted)
    offs = [(oy, ox) for oy in range(-max_offset[0], max_offset[0] + 1) for ox in range(-max_offset[1], max_offset[1] + 1)]
    offs.sort(key=lambda o: abs(o[0]) + abs(o[1]))             # prefer the least shift at equal size
    best = None
    for bw in range(max(4, int(cc.max() - cc.min()) + 1), 3 * dc):
        if best and bw * bw * (1 if dr >= dc else 0.5) >= best[0]:
            break
        for bh in (range(bw, 2 * bw) if dr >= dc else range(max(4, bw // 2), bw + 1)):
            if best and bw * bh >= best[0]:
                break
            hit = None
            for oy, ox in offs:
                gh, gw, r0, c0 = place(dr, dc, bw, bh, (oy, ox))
                dy = np.abs(r0 + rr - (gh - 1) / 2) + 0.5 + margin
                dx = np.abs(c0 + cc - (gw - 1) / 2) + 0.5 + margin
                if ((dx / (bw / 2)) ** 2 + (dy / (bh / 2)) ** 2).max() <= 1:
                    hit = [oy, ox]
                    break
            if hit:
                best = (bw * bh, bw, bh, hit)
                break
    return best[1], best[2], best[3]


def solid_ring(inside, width=1):
    """Edge ring `width` stitches deep whose stitches meet SIDE TO SIDE all the way round (2026-11-27, tight edges):
    every inside cell with an outside cell among its 8 neighbors (beyond the grid counts as outside), repeated inward.
    The plain edge_dist < width ring is only corner-connected on the diagonals of a 1-wide circle and reads dotted.
    Spec: "border": {"width": 1, "color": [...], "solid_line": true}."""
    from scipy import ndimage
    cur, ring = ~inside, np.zeros_like(inside)
    for _ in range(int(width)):
        grow = ndimage.binary_dilation(cur, structure=np.ones((3, 3), bool), border_value=1)
        ring |= grow & inside & ~cur
        cur = grow
    return ring


def compose_background(des, spec, bw, bh, bg=(255, 255, 255)):
    """Pad design `des` (rows, cols, 3) to a bw x bh-stitch shape, centered, and fill its
    background cells. Returns (cells, report) where report has fill/border counts and
    how many design stitches poke past the shape edge."""
    shape = spec["shape"]
    dr, dc = des.shape[:2]
    gh, gw, r0, c0 = place(dr, dc, bw, bh, spec.get("offset"))
    out = np.full((gh, gw, 3), bg, np.uint8)
    out[r0:r0 + dr, c0:c0 + dc] = des
    edge_dist = shape_edge_dist(shape, bw, bh, gh, gw, spec.get("radius", 0))       # >= 0 inside
    inside = edge_dist >= 0
    blank = np.all(out == np.array(bg), axis=2)
    n_out = int((~blank & ~inside).sum())
    if not spec.get("fill_enclosed", False):
        outer = outside_blank(blank)                          # keep white cream/windows bare
        nmin = spec.get("fill_enclosed_min")                  # ...except big enclosed holes (mug handle, 2026-12-11)
        if nmin:
            from scipy import ndimage as _ndi
            lab, k = _ndi.label(blank & ~outer)
            if k:
                sizes = _ndi.sum(np.ones_like(lab), lab, range(1, k + 1))
                outer = outer | np.isin(lab, [i + 1 for i, sz in enumerate(sizes) if sz >= nmin])
        blank = outer
    fill = inside & blank
    out[fill] = pattern_cells(gh, gw, spec)[fill]
    n_border = 0
    if spec.get("border"):
        if spec["border"].get("solid_line"):
            ring = fill & solid_ring(inside, spec["border"].get("width", 1))
        else:
            ring = fill & (edge_dist < spec["border"].get("width", 2))
        out[ring] = spec["border"]["color"]
        n_border = int(ring.sum())
    paint_mask = fill.copy()
    if spec.get("border"):
        paint_mask &= ~ring
    return out, {"filled": int(fill.sum()), "border": n_border, "outside": n_out, "pattern_mask": paint_mask}


# ---- stitch lines (the maker 2026-10-17: "C is so clear") ------------------------------------------------------------
# A decorative-stitch background prints each STITCH as one line over the intersections it covers, with bare thread
# between stitches, so stitch length and position read even in one color; the design keeps full squares.
UNIT_KINDS = ("cross", "x", "smyrna", "rice", "eyelet")   # one compound mark per n x n unit
KIND_WIDTH = 0.18          # line width for compound marks (0.42 would turn a Smyrna or eyelet into a blob)
SLANT = {"/": (-1, 1), "\\": (1, 1), "|": (1, 0), "-": (0, 1)}     # (dy, dx) step from a stitch's first cell to its next


BOX_UNIT_STITCHES = {"scotch", "scotch_3color", "mosaic", "mosaic_3color", "cushion", "mosaic_square", "wicker",
                     "reversed_mosaic", "alternating_scotch", "cashmere"}
LINE_WIDTH = 0.42          # stitch-line thickness in pitches (the maker 2026-10-17: thick lines; we place them well)
FENCE_WIDTH = 0.30         # fence tick thickness between units


def print_mode(spec):
    """Default print style: box-type units (gingham/checker "box_stitch", Scotch/Mosaic/Cushion/Mosaic Square tiles) =
    "outline" (stitch lines in every box + a fence between boxes; the maker's pick "C", 2026-10-17); other stitch guides =
    "lines". An explicit "print" always wins."""
    if spec.get("print"):
        return spec["print"]
    if spec.get("box_stitch") or (spec.get("pattern") == "stitch" and spec.get("stitch") in BOX_UNIT_STITCHES):
        return "outline"
    return "lines"


def line_cells(spec, mask):
    """Which pattern cells print as stitch lines: all of them for "print": "lines"; every other unit for "alternate"
    (the maker 2026-10-17: filled boxes make the box grid jump out, lined boxes show the stitch lengths); none otherwise."""
    mode = print_mode(spec)
    K = pattern_classes(*mask.shape, spec)
    if K is None or mode not in ("lines", "alternate", "wash", "outline", "blocks"):
        return np.zeros_like(mask)
    if mode in ("lines", "wash", "outline", "blocks"):
        return mask.copy()
    if spec.get("box_stitch"):                   # checks: checkerboard parity of the box
        return mask & (((K >> 1) ^ (K & 1)) == 1)
    return mask & (K % 2 == 1)                   # stitch tiles / diagonal mosaic: every other class


def wash_cells(spec, mask):
    """"print": "wash": every unit prints as stitch lines AND every other unit also gets a pale wash under its lines, so
    the unit grid reads (from the wash) while every unit still shows its stitches (the maker 2026-10-17: "make it great")."""
    if print_mode(spec) != "wash":
        return np.zeros_like(mask)
    K = pattern_classes(*mask.shape, spec)
    if K is None:
        return np.zeros_like(mask)
    if spec.get("box_stitch"):
        return mask & (((K >> 1) ^ (K & 1)) == 0)
    return mask & (K % 2 == 0)


def unit_edges(spec, mask):
    """"print": "outline": the edges between neighboring units, as (r, c, "h"|"v") = the thread segment between cell
    (r, c) and its right ("h": on the horizontal thread) or lower ("v": on the vertical thread) neighbor. The transfer
    prints a short tick across each, so every unit gets a fence around it (like a quilt grid) while every unit still
    shows its stitch lines (the maker 2026-10-17)."""
    from scipy import ndimage
    if print_mode(spec) != "outline":
        return []
    K = pattern_classes(*mask.shape, spec)
    if K is None:
        return []
    lab = np.zeros(mask.shape, int); nxt = 1
    for k in np.unique(K[mask]):
        l, n = ndimage.label(mask & (K == k)); lab[l > 0] = l[l > 0] + nxt; nxt += n + 1
    out = []
    h, w = mask.shape
    for r, c in zip(*np.nonzero(mask)):
        if c + 1 < w and mask[r, c + 1] and lab[r, c + 1] != lab[r, c]:
            out.append((int(r), int(c), "h"))
        if r + 1 < h and mask[r + 1, c] and lab[r + 1, c] != lab[r, c]:
            out.append((int(r), int(c), "v"))
    return out


def draw_unit_edges(d, edges, pos, color, period, width=None, length=0.75):
    """A short tick across the thread segment midway between two neighboring units' intersections."""
    wid, half = max(1, int(round((width or FENCE_WIDTH) * period))), length * period / 2
    for r, c, kind in edges:
        (x0, y0), (x1, y1) = pos(r, c), pos(r, c + 1) if kind == "h" else pos(r + 1, c)
        mx, my = (x0 + x1) / 2, (y0 + y1) / 2
        ux, uy = (x1 - x0), (y1 - y0); n = np.hypot(ux, uy) or 1; px, py = -uy / n, ux / n   # across the segment
        d.line([mx - px * half, my - py * half, mx + px * half, my + py * half], fill=color(r, c), width=wid)


def wash_color(rgb, spec):
    lift = spec.get("wash_lift", 0.55)
    return tuple(int(round(c + (255 - c) * lift)) for c in rgb)


def line_color(rgb, spec):
    dk = spec.get("line_darken", 0.0)
    return tuple(int(round(c * (1 - dk))) for c in rgb)


# ---- line contrast (the maker 2026-12-14, Railway Children pressed) --------------------------------------------------
# The pale sky's Wide Byzantine lines printed in the sky blue itself on a paler fill: 9 L* apart after the press, so the
# stitch guide vanished on the canvas. Lines now print at least LINE_CONTRAST L* (PREDICTED PRINTED, tools/press_model)
# darker than what lies under them (the field's fill, or bare canvas), same hue. `"line_contrast": 0` = the old print.
LINE_CONTRAST = 30.0       # printed L* gap, line vs what is under it
ALT_STEP = 12.0            # shade_stitches: the alternate stitch is this many more L* darker (two shades stay apart)
_CONTRAST_CACHE = {}


def line_contrast(spec):
    v = spec.get("line_contrast", LINE_CONTRAST)
    return 0.0 if v in (None, False) else float(v)


def contrast_line(rgb, under, gap):
    """`rgb` darkened in L* (hue kept) until its predicted printed L* is at least `gap` below `under`'s. Unchanged if it
    already is (dark colors) or gap <= 0."""
    rgb, under = tuple(int(v) for v in rgb), tuple(int(v) for v in under)
    if gap <= 0 or rgb == (255, 255, 255):              # bare-canvas white = drawn on purpose as nothing: keep it nothing
        return rgb
    key = (rgb, under, gap)
    if key not in _CONTRAST_CACHE:
        from tools.press_model import get_model          # lazy: press_model/print_check are heavier, and only needed here
        from tools.print_check import _lab, _shift_L
        m = get_model()
        target = _lab(m.predict(np.array(under, float)))[0] - gap
        out, dl = rgb, 0.0
        while _lab(m.predict(np.array(out, float)))[0] > target and dl > -90:
            dl -= 1.0
            out = _shift_L(rgb, dl)
        _CONTRAST_CACHE[key] = out
    return _CONTRAST_CACHE[key]


def darker_L(rgb, dl=ALT_STEP):
    from tools.print_check import _shift_L
    return _shift_L(tuple(int(v) for v in rgb), -dl)


# ---- two-tone blocks (the maker 2026-10-24, after Caspar's press) ---------------------------------------------------
# On the real canvas the 3x3 blocks of Wicker were hard to see: lines and fence blended into one even texture. Alternating
# units now print in two shades of the cell's design color (she still stitches the area in ONE thread; the shades only
# show where each block is). Every other unit (the same parity "print": "alternate" uses) gets a shifted shade:
# lightened toward white by `block_tint`, or, for very light colors that would vanish on white canvas, darkened toward black.
DEFAULT_BLOCK_TINT = 0.5   # default for box-unit stitches in outline mode; "block_tint": 0 opts out
LIGHT_LUMA = 0.75          # colors at least this light (0-1 luma) darken instead of lighten


def block_tint(spec):
    """Strength (0-1) of the two-tone block shade for this spec. An explicit "block_tint" key always wins (0/false = off);
    otherwise box-unit stitches in "outline" mode default to DEFAULT_BLOCK_TINT, everything else is off."""
    if "block_tint" in spec:
        v = spec["block_tint"]
        return 0.0 if v in (None, False) else max(0.0, min(1.0, float(v)))
    box = spec.get("box_stitch") or (spec.get("pattern") == "stitch" and spec.get("stitch") in BOX_UNIT_STITCHES)
    return DEFAULT_BLOCK_TINT if box and print_mode(spec) == "outline" else 0.0


def unit_parity(spec, shape):
    """Bool grid: True for the cells of every OTHER unit (checkerboard parity for box checks, class parity for stitch tiles;
    the same split "print": "alternate" uses). All False for plain patterns."""
    K = pattern_classes(shape[0], shape[1], spec)
    if K is None:
        return np.zeros(shape, bool)
    if spec.get("box_stitch"):
        return ((K >> 1) ^ (K & 1)) == 1
    return K % 2 == 1


def tint_color(rgb, t):
    """The alternate-unit shade of `rgb`: toward white by t, or toward black by t when the color is already very light."""
    rgb = tuple(int(v) for v in rgb)
    luma = (0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]) / 255
    if luma >= LIGHT_LUMA:
        return tuple(int(round(c * (1 - t))) for c in rgb)
    return tuple(int(round(c + (255 - c) * t)) for c in rgb)


def tone_color(design, spec, parity=None, tint=None):
    """color(r, c) for draw_stitch_lines / draw_unit_edges: line_color of the design cell, shifted to the alternate shade on
    odd-parity cells when two-tone is on. `parity` = bool grid in the canvas frame (default: unit_parity on the design's shape);
    with two-tone off this is exactly the old `line_color(design[r, c], spec)`."""
    t = block_tint(spec) if tint is None else tint
    if t <= 0:
        return lambda r, c: line_color(tuple(int(v) for v in design[r, c]), spec)
    par = unit_parity(spec, design.shape[:2]) if parity is None else parity

    def col(r, c):
        base = line_color(tuple(int(v) for v in design[r, c]), spec)
        return tint_color(base, t) if par[r, c] else base
    return col


def fence_color(design, spec, tint=None):
    """color(r, c) for the fence ticks between units. A tick sits between two units of opposite parity, so it takes ONE shade
    for every tick: "block_fence": "base" (default) = the plain line color, "tint" = the alternate shade."""
    t = block_tint(spec) if tint is None else tint
    if t > 0 and spec.get("block_fence", "base") == "tint":
        return lambda r, c: tint_color(line_color(tuple(int(v) for v in design[r, c]), spec), t)
    return lambda r, c: line_color(tuple(int(v) for v in design[r, c]), spec)


def stitch_segments(spec, mask):
    """Split the pattern's cells (mask = cells actually filled with it, design and border excluded) into stitches.
    Returns [{"kind": "line"|"cross", "cells": [(r, c), ...]}]; a line's cells run in stitch order.
    A stitch = a run along its class's slant inside one 4-connected same-class unit, cut to the class's max length.
    Design cells cut runs, so a stitch the design interrupts becomes its shorter compensating stitch."""
    from scipy import ndimage
    h, w = mask.shape
    K = pattern_classes(h, w, spec)
    if K is None:
        return []
    meta = {}
    if spec.get("pattern") == "stitch":
        from tools.bg_stitches import STITCHES, tile_rows
        st = STITCHES[spec["stitch"]]
        letters = sorted({ch for r in tile_rows(spec["stitch"]) for ch in r})
        meta = {i: {"slant": st.get("slant", {}).get(L, "/"), "max": st.get("maxlen", {}).get(L),
                    "kind": "bare" if L == "." else st.get("kind", {}).get(L, "line")} for i, L in enumerate(letters)}
    segs = []
    for k in np.unique(K[mask]):
        m = mask & (K == k)
        comp, _ = ndimage.label(m)                       # 4-connected units of this class
        info = meta.get(int(k), {"slant": "/", "max": None, "kind": "line"})
        slant = info["slant"]
        if spec.get("mirror") and slant in ("/", "\\"):
            slant = "\\" if slant == "/" else "/"
        if info["kind"] == "bare":                       # openwork: bare canvas, no stitch
            continue
        if info["kind"] == "knot":                       # French knots: one dot per cell
            segs += [{"kind": "knot", "cells": [(int(y), int(x))]} for y, x in zip(*np.nonzero(m))]
            continue
        if info["kind"] == "knit":                       # Knitting stitch: overlapping 1 x 2 slants down each column
            segs += knit_segments(m, slant)
            continue
        if info["kind"] == "slant2":                     # Slanted Gobelin (2026-12-07): 1 across x 2 down slants, NOT overlapping:
            for c in range(m.shape[1]):                  # each vertical run is cut into 2-cell stitches from its top (a leftover cell = over 1)
                ys = np.nonzero(m[:, c])[0]
                runs = np.split(ys, np.nonzero(np.diff(ys) > 1)[0] + 1) if len(ys) else []
                for run in runs:
                    for i in range(0, len(run), 2):
                        segs.append({"kind": "knit", "slant": slant, "seq": i // 2, "cells": [(int(y), c) for y in run[i:i + 2]]})
            continue
        if info["kind"] in UNIT_KINDS:
            # one compound mark per unit, only when the unit is a whole n x n square; a unit the design or the circle cut
            # falls back to a tent on each remaining cell (that's how it gets stitched as compensation)
            for lab in range(1, comp.max() + 1):
                ys, xs = np.nonzero(comp == lab)
                n = int(ys.max() - ys.min() + 1)
                if info["kind"] == "x" and len(ys) == 1:     # cross over 1 (Tent-Cross Check, Skip Cross): two tent dashes, / then \\
                    y1, x1 = int(ys[0]), int(xs[0])
                    segs += [{"kind": "line", "slant": "/", "cells": [(y1, x1)]}, {"kind": "line", "slant": "\\", "cells": [(y1, x1)]}]
                elif n == xs.max() - xs.min() + 1 and len(ys) == n * n and n >= 2:
                    segs.append({"kind": info["kind"], "n": n, "origin": (int(ys.min()), int(xs.min())),
                                 "cells": list(zip(ys.tolist(), xs.tolist()))})
                else:
                    segs += [{"kind": "line", "slant": "/", "cells": [(int(y), int(x))]} for y, x in zip(ys, xs)]
            continue
        dy, dx = SLANT[slant]
        same = lambda y, x, lab: 0 <= y < h and 0 <= x < w and comp[y, x] == lab
        for y, x in zip(*np.nonzero(m)):
            lab = comp[y, x]
            if same(y - dy, x - dx, lab):
                continue                                 # not the first cell of its run
            run = [(int(y), int(x))]
            while same(run[-1][0] + dy, run[-1][1] + dx, lab):
                run.append((run[-1][0] + dy, run[-1][1] + dx))
            n = info["max"] or len(run)
            segs += [{"kind": "line", "slant": slant, "cells": run[i:i + n]} for i in range(0, len(run), n)]
    return segs


def knit_segments(m, slant):
    """Knitting stitch (2026-11-28) on one class's cells `m`: every vertical run in a column gets an over-1 compensating
    stitch at the top, an over-2 stitch (1 across x 2 down) starting at EVERY row (they overlap, so a cell is under two
    stitches), and an over-1 compensating stitch at the bottom; a 1-cell run is one over-1 stitch. "seq" = position down
    the column (alternate stitches take the shifted shade with shade_stitches)."""
    segs = []
    h = m.shape[0]
    for c in range(m.shape[1]):
        r = 0
        while r < h:
            if not m[r, c]:
                r += 1
                continue
            r0 = r
            while r < h and m[r, c]:
                r += 1
            r1 = r - 1
            run = [(r0, 1)] if r1 == r0 else [(r0, 1)] + [(y, 2) for y in range(r0, r1)] + [(r1, 1)]
            segs += [{"kind": "knit", "slant": slant, "seq": i, "cells": [(y + k, c) for k in range(n)]}
                     for i, (y, n) in enumerate(run)]
    return segs


KNIT_WIDTH = 0.26          # knit stitches overlap (parallel lines 0.41 pitch apart), so they print thinner than LINE_WIDTH


def _draw_knit(d, sg, pos, col, period, ex, ey, width=None):
    """One knitting stitch: from near the top hole on one side of its column to near the bottom hole on the other side
    ("\\" = top-left to bottom-right), ends pulled in so the round caps stay inside the column's cells."""
    wid = max(1.0, (width or KNIT_WIDTH) * period)
    p0, p1 = np.array(pos(*sg["cells"][0]), float), np.array(pos(*sg["cells"][-1]), float)
    sx = 1 if sg.get("slant") == "\\" else -1
    hx, vy = 0.36, 0.30
    a, b = p0 - sx * hx * ex - vy * ey, p1 + sx * hx * ex + vy * ey
    d.line([a[0], a[1], b[0], b[1]], fill=col, width=int(round(wid)))
    for x, y in (a, b):
        d.ellipse([x - wid / 2, y - wid / 2, x + wid / 2, y + wid / 2], fill=col)


def _draw_unit_mark(d, sg, pos, col, period):
    """Compound marks for crossed / radiating stitches on an n x n unit (specs: debug/stitch_patterns/batch2_crossed.md).
    Unit coordinates (u, v): u = column, v = row from the unit's top-left cell; cells at integers, holes at half-integers."""
    n = sg["n"]; r0, c0 = sg["origin"]
    p00 = np.array(pos(r0, c0), float)
    ex = (np.array(pos(r0, c0 + n - 1), float) - p00) / (n - 1)       # one column step on this canvas
    ey = (np.array(pos(r0 + n - 1, c0), float) - p00) / (n - 1)       # one row step
    P = lambda u, v: p00 + u * ex + v * ey
    w = max(1, int(round(KIND_WIDTH * period))); c = n / 2 - 0.5; e = n - 0.5

    def seg(u0, v0, u1, v1, inset=0.0):
        a, b = P(u0, v0), P(u1, v1); L = np.hypot(*(b - a)) or 1; t = (b - a) / L * inset * period
        a, b = a + t, b - t
        d.line([a[0], a[1], b[0], b[1]], fill=col, width=w)
        for x, y in (a, b):
            d.ellipse([x - w / 2, y - w / 2, x + w / 2, y + w / 2], fill=col)
    k = sg["kind"]
    if k in ("x", "smyrna", "rice"):                     # big X corner to corner
        seg(-0.5, -0.5, e, e, 0.14); seg(e, -0.5, -0.5, e, 0.14)
    if k in ("cross", "smyrna"):                         # upright +, arms n/2 - 0.1 around the center
        a = n / 2 - 0.1
        seg(c, c - a, c, c + a); seg(c - a, c, c + a, c)
    if k == "rice":                                      # four ties between the edge-midpoint holes
        T, R, B, L = (c, -0.5), (e, c), (c, e), (-0.5, c)
        for (u0, v0), (u1, v1) in ((L, T), (T, R), (R, B), (B, L)):
            seg(u0, v0, u1, v1, 0.17)
    if k == "eyelet":                                    # spokes from the center hole to 8 boundary holes
        ends = [(-0.5, -0.5), (c, -0.5), (e, -0.5), (e, c), (e, e), (c, e), (-0.5, e), (-0.5, c)]
        for u1, v1 in ends:
            a, b = P(c, c), P(u1, v1); L = np.hypot(*(b - a)) or 1; t = (b - a) / L
            a2, b2 = a + t * 0.22 * period, b - t * 0.10 * period
            d.line([a2[0], a2[1], b2[0], b2[1]], fill=col, width=w)


def _lattice_steps(segs, pos, period):
    """Median (column step, row step) pixel vectors of pos() over the segments' cells, so straight stitches and single
    tent dashes follow the canvas lattice even when the scan is rotated, flipped or mirrored. Falls back to the pixel axes."""
    exs, eys = [], []
    for sg in segs:
        for r, c in sg["cells"]:
            p = np.array(pos(r, c), float)
            if not np.all(np.isfinite(p)):
                continue
            for dr, dc, acc in ((0, 1, exs), (1, 0, eys)):
                try:
                    q = np.array(pos(r + dr, c + dc), float)
                except IndexError:
                    continue
                if np.all(np.isfinite(q)):
                    acc.append(q - p)
        if len(exs) > 200 and len(eys) > 200:
            break
    ex = np.median(exs, axis=0) if exs else np.array([period, 0.0])
    ey = np.median(eys, axis=0) if eys else np.array([0.0, period])
    return ex, ey


def draw_stitch_lines(d, segs, pos, color, period, width=None):
    """Draw stitches on a PIL ImageDraw. pos(r, c) -> (x, y) of that cell's intersection; color(r, c) -> rgb.
    Line width `width` pitch (default LINE_WIDTH; BACKGROUND "line_width"), round ends pushed 0.18 pitch past the end intersections (a tent = a short slanted dash)."""
    wid, ext = max(1.0, (width or LINE_WIDTH) * period), 0.18 * period
    ex, ey = _lattice_steps(segs, pos, period)           # one column / one row step ON THIS CANVAS (scan may be rotated or flipped)
    for sg in segs:
        cells = sg["cells"]; col = color(*cells[0])
        pts = np.array([pos(r, c) for r, c in cells], float)
        if sg["kind"] == "knot":                         # French knot: a filled dot on the cell
            x, y = pts[0]; rr = 0.34 * period
            d.ellipse([x - rr, y - rr, x + rr, y + rr], fill=col)
            continue
        if sg["kind"] in UNIT_KINDS:
            _draw_unit_mark(d, sg, pos, col, period)
            continue
        if sg["kind"] == "knit":
            _draw_knit(d, sg, pos, col, period, ex, ey, width)
            continue
        if sg.get("slant") in ("|", "-"):
            # straight stitch: lies BETWEEN two threads, hole to hole, crossing one thread per cell. Upright: cell (r, c)
            # = the horizontal-thread segment just right of intersection (r, c); horizontal: the vertical-thread segment
            # just below it.
            # Offsets come from the canvas's own lattice, never the pixel axes: on a mirrored or rotated scan a fixed
            # +x half pitch landed the stitch on the NEIGHBOR column (NDLPT Bargello over the letters, 2026-10-17).
            up = sg["slant"] == "|"
            pts = pts + (ex if up else ey) / 2
            along = (ey if up else ex); along = along / (np.hypot(*along) or 1)
            if len(pts) > 1 and np.dot(pts[-1] - pts[0], along) < 0:
                along = -along
            # ends pulled in (0.12 pitch past the end cells + the round cap) so stacked stitches show a clear gap
            step = along * period * 0.12
            a, b = pts[0] - step, pts[-1] + step
            d.line([a[0], a[1], b[0], b[1]], fill=col, width=int(round(wid)))
            for x, y in (a, b):
                d.ellipse([x - wid / 2, y - wid / 2, x + wid / 2, y + wid / 2], fill=col)
            continue
        if len(pts) > 1:
            u = pts[-1] - pts[0]; u /= np.hypot(*u)
        else:                                            # tent: a short dash in the class's slant
            u = (ex + ey) if sg.get("slant") == "\\" else (ex - ey)   # "\\" = right + down, "/" = right + up, in canvas terms
            u = u / (np.hypot(*u) or 1)
        a, b = pts[0] - u * ext, pts[-1] + u * ext
        d.line([a[0], a[1], b[0], b[1]], fill=col, width=int(round(wid)))
        for x, y in (a, b):
            d.ellipse([x - wid / 2, y - wid / 2, x + wid / 2, y + wid / 2], fill=col)



def render_with_lines(cells, spec, mask, px=14, paper=(255, 255, 255), grid=(228, 228, 228)):
    """Preview image matching the transfer: squares for design/plain cells, stitch lines for a stitch-guide background
    (mask = compose_background's report["pattern_mask"])."""
    from PIL import Image, ImageDraw
    h, w = cells.shape[:2]
    line_mask = line_cells(spec, mask)
    segs = stitch_segments(spec, line_mask) if line_mask.any() else []
    sq = cells.copy(); sq[line_mask] = paper
    wm = wash_cells(spec, mask)
    for r, c in zip(*np.nonzero(wm)):
        sq[r, c] = wash_color(cells[r, c], spec)
    im = Image.fromarray(sq).resize((w * px, h * px), Image.NEAREST); d = ImageDraw.Draw(im)
    if grid:
        for x in range(0, w * px + 1, px): d.line([x, 0, x, h * px], fill=grid)
        for y in range(0, h * px + 1, px): d.line([0, y, w * px, y], fill=grid)
    pos = lambda r, c: (c * px + px / 2, r * px + px / 2)
    draw_unit_edges(d, unit_edges(spec, mask), pos, fence_color(cells, spec), px)
    draw_stitch_lines(d, segs, pos, tone_color(cells, spec), px, spec.get("line_width"))
    return im


def normalize_spec(spec):
    """A background spec read from JSON (design.json, the options .json) -> the shape the generators expect:
    every [r, g, b] list becomes an (r, g, b) tuple (colors lists stay lists), recursively. Idempotent."""
    def fix(v):
        if isinstance(v, dict):
            return {k: fix(x) for k, x in v.items()}
        if isinstance(v, (list, tuple)):
            if len(v) == 3 and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in v):
                return tuple(v)
            out = [fix(x) for x in v]
            return tuple(out) if isinstance(v, tuple) else out
        return v
    return fix(spec) if spec else spec
