"""Spot an AI-made grid chart (ChatGPT, Gemini...) and count its real squares.

AI chart pictures draw a grid over the art and print a size label that is often wrong (the 12/20 Lakewood sign said
"48 wide x 36 tall" but its square cells make it 48 x 26). So: find the grid lines themselves, measure their spacing,
and count. Columns and rows are measured separately; when the row lines are too faint or uneven to measure, the cells
are taken as square (they are, in every AI chart seen so far).

detect(img uint8 HxWx3) -> None (not a grid chart) or dict(box=(L,T,R,B), nc, nr, pitch=(px,py), square_assumed)
"""
import numpy as np


def _line_profile(gray, axis):
    """How 'line-like' each column (axis=1) or row (axis=0) is: the share of pixels darker than both neighbors 2 px away."""
    g = gray.astype(np.float32)
    if axis == 0:
        g = g.T
    a, b, c = g[:, :-4], g[:, 2:-2], g[:, 4:]
    dark = (b < a - 12) & (b < c - 12)
    prof = np.zeros(g.shape[1], np.float32)
    prof[2:-2] = dark.mean(axis=0)
    return prof


def _period(prof, lo=8, hi=160):
    """Strongest repeat spacing (px, sub-pixel) of a line profile, and how strong it is (0-1)."""
    p = prof - prof.mean()
    n = len(p)
    if n < 3 * lo:
        return None, 0.0
    f = np.fft.rfft(p, 2 * n)
    ac = np.fft.irfft(f * np.conj(f))[:n]
    if ac[0] <= 0:
        return None, 0.0
    ac = ac / ac[0]
    hi = min(hi, n // 3)
    lags = np.arange(lo, hi)
    if not len(lags):
        return None, 0.0
    best = int(lags[np.argmax(ac[lo:hi])])
    # prefer the fundamental: a half-period peak nearly as strong means the true spacing is smaller
    for d in (2, 3):
        cand = int(round(best / d))
        if cand >= lo and ac[cand] > 0.8 * ac[best]:
            best = cand
    y0, y1, y2 = ac[best - 1], ac[best], ac[min(best + 1, n - 1)]
    den = y0 - 2 * y1 + y2
    off = 0.5 * (y0 - y2) / den if den else 0.0
    return best + float(np.clip(off, -0.5, 0.5)), float(ac[best])


def _peaks(prof, thresh=0.2):
    """Centers of line-like runs in a profile."""
    pk = [i for i in range(1, len(prof) - 1) if prof[i] > thresh and prof[i] >= prof[i - 1] and prof[i] >= prof[i + 1]]
    groups = []
    for i in pk:
        if groups and i - groups[-1][-1] <= 3:
            groups[-1].append(i)
        else:
            groups.append([i])
    return [float(np.mean(g)) for g in groups]


def _extent(prof, pitch, frac=0.3):
    """First and last strong line along an axis (the chart border), ignoring stray marks."""
    strong = np.where(prof > max(0.2, frac * prof.max()))[0]
    if len(strong) < 2:
        return None
    return float(strong.min()), float(strong.max())


def _best_lattice(img, box, nc0, nr0):
    """Break +/-1 ties the way the grid reader judges a fit: the counts whose square centers are the most even in color
    (lowest within-square variance, chart_resample.grid_variance_2d)."""
    from tools.chart_resample import _build_2d_integral, grid_variance_2d
    L, T, R, B = (int(round(v)) for v in box)
    crop = img[T:B, L:R, :3]
    I1, I2 = _build_2d_integral(crop)
    Hc, Wc = crop.shape[:2]
    best = None
    for nc in range(max(5, nc0 - 1), nc0 + 2):
        for nr in range(max(5, nr0 - 1), nr0 + 2):
            v = grid_variance_2d(I1, I2, Wc, Hc, nc, nr)
            if best is None or v < best[0]:
                best = (v, nc, nr)
    return best[1], best[2]


def _best_count(prof, a, b, pitch):
    """How many squares between border lines a and b: of the counts near (b-a)/pitch, the one whose predicted lines land
    on the most line-like pixels."""
    n0 = max(1, int(round((b - a) / pitch)))
    best = (-1.0, n0)
    for n in range(max(1, n0 - 2), n0 + 3):
        xs = a + (b - a) * np.arange(n + 1) / n
        score = float(np.mean([prof[max(0, int(round(x)) - 1):int(round(x)) + 2].max() for x in xs]))
        if score > best[0] + 1e-6:
            best = (score, n)
    return best[1]


def _refine(prof, pitch):
    """Average gap between neighboring grid lines (only gaps within 25% of `pitch`): a finer square size than the
    autocorrelation's whole-pixel peak."""
    c = np.array(_peaks(prof))
    if len(c) < 4:
        return pitch
    d = np.diff(c)
    d = d[np.abs(d - pitch) < 0.25 * pitch]
    return float(d.mean()) if len(d) >= 3 else pitch


def detect(img):
    gray = img[..., :3].mean(axis=2)
    H, W = gray.shape
    colp = _line_profile(gray, 1)
    px, sx = _period(colp)
    if not px or sx < 0.25:
        return None
    ex = _extent(colp, px)
    if not ex:
        return None
    L, R = ex
    # rows: measure inside the chart's columns only (the color key below has no grid columns)
    rowp = _line_profile(gray[:, int(L):int(R) + 1], 0)
    ey = _extent(rowp, px)
    if not ey:
        return None
    T, B = ey
    py, sy = _period(rowp[int(T):int(B) + 1])
    square = (not py) or sy < 0.25 or abs(py - px) / px > 0.15
    if square:
        py = px
    nc, nr = _best_lattice(img, (L, T, R, B), int(round((R - L) / px)), int(round((B - T) / py)))
    px, py = (R - L) / nc, (B - T) / nr
    if nc < 5 or nr < 5:
        return None
    return {"box": (L, T, R, B), "nc": nc, "nr": nr, "pitch": (round(px, 2), round(py, 2)), "square_assumed": bool(square)}


if __name__ == "__main__":
    import sys
    from PIL import Image
    print(detect(np.asarray(Image.open(sys.argv[1]).convert("RGB"))))


# --------------------------------------------------------------------------- uneven grids
def _lines(prof, a, b, pitch):
    """Every grid line between borders a and b, following the drawn lines even where the spacing wanders: strong peaks,
    near-duplicates dropped, big gaps (a line hidden by the art) filled evenly."""
    seg = prof[int(a):int(b) + 1]
    c = [p + int(a) for p in _peaks(seg, max(0.2, 0.4 * float(seg.max())))]
    c = sorted(set([a] + c + [b]))
    keep = [c[0]]
    for x in c[1:]:
        if x - keep[-1] < 0.6 * pitch:
            # too close: keep whichever sits nearer the expected spacing
            if abs((x - keep[-2] if len(keep) > 1 else pitch) - pitch) < abs((keep[-1] - (keep[-2] if len(keep) > 1 else a - pitch)) - pitch) and x != b:
                keep[-1] = x
            elif x == b:
                keep[-1] = b
        else:
            keep.append(x)
    out = [keep[0]]
    for x in keep[1:]:
        gap = x - out[-1]
        k = int(round(gap / pitch))
        if k >= 2:
            out += [out[-1] + gap * j / k for j in range(1, k)]
        out.append(x)
    return np.array(out, dtype=float)


def rectify(img, cell=20, core=0.5):
    """An AI grid chart redrawn on an even grid: one flat block per drawn square (the median color of its middle `core`
    share), no grid lines, no color key. -> (rgb uint8 array, nc, nr, info) or None if it isn't a grid chart."""
    g = detect(img)
    if not g:
        return None
    L, T, R, B = g["box"]
    gray = img[..., :3].mean(axis=2)
    colp = _line_profile(gray[int(T):int(B) + 1], 1)
    rowp = _line_profile(gray[:, int(L):int(R) + 1], 0)
    xs = _lines(colp, L, R, g["pitch"][0])
    ys = _lines(rowp, T, B, g["pitch"][1])
    nc, nr = len(xs) - 1, len(ys) - 1
    out = np.zeros((nr * cell, nc * cell, 3), np.uint8)
    m = (1 - core) / 2
    for r in range(nr):
        y0, y1 = ys[r] + m * (ys[r + 1] - ys[r]), ys[r + 1] - m * (ys[r + 1] - ys[r])
        for c in range(nc):
            x0, x1 = xs[c] + m * (xs[c + 1] - xs[c]), xs[c + 1] - m * (xs[c + 1] - xs[c])
            blk = img[int(round(y0)):max(int(round(y1)), int(round(y0)) + 1), int(round(x0)):max(int(round(x1)), int(round(x0)) + 1), :3]
            out[r * cell:(r + 1) * cell, c * cell:(c + 1) * cell] = np.median(blk.reshape(-1, 3), axis=0)
    gaps = np.diff(xs)
    info = dict(g, nc=nc, nr=nr, uneven=round(float(gaps.max() / gaps.min()), 2))
    return out, nc, nr, info
