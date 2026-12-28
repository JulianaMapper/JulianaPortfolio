"""Does this picture show a real needlepoint canvas (photo or screenshot of one)?

The web pages turn those away in step 1: a painted or stitched canvas is somebody's design.
Real canvas gives itself away by its weave: small holes in a square grid, which show up as a
repeating pattern in two directions at once AND on the diagonals between them. A grid chart
(thin ruled lines) repeats in two directions but is weak on the diagonals, so charts still pass.
"""
from __future__ import annotations

import numpy as np
from PIL import Image, ImageOps

T = 96            # tile size, px
PMIN, PMAX = 2.6, 16.0   # weave spacing looked for, px (bigger ones are caught on the shrunken copies)


N = 192           # FFT size (tiles are zero-padded to this)
_f = np.fft.fftfreq(N)
_fy, _fx = np.meshgrid(_f, _f, indexing="ij")
_r = np.hypot(_fy, _fx)
_half = (_r >= 1 / PMAX) & (_r <= 1 / PMIN) & ((_fx > 0) | ((_fx == 0) & (_fy > 0)))   # one of each mirrored pair
_IDX = np.flatnonzero(_half)
_Y, _X, _R = _fy.flat[_IDX], _fx.flat[_IDX], _r.flat[_IDX]
_A = np.arctan2(_Y, _X)
_LIFT = (_r ** 2).astype(np.float32)       # lift fine detail over broad shapes
_WIN = (np.hanning(T)[:, None] * np.hanning(T)[None, :]).astype(np.float32)
_PATCH = np.arange(-3, 4)


def _measure(g, max_tiles=300):
    """Per tile: weave strength, diagonal ratio, spacing, tilt, peak sharpness, row, column."""
    h, w = g.shape
    if h < T or w < T:
        return np.zeros((0, 7))
    step = T // 2
    while ((h - T) // step + 1) * ((w - T) // step + 1) > max_tiles:
        step += 8
    out = []
    # cut one by one: a sliding-window view is too big an address range for the browser's 32-bit Python
    for row, y0 in enumerate(range(0, h - T + 1, step)):
        for col, x0 in enumerate(range(0, w - T + 1, step)):
            a = g[y0:y0 + T, x0:x0 + T].astype(np.float32)
            if a.std() < 1.0:
                continue
            P = np.abs(np.fft.fft2((a - a.mean()) * _WIN, (N, N))) ** 2
            W = P * _LIFT
            v = W.flat[_IDX]
            i = int(np.argmax(v))
            r1, ang = _R[i], _A[i]
            # partner: about a right angle away, about the same spacing
            m = np.flatnonzero((np.abs(_R / r1 - 1) < .18) & (np.abs((_A - ang) % np.pi - np.pi / 2) < np.radians(12)))
            if not len(m):
                continue
            j = m[int(np.argmax(v[m]))]

            def at(y, x):                  # a small patch round one frequency
                if np.hypot(y, x) >= .49:
                    return 0.0, 0.0
                ix = np.ix_((int(round(y * N)) + _PATCH) % N, (int(round(x * N)) + _PATCH) % N)
                return W[ix].sum(), P[ix].max()
            e1, p1 = at(_Y[i], _X[i])
            e2, p2 = at(_Y[j], _X[j])
            _, q1 = at(_Y[i] + _Y[j], _X[i] + _X[j])
            _, q2 = at(_Y[i] - _Y[j], _X[i] - _X[j])
            # a real weave is a sharp spike; a blurry picture only has a soft hump
            sharp = min(v[i], v[j]) / (np.median(v[np.abs(_R / r1 - 1) < .15]) + 1e-9)
            out.append((min(e1, e2) / (v.sum() + 1e-9), np.sqrt((q1 + q2) / 2 / (np.sqrt(p1 * p2) + 1e-9)),
                        1 / r1, np.degrees(ang) % 90, sharp, row, col))
    return np.array(out) if out else np.zeros((0, 7))


def load_gray(src):
    im = ImageOps.exif_transpose(Image.open(src))
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        im = Image.alpha_composite(Image.new("RGBA", im.size, "white"), im)
    return im.convert("L")


def has_weave(src):
    """True if a cluster of tiles shows one steady weave (same spacing and tilt).

    Counting a cluster, not a share of the whole picture, also catches a canvas that is only one
    part of it (a screenshot of a shop page). A tight crop has few tiles, so there 4 are enough
    when they are a fair share of the picture."""
    im = load_gray(src)
    im.thumbnail((2700, 2700))
    for s in (1, 2, 4):
        g = im.resize((im.width // s, im.height // s), Image.LANCZOS) if s > 1 else im
        m = _measure(np.asarray(g))
        if len(m) < 6:
            continue
        k = m[(m[:, 0] > .06) & (m[:, 1] > .22) & (m[:, 1] < .72) & (m[:, 4] > 40)
              & (max(g.size) / m[:, 2] >= 28)]       # fewer repeats than that: polka dots, big checks
        for t in k:
            tilt = np.abs((k[:, 3] - t[3] + 45) % 90 - 45)
            near = (np.abs(k[:, 5] - t[5]) <= 2) & (np.abs(k[:, 6] - t[6]) <= 2)
            same = (np.abs(k[:, 2] / t[2] - 1) < .07) & (tilt < 5)
            cluster = int((same & near).sum())
            if cluster >= 6 or (cluster >= 4 and same.sum() / len(m) >= .08):
                return True
    return False


def is_phone_screenshot(src):
    """Phone-shaped, with a status bar (clock on the left, battery on the right) across the top."""
    im = load_gray(src)
    w, h = im.size
    if not 2.13 <= h / w <= 2.24:
        return False
    a = np.asarray(im).astype(int)[int(h * .012):max(int(h * .045), int(h * .012) + 4)]
    mark = np.abs(a - np.median(a)) > 40
    return bool(mark.mean() < .2 and mark[:, int(w * .08):int(w * .35)].mean() > .04
                and mark[:, int(w * .7):int(w * .95)].mean() > .08)


def check(src):
    """'' if the picture is fine to use, else 'canvas' or 'screenshot'."""
    if is_phone_screenshot(src):
        return "screenshot"
    return "canvas" if has_weave(src) else ""
