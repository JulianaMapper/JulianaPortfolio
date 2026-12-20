#!/usr/bin/env python3
"""photo_prep.py -- clean up a PHOTO or SCAN before the lattice fit sees it.

The rest of this pipeline assumes the chart/canvas arrives as a flat, evenly
lit rectangle. A phone photo of a painted canvas and a scan of a printed chart
both break that assumption in the same three ways, so they share a front end:

    1. PERSPECTIVE   the rectangle is a quadrilateral (camera not square on,
                     page curl, canvas held at an angle). fit_lattice() models
                     a rigid grid plus an optional small linear bow -- it
                     cannot represent a projective warp, so cells drift off
                     content and the variance search locks onto nonsense.
    2. ILLUMINATION  a shadow gradient across the piece moves a color's mean
                     by more than the gap between two neighboring threads, so
                     the same floss classifies differently top vs bottom.
    3. SCREEN/NOISE  printed sources carry a halftone dot screen and JPEG
                     photos carry blocking, both of which read as per-cell
                     texture and confuse a variance-based fit.

Each stage is separately switchable and each writes a QA image, because every
one of them can be wrong in a way that is obvious to a human eye and invisible
in a residual number. NOTHING here is automatic in chart_resample.py unless
you pass --photo.

Deliberately numpy/scipy only -- no OpenCV. The venv at ~/.venvs/needlepoint
does not have cv2 and adding it for one homography is not worth the cloud-sync
venv fragility this folder has already been bitten by.

Usage (standalone, to eyeball the prep before charting):
    ~/.venvs/needlepoint/bin/python3 -m tools.photo_prep "photo.jpg" --out-dir debug

Then chart it:
    ~/.venvs/needlepoint/bin/python3 -m tools.chart_resample "photo.jpg" --photo --mesh 13
"""
import argparse
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage


# ---------------------------------------------------------------------------
# STAGE 1: find the quadrilateral
# ---------------------------------------------------------------------------
def find_quad(img, border_frac=0.02, min_area_frac=0.15):
    """Corners of the dominant quad (the canvas / page), as float
    [[x,y] x4] in TL, TR, BR, BL order.

    Method: sample the background color from a thin frame around the image
    edge, mask everything far from it, keep the largest connected component,
    then take the four extremes of (x+y) and (x-y) over that component's
    pixels. Those extremes ARE the corners for any convex quad whose sides are
    not wildly past 45 degrees, which covers a handheld photo or a skewed scan.

    Returns None when the found region is too small or too close to the whole
    frame to be a real boundary -- callers then skip the unwarp rather than
    invent one, which is the safe failure (a bad unwarp is much worse than
    none).
    """
    a = np.asarray(img, dtype=float)
    h, w = a.shape[:2]
    bw = max(2, int(round(min(h, w) * border_frac)))

    frame = np.concatenate([a[:bw].reshape(-1, 3), a[-bw:].reshape(-1, 3),
                            a[:, :bw].reshape(-1, 3), a[:, -bw:].reshape(-1, 3)])
    bg = np.median(frame, axis=0)
    dist = np.linalg.norm(a - bg, axis=2)

    # Threshold off the BACKGROUND's own spread, never off a percentile of the
    # whole image. A content percentile makes the mask depend on how much of the
    # frame the object fills: on the circular engagement photo, percentile(60)
    # landed inside the subject, so the mask became just the two red shirts --
    # which really are quad-shaped, so every downstream plausibility check
    # passed and it cheerfully unwarped a piece of someone's sleeve.
    frame_dist = np.linalg.norm(frame - bg, axis=1)
    mad = float(np.median(np.abs(frame_dist - np.median(frame_dist))))
    thr = max(30.0, 6.0 * mad)
    mask = dist > thr

    # close small holes so dark paint inside the design doesn't split the blob
    mask = ndimage.binary_closing(mask, structure=np.ones((5, 5)))
    mask = ndimage.binary_fill_holes(mask)

    lab, n = ndimage.label(mask)
    if n == 0:
        return None
    sizes = ndimage.sum(mask, lab, range(1, n + 1))
    big = (np.argmax(sizes) + 1)
    area_frac = sizes.max() / (h * w)
    if area_frac < min_area_frac or area_frac > 0.995:
        return None

    ys, xs = np.nonzero(lab == big)
    s, d = xs + ys, xs - ys
    quad = np.array([[xs[s.argmin()], ys[s.argmin()]],    # TL: min x+y
                     [xs[d.argmax()], ys[d.argmax()]],    # TR: max x-y
                     [xs[s.argmax()], ys[s.argmax()]],    # BR: max x+y
                     [xs[d.argmin()], ys[d.argmin()]]],   # BL: min x-y
                    dtype=float)

    # PLAUSIBILITY GATE. The extreme-points trick returns four points for ANY
    # blob, including one that is nothing like a quadrilateral -- on a circular
    # photo it happily returned a wedge of someone's red shirt. A confidently
    # wrong unwarp is far worse than no unwarp, so require the quad to actually
    # explain the blob before believing it: the blob must fill most of the quad,
    # and opposite sides must be within 2x of each other (a real rectangle seen
    # from a plausible angle never exceeds that).
    #
    # The UPPER fill bound is the one that does the work. A blob LARGER than the
    # quad its own extreme points define is, by definition, not a quadrilateral:
    # a circle scores pi*r^2 / 2r^2 = 1.57, which is exactly how the circular
    # engagement photo slipped through a lower-bound-only gate. A true rectangle
    # scores ~1.00 whatever angle it is seen from.
    fill = sizes.max() / max(_quad_area(quad), 1e-6)
    sides = [float(np.linalg.norm(quad[i] - quad[(i + 1) % 4])) for i in range(4)]
    if min(sides) < 1e-6:
        return None
    ratio = max(max(sides[0], sides[2]) / max(min(sides[0], sides[2]), 1e-6),
                max(sides[1], sides[3]) / max(min(sides[1], sides[3]), 1e-6))
    if not (0.80 <= fill <= 1.15) or ratio > 2.0:
        print(f"[photo] quad rejected (blob fills {fill:.2f} of it, "
              f"opposite-side ratio {ratio:.2f}) -- shape is not a rectangle "
              f"seen at an angle")
        return None
    return quad


def _quad_area(q):
    """Shoelace area of the 4 corners, in order."""
    x, y = q[:, 0], q[:, 1]
    return 0.5 * abs(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))


def quad_is_trivial(quad, img, tol_frac=0.01):
    """True when the quad is within tol of the full frame -- i.e. the image is
    already cropped to the piece and there is nothing to unwarp. Skipping is
    better than resampling for no reason (every warp costs sharpness)."""
    h, w = np.asarray(img).shape[:2]
    tol = tol_frac * max(h, w)
    corners = np.array([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]], float)
    return bool(np.all(np.linalg.norm(quad - corners, axis=1) < tol))


# ---------------------------------------------------------------------------
# STAGE 2: perspective unwarp
# ---------------------------------------------------------------------------
def _homography(src, dst):
    """Solve the 8-DOF projective transform mapping src -> dst (4 point pairs).
    Standard DLT: each correspondence gives two rows of A h = b."""
    A, b = [], []
    for (x, y), (u, v) in zip(src, dst):
        A.append([x, y, 1, 0, 0, 0, -u * x, -u * y]); b.append(u)
        A.append([0, 0, 0, x, y, 1, -v * x, -v * y]); b.append(v)
    h = np.linalg.solve(np.array(A), np.array(b))
    return np.append(h, 1.0).reshape(3, 3)


def unwarp(img, quad, out_size=None, order=1):
    """Projective-rectify the quad to a full rectangle.

    Output size defaults to the quad's own longest opposite sides, so the
    aspect ratio comes from the photographed object rather than from a guess.
    Inverse mapping + map_coordinates: for each destination pixel we ask where
    it came from, which avoids the holes a forward warp leaves.
    """
    a = np.asarray(img, dtype=float)
    tl, tr, br, bl = quad
    wq = max(np.linalg.norm(tr - tl), np.linalg.norm(br - bl))
    hq = max(np.linalg.norm(bl - tl), np.linalg.norm(br - tr))
    W, H = (int(round(wq)), int(round(hq))) if out_size is None else out_size
    W, H = max(W, 2), max(H, 2)

    dst = np.array([[0, 0], [W - 1, 0], [W - 1, H - 1], [0, H - 1]], float)
    Hm = _homography(dst, quad)          # destination -> source

    yy, xx = np.mgrid[0:H, 0:W]
    ones = np.ones_like(xx, dtype=float)
    # same reason as flatten_illumination: expand the 3x3 by hand rather than
    # hand a big array to BLAS matmul
    X, Y = xx.ravel(), yy.ravel()
    sxn = Hm[0, 0] * X + Hm[0, 1] * Y + Hm[0, 2]
    syn = Hm[1, 0] * X + Hm[1, 1] * Y + Hm[1, 2]
    sw = Hm[2, 0] * X + Hm[2, 1] * Y + Hm[2, 2]
    sw = np.where(np.abs(sw) < 1e-12, 1e-12, sw)
    sx = (sxn / sw).reshape(H, W)
    sy = (syn / sw).reshape(H, W)

    out = np.zeros((H, W, 3), float)
    for c in range(3):
        out[..., c] = ndimage.map_coordinates(a[..., c], [sy, sx], order=order,
                                              mode="nearest")
    return np.clip(out, 0, 255)


# ---------------------------------------------------------------------------
# STAGE 3: illumination flattening
# ---------------------------------------------------------------------------
def flatten_illumination(img, sigma_frac=0.12, strength=1.0):
    """Divide out a large-scale lighting gradient while keeping hue.

    Estimates the shading field from a heavily blurred LUMINANCE channel and
    divides all three channels by it, so a color's hue and saturation survive
    and only its brightness is normalized. Dividing each channel by its own
    blur would grey the image out -- that is a white balance, not a shadow fix.

    sigma_frac is a fraction of the long side: the blur has to be much larger
    than any design feature or it will eat the artwork's own light and dark
    areas. strength=0 disables, 1.0 fully flattens.
    """
    a = np.asarray(img, dtype=float)
    if strength <= 0:
        return a
    # explicit weighted sum, NOT `a @ [w]`: numpy 2.0 on macOS Accelerate emits
    # spurious divide-by-zero/overflow/invalid RuntimeWarnings from matmul on
    # perfectly ordinary data (reproduced on a bare random array). The output was
    # always correct, but a warning you learn to ignore is a warning that hides
    # the next real one.
    lum = (0.2126 * a[..., 0] + 0.7152 * a[..., 1] + 0.0722 * a[..., 2])
    sigma = max(8.0, sigma_frac * max(a.shape[:2]))
    field = ndimage.gaussian_filter(lum, sigma=sigma, mode="nearest")
    field = np.maximum(field, 1e-3)
    gain = (field.mean() / field)[..., None]
    gain = 1.0 + strength * (gain - 1.0)
    return np.clip(a * gain, 0, 255)


# ---------------------------------------------------------------------------
# STAGE 4: descreen / denoise
# ---------------------------------------------------------------------------
def descreen(img, sigma=1.2):
    """Small Gaussian to kill a halftone dot screen or JPEG blocking.

    Intentionally mild and intentionally NOT edge-preserving-clever: the cell
    sampler already takes a median over an inset core, so its job is only to
    stop a dot pattern from registering as per-cell texture during the variance
    fit. Anything stronger starts merging thin one-stitch lines, which
    CLAUDE.md records as real design content on more than one source.
    """
    a = np.asarray(img, dtype=float)
    if sigma <= 0:
        return a
    out = np.empty_like(a)
    for c in range(3):
        out[..., c] = ndimage.gaussian_filter(a[..., c], sigma=sigma, mode="nearest")
    return out


# ---------------------------------------------------------------------------
# driver + QA
# ---------------------------------------------------------------------------
def save_quad_qa(img, quad, path, max_side=1200):
    """Source with the detected quad drawn on it. LOOK AT THIS -- a wrong quad
    produces a confidently rectangular, confidently wrong chart."""
    im = Image.fromarray(np.asarray(img, dtype=np.uint8)).convert("RGB")
    sc = min(1.0, max_side / max(im.size))
    if sc < 1.0:
        im = im.resize((int(im.width * sc), int(im.height * sc)))
    d = ImageDraw.Draw(im)
    pts = [tuple(p * sc) for p in quad]
    d.line(pts + [pts[0]], fill=(255, 0, 0), width=4)
    for i, p in enumerate(pts):
        r = 9
        d.ellipse([p[0] - r, p[1] - r, p[0] + r, p[1] + r], fill=(255, 0, 0))
        d.text((p[0] + 12, p[1] + 6), "TL TR BR BL".split()[i], fill=(255, 0, 0))
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    im.save(path)
    print(f"[photo-qa] saved {path}  <-- check the outline before trusting the chart")


def prep_photo(img, out_dir=None, name="photo", do_unwarp=True, quad=None,
               flatten=1.0, screen_sigma=1.2, verbose=True):
    """Full front end. Returns the cleaned float RGB array, ready for
    detect_chart_box / fit_lattice or the canvas sampler."""
    a = np.asarray(img, dtype=float)
    if verbose:
        print(f"[photo] input {a.shape[1]}x{a.shape[0]}")

    if do_unwarp:
        q = np.array(quad, float) if quad is not None else find_quad(a)
        if q is None:
            if verbose:
                print("[photo] no quad found -- skipping unwarp "
                      "(pass --quad to force one)")
        elif quad is None and quad_is_trivial(q, a):
            if verbose:
                print("[photo] quad is the whole frame -- already cropped, "
                      "skipping unwarp")
        else:
            if out_dir:
                save_quad_qa(a, q, Path(out_dir) / f"{name}_photo_quad.png")
            a = unwarp(a, q)
            if verbose:
                sides = [float(np.linalg.norm(q[i] - q[(i + 1) % 4])) for i in range(4)]
                skew = (max(sides[0], sides[2]) / max(min(sides[0], sides[2]), 1e-6),
                        max(sides[1], sides[3]) / max(min(sides[1], sides[3]), 1e-6))
                print(f"[photo] unwarped to {a.shape[1]}x{a.shape[0]}  "
                      f"(opposite-side ratio {skew[0]:.3f} / {skew[1]:.3f}; "
                      f"1.000 = was already square on)")

    if flatten > 0:
        a = flatten_illumination(a, strength=flatten)
        if verbose:
            print(f"[photo] illumination flattened (strength {flatten:g})")
    if screen_sigma > 0:
        a = descreen(a, sigma=screen_sigma)
        if verbose:
            print(f"[photo] descreened (sigma {screen_sigma:g})")

    if out_dir:
        p = Path(out_dir) / f"{name}_photo_prepped.png"
        Path(out_dir).mkdir(parents=True, exist_ok=True)
        Image.fromarray(a.astype(np.uint8)).save(p)
        print(f"[photo-qa] saved {p}")
    return a


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("image")
    ap.add_argument("--out-dir", default="debug")
    ap.add_argument("--name", default=None)
    ap.add_argument("--no-unwarp", action="store_true")
    ap.add_argument("--quad", default=None,
                    help="force corners: x1,y1,x2,y2,x3,y3,x4,y4 in TL,TR,BR,BL order")
    ap.add_argument("--flatten", type=float, default=1.0,
                    help="illumination flattening strength 0-1 (default 1)")
    ap.add_argument("--screen-sigma", type=float, default=1.2,
                    help="descreen blur sigma, 0 to disable (default 1.2)")
    args = ap.parse_args()

    img = np.array(Image.open(args.image).convert("RGB"), dtype=float)
    name = args.name or Path(args.image).stem.replace(" ", "_")
    quad = None
    if args.quad:
        v = [float(x) for x in args.quad.split(",")]
        quad = np.array(v, float).reshape(4, 2)
    prep_photo(img, out_dir=args.out_dir, name=name,
               do_unwarp=not args.no_unwarp, quad=quad,
               flatten=args.flatten, screen_sigma=args.screen_sigma)


if __name__ == "__main__":
    main()
