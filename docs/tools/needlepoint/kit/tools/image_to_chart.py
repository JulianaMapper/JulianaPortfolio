#!/usr/bin/env python3
# Credit: the idea of rule-based, in-browser image -> chart conversion with a few STYLE PRESETS (simplified colors /
# one-color line / keep shading) is inspired by The Stitch Ladi's Chart Studio (https://chartstudio.thestitchladi.com/),
# seen 2026-10-10. Ideas only; we never saw or copied her code. Everything below (Lab k-means palette, dE2000 folding,
# area-majority voting, skeleton-based thin-feature priority) is our own and runs locally.
"""
image_to_chart.py -- local, deterministic "original image -> stitch cells" converter (2026-10-10).

WHY: Gemini is bad at GRIDDING (wobbly grids, lying stitch counts, anti-aliasing, split cells, invented or dropped
detail). Gemini may still be used UPSTREAM to simplify a photo into a flat illustration (no grid). Everything from
there is measurement, no AI: this tool turns that flat original into the same {name, mesh, nc, nr, palette, cells}
JSON + _<name>_cells.npy (in the design's cells/) that chart_resample.py produces, so the rest of the pipeline (Needlepoint
Check, Stitch Studio editor, build_transfer.py) is unchanged.

THE RULE (CLAUDE.md "scan and match up"): the stitch count is YOUR input (--size-in x --mesh), never read from the
art; every cell is a vote over real source pixels; every override is a flag you can see; nothing is invented.

Pipeline:
  1. load (alpha: transparent = bare canvas; EXIF rotation), optional --crop, grid = round(W*mesh) x round(H*mesh)
  2. background: auto (dominant edge-connected border color, flood in Lab) | keep | COLOR  -> bare canvas (white)
  3. palette in Lab from the FULL-RES image (flat pixels + all very dark pixels), k-means, then hierarchical fold:
     pairs closer than dE2000 MERGE_DE are always folded, extra folds down to --max-colors (dark colors protected)
  4. every full-res pixel -> nearest palette color (dE2000); per cell AREA-MAJORITY vote over all its source pixels
     (not center sampling, not averaging). Edge awareness: THIN structures (outlines, pupils, lettering strokes)
     get priority -- see thin_priority()
  5. cleanup: a one-cell speck is removed only when its own source core does not support it
  6. optional --stash: snap palette to your threads by dE2000, report weak (> 10) matches
  7. export through chart_resample's writers; Needlepoint Check runs on the result
  8. preview PNG: source | flat print image | 3x zoom of the busiest region

    ~/.venvs/needlepoint/bin/python3 -m tools.image_to_chart IMAGE --size-in 4 [--mesh 13] \\
        [--height-in H] [--max-colors N] [--style simplified|line|shading] [--background auto|keep|COLOR] \\
        [--name NAME] [--crop L,T,R,B] [--stash stash.json] [--pin-from CELLS.json] [--denoise N] [--out-dir DIR] [--cells-dir DIR]

SIMPLE BY DEFAULT (2026-10-10, the maker: "SIMPLE designs, not too many colors; 13 mesh only for now"): the mesh defaults to 13, and the
converter picks the SMALLEST color count the image needs (an elbow on the dE2000 error vs colors curve, with small-but-distinct
colors like a red mouth protected), hard cap 12 unless --max-colors says otherwise. Every run prints one plain-English line:
"Using 8 colors -- this image only needs 8; a 9th would change less than 1.2% of stitches." The same line is saved in the cells
JSON (converter.colors). Colors you PINNED in the Stitch Studio editor (--pin-from, or the existing cells JSON next to the output)
stay fixed palette entries on a re-run.

Test runs write to --out-dir (default: the repo's scratch/ folder). `np chart <design>` runs this with --out-dir qa/ and
--cells-dir cells/ so the cells land in the design folder; the design.json bookkeeping and library rebuild are np's job.
"""
import os
import sys
import json
import argparse
import warnings
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps, ImageDraw, ImageFont
from scipy import ndimage

from tools.color_metrics import srgb_to_lab, de2000, de2000_matrix

# numpy 2 + macOS Accelerate emits spurious matmul RuntimeWarnings on ordinary data (see CLAUDE.md photo_prep gotcha)
warnings.filterwarnings("ignore", category=RuntimeWarning)

from tools import paths
DEFAULT_OUT = paths.scratch_dir() / "i2c_out"

# ---------------------------------------------------------------------------
# style presets: max colors, merge dE2000 (always fold pairs closer than this), how eager thin-feature priority is
# ---------------------------------------------------------------------------
ELBOW_DE = 0.25          # simple by default: a color earns a place only if folding it away adds >= this much MEAN dE2000 error (share x distance) ...
ELBOW_SHARE = 0.06       # ... or it is a big area (>= this share of the painted pixels), or it is DISTINCT (below)
ELBOW_DISTINCT_DE = 14.0     # a color this far (hue-aware dE2000) from every other color and ...
ELBOW_DISTINCT_CELLS = 1.5   # ... at least this many stitches big is DISTINCT (a red mouth): it is never folded away for simplicity
MIN_COLOR_CELLS = 3          # a painted color that ends up on fewer stitches than this is not worth a skein: folded into its neighbors
ELBOW_DISTINCT_DARK = 1.0    # (a near-NEUTRAL dark color, black pupils and outlines, counts from one stitch: thin-feature priority puts them back)
PIN_SNAP_DE = 18.0       # a pinned color replaces the nearest palette entry when it is this close (dE2000), else it is added

# elbow_de / elbow_share (2026-10-10, simple by default): adding a color is only "worth it" if folding it away would add elbow_de
# mean dE2000 error (the elbow of the error-vs-colors curve), or it is a big area (elbow_share), or it is distinct
STYLES = {
    "simplified": dict(max_colors=12, merge_de=7.0, ridge_dark=0.35, ridge_other=0.60, blob_dark=0.05, blob_other=0.14,
                       force_outline=False, smooth=0.12, simplify=1.0, elbow_share=ELBOW_SHARE, elbow_de=ELBOW_DE),
    "line":       dict(max_colors=10, merge_de=8.0, ridge_dark=0.25, ridge_other=0.60, blob_dark=0.04, blob_other=0.14,
                       force_outline=True, smooth=0.12, simplify=1.0, elbow_share=ELBOW_SHARE, elbow_de=ELBOW_DE),
    "shading":    dict(max_colors=24, merge_de=4.0, ridge_dark=0.35, ridge_other=0.80, blob_dark=0.06, blob_other=0.20,
                       force_outline=False, smooth=0.06, simplify=0.5, elbow_share=0.004, elbow_de=0.08),
}
DEFAULT_MESH = 13        # the maker only stitches 13 mesh for now (2026-10-10); --mesh still overrides
DARK_L = 38.0            # L* at or below this = a "dark" class (outline / pupil / dark lettering)
THIN_RADIUS = 0.50       # a feature narrower than 2*THIN_RADIUS cells (= 1 stitch) is "thin" (opening radius, in cells)
REMOVE_R = 0.17          # ... and one narrower than 2*REMOVE_R cells (outline edge, fringe, halo) is stripped from the vote
THIN_SHARE_MIN = 0.25    # a class takes part in thin priority only if >= this share of its pixels is thin
DARK_NEUTRAL_C = 24.0    # chroma below which a dark color counts as near-neutral (black / charcoal / dark teal blur)
DARK_FOLD = 4.0          # two dark classes fold at this multiple of merge_de (all "black" to a stitcher)
PRIO_DARK_DL = 28.0      # ... and a DARK feature must be this much darker (L*) than the cell's majority color
PRIO_OTHER_DE = 30.0     # ... a non-dark thin feature must differ from the majority by this much dE2000
RING_SHARE = 0.12        # a region counts as touching a dark feature when it holds >= this share of the feature's ring
SIDE_SHARE = 0.15        # a region counts as a 'side' of a thin feature in a cell when it holds >= this share
BLOB_MAX_CELLS = 1.3     # a "small feature" (eye, dot) is a component at most this many cells in area
SUPPORT_CORE = 0.60      # speck cleanup: keep a 1-cell speck if >= this share of its core pixels are its class
CORE_INSET = 0.30        # same inset the checker uses
BG_TOL_DE = 8.0          # dE2000 (on a blurred image) within which a pixel counts as "the background color"
RESCUE_DE = 12.0          # palette rescue: flat pixels this far (dE2000) from every k-means center ...
RESCUE_SHARE = 0.004      # ... making up this share of the sample get their own center(s)
MIN_COLOR_SHARE = 0.0008  # palette color with fewer pixels than this share (of non-bare) is folded unless dark
WHITE_L = 91.0           # a palette color this light with chroma <= WHITE_CHROMA is white (bare canvas / white thread)
WHITE_CHROMA = 8.0
MAX_SIDE = 3200          # downscale (area) anything bigger so the EDT/opening stay quick
# ---- v2 (2026-10-10)
NEUTRAL_C = 10.0         # chroma below which a color is "neutral" (black / gray / white); hue means nothing there
HUE_SPLIT_DEG = 40.0     # two chromatic colors whose hue differs by more than this are NEVER folded by distance alone
HUE_FOLD_PENALTY = 2.5   # ... their fold distance is multiplied by this
PROTECT_DE = 12.0        # a cluster this far (dE2000) from every other and >= PROTECT_CELLS stitches big is protected
PROTECT_CELLS = 3.0      # ... from forced (down-to-max-colors) folds
CORE_MIN_PX = 40         # palette entry = median of the class's CORE pixels when it has at least this many
SOFT_SPECK_DE = 14.0     # textured sources: a one-cell speck within this dE2000 of its surroundings is removed even if 'supported'
COH_MIN = 1.5           # a class whose pixels sit in components averaging < this many stitches (area-weighted) is texture noise ...
COH_FOLD_DE = 12.0      # ... and folds into its nearest color if that color is within this dE2000 (never a distinct color)
TEX_FULL = 4.0           # local-std texture level (L*, window 0.6 stitch) at which pre-simplification is full strength


def say(*a):
    print(*a, flush=True)


# ===========================================================================
# 1. load
# ===========================================================================
def parse_box(s):
    p = [float(x) for x in s.split(",")]
    if len(p) != 4:
        raise argparse.ArgumentTypeError("--crop must be L,T,R,B")
    return tuple(p)


def parse_color(s):
    s = s.strip()
    if s.startswith("#") and len(s) == 7:
        return tuple(int(s[i:i + 2], 16) for i in (1, 3, 5))
    p = s.replace(" ", "").split(",")
    if len(p) == 3:
        return tuple(int(x) for x in p)
    raise argparse.ArgumentTypeError("--background must be auto, keep, #RRGGBB or R,G,B")


def load_source(path, crop=None, out_dir=None, safe_name="design"):
    """Returns dict: rgb (H,W,3 uint8, composited on white), transparent (H,W bool), box (L,T,R,B in ORIGINAL px),
    check_path (the image needlepoint_check should read; a flattened copy when alpha/EXIF made the original unusable)."""
    im0 = Image.open(path)
    exif_changed = False
    try:
        im1 = ImageOps.exif_transpose(im0)
        exif_changed = im1.size != im0.size or (im0.getexif().get(0x0112, 1) not in (1, None))
    except Exception:
        im1 = im0
    rgba = np.array(im1.convert("RGBA"))
    a = rgba[..., 3].astype(np.float64) / 255.0
    rgb = (rgba[..., :3].astype(np.float64) * a[..., None] + 255.0 * (1 - a[..., None])).round().astype(np.uint8)
    transparent = rgba[..., 3] < 128
    H, W = rgb.shape[:2]
    check_path = Path(path).resolve()
    if transparent.any() or exif_changed or (rgba[..., 3] < 255).any():
        flat = Path(out_dir) / f"{safe_name}_source_flat.png"
        Image.fromarray(rgb).save(flat)
        check_path = flat.resolve()
    if crop:
        L, T, R, B = [int(round(v)) for v in crop]
        L, T = max(0, L), max(0, T)
        R, B = min(W, R), min(H, B)
        if R - L < 4 or B - T < 4:
            sys.exit("ERROR: --crop box is empty")
    else:
        L, T, R, B = 0, 0, W, H
    return dict(rgb=rgb[T:B, L:R], transparent=transparent[T:B, L:R], box=(L, T, R, B), check_path=check_path,
                had_alpha=bool(transparent.any()), full_size=(W, H))


# ===========================================================================
# 2. background / bare canvas
# ===========================================================================
def detect_background(rgb, transparent, mode, cell_px, tol="auto"):
    """Bare-canvas mask (H,W bool). Transparent pixels are always bare. `auto`: the dominant color of the border
    (Lab histogram on a stitch-scale blur) if it covers >= 30% of the border, then every pixel within `tol` dE2000 of it
    that is edge-connected (flood). COLOR: same flood from that color. keep: only transparency.
    tol='auto' (v2): the plateau rule (see below), a number overrides."""
    H, W = rgb.shape[:2]
    bg = transparent.copy()
    info = {"mode": mode, "color": None, "tol": None, "spread": None}
    if mode == "keep":
        return bg, info
    lab = srgb_to_lab(rgb.astype(np.float64))
    sig = max(0.8, 0.12 * cell_px)
    blab = np.stack([ndimage.gaussian_filter(lab[..., i], sig) for i in range(3)], axis=-1)
    ring = np.zeros((H, W), bool)
    w = max(2, int(round(min(H, W) * 0.01)))
    ring[:w, :] = ring[-w:, :] = ring[:, :w] = ring[:, -w:] = True
    ring &= ~transparent
    spread = None
    if mode == "auto":
        if ring.sum() < 20:
            return bg, info
        sig2 = max(1.5, 0.5 * cell_px)           # a weave or paper grain averages out at stitch scale
        blab2 = np.stack([ndimage.gaussian_filter(lab[..., i], sig2) for i in range(3)], axis=-1)
        bl2 = blab2[ring]
        keys = np.round(bl2 / 6.0).astype(int)
        uk, inv, cnt = np.unique(keys, axis=0, return_inverse=True, return_counts=True)
        top = int(np.argmax(cnt))
        share = cnt[top] / len(bl2)
        if share < 0.30:
            say(f"[background] auto: no dominant border color (top share {share:.0%} < 30%) -> nothing removed")
            return bg, info
        target = np.median(bl2[inv.ravel() == top], axis=0)
        mem = ring & (de2000(blab2, target[None, None, :]) <= 12.0)       # border pixels that belong to that color
        spread = float(np.percentile(de2000(blab[mem], target[None, :]), 90)) if mem.any() else 0.0
    else:
        target = srgb_to_lab(np.array(mode, dtype=np.float64))
    dmap = de2000(blab, target[None, None, :])

    def flood(t):
        near = (dmap <= t) & ~transparent
        lbl, n = ndimage.label(near)
        border_lbls = np.unique(np.concatenate([lbl[0], lbl[-1], lbl[:, 0], lbl[:, -1]])) if n else []
        border_lbls = [b for b in border_lbls if b != 0]
        return np.isin(lbl, border_lbls)

    if tol == "auto" or tol is None:
        # PLATEAU rule: grow the tolerance until the flooded area stops growing (< 0.4% of the image per +2 dE). A weave
        # or paper grain needs a bigger tolerance than a flat page, but a tolerance that reaches the subject's own pale
        # color makes the flooded area JUMP, so we stop at 16 and distrust any result that grew > 25% over tol 8.
        cand = list(range(6, 17, 2))
        share = [float(flood(t).mean()) for t in cand]
        tol = BG_TOL_DE
        for i in range(1, len(cand) - 1):
            if share[i + 1] - share[i] < 0.004:
                tol = float(cand[i])
                break
        if share[cand.index(int(tol))] - share[1] > 0.25:
            tol = BG_TOL_DE
    info["tol"], info["spread"] = float(tol), spread
    flooded = flood(tol)
    bg |= flooded
    if mode == "auto":
        # leftovers: small islands of background-looking color the flood could not reach (weave highlights beside the
        # subject). Any non-bare island under 0.3% of the picture whose color is within 20 dE of the background is bare too.
        lbl, n = ndimage.label(~bg)
        if n:
            area = ndimage.sum(np.ones_like(lbl), lbl, range(1, n + 1))
            dmean = ndimage.mean(dmap, lbl, range(1, n + 1))
            small = [i + 1 for i in range(n) if area[i] < 0.003 * H * W and dmean[i] < 20.0]
            if small:
                bg |= np.isin(lbl, small)
    info["color"] = [int(v) for v in np.round(_lab_to_rgb(target))]
    return bg, info


def _lab_to_rgb(lab):
    """Tiny Lab (D65) -> sRGB for reporting only."""
    L, a, b = lab
    fy = (L + 16) / 116.0
    fx = fy + a / 500.0
    fz = fy - b / 200.0
    eps, kap = 216 / 24389.0, 24389 / 27.0
    def finv(t):
        return t ** 3 if t ** 3 > eps else (116 * t - 16) / kap
    X = finv(fx) * 0.95047
    Y = (L + 16) / 116.0
    Y = Y ** 3 if L > 8 else L / kap
    Z = finv(fz) * 1.08883
    M = np.array([[3.2404542, -1.5371385, -0.4985314], [-0.9692660, 1.8760108, 0.0415560],
                  [0.0556434, -0.2040259, 1.0572252]])
    lin = M @ np.array([X, Y, Z])
    lin = np.clip(lin, 0, 1)
    srgb = np.where(lin <= 0.0031308, 12.92 * lin, 1.055 * lin ** (1 / 2.4) - 0.055)
    return np.clip(srgb * 255, 0, 255)


# ===========================================================================
# 2b. pre-simplification (v2): flatten texture into shapes BEFORE the palette is built
# ===========================================================================
def texture_level(rgb, bare, up=1):
    """How textured is the source? 30th percentile of the local std of L* over a fixed 7 px window (x `up` if the source
    was upsampled), non-bare pixels. Fixed, not per-stitch, because weave and thread texture have their own physical
    scale. ~0 for a smooth sticker/illustration, 3-4 for a clean stitched cartoon, 7 for a photo of stitching, 12 for a
    photo with a weave and uneven light."""
    L = srgb_to_lab(rgb.astype(np.float64))[..., 0]
    w = 7 * int(up)
    m = ndimage.uniform_filter(L, w)
    m2 = ndimage.uniform_filter(L * L, w)
    sd = np.sqrt(np.maximum(m2 - m * m, 0))
    use = ~bare
    return float(np.percentile(sd[use], 30)) if use.sum() > 50 else 0.0


def kuwahara(rgb, r):
    """Edge-preserving flattening (Kuwahara): every pixel takes the mean color of whichever of its four (r+1)x(r+1)
    quadrant windows is the FLATTEST (lowest summed channel variance). Texture inside an area melts into the area's
    color; a boundary between two areas stays a boundary because a pixel near it picks the window on its own side.
    numpy/scipy only (no OpenCV)."""
    if r < 1:
        return rgb
    f = rgb.astype(np.float64)
    s = r + 1
    off = (r + 1) // 2
    means, vars_ = [], []
    chans = [ndimage.uniform_filter(f[..., c], s, mode="reflect") for c in range(3)]
    chans2 = [ndimage.uniform_filter(f[..., c] ** 2, s, mode="reflect") for c in range(3)]
    for sy in (-1, 1):
        for sx in (-1, 1):
            sh = (sy * off, sx * off)
            m = np.stack([ndimage.shift(c, sh, order=0, mode="nearest") for c in chans], -1)
            v = sum(ndimage.shift(c2 - c * c, sh, order=0, mode="nearest") for c, c2 in zip(chans, chans2))
            means.append(m)
            vars_.append(v)
    means, vars_ = np.stack(means, 0), np.stack(vars_, 0)
    idx = vars_.argmin(0)
    out = np.take_along_axis(means, idx[None, ..., None].repeat(3, -1), 0)[0]
    return np.clip(np.round(out), 0, 255).astype(np.uint8)


def rank_color_filter(rgb, k, q, neutral_c=8.0):
    """CHROMA-ranked vector filter (thread-color recovery). Every pixel takes the color of the pixel at chroma rank q
    (0..1) inside its k x k window -- the most COLORFUL pixel of the neighborhood is the thread; the gaps (dark shadow
    between threads, or light canvas peeking through) have no chroma. That recovers maroon from 'dark brown', gold from
    'olive', chocolate from 'chocolate with pink dots', whichever way the gaps lean. In windows with no color at all
    (median chroma < neutral_c: black outlines, white fabric) it falls back to the luminance MEDIAN, which leaves
    neutral line work alone. Every output pixel is a real source pixel (nothing invented)."""
    H, W = rgb.shape[:2]
    r = k // 2
    lab = srgb_to_lab(rgb.astype(np.float64))
    pad = np.pad(rgb, ((r, r), (r, r), (0, 0)), mode="edge")
    padl = np.pad(lab, ((r, r), (r, r), (0, 0)), mode="edge")
    st = np.stack([pad[dy:dy + H, dx:dx + W] for dy in range(k) for dx in range(k)], 0)
    sl = np.stack([padl[dy:dy + H, dx:dx + W] for dy in range(k) for dx in range(k)], 0)
    C = np.hypot(sl[..., 1], sl[..., 2])
    n = k * k
    pickC = np.argsort(C, axis=0)[int(round(q * (n - 1)))]
    pickL = np.argsort(sl[..., 0], axis=0)[(n - 1) // 2]
    pick = np.where(np.median(C, axis=0) >= neutral_c, pickC, pickL)
    return np.take_along_axis(st, pick[None, ..., None].repeat(3, -1), 0)[0]


def presimplify(rgb, bare, cell_px, strength, tex=0.0):
    """Pre-simplification, strength 0..1 (0 = off; a smooth illustration gets ~0, a photo of stitching ~1):
      1. thread-color recovery (rank_color_filter: chroma-ranked, window ~half a stitch) -- the gaps between threads
         (dark shadow or light canvas) stop diluting each thread's own color;
      2. Kuwahara flattening, radius ~0.3 stitch * strength (up to 0.55 for a very mottled source) -- melts what is left of the texture into flat areas while
         boundaries stay put.
    Returns (image, info dict)."""
    if strength <= 0:
        return rgb, {}
    k = int(np.clip(round(0.5 * cell_px), 3, 9))
    k += (k + 1) % 2
    q = 0.5 + 0.2 * min(1.0, strength)
    out = rank_color_filter(rgb, k, q)
    r = int(np.clip(round((0.3 + 0.25 * float(np.clip((tex - 6.0) / 5.0, 0.0, 1.0))) * cell_px * strength), 1, 10))
    out = kuwahara(out, r)
    return out, dict(window=k, rank=q, radius=r)


# ===========================================================================
# 3. palette (Lab, from the full-res image)
# ===========================================================================
def local_flatness(lab_L, size=3):
    """Per-pixel local std of L* in a size x size window (flat interior pixels are small, edge/AA pixels large)."""
    m = ndimage.uniform_filter(lab_L, size)
    m2 = ndimage.uniform_filter(lab_L * lab_L, size)
    return np.sqrt(np.maximum(m2 - m * m, 0))


def flat_selection(rgb, bare, lab=None):
    """The pixels that speak for a color: flat interior pixels (no anti-alias fringe, no texture) + every very dark pixel
    (thin outlines never have a flat core); a very dark pixel counts only if it is a local luminance minimum (a line core),
    not the dark anti-alias fringe of a dark-on-color edge (that fringe would become a phantom "dark teal" thread).
    Shared by the palette (k-means) and by the color-count elbow, so both see the same pixels."""
    if lab is None:
        lab = srgb_to_lab(rgb.astype(np.float64))
    use = ~bare
    L = lab[..., 0]
    flat = local_flatness(L, 3)
    dark_core = (L <= 32.0) & (L <= ndimage.minimum_filter(L, size=5) + 4.0)
    sel = use & ((flat <= max(2.5, np.percentile(flat[use], 70))) | dark_core)
    if sel.sum() < 400:
        sel = use
    return sel


def build_palette(rgb, bare, style, max_colors, merge_de, seed=0):
    """Returns (pal_lab (K,3), pal_count (K,)) -- cluster centers in Lab. Only non-bare pixels vote."""
    from sklearn.cluster import KMeans
    H, W = rgb.shape[:2]
    lab = srgb_to_lab(rgb.astype(np.float64))
    use = ~bare
    if use.sum() < 50:
        return np.zeros((0, 3)), np.zeros(0)
    sel = flat_selection(rgb, bare, lab)
    pts = lab[sel]
    rng = np.random.RandomState(seed)
    if len(pts) > 80000:
        pts = pts[rng.choice(len(pts), 80000, replace=False)]
    k0 = int(min(max(2 * max_colors, 12), 40, len(np.unique(np.round(pts, 0), axis=0))))
    k0 = max(k0, 1)
    km = KMeans(n_clusters=k0, n_init=4, random_state=seed).fit(pts)
    centers = km.cluster_centers_
    cnt = np.bincount(km.labels_, minlength=k0).astype(float)
    # OUTLIER RESCUE: k-means spends its clusters on the big areas; a small, clearly different color (a maroon flower
    # on blue, a gold dot) can get no cluster at all. Flat/dark-core pixels farther than RESCUE_DE from every center,
    # if they make up a real share, get their own centers (anti-alias fringe is excluded because `pts` is flat-only).
    dmin = de2000(pts[:, None, :], centers[None, :, :]).min(axis=1)
    out = pts[dmin > RESCUE_DE]
    if len(out) >= RESCUE_SHARE * len(pts):
        kk = int(min(3, max(1, len(out) // max(1, int(RESCUE_SHARE * len(pts))))))
        km2 = KMeans(n_clusters=kk, n_init=3, random_state=seed).fit(out)
        c2 = np.bincount(km2.labels_, minlength=kk).astype(float)
        good = c2 >= RESCUE_SHARE * len(pts)
        if good.any():
            centers = np.vstack([centers, km2.cluster_centers_[good]])
            cnt = np.concatenate([cnt, c2[good]])
    # scale counts to the full non-bare pixel population so thresholds are real shares
    cnt = cnt / cnt.sum() * use.sum()
    keep = cnt > 0
    return centers[keep], cnt[keep]


def _hue(c):
    return np.degrees(np.arctan2(c[2], c[1])) % 360.0


def fold_distance_matrix(C):
    """Effective fold distance between palette colors (Lab rows): dE2000, made hue-aware.
      * two near-neutral DARK colors (black / charcoal) are one 'black' to a stitcher: distance / DARK_FOLD
      * two CHROMATIC colors (chroma >= NEUTRAL_C) whose hue differs by more than HUE_SPLIT_DEG are different
        families (maroon vs black-green, green vs blue): distance * HUE_FOLD_PENALTY so a small dE alone never folds them
      * a chromatic color vs a neutral one (maroon vs black) keeps its plain dE2000.
    Returns (Deff, D)."""
    C = np.asarray(C)
    D = de2000(C[:, None, :], C[None, :, :])
    np.fill_diagonal(D, 1e9)
    ch = np.hypot(C[:, 1], C[:, 2])
    hue = np.array([_hue(c) for c in C])
    dark = C[:, 0] <= DARK_L
    neutral = ch < NEUTRAL_C
    scale = np.ones_like(D)
    both_dark_neutral = dark[:, None] & dark[None, :] & neutral[:, None] & neutral[None, :]
    scale[both_dark_neutral] = DARK_FOLD
    chrom = (~neutral)[:, None] & (~neutral)[None, :]
    dh = np.abs(hue[:, None] - hue[None, :])
    dh = np.minimum(dh, 360 - dh)
    far = chrom & (dh > HUE_SPLIT_DEG)
    scale[far] = 1.0 / HUE_FOLD_PENALTY
    return D / scale, D


def fold_palette(centers, counts, merge_de, max_colors, outline=False, cell_px_area=None):
    """Hierarchical fold in Lab (v2). Pairs closer than merge_de (hue-aware, see fold_distance_matrix) always fold;
    then, only while more than max_colors remain, the cheapest pair folds. The forced-fold cost is
    dE^2 * (harmonic mass)^0.4 (the old ward cost, dE^2 * mass, let a big area eat every small color). A cluster that is
    far (>= PROTECT_DE) from every other and at least PROTECT_CELLS stitches big is PROTECTED from forced folds (x50),
    so a maroon flower or a gold dot cannot be sacrificed to make room for a fourth blue. Dark classes keep their x6.
    Merged colors take the count-weighted Lab mean. Returns centers, counts."""
    C, N = [c.copy() for c in centers], list(counts)
    while len(C) > 1:
        Deff, D = fold_distance_matrix(C)
        i, j = np.unravel_index(np.argmin(Deff), Deff.shape)
        if Deff[i, j] < merge_de:
            pair = (i, j)
        elif len(C) > max_colors:
            Na = np.array(N, dtype=float)
            harm = Na[:, None] * Na[None, :] / (Na[:, None] + Na[None, :])
            cost = (Deff ** 2) * (harm ** 0.4)
            dk = np.array([c[0] <= DARK_L for c in C])
            cost = np.where(dk[:, None] | dk[None, :], cost * 6.0, cost)
            if cell_px_area:
                mind = D.min(axis=1)
                prot = (mind >= PROTECT_DE) & (Na >= PROTECT_CELLS * cell_px_area)
                cost = np.where(prot[:, None] | prot[None, :], cost * 50.0, cost)
            np.fill_diagonal(cost, 1e30)
            pair = np.unravel_index(np.argmin(cost), cost.shape)
        else:
            break
        i, j = pair
        n = N[i] + N[j]
        c = (C[i] * N[i] + C[j] * N[j]) / n
        C[i], N[i] = c, n
        del C[j], N[j]
    if outline:
        C, N = merge_dark_outline(C, N)
    return np.array(C), np.array(N)


def merge_dark_outline(C, N):
    """line style: ONE dark outline color -- fold every NEUTRAL dark class into the darkest."""
    C, N = [np.array(c, dtype=float) for c in C], [float(n) for n in N]
    idx = [k for k, c in enumerate(C) if c[0] <= DARK_L and np.hypot(c[1], c[2]) < 2 * NEUTRAL_C]
    if len(idx) > 1:
        n = sum(N[k] for k in idx)
        c = sum(C[k] * N[k] for k in idx) / n
        first = idx[0]
        C[first], N[first] = c, n
        for k in sorted(idx[1:], reverse=True):
            del C[k], N[k]
    return C, N


# ---------------------------------------------------------------------------
# simple by default (2026-10-10): the SMALLEST palette the image needs. An elbow on the error-vs-colors curve.
# ---------------------------------------------------------------------------
def painted_histogram(rgb, sel):
    """Lab + weight of every distinct (6-bit quantized) color among the selected painted pixels (same quantization as
    classify_pixels), so the error of a candidate palette is measured on a few thousand colors, not millions of pixels."""
    q = rgb[sel] >> 2
    key = (q[:, 0].astype(np.int32) << 12) | (q[:, 1].astype(np.int32) << 6) | q[:, 2].astype(np.int32)
    uk, cnt = np.unique(key, return_counts=True)
    reps = np.stack([((uk >> 12) & 63) * 4 + 2, ((uk >> 6) & 63) * 4 + 2, (uk & 63) * 4 + 2], axis=1).astype(np.float64)
    return srgb_to_lab(reps), cnt.astype(np.float64)


def elbow_chain(centers, hist_lab, hist_w, painted_px, cell_area, share_min=ELBOW_SHARE, de_min=ELBOW_DE):
    """Fold the palette down one color at a time (cheapest first) and remember every level. Dropping a color is allowed
    only while it does NOT matter: removing it adds < de_min mean dE2000 error (its pixel share x its distance from the color it
    folds into) AND it is not a big area (>= share_min of the painted pixels) AND it is not DISTINCT (>= ELBOW_DISTINCT_DE from every other color,
    hue-aware, and >= ELBOW_DISTINCT_CELLS stitches big: a red mouth, a gold dot, a pupil). The first level where every possible fold
    matters is the elbow = the smallest count that still tells the whole picture. Folding continues below it only to
    record the curve and to serve a lower --max-colors.
    Returns dict(auto_k, levels {k: (centers, pixel counts)}, curve {k: mean dE2000 error}, fold_share {k: share of the
    color that folding k+1 -> k removed}, natural = the starting count)."""
    C = [np.array(c, dtype=float) for c in centers]
    tot = float(hist_w.sum())
    levels, curve, fold_share = {}, {}, {}
    auto_k = None
    stop = None
    natural = len(C)
    while True:
        K = len(C)
        Ca = np.array(C)
        D = de2000(hist_lab[:, None, :], Ca[None, :, :])
        a = D.argmin(axis=1)
        dmin = D[np.arange(len(a)), a]
        share = np.bincount(a, weights=hist_w, minlength=K) / tot
        curve[K] = float((dmin * hist_w).sum() / tot)
        levels[K] = (Ca.copy(), share * painted_px)
        if K <= 2:
            break
        Deff, Dp = fold_distance_matrix(C)
        dark = [c[0] <= DARK_L for c in C]
        best_ok, best_any = None, None
        for i in range(K):
            for j in range(i + 1, K):
                small, big = (i, j) if share[i] <= share[j] else (j, i)
                sh = float(share[small])
                add_err = sh * float(Dp[small, big])
                need = ELBOW_DISTINCT_DARK if (dark[small] and np.hypot(C[small][1], C[small][2]) < 2 * NEUTRAL_C) else ELBOW_DISTINCT_CELLS
                distinct = bool(Deff[small].min() >= ELBOW_DISTINCT_DE and sh * painted_px / cell_area >= need)
                meaningful = sh >= share_min or add_err >= de_min or distinct
                cost = add_err * (6.0 if (dark[small] or dark[big]) else 1.0) * (50.0 if distinct else 1.0)
                cand = (cost, small, big, sh)
                if best_any is None or cost < best_any[0]:
                    best_any = cand
                    why_any = dict(share=sh, add_err=add_err, distinct=distinct, de=float(Dp[small, big]),
                                   stitches=sh * painted_px / cell_area, lab=C[small].copy())
                if not meaningful and (best_ok is None or cost < best_ok[0]):
                    best_ok = cand
        if best_ok is None and auto_k is None:
            auto_k = K
            stop = dict(why_any, k=K)
        _, small, big, sh = best_ok if (best_ok is not None and auto_k is None) else best_any
        fold_share[K - 1] = sh
        w_s, w_b = max(share[small], 1e-9), max(share[big], 1e-9)
        C[big] = (C[big] * w_b + C[small] * w_s) / (w_b + w_s)
        del C[small]
    if auto_k is None:
        auto_k = min(levels)
    return dict(auto_k=auto_k, levels=levels, curve=curve, fold_share=fold_share, natural=natural, stop=stop)


def ordinal(n):
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def a_an(n):
    """'a 9th' / 'an 8th' / 'an 11th' / 'an 18th'."""
    return "an" if str(n)[0] == "8" or str(n)[:2] in ("11", "18") and len(str(n)) == 2 else "a"


def share_bound(share):
    """'1.2%' -- an upper bound (rounded UP to a tenth of a percent) for a share of stitches."""
    return f"{max(0.1, np.ceil(float(share) * 1000.0 - 1e-9) / 10.0):.1f}%"


def color_choice_line(n, info):
    """The plain-English line printed on every run and saved in the cells JSON (converter.colors.line).
    n = painted threads; info["entries"] = palette entries (threads + unpainted white), the level the elbow measured."""
    nxt = n + 1
    nxt_txt = f"{a_an(nxt)} {ordinal(nxt)}"
    fs = info["fold_share"]
    ent = info.get("entries", n)
    x = share_bound(fs.get(ent, fs.get(info["k_used"], 0.0)))
    cap, user = info["cap"], info["requested"]
    pin_txt = f" ({info['pinned']} of them pinned)" if info.get("pinned") else ""
    merged = ""
    if ent < info["k_used"] and not info["capped"]:
        d = info["k_used"] - ent
        merged = (f" (the cleanup merged {d} near-duplicate or stray color{'s' if d > 1 else ''} into the neighbors: "
                  f"texture, an anti-alias blend or a stitch or two, not design)")
    if info["capped"]:
        who = f"you capped it at {cap}" if user else f"that is the default cap, {cap}"
        return (f"Using {n} colors — {who}; this image could use {info['auto_k']}. Dropping the least-used color would "
                f"change about {share_bound(fs.get(ent - 1, 0.0))} of stitches. Raise --max-colors if you want them all.")
    if user and user > n:
        return (f"Using {n} colors{pin_txt} — you asked for up to {user}, but your image only needs {n} colors{merged}; "
                f"{nxt_txt} would change less than {x} of stitches.")
    return f"Using {n} colors{pin_txt} — this image only needs {n}{merged}; {nxt_txt} would change less than {x} of stitches."


def load_pins(path):
    """Pinned colors from a cells JSON (top-level `pins`, else palette entries flagged `pinned`): [{rgb, name}]. [] if none."""
    try:
        data = json.load(open(path))
    except Exception:
        return []
    pins = data.get("pins")
    if pins is None:
        pins = [p for p in data.get("palette", []) if p.get("pinned")]
    out = []
    for p in pins:
        rgb = p.get("rgb")
        if rgb and len(rgb) == 3:
            out.append({"rgb": [int(v) for v in rgb], "name": p.get("name")})
    return out


def apply_pins(pal_rgb, pins, log=None):
    """Keep pinned colors as FIXED palette entries. A pin within PIN_SNAP_DE (dE2000) of a palette entry replaces that entry's
    color exactly; a pin with nothing near it is added as its own entry (it only survives if some pixels vote for it).
    White is never pinned (white = bare canvas). Returns (palette uint8 (K,3), list of palette indices that are pinned,
    list of pin dicts)."""
    pal = [np.array(c, dtype=np.uint8) for c in pal_rgb]
    pinned = {}
    for pin in pins:
        rgb = np.array(pin["rgb"], dtype=np.uint8)
        if (rgb >= 245).all():
            continue
        plab = srgb_to_lab(np.array(pal, dtype=np.float64))
        d = de2000(srgb_to_lab(rgb.astype(np.float64))[None, :], plab)
        for j in pinned:
            d[j] = 1e9
        j = int(np.argmin(d)) if len(d) else -1
        if j >= 0 and d[j] <= PIN_SNAP_DE:
            if log:
                log(f"[pins] pinned {tuple(int(v) for v in rgb)} kept as a fixed color (replaces {tuple(int(v) for v in pal[j])}, dE {d[j]:.1f})")
            pal[j] = rgb
        else:
            pal.append(rgb)
            j = len(pal) - 1
            if log:
                log(f"[pins] pinned {tuple(int(v) for v in rgb)} added as its own color (nothing within dE {PIN_SNAP_DE:g} in the palette)")
        pinned[j] = pin
    # two entries that became the same color are one color
    arr = np.array(pal, dtype=np.uint8)
    keep, seen = [], {}
    remap = {}
    for i, c in enumerate(map(tuple, arr.tolist())):
        if c in seen:
            remap[i] = seen[c]
        else:
            seen[c] = len(keep)
            remap[i] = len(keep)
            keep.append(i)
    arr = arr[keep]
    pinned = {remap[j]: pin for j, pin in pinned.items()}
    return arr, sorted(pinned), [pinned[j] for j in sorted(pinned)]


BLEND_TOL = 7.0          # a color within this Lab distance of the segment between two other palette colors is a blend
BLEND_CORE = 0.12        # ... and fewer than this share of its pixels sit in a solid 3x3 core
RIM_DE = 22.0            # ... or it is a thin rim shade within this dE2000 of another color
BLEND_SHARE = 0.04       # ... and is dropped from the palette if it covers less than this share of the painted pixels


def drop_blend_colors(centers, counts, core_share, log=None):
    """Anti-alias blends are not threads. A palette color that lies on the straight line between two OTHER palette colors
    (a dark teal between black and blue, a tan between black and beige) and covers little area is the fringe where those
    two meet; as a palette entry it would be stitched into outlines as a phantom thread. Dropped (its pixels go to the
    nearest remaining color). Extremes are never blends (black, white, a saturated accent), and neither is a color that
    forms real areas: `core_share` = the share of the color's pixels whose 3x3 neighborhood is all that color (a fringe
    has almost none, a glasses rim or a pupil does).  Dropped only when that share < BLEND_CORE."""
    C, N = [c.copy() for c in centers], list(counts)
    cs = list(core_share)
    changed = True
    while changed and len(C) > 3:
        changed = False
        tot = float(sum(N))
        order = np.argsort(N)
        for k in order:
            if N[k] / tot >= BLEND_SHARE or cs[k] >= BLEND_CORE:
                continue
            others = [j for j in range(len(C)) if j != k]
            hit = None
            for ii, i in enumerate(others):
                for j in others[ii + 1:]:
                    ab = C[j] - C[i]
                    n2 = float(ab @ ab)
                    if n2 < 1e-6:
                        continue
                    t = float((C[k] - C[i]) @ ab) / n2
                    if 0.10 <= t <= 0.90 and np.linalg.norm(C[k] - (C[i] + t * ab)) <= BLEND_TOL:
                        hit = (i, j)
                        break
                if hit:
                    break
            if not hit and cs[k] < BLEND_CORE:
                # a RIM shade: same family as, and only a few dE from, the color it edges (the dark red edge of a red letter)
                dn = min(float(de2000(C[k], C[j])) for j in others)
                if dn < RIM_DE:
                    hit = True
            if hit:
                if log:
                    log(f"[palette] dropped anti-alias blend color (L*{C[k][0]:.0f}) lying between two palette colors")
                del C[k], N[k], cs[k]
                changed = True
                break
    return np.array(C), np.array(N)


def snap_to_stash(pal_rgb, stash):
    """Nearest stash thread per palette color by dE2000. Returns (new_rgb list, matches list, merged index map)."""
    th = stash["threads"]
    trgb = np.array([t["rgb"] for t in th], dtype=np.float64)
    D = de2000_matrix(pal_rgb, trgb)
    best = D.argmin(axis=1)
    return best, D[np.arange(len(pal_rgb)), best], th


# ===========================================================================
# 4. classification + area majority + thin priority
# ===========================================================================
def classify_pixels(rgb, pal_rgb):
    """Nearest palette color (dE2000) for every pixel. Works on unique 6-bit colors so a photo costs ~1s."""
    H, W = rgb.shape[:2]
    q = rgb.reshape(-1, 3) >> 2
    key = (q[:, 0].astype(np.int32) << 12) | (q[:, 1].astype(np.int32) << 6) | q[:, 2].astype(np.int32)
    uk, inv = np.unique(key, return_inverse=True)
    r = ((uk >> 12) & 63) * 4 + 2
    g = ((uk >> 6) & 63) * 4 + 2
    b = (uk & 63) * 4 + 2
    reps = np.stack([r, g, b], axis=1).astype(np.float64)
    D = de2000_matrix(reps, pal_rgb)
    lab_of_uk = D.argmin(axis=1)
    return lab_of_uk[inv].reshape(H, W)


def cell_edges_1d(n_px, n_cells):
    return np.round(np.linspace(0, n_px, n_cells + 1)).astype(int)


def integral_counts(mask, ye, xe):
    """Count of True pixels of `mask` inside every cell: (nr, nc). ye/xe are cell edges in px."""
    cs = np.zeros((mask.shape[0] + 1, mask.shape[1] + 1), dtype=np.int32)
    cs[1:, 1:] = np.cumsum(np.cumsum(mask, axis=0, dtype=np.int32), axis=1, dtype=np.int32)
    y1, y2 = ye[:-1][:, None], ye[1:][:, None]
    x1, x2 = xe[:-1][None, :], xe[1:][None, :]
    return cs[y2, x2] - cs[y1, x2] - cs[y2, x1] + cs[y1, x1]


def _class_thin_masks(m, d, r_px):
    """Pixels of class mask m (with its EDT d) that a morphological opening of radius r_px removes (= narrower than
    2*r_px: strokes, outlines, anti-alias fringes, dots)."""
    core = d > r_px
    if not core.any():
        return m.copy()
    opened = m & (ndimage.distance_transform_edt(~core) <= r_px)
    return m & ~opened


def _ring_dark_ok(region, comp, class_lab, k, rr):
    """A DARK feature component is a real outline/pupil/stroke only if EVERY broad region it touches is distinctly
    lighter (>= PRIO_DARK_DL in L*). A dark-red rim touching the red it outlines (L* only ~14 lighter) is shading of
    that region, not a line of its own. `region` is the broad-region map (thin stuff already stripped)."""
    near = ndimage.distance_transform_edt(~comp) <= rr
    ring = region[near & ~comp]
    if ring.size == 0:
        return True
    cnt = np.bincount(ring.ravel(), minlength=len(class_lab)).astype(float)
    cnt[k] = 0
    tot = cnt.sum()
    if tot == 0:
        return True
    for j in np.nonzero(cnt / tot >= RING_SHARE)[0]:
        if class_lab[j][0] - class_lab[k][0] < PRIO_DARK_DL:
            return False
    return True


def edge_aware_prep(labels, n_classes, class_lab, bare_idx, ye, xe, cell_px, cfg, thin=True):
    """Edge awareness, in two coordinated parts (the heart of this converter).

    A. REGION MAP for the vote. Everything narrower than 2*REMOVE_R cells (1-3 px outlines, anti-alias fringe, JPEG
       halos, texture) is stripped from the label map and filled from the nearest broad region, so a letter's thin
       dark-red edge or a color fringe can never win a cell on area alone.
    B. THIN-FEATURE PRIORITY. Features narrower than 2*THIN_RADIUS cells (one stitch) that are real (dark outlines,
       pupils, lettering strokes) are put back on purpose:
         * RIDGE rule = the centerline LENGTH of the thin mask of an eligible class inside each cell (thin area / local
           stroke width); a cell holding >= ridge_frac * cell_px is a candidate. One centerline -> one stitch wide:
           outlines stay CONTINUOUS instead of splitting 50/50 across two rows and vanishing.
         * BLOB rule = a small component (<= BLOB_MAX_CELLS cells in area, >= blob_frac of a cell) is a dot/pupil/eye;
           the cell holding most of it is a candidate.
       A class is eligible if it is dark (L* <= DARK_L) or at least THIN_SHARE_MIN of its pixels are thin. A dark
       component must be distinctly darker than every broad region it touches (_ring_dark_ok). The caller applies
       the per-cell contrast + anti-alias-blend tests.
    Returns (region_labels, candidates {(r,c): [(strength, class), ...]}, stats)."""
    nr, nc = len(ye) - 1, len(xe) - 1
    H, W = labels.shape
    rows_of_y = np.repeat(np.arange(nr), np.diff(ye))
    cols_of_x = np.repeat(np.arange(nc), np.diff(xe))
    cell_area = (W / nc) * (H / nr)
    r_rm = max(0.9, REMOVE_R * cell_px)
    r_th = max(1.0, THIN_RADIUS * cell_px)
    rr = max(2.0, 0.25 * cell_px)
    objs = ndimage.find_objects(labels + 1)   # +1 so class 0 (bare) gets a slice too
    pad = int(np.ceil(r_th)) + 2

    def crop(k):
        sl0 = objs[k] if k < len(objs) else None
        if sl0 is None:
            return None
        return (slice(max(0, sl0[0].start - pad), min(H, sl0[0].stop + pad)),
                slice(max(0, sl0[1].start - pad), min(W, sl0[1].stop + pad)))

    # ---- pass 1: strip everything thinner than 2*REMOVE_R cells -> broad-region map
    remove = np.zeros((H, W), bool)
    for k in range(n_classes):
        sl = crop(k)
        if sl is None:
            continue
        m = labels[sl] == k
        if m.sum() < 4:
            continue
        remove[sl] |= _class_thin_masks(m, ndimage.distance_transform_edt(m), r_rm)
    region = labels
    if remove.any() and not remove.all():
        idx = ndimage.distance_transform_edt(remove, return_distances=False, return_indices=True)
        region = labels[idx[0], idx[1]]

    # ---- pass 2: thin-feature candidates
    cand, stats = {}, {}
    if not thin:
        return region, cand, stats
    for k in range(n_classes):
        if k == bare_idx:
            continue
        sl = crop(k)
        if sl is None:
            continue
        m = labels[sl] == k
        total = int(m.sum())
        if total < 6:
            continue
        is_dark = class_lab[k][0] <= DARK_L
        d = ndimage.distance_transform_edt(m)
        thin_m = _class_thin_masks(m, d, r_th)
        if class_lab[k][0] > DARK_L:
            # v2: a non-dark class is only a thin FEATURE where it is wider than an anti-alias fringe (> 2*REMOVE_R cells);
            # the 1-2 px tan ring around a black bar is the edge of the bar, not a tan line
            thin_m = thin_m & ~remove[sl]
        share = thin_m.sum() / total
        stats[k] = (bool(is_dark), round(float(share), 3))
        if not is_dark and share < THIN_SHARE_MIN:
            continue
        ridge_frac = cfg["ridge_dark"] if is_dark else cfg["ridge_other"]
        blob_frac = cfg["blob_dark"] if is_dark else cfg["blob_other"]
        oy, ox = sl[0].start, sl[1].start
        reg = region[sl]
        if is_dark and thin_m.any():
            cl8, n8 = ndimage.label(thin_m, structure=np.ones((3, 3)))
            keep = np.zeros(n8 + 1, bool)
            for li, cs in enumerate(ndimage.find_objects(cl8), start=1):
                if cs is None:
                    continue
                cy = slice(max(0, cs[0].start - int(rr) - 2), cs[0].stop + int(rr) + 2)
                cx = slice(max(0, cs[1].start - int(rr) - 2), cs[1].stop + int(rr) + 2)
                comp = cl8[cy, cx] == li
                keep[li] = _ring_dark_ok(reg[cy, cx], comp, class_lab, k, rr)
            thin_m = thin_m & keep[cl8]
        if thin_m.any():
            ridge = thin_m & (d >= ndimage.maximum_filter(d, size=3)) & (d > 0.5)
            if ridge.any():
                # centerline LENGTH inside each cell = thin area / local stroke width (width from the nearest ridge
                # point's half-width). Counting raw ridge pixels undercounts diagonals (the discrete ridge is sparse).
                idx2 = ndimage.distance_transform_edt(~ridge, return_distances=False, return_indices=True)
                width = np.maximum(1.0, 2.0 * d[idx2[0], idx2[1]] - 1.0)
                ys, xs = np.nonzero(thin_m)
                cnt = np.bincount(rows_of_y[ys + oy] * nc + cols_of_x[xs + ox], weights=1.0 / width[ys, xs],
                                  minlength=nr * nc).reshape(nr, nc)
                need = ridge_frac * cell_px
                for r, c in zip(*np.nonzero(cnt >= need)):
                    cand.setdefault((r, c), []).append((cnt[r, c] / need, k))
        cl, n = ndimage.label(m)
        if n:
            area = ndimage.sum(m, cl, index=np.arange(1, n + 1))
            small = np.nonzero((area <= BLOB_MAX_CELLS * cell_area) & (area >= blob_frac * cell_area))[0] + 1
            if len(small):
                cobjs = ndimage.find_objects(cl)
                for li in small:
                    cs = cobjs[li - 1]
                    comp_full = cl[cs] == li
                    if is_dark:
                        cy = slice(max(0, cs[0].start - int(rr) - 2), cs[0].stop + int(rr) + 2)
                        cx = slice(max(0, cs[1].start - int(rr) - 2), cs[1].stop + int(rr) + 2)
                        if not _ring_dark_ok(reg[cy, cx], cl[cy, cx] == li, class_lab, k, rr):
                            continue
                    yy, xx = np.nonzero(comp_full)
                    yy = yy + cs[0].start + oy
                    xx = xx + cs[1].start + ox
                    cnt = np.bincount(rows_of_y[yy] * nc + cols_of_x[xx], minlength=nr * nc)
                    best = int(cnt.argmax())
                    r, c = divmod(best, nc)
                    cand.setdefault((r, c), []).append((1.0 + cnt[best] / cell_area, k))
    return region, cand, stats


def _is_blend(class_lab, k, sides, tol=14.0):
    """True if class k's Lab color lies on the segment between two of the neighboring regions (a gray between black
    and white, a dark teal between black and blue): an anti-alias blend, not a feature of its own."""
    kl = class_lab[k]
    for i in range(len(sides)):
        for j in range(i + 1, len(sides)):
            a, b = class_lab[sides[i]], class_lab[sides[j]]
            ab = b - a
            n2 = float(ab @ ab)
            if n2 < 1e-6:
                continue
            t = float((kl - a) @ ab) / n2
            if 0.12 <= t <= 0.88 and np.linalg.norm(kl - (a + t * ab)) <= tol:
                return True
    return False


def icm_smooth(cls, votes, beta, iters=3):
    """Light regularization of AMBIGUOUS cells only: score_k = vote share_k + beta * (4-neighbors already k)/4.
    A cell whose best class wins by more than beta never changes, so confident cells and clean edges are untouched;
    a 38/34/28 three-way toss-up follows its neighbors instead of becoming salt-and-pepper speckle."""
    if beta <= 0:
        return cls
    nr, nc, K = votes.shape
    cls = cls.copy()
    for _ in range(iters):
        changed = 0
        pad = np.pad(cls, 1, constant_values=-1)
        nbr = np.stack([pad[:-2, 1:-1], pad[2:, 1:-1], pad[1:-1, :-2], pad[1:-1, 2:]], axis=-1)   # (nr,nc,4)
        score = votes.copy()
        for k in range(K):
            score[..., k] += beta * (nbr == k).sum(axis=-1) / 4.0
        new = score.argmax(axis=2)
        changed = int((new != cls).sum())
        cls = new
        if not changed:
            break
    return cls


def resample_cells(labels, n_classes, class_lab, bare_idx, nc, nr, cfg, cell_px, thin=True):
    """Area-majority vote per cell over the REGION map (thin stuff stripped), then thin-feature priority.
    Returns (cls (nr,nc) int, votes (nr,nc,K) share, prio_cells set, stats, (ye, xe), n_voted_differently)."""
    H, W = labels.shape
    ye, xe = cell_edges_1d(H, nr), cell_edges_1d(W, nc)
    region, cand, stats = edge_aware_prep(labels, n_classes, class_lab, bare_idx, ye, xe, cell_px, cfg, thin=thin)
    area = np.maximum(integral_counts(np.ones_like(labels, dtype=bool), ye, xe), 1).astype(np.float64)
    votes = np.zeros((nr, nc, n_classes))
    raw = np.zeros((nr, nc, n_classes))
    for k in range(n_classes):
        votes[..., k] = integral_counts(region == k, ye, xe) / area
        raw[..., k] = integral_counts(labels == k, ye, xe) / area if region is not labels else votes[..., k]
    cls = votes.argmax(axis=2)
    cls = icm_smooth(cls, votes, cfg.get("smooth", 0.0))
    prio_cells = set()
    if thin:
        for (r, c), lst in cand.items():
            # dark classes first (darkest first), then the rest by strength; the first that passes every test wins
            lst = sorted(lst, key=lambda t: (class_lab[t[1]][0] > DARK_L, class_lab[t[1]][0] if class_lab[t[1]][0] <= DARK_L else -t[0]))
            cur = cls[r, c]
            for s_, k in lst:
                if cur == k:
                    prio_cells.add((r, c))
                    break
                # every region that shares this cell (raw share >= SIDE_SHARE) must contrast with the feature,
                # otherwise it is the shaded edge of a region (a darker red rim on a red letter) or the anti-alias
                # blend between two regions (gray between black and white), not an outline/pupil/stroke
                sides = [j for j in range(n_classes) if j != k and raw[r, c, j] >= SIDE_SHARE]
                if cur not in sides and cur != k:
                    sides.append(cur)
                nbr = {int(cls[rr, cc]) for rr, cc in ((r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1))
                       if 0 <= rr < nr and 0 <= cc < nc} - {k}
                if _is_blend(class_lab, k, sorted(set(sides) | nbr)):
                    continue
                if class_lab[k][0] <= DARK_L:
                    ok = all((class_lab[j][0] - class_lab[k][0]) >= PRIO_DARK_DL for j in sides)
                else:
                    ok = all(float(de2000(class_lab[k], class_lab[j])) >= PRIO_OTHER_DE for j in sides)
                if ok:
                    cls[r, c] = k
                    prio_cells.add((r, c))
                    break
    return cls, votes, prio_cells, stats, (ye, xe)


def cleanup_specks(cls, labels, ye, xe, prio_cells, n_classes, class_lab, soft_de=0.0):
    """Remove one-cell specks (no same-class 8-neighbor) ONLY when the source core doesn't support them:
    < SUPPORT_CORE of the cell's core pixels carry its class and it was not a thin-priority cell.
    Replacement = the class that wins the cell's own vote among the classes present in the 4-neighborhood, else the
    most common neighbor. Returns (cls, n_removed, n_kept)."""
    nr, nc = cls.shape
    H, W = labels.shape
    ycore1 = ye[:-1] + np.round((ye[1:] - ye[:-1]) * CORE_INSET).astype(int)
    ycore2 = np.maximum(ye[1:] - np.round((ye[1:] - ye[:-1]) * CORE_INSET).astype(int), ycore1 + 1)
    xcore1 = xe[:-1] + np.round((xe[1:] - xe[:-1]) * CORE_INSET).astype(int)
    xcore2 = np.maximum(xe[1:] - np.round((xe[1:] - xe[:-1]) * CORE_INSET).astype(int), xcore1 + 1)
    removed = kept = 0
    for r in range(nr):
        for c in range(nc):
            k = cls[r, c]
            nb = [(rr, cc) for rr in range(max(0, r - 1), min(nr, r + 2)) for cc in range(max(0, c - 1), min(nc, c + 2))
                  if (rr, cc) != (r, c)]
            if any(cls[rr, cc] == k for rr, cc in nb):
                continue
            if (r, c) in prio_cells:
                kept += 1
                continue
            core = labels[ycore1[r]:ycore2[r], xcore1[c]:xcore2[c]]
            share = float((core == k).mean()) if core.size else 0.0
            near_tone = False
            if soft_de > 0:
                # textured source: a lone cell that is only a few dE from the color all around it is the weave, not a stitch
                nbc = np.bincount([cls[rr, cc] for rr, cc in nb], minlength=n_classes)
                maj = int(nbc.argmax())
                near_tone = float(de2000(class_lab[k], class_lab[maj])) < soft_de
            if share >= SUPPORT_CORE and not near_tone:
                kept += 1
                continue
            present = [cls[rr, cc] for rr, cc in nb]
            if not present:
                continue
            counts = np.bincount(present, minlength=n_classes)
            cell = labels[ye[r]:ye[r + 1], xe[c]:xe[c + 1]]
            cv = np.bincount(cell.ravel(), minlength=n_classes).astype(float)
            cv[counts == 0] = -1
            newk = int(cv.argmax()) if cv.max() > 0 else int(counts.argmax())
            if newk != k:
                cls[r, c] = newk
                removed += 1
    return cls, removed, kept


def prune_tiny_colors(cls, n_classes, class_lab, bare_idx, min_cells=MIN_COLOR_CELLS):
    """Simple by default: a color that ended up on fewer than `min_cells` stitches (a stray 1-2 stitch fringe or weave color)
    is folded into its neighbors (most common 4-neighbor, else the nearest palette color by dE2000). A near-NEUTRAL dark
    color (black pupil / outline stitch) is a feature, never pruned. Returns (cls, [pruned class ids])."""
    cls = cls.copy()
    nr, nc = cls.shape
    cnt = np.bincount(cls.ravel(), minlength=n_classes)
    pruned = []
    for k in np.argsort(cnt):
        if k == bare_idx or cnt[k] == 0 or cnt[k] >= min_cells:
            continue
        if class_lab[k][0] <= DARK_L and np.hypot(class_lab[k][1], class_lab[k][2]) < 2 * NEUTRAL_C:
            continue
        for r, c in zip(*np.nonzero(cls == k)):
            nb = [cls[rr, cc] for rr, cc in ((r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1))
                  if 0 <= rr < nr and 0 <= cc < nc and cls[rr, cc] != k]
            if nb:
                pick = int(np.bincount(nb, minlength=n_classes).argmax())
            else:
                live = [j for j in range(n_classes) if j != k and j != bare_idx and cnt[j] > 0]
                pick = int(live[int(np.argmin([float(de2000(class_lab[k], class_lab[j])) for j in live]))]) if live else int(k)
            cls[r, c] = pick
        pruned.append(int(k))
        cnt = np.bincount(cls.ravel(), minlength=n_classes)
    return cls, pruned


# ===========================================================================
# 8. preview
# ===========================================================================
def get_font(size):
    for p in ("/System/Library/Fonts/Helvetica.ttc", "/System/Library/Fonts/Supplemental/Arial.ttf"):
        try:
            return ImageFont.truetype(p, size)
        except Exception:
            pass
    return ImageFont.load_default()


def print_image(cls, pal_rgb, scale, mark=None):
    """Flat print image: one solid square per cell, nearest-neighbor, white = white. (Same recipe the Design Library
    uses for its 'Print image'.) `mark` (bool grid, optional): cells to hatch with thin blue diagonals -- used for WHITE
    INSIDE the design, which sublimation cannot print and which therefore stays bare canvas."""
    rgb = np.array(pal_rgb, dtype=np.uint8)[cls]
    im = Image.fromarray(rgb).resize((cls.shape[1] * scale, cls.shape[0] * scale), Image.NEAREST)
    if mark is not None and mark.any() and scale >= 4:
        a = np.array(im)
        big = np.repeat(np.repeat(mark, scale, 0), scale, 1)
        yy, xx = np.mgrid[0:a.shape[0], 0:a.shape[1]]
        lines = ((xx + yy) % max(7, scale)) == 0
        a[big & lines] = (150, 175, 225)
        im = Image.fromarray(a)
    return im


def busiest_window(cls, win=14):
    nr, nc = cls.shape
    win_r, win_c = min(win, nr), min(win, nc)
    edges = np.zeros((nr, nc))
    edges[:, 1:] += (cls[:, 1:] != cls[:, :-1])
    edges[1:, :] += (cls[1:, :] != cls[:-1, :])
    cs = np.zeros((nr + 1, nc + 1))
    cs[1:, 1:] = edges.cumsum(0).cumsum(1)
    best, pos = -1, (0, 0)
    for r in range(0, nr - win_r + 1):
        for c in range(0, nc - win_c + 1):
            s = cs[r + win_r, c + win_c] - cs[r, c + win_c] - cs[r + win_r, c] + cs[r, c]
            if s > best:
                best, pos = s, (r, c)
    return pos[0], pos[1], win_r, win_c


def make_preview(src_rgb, cls, pal_rgb, title, out_path, mark=None):
    nr, nc = cls.shape
    scale = max(4, min(14, 600 // max(nr, nc)))
    pr = print_image(cls, pal_rgb, scale, mark)
    H = pr.height
    src = Image.fromarray(src_rgb)
    src = src.resize((max(1, round(src.width * H / src.height)), H), Image.LANCZOS)
    r0, c0, wr, wc = busiest_window(cls)
    z = 3
    zs = scale * z
    zoom_pr = print_image(cls[r0:r0 + wr, c0:c0 + wc], pal_rgb, zs, None if mark is None else mark[r0:r0 + wr, c0:c0 + wc])
    sh, sw = src_rgb.shape[:2]
    box = (c0 / nc * sw, r0 / nr * sh, (c0 + wc) / nc * sw, (r0 + wr) / nr * sh)
    zoom_src = Image.fromarray(src_rgb).crop(tuple(int(round(v)) for v in box)).resize(zoom_pr.size, Image.LANCZOS)
    pad, lab_h = 14, 26
    W1 = src.width + pr.width + pad * 3
    W2 = zoom_src.width + zoom_pr.width + pad * 3
    Wt = max(W1, W2)
    Ht = lab_h * 2 + H + pad + zoom_pr.height + pad * 3 + 30
    canvas = Image.new("RGB", (Wt, Ht), (245, 245, 245))
    d = ImageDraw.Draw(canvas)
    f, fs = get_font(18), get_font(14)
    d.text((pad, 6), title, fill=(20, 20, 20), font=f)
    y = 30
    d.text((pad, y), "source", fill=(60, 60, 60), font=fs)
    cap = f"print image  {nc}x{nr}" + ("   (hatched = white inside the design: prints as bare canvas)" if mark is not None and mark.any() else "")
    d.text((pad * 2 + src.width, y), cap, fill=(60, 60, 60), font=fs)
    canvas.paste(src, (pad, y + 18))
    canvas.paste(pr, (pad * 2 + src.width, y + 18))
    y2 = y + 18 + H + pad
    d.text((pad, y2), f"zoom: source r{r0 + 1}-{r0 + wr} c{c0 + 1}-{c0 + wc}", fill=(60, 60, 60), font=fs)
    d.text((pad * 2 + zoom_src.width, y2), "print image 3x", fill=(60, 60, 60), font=fs)
    canvas.paste(zoom_src, (pad, y2 + 18))
    canvas.paste(zoom_pr, (pad * 2 + zoom_src.width, y2 + 18))
    canvas.save(out_path)
    return out_path


# ===========================================================================
# core entry point (importable: bakeoff + tests)
# ===========================================================================
def merge_incoherent(pal_rgb, labels, cell_area, log=None):
    """Texture-noise fold (textured sources only). A palette class that never forms a real area -- its pixels live in
    fragments averaging < COH_MIN stitches (area-weighted) -- and sits within COH_FOLD_DE of another color is the
    weave/lighting speckling a field of ONE color (Kirsten's blue split into 3), not a design color. It folds into its
    nearest neighbor. A class far from every other color (gold dots, white petals, a dark stem) stays however small,
    and near-neutral dark classes (outlines, pupils) are never folded. Returns (pal_rgb, labels)."""
    pal = np.array(pal_rgb, dtype=np.uint8)
    labels = labels.copy()
    while len(pal) > 1:
        plab = srgb_to_lab(pal.astype(np.float64))
        D = de2000(plab[:, None, :], plab[None, :, :])
        np.fill_diagonal(D, 1e9)
        worst = None
        for k in range(len(pal)):
            m = labels == k + 1
            if not m.any() or (plab[k][0] <= DARK_L and np.hypot(plab[k][1], plab[k][2]) < 20.0):
                continue
            cl, n = ndimage.label(m)
            a = ndimage.sum(m, cl, range(1, n + 1))
            coh = float((a * a).sum() / a.sum() / cell_area)
            near = int(D[k].argmin())
            if coh < COH_MIN and D[k, near] < COH_FOLD_DE and (worst is None or coh < worst[0]):
                worst = (coh, k, near)
        if worst is None:
            break
        _, k, near = worst
        labels[labels == k + 1] = near + 1
        if log:
            log(f"[palette] folded fragmented color {tuple(int(v) for v in pal[k])} into {tuple(int(v) for v in pal[near])} "
                f"(texture noise: its pixels never form an area)")
        keep = np.array([i != k for i in range(len(pal))])
        remap = np.cumsum(keep) - 1
        labels = np.where(labels == 0, 0, remap[np.clip(labels - 1, 0, len(pal) - 1)] + 1)
        pal = pal[keep]
    return pal, labels


# ===========================================================================
# 4b. detail-aware size suggestion (v2). Idea from The Stitch Ladi's Chart Studio (suggest a finished size / mesh from the
# artwork's detail); the measurement below is ours.
# ===========================================================================
DETAIL_PCT = 20          # the thinnest this percent of the line work (by length) is the detail that must survive
DETAIL_MIN_THICK = 3.0   # thinner than this many px is noise/anti-alias, not line work
MIN_SRC_PX_PER_STITCH = 4.0   # never suggest a grid finer than this many NATIVE source px per stitch (nothing left to recover)


def thin_structure_mask(img, bare, cell_px, t_l=22.0, t_ab=14.0):
    """Pixels that belong to a STRUCTURE narrower than 3 stitches: dark or light lines, strokes, bars, dots, narrow bands.
    Black/white top-hat (closing/opening with a square of 3 stitches) of L*, a* and b*, so a red stroke on beige counts
    as well as a black one. A flat area or a step edge is never flagged (a closing fills a valley, not a step)."""
    lab = srgb_to_lab(img.astype(np.float64))
    s = max(5, int(round(3.0 * cell_px)))
    mask = np.zeros(bare.shape, bool)
    for ch, thr in ((0, t_l), (1, t_ab), (2, t_ab)):
        x = lab[..., ch]
        bh = ndimage.grey_closing(x, size=(s, s)) - x
        wh = x - ndimage.grey_opening(x, size=(s, s))
        mask |= (bh >= thr) | (wh >= thr)
    return mask & ~bare


def estimate_source_pitch(rgb, bare, lo=4, hi=16, min_strength=0.2):
    """Photo of a STITCHED piece: the stitch / thread pitch in px, from the autocorrelation of the high-passed luminance
    (rows and columns separately; the two must agree, one may be a whole multiple of the other). Returns
    (pitch_px, strength) or None when there is no clear, strong periodic texture. Only trusted at strength >= 0.2."""
    from scipy import signal
    L = srgb_to_lab(rgb.astype(np.float64))[..., 0]
    valid = (~ndimage.binary_dilation(bare, iterations=6)).astype(np.float64)
    if valid.sum() < 2000:
        return None
    g = ndimage.gaussian_filter(L - ndimage.gaussian_filter(L, 5.0), 0.7) * valid
    res = []
    for ax in (0, 1):
        n = g.shape[ax]
        F = np.fft.rfft(g, n=2 * n, axis=ax)
        ac = np.fft.irfft(F * np.conj(F), axis=ax).sum(axis=1 - ax)
        Fv = np.fft.rfft(valid, n=2 * n, axis=ax)
        nv = np.fft.irfft(Fv * np.conj(Fv), axis=ax).sum(axis=1 - ax)
        ac = ac[:n // 2] / np.maximum(nv[:n // 2], 1)
        if ac[0] <= 0:
            return None
        ac = ac / ac[0]
        pk, _ = signal.find_peaks(ac[lo:hi], prominence=0.01)
        pk = [(int(p + lo), float(ac[p + lo])) for p in pk]
        if not pk:
            return None
        res.append(pk)
    best = None
    for px_, sx in res[0][:3]:
        for py_, sy in res[1][:3]:
            lo_, hi_ = sorted((px_, py_))
            ratio = hi_ / lo_
            if abs(ratio - round(ratio)) * lo_ <= 1.5 and round(ratio) in (1, 2, 3) and min(sx, sy) >= min_strength * 0.5 \
                    and max(sx, sy) >= min_strength:
                cand = (float(lo_), max(sx, sy))
                if best is None or cand[1] > best[1]:
                    best = cand
    return best


def detail_report(img, bare, cell_px, nc, nr, up=1, mesh=None, pitch=None):
    """Fixed-point wrapper: 'structures narrower than 3 stitches' depends on the stitch size, so measure at the suggested
    size until it settles (<= 3 passes) -- the suggestion then does not depend on the size you happened to try."""
    W = bare.shape[1]
    n = nc
    det = None
    for _ in range(3):
        det = _detail_once(img, bare, W / n, nc, nr, up, mesh, pitch, cell_now=cell_px)
        if det is None or abs(det['suggest_nc'] - n) <= 0.05 * n:
            break
        n = det['suggest_nc']
    return det


def _detail_once(img, bare, cell_px, nc, nr, up=1, mesh=None, pitch=None, cell_now=None):
    """How thin is the thinnest line work, in stitches? Structures narrower than 3 stitches (thin_structure_mask) get a
    thickness (2 x inscribed-disc radius along their medial axis); each medial-axis point counts once, so a long outline
    weighs more than a dot. dscale = the DETAIL_PCT-th percentile thickness: if one stitch is as wide as dscale, the
    thinnest 20% of the detail is at least one stitch wide. All px are WORKING pixels; `up` converts to native source px
    for the source limit. Returns a dict, or None when there is no thin structure at all."""
    H, W = bare.shape
    m = thin_structure_mask(img, bare, cell_px)
    lbl, n = ndimage.label(m, structure=np.ones((3, 3)))
    if n == 0:
        return None
    area = ndimage.sum(m, lbl, range(1, n + 1))
    keep = np.zeros(n + 1, bool)
    keep[1:] = area >= 20
    m &= keep[lbl]
    if m.sum() < 0.002 * (~bare).sum():
        return None
    d = ndimage.distance_transform_edt(np.pad(m, 1))[1:-1, 1:-1]
    ridge = m & (d >= ndimage.maximum_filter(d, size=3)) & (d >= DETAIL_MIN_THICK / 2.0)
    t = 2.0 * d[ridge] - 1.0
    if len(t) < 20:
        return None
    dscale = max(float(np.percentile(t, DETAIL_PCT)), DETAIL_MIN_THICK)
    cn = cell_now or cell_px
    out = dict(dscale_px=dscale, dscale_stitches=dscale / cn,
               under_half=float((t < 0.5 * cn).mean()), under_one=float((t < 1.0 * cn).mean()),
               narrowest_px=float(np.percentile(t, 5)), structure_share=float(m.sum() / max(1, (~bare).sum())))
    n_need = int(np.ceil(W / dscale))
    n_cap = int(np.floor((W / up) / MIN_SRC_PX_PER_STITCH))
    n_sug = min(n_need, n_cap)
    pitch_limited = False
    if pitch is not None:
        n_pitch = int(round(W / pitch[0]))
        out["pitch_px"], out["pitch_stitches"] = pitch[0], n_pitch
        if n_pitch < n_sug:
            n_sug, pitch_limited = n_pitch, True
    out.update(suggest_nc=n_sug, source_limited=bool(n_need > n_cap), pitch_limited=pitch_limited,
               enough=bool(n_sug <= nc * 1.05), suggest_scale=n_sug / nc)
    if mesh:
        out["suggest_in"] = {int(mesh): n_sug / mesh}
    return out


def log_detail(det, nc, nr, mesh, log):
    if det is None:
        log("[detail] no thin line work (nothing narrower than 3 stitches): no size suggestion needed")
        return
    msg = (f"[detail] thinnest 20% of the line work is {det['dscale_px']:.1f} px wide = {det['dscale_stitches']:.2f} stitch at this size; "
           f"{det['under_one']:.0%} of the line work is narrower than 1 stitch, {det['under_half']:.0%} narrower than half a stitch")
    log(msg)
    if det.get("pitch_px"):
        log(f"[detail] photo of stitching: stitch/thread pitch about {det['pitch_px']:.1f} px = about {det['pitch_stitches']} stitches across the picture")
    if det["enough"]:
        log(f"[size] OK: at {nc} stitches across the thin detail is wide enough (suggested >= {det['suggest_nc']})")
    else:
        inch = ""
        if det.get("suggest_in"):
            inch = "  (" + ", ".join(f">= {v:.1f} in at {m} mesh" for m, v in det["suggest_in"].items()) + ")"
        log(f"[size] SUGGEST >= {det['suggest_nc']} stitches across (now {nc}){inch} so the thin detail is at least one stitch wide"
            + ("; capped where the source has only 4 px per stitch" if det["source_limited"] else "")
            + (f"; capped at the photo's own stitch pitch ({det['pitch_px']:.1f} px = about {det['pitch_stitches']} stitches across: "
               f"a finer grid than the stitched piece itself adds nothing)" if det.get("pitch_limited") else ""))


def refine_palette(centers_rgb, labels, work, ncls_offset=1):
    """v2: a palette entry is the MEDIAN real color of its own CORE pixels (pixels whose 3x3 neighborhood is all the same
    class), taken from the unsimplified source -- not the k-means centroid of whatever flat pixels voted. A core median is
    not dragged by anti-alias fringe or by a few outliers. Falls back to the given color when the class has < CORE_MIN_PX
    core pixels (a one-stitch outline has no core: its centroid stays). Returns (new_rgb uint8, n_changed)."""
    out = np.array(centers_rgb, dtype=np.uint8).copy()
    same = ndimage.minimum_filter(labels, size=3) == ndimage.maximum_filter(labels, size=3)
    changed = 0
    for k in range(len(out)):
        m = same & (labels == k + ncls_offset)
        if m.sum() >= CORE_MIN_PX:
            med = np.median(work[m], axis=0)
            new = np.clip(np.round(med), 0, 255).astype(np.uint8)
            if (new != out[k]).any():
                changed += 1
            out[k] = new
    return out, changed


def convert(rgb, transparent, nc, nr, style="simplified", max_colors=None, background="auto", denoise=0,
            stash=None, bg_tol="auto", thin=True, verbose=True, simplify="auto", white_as=None, refine=True,
            mesh=None, pins=None):
    """rgb (H,W,3 uint8, on white), transparent (H,W bool) -> dict(cls, palette (list of {name,rgb}), bare_share, ...).
    Palette index order: bare canvas first (only if used), then by cell count.
    simplify: 'auto' (strength from the source's texture) | 0..1 (0 = off) -- Kuwahara pre-simplification.
    white_as: None (white interior = bare canvas, the default) | (r,g,b) paint interior white with that tint.
    max_colors: a CAP (default: the style's, 12 for simplified); the converter uses the smallest count the image needs, up to it.
    pins: [{rgb, name}] colors to keep as fixed palette entries (from the editor's pins, see load_pins)."""
    log = say if verbose else (lambda *a: None)
    cfg = dict(STYLES[style])
    requested = max_colors
    if max_colors is None:
        max_colors = cfg["max_colors"]
    H, W = rgb.shape[:2]
    # work resolution: cap the side, and make sure a cell has >= 6 source px
    if max(H, W) > MAX_SIDE:
        f = MAX_SIDE / max(H, W)
        im = Image.fromarray(rgb).resize((round(W * f), round(H * f)), Image.LANCZOS)
        rgb = np.array(im)
        transparent = np.array(Image.fromarray(transparent.astype(np.uint8) * 255).resize(im.size, Image.NEAREST)) > 127
        H, W = rgb.shape[:2]
        log(f"[load] downscaled to {W}x{H} for speed")
    cell_px = min(W / nc, H / nr)
    up_f = 1
    if cell_px < 6:
        f = int(np.ceil(6 / cell_px))
        up_f = f
        im = Image.fromarray(rgb).resize((W * f, H * f), Image.BICUBIC)
        rgb = np.array(im)
        transparent = np.repeat(np.repeat(transparent, f, 0), f, 1)
        H, W = rgb.shape[:2]
        cell_px *= f
        log(f"[load] source is only {W / f / nc:.1f} px per stitch; upsampled x{f} so each cell has real pixels "
            f"(there is no detail to recover -- the cells will be soft)")
    log(f"[grid] {nc} x {nr} = {nc * nr} stitches; source {W}x{H}px -> {W / nc:.1f} x {H / nr:.1f} px per stitch")
    if abs((W / nc) / (H / nr) - 1) > 0.03:
        log(f"*** WARNING: cells are {W / nc:.1f} x {H / nr:.1f} source px -- the art will be stretched "
            f"{(W / nc) / (H / nr):.2f}x; check --size-in/--height-in against the crop ***")
    work = rgb
    if denoise and denoise >= 3:
        work = ndimage.median_filter(rgb, size=(int(denoise), int(denoise), 1))
        log(f"[denoise] {int(denoise)}x{int(denoise)} median (for textured sources like photos of stitching)")

    # 2. background
    bare, binfo = detect_background(work, transparent, background, cell_px, tol=bg_tol)
    bare_px = float(bare.mean())
    tol_txt = f", tolerance dE {binfo['tol']:g}" if binfo.get("tol") else ""
    log(f"[background] mode={background if isinstance(background, str) else 'color'}  "
        f"bare-canvas pixels {bare_px:.1%}  (edge color {binfo['color']}{tol_txt})")

    # 2b. pre-simplification: flatten texture into shapes before any color is chosen
    tex = texture_level(work, bare, up_f)
    if simplify == "auto":
        strength = min(1.0, tex / TEX_FULL) * cfg.get("simplify", 1.0)
        if strength < 0.15:
            strength = 0.0
    else:
        strength = float(simplify)
    simp, sinfo = presimplify(work, bare, cell_px, strength, tex)
    kr = sinfo.get("radius", 0)
    if kr:
        log(f"[simplify] texture level {tex:.1f} -> strength {strength:.2f}: thread-color recovery ({sinfo['window']}px window, "
            f"rank {sinfo['rank']:.2f}) + Kuwahara radius {kr}px (edge-preserving)")
    else:
        log(f"[simplify] texture level {tex:.1f} -> source is smooth, no pre-simplification")

    # 3. palette from the simplified image
    cell_area = cell_px * cell_px
    centers, counts = build_palette(simp, bare, style, max_colors, cfg["merge_de"])
    if len(centers) == 0:
        raise SystemExit("ERROR: no non-background pixels to build a palette from")
    n0 = len(centers)
    # a mottled source (weave + uneven light: texture level well above a clean photo's) spreads ONE color over several
    # dE; widen the merge distance with it (0 up to texture 6, +5 dE at texture 10 and above)
    merge_de = cfg["merge_de"] + 5.0 * float(np.clip((tex - 6.0) / 5.0, 0.0, 1.0)) * (1.0 if strength > 0 else 0.0)
    if merge_de > cfg["merge_de"]:
        log(f"[palette] mottled source (texture {tex:.1f}): merge distance widened {cfg['merge_de']:g} -> {merge_de:.1f} dE")
    # fold the similar colors first (hue-aware, up to 16 so the elbow below can see the whole range), then let the elbow choose
    # the SMALLEST count the picture needs (hard cap = max_colors)
    centers, counts = fold_palette(centers, counts, merge_de, max(max_colors, 16), outline=False, cell_px_area=cell_area)
    sel_px = flat_selection(simp, bare)
    h_lab, h_w = painted_histogram(simp, sel_px)
    chain = elbow_chain(centers, h_lab, h_w, int((~bare).sum()), cell_area, cfg["elbow_share"], cfg["elbow_de"])
    k_use = max(1, min(chain["auto_k"], max_colors, max(chain["levels"])))
    k_use = max(k_use, min(chain["levels"]))
    centers, counts = chain["levels"][k_use]
    if cfg["force_outline"]:
        centers, counts = merge_dark_outline(centers, counts)
        centers, counts = np.array(centers), np.array(counts)
    capped = chain["auto_k"] > max_colors or (chain["auto_k"] == max_colors and chain["natural"] > max_colors)
    cchoice = dict(auto_k=int(chain["auto_k"]), cap=int(max_colors), requested=requested, k_used=int(k_use), capped=bool(capped),
                   natural=int(chain["natural"]), fold_share={int(k): round(float(v), 5) for k, v in chain["fold_share"].items()},
                   curve={int(k): round(float(v), 3) for k, v in sorted(chain["curve"].items())})
    log(f"[elbow] mean dE2000 error by color count: " + ", ".join(f"{k}: {v:.2f}" for k, v in sorted(chain["curve"].items()) if k <= max(chain['natural'], 1) and k >= 2)
        + f"  -> elbow at {chain['auto_k']} (a color stays if folding it adds >= {cfg['elbow_de']:g} dE mean error, or it holds >= {cfg['elbow_share']:.0%} of the pixels, or it is distinct)")
    if chain["stop"]:
        st_ = chain["stop"]
        log(f"[elbow] stopped at {st_['k']}: the least important color {tuple(int(v) for v in _lab_to_rgb(st_['lab']))} holds {st_['share']:.1%} of the pixels "
            f"(~{st_['stitches']:.0f} stitches), is dE {st_['de']:.1f} from its nearest color; dropping it would add {st_['add_err']:.2f} dE mean error"
            + ("; it is DISTINCT, so it stays" if st_["distinct"] else ""))
    _pr = np.array([_lab_to_rgb(c) for c in centers]).round().clip(0, 255).astype(np.uint8)
    _l0 = classify_pixels(simp, _pr.astype(np.float64)) + 1
    _l0[bare] = 0
    _same = ndimage.minimum_filter(_l0, size=3) == ndimage.maximum_filter(_l0, size=3)
    _core = [float((_same & (_l0 == k + 1)).sum() / max(1, (_l0 == k + 1).sum())) for k in range(len(centers))]
    centers, counts = drop_blend_colors(centers, counts, _core, log)
    # drop vanishingly rare non-dark colors
    tot = counts.sum()
    keep = [i for i in range(len(centers)) if counts[i] / tot >= MIN_COLOR_SHARE or centers[i][0] <= DARK_L]
    centers, counts = centers[keep], counts[keep]
    pal_rgb = np.array([_lab_to_rgb(c) for c in centers]).round().clip(0, 255).astype(np.uint8)
    if refine:
        lab0 = classify_pixels(simp, pal_rgb.astype(np.float64)) + 1
        lab0[bare] = 0
        if strength > 0:
            pal_rgb, lab0 = merge_incoherent(pal_rgb, lab0, cell_area, log)
        pal_rgb, nchg = refine_palette(pal_rgb, lab0, simp)
        log(f"[palette] entries re-measured as the median of their core pixels ({nchg} changed from the k-means center)")
    # near-white palette colors are canvas-white for the printer (white = bare canvas); a photo of white stitching reads
    # ~(235,235,235) because of shadow, so snap L* >= WHITE_L with low chroma to pure white, then merge duplicates
    pl = srgb_to_lab(pal_rgb.astype(np.float64))
    chroma = np.hypot(pl[:, 1], pl[:, 2])
    snap = ((pal_rgb >= 245).all(axis=1)) | ((pl[:, 0] >= WHITE_L) & (chroma <= WHITE_CHROMA))
    pal_rgb = np.where(snap[:, None], 255, pal_rgb).astype(np.uint8)
    pal_rgb, uidx = np.unique(pal_rgb, axis=0, return_index=True)
    pal_rgb = pal_rgb[np.argsort(uidx)]
    log(f"[palette] k-means {n0} clusters -> {len(pal_rgb)} colors after hue-aware dE2000 fold + elbow "
        f"(merge < {cfg['merge_de']:g}, cap {max_colors}, style {style})")

    snap_info = None
    if stash is not None:
        best, de, th = snap_to_stash(pal_rgb.astype(float), stash)
        uniq = sorted(set(best.tolist()))
        snap_info = []
        new_rgb = []
        for u in uniq:
            members = [i for i in range(len(pal_rgb)) if best[i] == u]
            t = th[u]
            worst = max(de[i] for i in members)
            snap_info.append(dict(num=t["num"], name=t["name"], rgb=t["rgb"], de=float(worst), members=len(members)))
            new_rgb.append(t["rgb"])
        folded = len(pal_rgb) - len(uniq)
        pal_rgb = np.array(new_rgb, dtype=np.uint8)
        log(f"[stash] snapped {len(best)} colors to {len(uniq)} stash threads"
            + (f" ({folded} merged because they share a thread)" if folded else ""))
        for s in snap_info:
            flag = "   <-- WEAK (> 10)" if s["de"] > 10 else ""
            log(f"    {s['num']:>6} {s['name'][:24]:24s} {tuple(s['rgb'])}  dE {s['de']:5.1f}{flag}")

    pinned_idx, pinned_info = [], []
    if pins:
        pal_rgb, pinned_idx, pinned_info = apply_pins(pal_rgb, pins, log)

    # 4. classify every full-res pixel of the simplified image; bare canvas is class 0
    pix = classify_pixels(simp, pal_rgb.astype(np.float64)) + 1
    pix[bare] = 0
    n_classes = len(pal_rgb) + 1
    class_rgb = np.vstack([[255, 255, 255], pal_rgb]).astype(np.uint8)
    class_lab = srgb_to_lab(class_rgb.astype(np.float64))
    pitch = estimate_source_pitch(work, bare) if tex >= 5.0 else None
    detail = detail_report(simp, bare, cell_px, nc, nr, up=up_f, mesh=mesh, pitch=pitch)
    log_detail(detail, nc, nr, mesh, log)
    cls, votes, prio_cells, tstats, (ye, xe) = resample_cells(pix, n_classes, class_lab, 0, nc, nr, cfg, cell_px,
                                                              thin=thin)
    n_prio = len(prio_cells)
    log(f"[cells] area-majority vote over every source pixel in each cell; thin-feature priority took "
        f"{n_prio} cell(s) that lost the vote or were a thin/dot feature")
    cls, rem, kept = cleanup_specks(cls, pix, ye, xe, prio_cells, n_classes, class_lab,
                                    soft_de=(SOFT_SPECK_DE if strength > 0 else 0.0))
    log(f"[cleanup] one-cell specks: removed {rem} the source does not support, kept {kept} it supports "
        f"(eyes/dots/thin lines)")
    cls, pruned = prune_tiny_colors(cls, n_classes, class_lab, 0)
    if pruned:
        log(f"[cleanup] {len(pruned)} color(s) ended up on fewer than {MIN_COLOR_CELLS} stitches: folded into their neighbors "
            f"(not worth a skein: " + ", ".join(str(tuple(int(v) for v in class_rgb[k])) for k in pruned) + ")")

    # bare is class 0; build final palette (drop unused classes, order: bare first, then by count)
    cnts = np.bincount(cls.ravel(), minlength=n_classes)
    order = [0] if cnts[0] > 0 else []
    order += [k for k in np.argsort(-cnts[1:]) + 1 if cnts[k] > 0]
    remap = {old: new for new, old in enumerate(order)}
    final = np.vectorize(remap.get)(cls)
    palette = []
    n_col = 0
    white_idx = []
    for old in order:
        if old == 0:
            palette.append({"name": "Bare canvas", "rgb": [255, 255, 255]})
        else:
            n_col += 1
            rgbv = [int(v) for v in class_rgb[old]]
            if rgbv == [255, 255, 255]:
                white_idx.append(len(palette))
            palette.append({"name": f"Color {n_col}", "rgb": rgbv})
    if snap_info is not None:
        # name painted colors after their thread
        for new_i, old in enumerate(order):
            if old == 0:
                continue
            t = [s for s in snap_info if s["rgb"] == [int(v) for v in class_rgb[old]]]
            if t:
                palette[new_i]["name"] = f"{t[0]['num']} {t[0]['name']}"
    # pinned colors stay fixed entries: flag them (and keep the name the editor gave them when it is usable)
    pin_by_rgb = {tuple(int(v) for v in pal_rgb[j]): pin for j, pin in zip(pinned_idx, pinned_info)}
    used_names = {pp["name"] for pp in palette}
    pinned_used = []
    for new_i, old in enumerate(order):
        if old == 0:
            continue
        pin = pin_by_rgb.get(tuple(int(v) for v in class_rgb[old]))
        if pin is None:
            continue
        palette[new_i]["pinned"] = True
        pinned_used.append(tuple(int(v) for v in class_rgb[old]))
        nm = pin.get("name")
        if nm and not str(nm).startswith("Color ") and nm != "Bare canvas" and nm not in used_names:
            used_names.discard(palette[new_i]["name"])
            palette[new_i]["name"] = nm
            used_names.add(nm)
    pins_unused = [list(r) for r in pin_by_rgb if r not in pinned_used]
    if pins_unused:
        log(f"[pins] {len(pins_unused)} pinned color(s) got no stitches (nothing in the picture is close enough): "
            + ", ".join(str(tuple(r)) for r in pins_unused))
    # interior white = white painted INSIDE the design (not the edge-connected background). Sublimation cannot print white.
    interior_white = np.isin(final, white_idx) if white_idx else np.zeros(final.shape, bool)
    n_iw = int(interior_white.sum())
    if n_iw:
        if white_as is not None:
            tint = [int(v) for v in white_as]
            for wi_ in white_idx:
                palette[wi_] = {"name": "Painted white (tint)", "rgb": tint}
            log(f"[white] {n_iw} interior white cells ({n_iw / final.size:.1%}) painted as {tuple(tint)} (--white-as)")
        else:
            log(f"[white] {n_iw} cells ({n_iw / final.size:.1%}) are WHITE INSIDE the design: sublimation cannot print white, "
                f"so they stay bare canvas (pass --white-as '#F4ECDC' to paint them a cream)")
    bare_cells = float((final == 0).mean()) if cnts[0] > 0 else 0.0
    # the plain-English color count: painted threads only (bare canvas and unpainted interior white are not threads)
    white_unpainted = {i for i in white_idx if white_as is None}
    n_threads = sum(1 for i, pp in enumerate(palette) if pp["name"] != "Bare canvas" and i not in white_unpainted)
    cchoice["n"] = int(n_threads)
    cchoice["entries"] = int(n_threads + (1 if white_unpainted and n_iw else 0))
    cchoice["pinned"] = len(pinned_used)
    cchoice["line"] = color_choice_line(n_threads, cchoice)
    if white_unpainted and n_iw:
        cchoice["line"] += " (White inside the design is not a thread: it stays bare canvas.)"
    log(f"[colors] {cchoice['line']}")
    return dict(cls=final, palette=palette, colors=cchoice, pins=pinned_info, pins_unused=pins_unused, bare_px=bare_px, bare_cells=bare_cells, prio=n_prio, specks_removed=rem,
                specks_kept=kept, bg_color=binfo["color"], bg_tol=binfo.get("tol"), stash=snap_info, thin_stats=tstats,
                cell_px=cell_px, detail=detail, texture=tex, simplify_radius=kr, interior_white=interior_white,
                bare_idx=0 if cnts[0] > 0 else None, white_painted=white_as is not None)


# ===========================================================================
# CLI
# ===========================================================================
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("image")
    ap.add_argument("--size-in", type=float, required=True, help="finished width in inches")
    ap.add_argument("--height-in", type=float, default=None, help="finished height in inches (default: keep aspect)")
    ap.add_argument("--mesh", type=int, default=DEFAULT_MESH, help=f"canvas count (default {DEFAULT_MESH}: the maker stitches 13 mesh for now)")
    ap.add_argument("--max-colors", type=int, default=None,
                    help="CAP on the color count (default 12). The converter picks the smallest count the image needs, up to this")
    ap.add_argument("--pin-from", default=None, metavar="CELLS.json",
                    help="a cells JSON whose pinned colors (set in the Stitch Studio editor) stay fixed palette entries; "
                         "default: the pins in an existing <name>_cells_edited.json / <name>_cells.json in the output folder")
    ap.add_argument("--no-pins", action="store_true", help="ignore pinned colors (also the automatic reuse)")
    ap.add_argument("--style", choices=list(STYLES), default="simplified")
    ap.add_argument("--background", default="auto", help="auto | keep | #RRGGBB | R,G,B")
    ap.add_argument("--name", default=None)
    ap.add_argument("--crop", type=parse_box, default=None, help="L,T,R,B in source pixels")
    ap.add_argument("--stash", default=None, help='stash.json {"name":..., "threads":[{"num","name","rgb"}]}')
    ap.add_argument("--denoise", type=int, default=0, help="median filter size (odd, >=3) for textured sources")
    ap.add_argument("--bg-tol", default="auto", help="auto (default: plateau rule, measured from the border) | dE2000 number")
    ap.add_argument("--simplify", default="auto", help="pre-simplification strength: auto (from the source's texture) | 0 (off) | 0.1-1")
    ap.add_argument("--white-as", default=None, metavar="COLOR",
                    help="paint white INSIDE the design this color (e.g. '#F4ECDC' cream) instead of leaving it bare canvas")
    ap.add_argument("--no-thin", action="store_true", help="disable thin-feature priority (for A/B tests only)")
    ap.add_argument("--no-dmc", action="store_true")
    ap.add_argument("--no-check", action="store_true")
    ap.add_argument("--out-dir", default=None, help=f"QA images, preview, the Needlepoint Check report (default: scratch, {DEFAULT_OUT})")
    ap.add_argument("--cells-dir", default=None,
                    help="where <name>_cells.json and _<name>_cells.npy go (default: --out-dir). np chart passes the design's cells/")
    a = ap.parse_args()

    out_dir = Path(a.out_dir) if a.out_dir else DEFAULT_OUT
    out_dir.mkdir(parents=True, exist_ok=True)
    cells_dir = Path(a.cells_dir) if a.cells_dir else out_dir
    cells_dir.mkdir(parents=True, exist_ok=True)
    name = a.name or Path(a.image).stem
    safe = name.replace(" ", "_")
    say(f"=== {name}: image -> {a.mesh}-mesh stitch cells (local converter, style {a.style}) ===")
    src = load_source(a.image, crop=a.crop, out_dir=out_dir, safe_name=safe)
    rgb, transparent = src["rgb"], src["transparent"]
    H, W = rgb.shape[:2]
    if a.crop:
        say(f"[load] crop {tuple(int(v) for v in src['box'])} -> {W}x{H}px")
    if src["had_alpha"]:
        say(f"[load] alpha channel: {transparent.mean():.1%} transparent -> bare canvas")
    wi = a.size_in
    hi = a.height_in if a.height_in else wi * H / W
    nc, nr = int(round(wi * a.mesh)), int(round(hi * a.mesh))
    say(f"[size] {wi:g} x {hi:.2f} in on {a.mesh} mesh = {nc} x {nr} stitches ({nc * nr} cells)")

    background = a.background
    if background not in ("auto", "keep"):
        background = parse_color(background)
    stash = json.load(open(a.stash)) if a.stash else None
    bg_tol = a.bg_tol if a.bg_tol == "auto" else float(a.bg_tol)
    simplify = a.simplify if a.simplify == "auto" else float(a.simplify)
    white_as = parse_color(a.white_as) if a.white_as else None
    pins, pin_src = [], None
    if not a.no_pins:
        cands = [Path(a.pin_from)] if a.pin_from else [cells_dir / f"{safe}_cells_edited.json", cells_dir / f"{safe}_cells.json"]
        for cand in cands:
            if cand.exists():
                pins = load_pins(cand)
                if pins:
                    pin_src = str(cand)
                    say(f"[pins] {len(pins)} pinned color(s) from {cand.name}" + ("" if a.pin_from else " (existing cells JSON, reused automatically; --no-pins ignores them)"))
                    break
        if a.pin_from and not pins:
            say(f"[pins] no pinned colors found in {a.pin_from}")
    res = convert(rgb, transparent, nc, nr, style=a.style, max_colors=a.max_colors, background=background,
                  denoise=a.denoise, stash=stash, bg_tol=bg_tol, thin=not a.no_thin, simplify=simplify,
                  white_as=white_as, mesh=a.mesh, pins=pins)
    cls, palette = res["cls"], res["palette"]

    # ------------------------------------------------------------------ 7. export through chart_resample's writers
    from tools import chart_resample as cr
    geom = {"L": float(src["box"][0]), "T": float(src["box"][1]), "R": float(src["box"][2]), "B": float(src["box"][3]),
            "nc": nc, "nr": nr, "px": (src["box"][2] - src["box"][0]) / nc, "py": (src["box"][3] - src["box"][1]) / nr,
            "bow_x": 0.0, "bow_y": 0.0}
    src_rec = cr.source_record(str(src["check_path"]), geom, out_dir, mode="converter", rel_to=cells_dir)
    cells_json = cr.save_cells_json(cells_dir / f"{safe}_cells.json", name, a.mesh, cls, palette, source=src_rec)
    with open(cells_json) as f:
        data = json.load(f)
    data["converter"] = {"tool": "image_to_chart.py", "style": a.style, "max_colors": a.max_colors or STYLES[a.style]["max_colors"],
                         "background": a.background, "size_in": [wi, hi], "denoise": a.denoise, "version": 3,
                         "simplify": a.simplify, "white_as": a.white_as, "detail": res.get("detail"),
                         "interior_white_cells": int(res["interior_white"].sum()),
                         "bare_pixel_share": round(res["bare_px"], 4), "stash": a.stash, "mesh": a.mesh,
                         "colors": res["colors"],
                         "pins": {"from": pin_src, "applied": res["colors"]["pinned"], "unused": res["pins_unused"]}}
    data["converter"]["max_colors"] = res["colors"]["cap"]
    for entry, p_ in zip(data["palette"], palette):
        if p_.get("pinned"):
            entry["pinned"] = True
    # pinned colors are saved at the top level too: the editor re-reads them, and a re-run (--pin-from, or the automatic reuse)
    data["pins"] = [{"rgb": e["rgb"], "name": e["name"]} for e in data["palette"] if e.get("pinned")]
    with open(cells_json, "w") as f:
        json.dump(data, f)
    npy_path, dmc_map = cr.export_design(cls, palette, name, dmc=not a.no_dmc, out_dir=cells_dir)
    cr.attach_dmc_to_cells_json(cells_json, dmc_map, palette)
    report = None
    if not a.no_check:
        try:
            from tools.needlepoint_check import check_file
            report, _ = check_file(cells_json, mesh=a.mesh, size_in=wi, out=out_dir / f"{safe}_check.json")
        except Exception as e:
            say(f"[check] Needlepoint Check skipped ({type(e).__name__}: {e})")

    pal_rgb = [p["rgb"] for p in palette]
    prev = make_preview(rgb, cls, pal_rgb, f"{name}  {nc}x{nr} stitches, {len(palette) - (1 if res['bare_idx'] == 0 else 0)} colors, "
                        f"{a.mesh} mesh, {wi:g}x{hi:.1f} in  ({a.style})", out_dir / f"{safe}_preview.png",
                        mark=None if res["white_painted"] else res["interior_white"])
    say(f"[preview] {prev}")
    say(f"[done] {name}: {nc}x{nr}, {len(palette)} palette entries, {res['bare_cells']:.1%} of cells bare canvas"
        + (f", check recommended={report['summary']['recommended']} inspect={report['summary']['inspect']}" if report else ""))


if __name__ == "__main__":
    main()
