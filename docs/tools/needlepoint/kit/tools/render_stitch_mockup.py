#!/usr/bin/env python3
# Credit: the "see the chart as painted canvas / stitched preview" idea is likely inspired by The Stitch Ladi's Chart Studio (https://chartstudio.thestitchladi.com/), studied 2026-09-15. Ideas only; no code was copied.
"""
One-off "finished needlepoint" mockup: renders a stitch grid (cells .npy, HxWx3 RGB,
white = background) as yarn on canvas, using a different decorative stitch per region.

  ~/.venvs/needlepoint/bin/python3 -m tools.render_stitch_mockup CELLS.npy_OR_DESIGN NAME \
        [--out-dir DIR] [--config stitches.json] [--px 56] [--zoom r0,c0,r1,c1] \
        [--title "Pumpkin Pie"]

Writes  NAME_stitched.png  and  NAME_stitch_preview.html  into --out-dir (default: the design's qa/ when CELLS is a design
slug, else the repo's scratch/stitch_mockups).

Config JSON (all keys optional) overrides the dicts below:
  {"stitches": {"crust": "tent"}, "roles": {"52,36,20": "outline"},
   "colors": {"crust": [188,148,100]}}
Stitch names: tent, continental, basketweave, scotch, french_knot, bare.
Roles: outline, crust, filling, cream (white enclosed by the design), background
(white connected to the edge). Colors not in ROLES become role "color_RRGGBB"
(stitched as tent); the darkest color becomes "outline" if ROLES has no match.
This is an illustration of a possible finished piece, not a photo.
"""
import argparse, base64, colorsys, io, json, os, sys
import numpy as np
from PIL import Image
from scipy import ndimage as ndi
from tools import paths

# ----------------------------------------------------------------------------
# EASY-TO-SWAP SETTINGS
# ----------------------------------------------------------------------------
STITCHES = {                      # role -> stitch name
    "outline":    "continental",
    "crust":      "scotch",
    "filling":    "basketweave",
    "cream":      "french_knot",
    "background": "bare",
}
ROLES = {                         # cell RGB -> role (Pumpkin Pie palette)
    (52, 36, 20):   "outline",
    (188, 148, 100): "crust",
    (196, 108, 36): "filling",
}
STITCH_INFO = {                   # legend text
    "continental": ("Continental tent", "Small slanted stitches worked in rows, each over one canvas intersection; firm and dense."),
    "basketweave": ("Basketweave", "Tent stitch worked in diagonal passes; a smooth, woven fill that keeps the canvas square."),
    "scotch":      ("Scotch stitch", "Diagonal stitches over a 3x3 block, graduating 1-2-3-2-1, with the slant flipped block to block."),
    "french_knot": ("French knots", "Thread wrapped and anchored in a raised round knot; gives the cream its fluffy texture."),
    "tent":        ("Tent stitch", "One diagonal stitch over a single canvas intersection."),
    "bare":        ("Bare canvas", "Left unstitched; the mesh threads and open holes show."),
}
MARGIN = 3          # cells of bare canvas around the design
LIGHT = np.array([-0.45, -0.6, 0.66]); LIGHT = LIGHT / np.linalg.norm(LIGHT)
SHADOW_OFF = (0.07, 0.095)   # cells, light from top-left
SHADOW_AMT = 1.0             # multiplies the drop-shadow strength (the ask-me hat patch build lowers it for light yarn)
# ----------------------------------------------------------------------------


def load_config(path):
    global STITCHES, ROLES
    colors = {}
    if path:
        cfg = json.load(open(path))
        STITCHES = {**STITCHES, **cfg.get("stitches", {})}
        if "roles" in cfg:
            ROLES = {tuple(int(v) for v in k.split(",")): r for k, r in cfg["roles"].items()}
        colors = {k: tuple(v) for k, v in cfg.get("colors", {}).items()}
    return colors


# ------------------------------- segmentation -------------------------------
def segment(cells):
    H, W, _ = cells.shape
    white = (cells >= 250).all(axis=2)
    lab, n = ndi.label(white)                       # 4-connected
    edge = set(lab[0].tolist()) | set(lab[-1].tolist()) | set(lab[:, 0].tolist()) | set(lab[:, -1].tolist())
    edge.discard(0)
    bg = np.isin(lab, list(edge)) & white
    roles = np.full((H, W), "", dtype=object)
    roles[bg] = "background"
    roles[white & ~bg] = "cream"
    cols = {tuple(int(v) for v in c) for c in cells.reshape(-1, 3)} - {(255, 255, 255)}
    lum = lambda c: 0.3 * c[0] + 0.59 * c[1] + 0.11 * c[2]
    for c in cols:
        r = ROLES.get(c)
        if r is None:
            r = "outline" if (c == min(cols, key=lum) and "outline" not in ROLES.values()) else "color_%02x%02x%02x" % c
        m = (cells == np.array(c)).all(axis=2)
        roles[m] = r
    return roles


def components(roles):
    """8-connected components per role -> list of (role, [(r,c),...])."""
    out = []
    for role in sorted(set(roles.ravel().tolist())):
        lab, n = ndi.label(roles == role, structure=np.ones((3, 3)))
        for i in range(1, n + 1):
            rr, cc = np.nonzero(lab == i)
            out.append((role, list(zip(rr.tolist(), cc.tolist()))))
    return out


# --------------------------------- yarn color --------------------------------
def yarn_color(rgb, role):
    r, g, b = [v / 255 for v in rgb]
    if min(r, g, b) > 0.95:
        return np.array([252.0, 247.0, 235.0])      # warm cream wool
    h, s, v = colorsys.rgb_to_hsv(r, g, b)
    s = min(1, s * 1.08); v = v * (0.84 if role == "outline" else 0.94)
    return np.array(colorsys.hsv_to_rgb(h, s, v)) * 255


# ------------------------------ stitch layouts -------------------------------
class Layout:
    def __init__(self, seed=7):
        self.prims = []
        self.rng = np.random.default_rng(seed)
        self.counts = {}

    def _jit(self):
        rng = self.rng
        return dict(cj=(1 + rng.normal(0, 0.035)) * (1 + rng.normal(0, 0.006, 3)), phase=rng.uniform(0, 6.28),
                    hwj=1 + rng.normal(0, 0.025), off=rng.normal(0, 0.012, 2))

    def strand(self, p0, p1, hw, color, layer, bias=0.0, shift=(0, 0), tag=""):
        j = self._jit()
        p0 = np.array(p0, float) + j["off"] + shift
        p1 = np.array(p1, float) + j["off"] + shift
        e = (p1 - p0) / np.linalg.norm(p1 - p0)
        p0 = p0 + e * hw * 0.62; p1 = p1 - e * hw * 0.62   # tips dive into the holes
        self.prims.append(dict(kind="strand", p0=p0, p1=p1, hw=hw * j["hwj"],
                               color=np.clip(color * j["cj"] * (1 + bias), 0, 255),
                               phase=j["phase"], layer=layer))
        self.counts[tag] = self.counts.get(tag, 0) + 1

    def knot(self, c, R, color, layer, tag="french_knot"):
        j = self._jit()
        self.prims.append(dict(kind="knot", c=np.array(c, float) + j["off"] * 2.5, R=R * j["hwj"],
                               color=np.clip(color * j["cj"], 0, 255), phase=j["phase"], layer=layer))
        self.counts[tag] = self.counts.get(tag, 0) + 1


def tent_cell(L, r, c, color, layer, hw=0.345, bias=0.0, shift=(0, 0), tag="tent"):
    L.strand((c, r + 1), (c + 1, r), hw, color, layer, bias, shift, tag)


def lay_scotch(L, comp, cells, role, layer):
    S = set(comp)
    used = set()

    def free(r, c, n):
        return all((r + i, c + j) in S and (r + i, c + j) not in used for i in range(n) for j in range(n))

    def place_greedy(n, offs=None):
        blocks = []
        taken = set(used)
        rs = [r for r, _ in S]; cs = [c for _, c in S]
        for r in range(min(rs), max(rs) + 1):
            for c in range(min(cs), max(cs) + 1):
                if all((r + i, c + j) in S and (r + i, c + j) not in taken for i in range(n) for j in range(n)):
                    blocks.append((r, c))
                    taken |= {(r + i, c + j) for i in range(n) for j in range(n)}
        return blocks

    def place_aligned(n, dr, dc):
        blocks = []
        rs = [r for r, _ in S]; cs = [c for _, c in S]
        for r in range(min(rs) - n + dr, max(rs) + 1, n):
            for c in range(min(cs) - n + dc, max(cs) + 1, n):
                if all((r + i, c + j) in S for i in range(n) for j in range(n)):
                    blocks.append((r, c))
        return blocks

    cand = [place_greedy(3)] + [place_aligned(3, dr, dc) for dr in range(3) for dc in range(3)]
    blocks3 = max(cand, key=len)
    for (r, c) in blocks3:
        used |= {(r + i, c + j) for i in range(3) for j in range(3)}
    blocks2 = place_greedy(2)
    for (r, c) in blocks2:
        used |= {(r + i, c + j) for i in range(2) for j in range(2)}
    col = yarn_color(cells[comp[0]], role)
    hw = 0.345
    for (r, c) in blocks3:
        flip = ((r // 3) + (c // 3)) % 2
        for k, k0 in enumerate((1, 2, 3, 2, 1)):
            # '/' stitches on u+v = 1..5 inside a 3x3 block (u right, v down)
            s = k + 1
            pts = [(u, s - u) for u in range(0, 4) if 0 <= s - u <= 3]
            a, b = pts[0], pts[-1]               # a = (0,s) .. b = (s,0) clipped
            a = (max(0, s - 3), min(3, s)); b = (min(3, s), max(0, s - 3))
            if flip:
                a = (3 - a[0], a[1]); b = (3 - b[0], b[1])
            L.strand((c + a[0], r + a[1]), (c + b[0], r + b[1]), hw, col, layer, bias=0.0, tag="scotch")
    for (r, c) in blocks2:
        flip = ((r // 2) + (c // 2)) % 2
        for a, b in (((0, 1), (1, 0)), ((0, 2), (2, 0)), ((1, 2), (2, 1))):
            if flip:
                a = (2 - a[0], a[1]); b = (2 - b[0], b[1])
            L.strand((c + a[0], r + a[1]), (c + b[0], r + b[1]), hw, col, layer, tag="scotch_2x2")
    for (r, c) in comp:
        if (r, c) not in used:
            tent_cell(L, r, c, yarn_color(cells[r, c], role), layer, tag="tent_fallback")
    return len(blocks3), len(blocks2), sum(1 for x in comp if x not in used)


def lay_region(L, role, comp, cells, stitch, layer):
    info = {}
    if stitch == "bare":
        return info
    if stitch == "scotch":
        n3, n2, nt = lay_scotch(L, comp, cells, role, layer)
        return dict(blocks3=n3, blocks2=n2, tent_fallback=nt)
    for (r, c) in sorted(comp):
        col = yarn_color(cells[r, c], role)
        if stitch == "french_knot":
            L.knot((c + 0.5, r + 0.5), 0.47, col, layer)
        elif stitch == "basketweave":
            band = (r - c) % 2
            tent_cell(L, r, c, col, layer + 0.01 * band, hw=0.355, bias=0.035 if band == 0 else -0.035,
                      shift=(0.012, -0.012) if band else (0, 0), tag="basketweave")
        elif stitch == "continental":
            tent_cell(L, r, c, col, layer, hw=0.32, bias=0.0, tag="continental")
        else:
            tent_cell(L, r, c, col, layer, tag="tent")
    return info


# ---------------------------------- rendering --------------------------------
def smooth(x):
    x = np.clip(x, 0, 1); return x * x * (3 - 2 * x)


def render_canvas(X, Y, P, noise):
    """X,Y: cell coords (float arrays). Bare plain-weave canvas."""
    fx = X - np.floor(X); fy = Y - np.floor(Y)
    hwc = 0.34
    dy = (fy - 0.5) / hwc; dx = (fx - 0.5) / hwc
    hm = np.abs(dy) < 1; vm = np.abs(dx) < 1
    over_h = ((np.floor(X) + np.floor(Y)) % 2 == 0)

    def thread(d, along):          # d: across (-1..1), along: 0..1 along cell
        nz = np.sqrt(np.clip(1 - d * d, 0, 1))
        lit = 0.70 + 0.34 * nz - 0.08 * d
        bump = 0.86 + 0.14 * np.cos(2 * np.pi * (along - 0.5))
        return lit * bump
    sh = thread(dy, fx); sv = thread(dx, fy)
    # the under thread dives near the crossing
    cross = hm & vm
    sh = np.where(cross & ~over_h, sh * 0.88, sh); sv = np.where(cross & over_h, sv * 0.88, sv)
    base = np.array([232.0, 222.0, 198.0])
    hole = np.array([128.0, 112.0, 94.0])
    img = np.empty(X.shape + (3,))
    img[:] = hole
    # soft ambient occlusion in the holes
    dmin = np.minimum(np.abs(dx), np.abs(dy))
    img *= (0.85 + 0.25 * smooth((dmin - 1) * 2.5 + 0.2))[..., None]
    tex = (1 + 0.05 * noise)[..., None]
    pick_h = hm & (~vm | over_h); pick_v = vm & (~hm | ~over_h)
    img = np.where(pick_v[..., None], base * sv[..., None] * tex, img)
    img = np.where(pick_h[..., None], base * sh[..., None] * tex, img)
    # faint twist streaks along threads
    streak = np.sin(2 * np.pi * (np.where(pick_h, X, Y) * 7.0 + (np.where(pick_h, dy, dx)) * 0.9))
    img = img * np.where(pick_h | pick_v, 1 + 0.035 * streak, 1)[..., None]
    return img


def render(prims, window, P, seed=3):
    cx0, cy0, cx1, cy1 = window
    Wp = int(round((cx1 - cx0) * P)); Hp = int(round((cy1 - cy0) * P))
    rng = np.random.default_rng(seed)
    noise = ndi.gaussian_filter(rng.standard_normal((Hp, Wp)), 0.8 * P / 56)
    noise /= noise.std() + 1e-9
    jj, ii = np.meshgrid(np.arange(Wp), np.arange(Hp))
    X = cx0 + (jj + 0.5) / P; Y = cy0 + (ii + 0.5) / P
    img = render_canvas(X, Y, P, noise)
    # global soft lighting
    img *= (1.06 - 0.10 * ((jj / Wp) * 0.5 + (ii / Hp) * 0.5))[..., None]
    L = LIGHT
    order = sorted(range(len(prims)), key=lambda k: (prims[k]["layer"], k))
    for k in order:
        p = prims[k]
        if p["kind"] == "strand":
            lo = np.minimum(p["p0"], p["p1"]) - p["hw"] - 0.4; hi = np.maximum(p["p0"], p["p1"]) + p["hw"] + 0.4
        else:
            lo = p["c"] - p["R"] - 0.4; hi = p["c"] + p["R"] + 0.4
        if hi[0] < cx0 or hi[1] < cy0 or lo[0] > cx1 or lo[1] > cy1:
            continue
        x0 = max(0, int(np.floor((lo[0] - cx0) * P))); x1 = min(Wp, int(np.ceil((hi[0] - cx0) * P)))
        y0 = max(0, int(np.floor((lo[1] - cy0) * P))); y1 = min(Hp, int(np.ceil((hi[1] - cy0) * P)))
        if x1 <= x0 or y1 <= y0:
            continue
        sx = X[y0:y1, x0:x1]; sy = Y[y0:y1, x0:x1]
        nz_ = noise[y0:y1, x0:x1]
        patch = img[y0:y1, x0:x1]
        if p["kind"] == "strand":
            a = p["p0"]; b = p["p1"]; hw = p["hw"]
            d = b - a; Ln = np.linalg.norm(d); e = d / Ln; perp = np.array([-e[1], e[0]])

            def seg_dist(ox, oy):
                rx = sx - a[0] - ox; ry = sy - a[1] - oy
                t = np.clip(rx * e[0] + ry * e[1], 0, Ln)
                vx = rx - t * e[0]; vy = ry - t * e[1]
                return np.hypot(vx, vy), vx, vy, rx, ry
            ds = seg_dist(*SHADOW_OFF)[0]
            sa = smooth(1 - (ds - hw * 0.95) / 0.13) * 0.42 * SHADOW_AMT
            patch *= (1 - sa[..., None] * np.array([0.80, 0.86, 0.95]))
            dist, vx, vy, rx, ry = seg_dist(0, 0)
            r = np.clip(dist / hw, 0, 1)
            nz = np.sqrt(1 - r * r)
            Nx = vx / hw; Ny = vy / hw
            lam = np.clip(Nx * L[0] + Ny * L[1] + nz * L[2], 0, 1)
            shade = (0.36 + 0.78 * lam) * (0.70 + 0.30 * np.sqrt(nz))
            t = rx * e[0] + ry * e[1]; s = rx * perp[0] + ry * perp[1]
            body = (t > 0) & (t < Ln)
            ridge = np.exp(-((s / hw) / 0.38) ** 2)
            shade *= 1 + 0.10 * ridge * body
            ph = 2 * np.pi * (t / 0.17) + 1.7 * (s / hw) + p["phase"]
            sn = np.sin(ph)
            shade *= 1 + 0.06 * np.sign(sn) * np.abs(sn) ** 0.7 * (0.5 + 0.5 * body)
            tip = np.minimum(t, Ln - t) + hw          # distance from the nearest yarn tip
            shade *= 1 - 0.38 * (1 - smooth(tip / (1.15 * hw)))   # yarn dives into the hole
            shade *= 1 + 0.035 * nz_
            alpha = np.clip((hw * (1 + 0.008 * nz_) - dist) * P / 1.3 + 0.5, 0, 1)
            col = p["color"] * shade[..., None]
        else:
            c = p["c"]; R = p["R"]
            vx = sx - c[0]; vy = sy - c[1]
            dist = np.hypot(vx, vy); r = np.clip(dist / R, 0, 1)
            ds = np.hypot(vx - SHADOW_OFF[0], vy - SHADOW_OFF[1])
            sa = smooth(1 - (ds - R * 0.95) / 0.13) * 0.45 * SHADOW_AMT
            patch *= (1 - sa[..., None] * np.array([0.80, 0.86, 0.95]))
            nz = np.sqrt(np.clip(1 - 0.85 * r * r, 0, 1))
            Nx = 0.9 * vx / R; Ny = 0.9 * vy / R
            lam = np.clip(Nx * L[0] + Ny * L[1] + nz * L[2], 0, 1)
            shade = (0.36 + 0.78 * lam) * (0.72 + 0.28 * nz)
            th = np.arctan2(vy, vx)
            sp = np.sin(2 * np.pi * (r * 2.3 + th / (2 * np.pi)) + p["phase"])
            shade *= 1 + 0.085 * sp * (1 - 0.4 * r)
            shade *= 1 - 0.30 * np.exp(-(r / 0.13) ** 2)                  # dimple
            hl = np.hypot(vx / R + 0.30, vy / R + 0.34)
            shade += 0.14 * np.exp(-(hl / 0.28) ** 2)
            shade *= 1 + 0.04 * nz_
            alpha = np.clip((R * (1 + 0.006 * nz_) - dist) * P / 1.3 + 0.5, 0, 1)
            col = p["color"] * shade[..., None]
        patch[:] = patch * (1 - alpha[..., None]) + col * alpha[..., None]
    return np.clip(img, 0, 255).astype(np.uint8)


# ----------------------------------- HTML ------------------------------------
def b64(img, fmt, **kw):
    buf = io.BytesIO(); Image.fromarray(img).save(buf, fmt, **kw)
    return base64.b64encode(buf.getvalue()).decode()


def pick_zoom(roles, hh=9, ww=14):
    H, W = roles.shape
    best = None
    for r in range(0, H - hh + 1):
        for c in range(0, W - ww + 1):
            win = roles[r:r + hh, c:c + ww].ravel().tolist()
            cnt = {k: win.count(k) for k in ("crust", "filling", "cream", "outline")}
            score = min(cnt["crust"], cnt["filling"], cnt["cream"]) - 0.05 * win.count("background")
            if best is None or score > best[0]:
                best = (score, r, c)
    return best[1], best[2], best[1] + hh, best[2] + ww


def build_html(path, title, main_b64, zoom_b64, legend, zoom_box, size):
    items = "".join(
        f'<li><span class="sw" style="background:{hexc}"></span><div><b>{name}</b> <em>{where}</em><p>{desc}</p></div></li>'
        for hexc, name, where, desc in legend)
    html = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{title} — Stitch Preview</title>
<style>
:root{{--bg:#f6efe4;--ink:#3a2a1c;--mut:#6b5846;--card:#fffaf1;--line:#e2d4bd}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:var(--ink);font:17px/1.55 Georgia,'Times New Roman',serif}}
main{{max-width:1100px;margin:0 auto;padding:40px 24px 56px}}
h1{{font-weight:600;font-size:2rem;margin:0 0 6px}}p.sub{{margin:0 0 28px;color:var(--mut)}}
figure{{margin:0 0 36px}}figure img{{width:100%;height:auto;display:block;border-radius:10px;box-shadow:0 8px 28px rgba(58,42,28,.22)}}
figcaption{{color:var(--mut);font-size:.92rem;margin-top:10px}}
h2{{font-weight:600;font-size:1.3rem;margin:0 0 12px}}
ul{{list-style:none;margin:0 0 36px;padding:0;display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:14px}}
li{{display:flex;gap:14px;background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px}}
.sw{{flex:0 0 38px;height:38px;border-radius:50%;border:2px solid rgba(58,42,28,.35)}}
li p{{margin:2px 0 0;font-size:.92rem;color:var(--mut)}}li em{{font-style:normal;color:var(--mut);font-size:.85rem}}
footer{{color:var(--mut);font-size:.9rem;border-top:1px solid var(--line);padding-top:16px}}
</style></head><body><main>
<h1>{title} — Stitch Preview</h1>
<p class="sub">The same chart, stitched in a different decorative stitch for each region.</p>
<figure><img src="data:image/jpeg;base64,{main_b64}" alt="Finished needlepoint mockup of {title}">
<figcaption>Full piece, {size}.</figcaption></figure>
<figure><img src="data:image/jpeg;base64,{zoom_b64}" alt="3x close-up where crust, filling and cream meet">
<figcaption>Close-up at 3x (rows {zoom_box[0]+1}–{zoom_box[2]}, columns {zoom_box[1]+1}–{zoom_box[3]}), where the crust, filling and whipped cream meet.</figcaption></figure>
<h2>Stitch legend</h2><ul>{items}</ul>
<footer>Illustration of a possible finished piece, not a photo.</footer>
</main></body></html>"""
    open(path, "w").write(html)


# ------------------------------------ main -----------------------------------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cells"); ap.add_argument("name")
    ap.add_argument("--out-dir", default=None)
    ap.add_argument("--config"); ap.add_argument("--px", type=int, default=56)
    ap.add_argument("--zoom"); ap.add_argument("--title")
    a = ap.parse_args()
    load_config(a.config)
    cells_path = paths.cells_arg(a.cells)
    cells = np.load(cells_path)
    if not a.out_dir:
        a.out_dir = str(paths.qa_dir(paths.resolve_slug(a.cells))) if not a.cells.endswith(".npy") \
            else str(paths.scratch_dir() / "stitch_mockups")
    H, W, _ = cells.shape
    roles = segment(cells)
    comps = components(roles)
    L = Layout()
    layer_of = {"bare": 0, "scotch": 1, "basketweave": 1, "tent": 1, "french_knot": 2, "continental": 3}
    print(f"grid {W}x{H} cells")
    legend_roles = {}
    for role, comp in comps:
        stitch = STITCHES.get(role, "tent")
        info = lay_region(L, role, comp, cells, stitch, layer_of.get(stitch, 1))
        rgb = tuple(int(v) for v in cells[comp[0]])
        print(f"  {role:11s} comp size {len(comp):4d}  stitch={stitch:12s} {info if info else ''}")
        legend_roles.setdefault(role, [rgb, stitch, 0])[2] += len(comp)
    print("primitives:", {k: v for k, v in L.counts.items()})
    out = a.out_dir; os.makedirs(out, exist_ok=True)
    P = a.px
    img = render(L.prims, (-MARGIN, -MARGIN, W + MARGIN, H + MARGIN), P)
    png = os.path.join(out, f"{a.name}_stitched.png")
    Image.fromarray(img).save(png)
    print("wrote", png, img.shape)
    zb = tuple(int(v) for v in a.zoom.split(",")) if a.zoom else pick_zoom(roles)
    r0, c0, r1, c1 = zb
    zimg = render(L.prims, (c0, r0, c1, r1), P * 3)
    title = a.title or a.name.replace("_", " ").title()
    legend = []
    order = ["outline", "crust", "filling", "cream", "background"]
    for role in order + [r for r in legend_roles if r not in order]:
        if role not in legend_roles:
            continue
        rgb, stitch, n = legend_roles[role]
        nm, desc = STITCH_INFO.get(stitch, (stitch, ""))
        hexc = "#%02x%02x%02x" % tuple(int(v) for v in yarn_color(rgb, role)) if role != "background" else "#e8dcc0"
        where = {"outline": "dark-brown outline", "crust": "tan crust", "filling": "orange filling",
                 "cream": "whipped cream", "background": "background"}.get(role, role)
        legend.append((hexc, nm, f"· {where}", desc))
    build_html(os.path.join(out, f"{a.name}_stitch_preview.html"), title,
               b64(img, "JPEG", quality=90), b64(zimg, "JPEG", quality=90), legend, (r0, c0, r1, c1),
               f"{W} x {H} stitches")
    Image.fromarray(zimg).save(os.path.join(out, f"{a.name}_zoom3x.png"))
    print("zoom window", zb)


if __name__ == "__main__":
    main()
