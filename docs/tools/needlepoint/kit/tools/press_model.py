#!/usr/bin/env python3
"""press_model.py -- predicts the color a design color PRINTS as on the pressed canvas.

WHY (2026-10-24): three pressed canvases (campfire 9/29, Little Blue Truck, Caspar) all came out much darker than the design
with a weak-yellow cast, so colors that were distinct as THREAD colors collapsed on the canvas. The print is only the
stitching guide (thread covers it), but she stitches from it, so neighbors must still READ as printed. Our older contrast
checks use design/thread colors, which is the wrong place. This model maps design RGB -> printed RGB so a check can run
on what the press actually produces.

MODEL (deliberately simple; there are only ~9 measured pairs):
    printed = clip( design @ W  +  small kernel correction )          all in 0-1 sRGB (gamma-encoded) values
  * W is a 3x3 matrix, ridge-regularized (RIDGE), no offset (black stays black). It carries the global behavior: darkening,
    and the yellow loss (gold prints almost like orange; the green channel's contribution to red goes negative).
  * The kernel term is a Gaussian-weighted correction (KERNEL_LEN in 0-1 RGB units, KERNEL_NUGGET smoothing) that makes the
    model reproduce a color we MEASURED almost exactly, and fades back to the plain matrix away from measured colors. Without
    it the matrix alone is 5-14 dE off on the extremes (it is a coarse map of a nonlinear press). Leave-one-out error is
    nearly the same with or without the kernel (about 7 dE per color), so it costs nothing in honesty: the honest number for a
    NEW color is the leave-one-out one, see `leave_one_out()`.
  Tried and rejected: matrix in linear light (worse leave-one-out), gamma exponents 1.5-3 (no better), offset term (worse).

DATA: tools/press_data/press_pairs.json (design RGB -> printed RGB, with source + date). Add pairs there after each pressed
canvas is scanned; the model refits from the file every run. `"use": false` keeps a measurement on file without fitting it.
Measure printed color as the median of interior cell centers of one design color on the registered scan.

Usage:  PYTHONPATH=. ~/.venvs/needlepoint/bin/python3 -m tools.press_model        (prints the fit and leave-one-out error)
"""
import json
from pathlib import Path

import numpy as np

from tools.color_metrics import rgb_de2000, srgb_to_lab

PAIRS_JSON = Path(__file__).with_name("press_data") / "press_pairs.json"
RIDGE = 0.01          # shrinkage on the 3x3 matrix (9 points: do not let it chase noise)
KERNEL_LEN = 0.15     # Gaussian width of the "measured color" correction, in 0-1 RGB units (~38 of 255)
KERNEL_NUGGET = 0.05  # smoothing: the correction follows measurements closely but not through their noise


def load_pairs(path=None):
    """(design Nx3, printed Nx3, names) from every measurement with use != false."""
    data = json.loads(Path(path or PAIRS_JSON).read_text())
    d, p, names = [], [], []
    for m in data["measurements"]:
        if m.get("use", True) is False:
            continue
        for pr in m["pairs"]:
            d.append(pr["design"])
            p.append(pr["printed"])
            names.append(f"{pr.get('name', '')} [{m['id']}]".strip())
    if len(d) < 4:
        raise ValueError(f"need at least 4 measured pairs to fit the press model, found {len(d)}")
    return np.array(d, float), np.array(p, float), names


def lab_to_srgb(lab):
    """CIE Lab (D65) -> sRGB 0-255 float, UNclipped (callers decide how to handle out-of-gamut)."""
    lab = np.asarray(lab, float)
    fy = (lab[..., 0] + 16.0) / 116.0
    fx = fy + lab[..., 1] / 500.0
    fz = fy - lab[..., 2] / 200.0
    eps, kap = 216.0 / 24389.0, 24389.0 / 27.0

    def finv(f):
        return np.where(f ** 3 > eps, f ** 3, (116.0 * f - 16.0) / kap)
    xyz = np.stack([finv(fx), finv(fy), finv(fz)], -1) * np.array([0.95047, 1.0, 1.08883])
    m = np.array([[3.2404542, -1.5371385, -0.4985314], [-0.9692660, 1.8760108, 0.0415560], [0.0556434, -0.2040259, 1.0572252]])
    lin = xyz @ m.T
    enc = np.where(lin <= 0.0031308, 12.92 * lin, 1.055 * np.sign(lin) * np.abs(lin) ** (1 / 2.4) - 0.055)
    return enc * 255.0


class PressModel:
    def __init__(self, design, printed, names=None, ridge=RIDGE, kernel_len=KERNEL_LEN, nugget=KERNEL_NUGGET):
        self.design = np.asarray(design, float)
        self.printed = np.asarray(printed, float)
        self.names = list(names) if names is not None else [""] * len(self.design)
        self.ridge, self.kernel_len, self.nugget = ridge, kernel_len, nugget
        f, t = self.design / 255.0, self.printed / 255.0
        self.W = np.linalg.solve(f.T @ f + ridge * np.eye(3), f.T @ t)
        resid = t - f @ self.W
        k = self._kernel(f, f)
        self.alpha = np.linalg.solve(k + nugget * np.eye(len(f)), resid) if kernel_len > 0 else np.zeros_like(resid)
        self._f = f

    def _kernel(self, a, b):
        d2 = ((a[..., :, None, :] - b[None, :, :]) ** 2).sum(-1)
        return np.exp(-d2 / (2.0 * self.kernel_len ** 2))

    def predict(self, rgb):
        """Design RGB (any shape ending in 3, 0-255) -> predicted printed RGB (float, clipped 0-255, same shape)."""
        x = np.asarray(rgb, float)
        flat = x.reshape(-1, 3) / 255.0
        out = flat @ self.W
        if self.kernel_len > 0:
            out = out + self._kernel(flat, self._f) @ self.alpha
        return (np.clip(out, 0.0, 1.0) * 255.0).reshape(x.shape)

    def predict_u8(self, rgb):
        return np.rint(self.predict(rgb)).astype(np.uint8)

    def fit_error(self):
        """In-sample dE2000 per measured pair (small by design: the kernel pins measured colors)."""
        return rgb_de2000(self.predict(self.design), self.printed)


def fit(path=None, **kw):
    d, p, n = load_pairs(path)
    return PressModel(d, p, n, **kw)


_cache = {}


def get_model(path=None):
    key = str(path or PAIRS_JSON)
    if key not in _cache:
        _cache[key] = fit(path)
    return _cache[key]


def leave_one_out(path=None, **kw):
    """Refit without each pair in turn and predict it. Returns dict(per_pair=[(name, dE)], mean, median, max,
    pair_de_error = mean |predicted pair dE - measured pair dE| over all pairs of colors, pair_dl_error likewise for |dL*|)."""
    d, p, names = load_pairs(path)
    n = len(d)
    preds = np.zeros_like(p)
    for i in range(n):
        keep = np.arange(n) != i
        preds[i] = PressModel(d[keep], p[keep], None, **kw).predict(d[i])
    de = rgb_de2000(preds, p)
    lp, lm = srgb_to_lab(preds), srgb_to_lab(p)
    pe, pl = [], []
    for i in range(n):
        for j in range(i + 1, n):
            pe.append(abs(float(rgb_de2000(preds[i], preds[j])) - float(rgb_de2000(p[i], p[j]))))
            pl.append(abs(abs(lp[i, 0] - lp[j, 0]) - abs(lm[i, 0] - lm[j, 0])))
    return {"per_pair": list(zip(names, [float(x) for x in de])), "n": n, "mean": float(np.mean(de)),
            "median": float(np.median(de)), "max": float(np.max(de)),
            "pair_de_error": float(np.mean(pe)), "pair_dl_error": float(np.mean(pl))}


def main():
    m = get_model()
    print(f"press model fitted from {len(m.design)} measured pairs ({PAIRS_JSON})")
    print("3x3 matrix (rows = design R,G,B -> columns = printed R,G,B):")
    print(np.round(m.W, 3))
    print("in-sample dE2000:", np.round(m.fit_error(), 1).tolist())
    r = leave_one_out()
    print(f"leave-one-out dE2000: mean {r['mean']:.1f}, median {r['median']:.1f}, max {r['max']:.1f}; "
          f"pair dE off by {r['pair_de_error']:.1f} on average, pair dL* by {r['pair_dl_error']:.1f}")
    for n, v in r["per_pair"]:
        print(f"  {v:5.1f}  {n}")


if __name__ == "__main__":
    main()
