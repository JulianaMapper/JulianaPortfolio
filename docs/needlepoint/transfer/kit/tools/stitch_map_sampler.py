"""Verdant Map stitch sampler (2026-10-17): a stitch sampler that looks like an aerial view over the Cotswolds.

    ~/.venvs/needlepoint/bin/python3 -m tools.stitch_map_sampler [--w 116 --h 100 --mesh 18 --fields 11 --seed 3]
        [--lanes] [--solid] [--grid 3x4] [--png "Verdant Map Sampler.png"] [--dump DIR]

W x H = the open canvas area in stitches (default 116 x 100 on 18 mesh; the measured open mesh is ~121 x 105 holes, so a small
margin for count error; rerun with other numbers any time). One run writes THREE layout variants (seeds SEED, SEED+1,
SEED+2) of the same idea plus the old boxes grid for reference, and ONE page, <qa>/verdant_map_options.html:
flat color + "as printed on the transfer" (stitch lines) for each, a legend, a toggle for two thin pale-gray lanes, and
the DMC shopping list. Design arrays (what the transfer paints), all H x W x 3 uint8 like the other _*_cells.npy:
  _verdant_map_cells.npy        variant 1 (her likely pick); with --lanes the gray lanes are baked in
  _verdant_map_lanes_cells.npy  variant 1 with the lanes;  _verdant_map_v2_cells.npy, _verdant_map_v3_cells.npy
  _verdant_map_a_cells.npy      layout 1 with ~14 fields (field 8 + its two largest neighbors cut once each), _verdant_map_b_cells.npy ~17 fields
  _sampler_boxes_cells.npy      the boxes grid;  _verdant_map_classes.npy = per-cell class of variant 1
                                (0 bare, 1 field, 2 hedge, 3 lane) so a later step can print stitch lines

The map: fields are irregular convex quadrilaterals made by recursive TILTED guillotine cuts (fixed seed), each cut
a slightly angled line (4-24 degrees off the axis) that splits the area about as the field counts ask; every field is at least
~12 stitches across (inscribed circle) with room for >= 2 full repeats of its stitch each way. Field boundaries are
HEDGEROWS: a continuous 1-stitch line of dark hedge green in plain tent stitch, 4-connected (a stepped line on the grid, no
diagonal-only joins). Each field = a different stitch from bg_stitches.STITCHES in ONE thread color; the stitch tile is
anchored to the canvas grid (0, 0) and clipped to the field. Every color is a REAL DMC number (pearl cotton #5 uses the same
numbers as floss; dmc_match.py's table + the extra greens/golds below, dE2000), painted in the npy with that DMC rgb.
Adjacent fields differ by dE2000 >= 10. Her owned threads (mesh-filtered) appear only as a secondary "you already have
something close" note, dE2000 <= 6, photo estimates. The npy holds a TONAL PAIR per field (the DMC color + a lighter
shade, the house tonal idea: one thread, the shade guides the stitch units); --solid writes the flat color instead.
"""
import argparse, base64, io, json, os, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage
from scipy.optimize import linear_sum_assignment
from tools import paths
# Where output goes: set in main() from --design SLUG (cells/, qa/, data/, source/ of that design) or --out-dir.
OUTD = {"cells": None, "qa": None, "data": None, "source": None}
from tools.bg_patterns import compose_background, render_with_lines, tonal_pair
from tools.bg_stitches import STITCHES, tile_rows
from tools.color_metrics import de2000_matrix, srgb_to_lab
from tools.dmc_match import DMC as DMC_REPO

MIN_R, MIN_AREA, MAX_AR, MIN_FILL = 6.0, 240, 3.2, .62     # field: inscribed radius >= 6 (>= 12 across), >= 240 stitches, bbox no longer than 3.2:1
INF, NEIGH_DE, TILT = 1e4, 10.0, (4, 24)    # neighbors differ by dE2000 >= 10; cut tilt range in degrees
OWN_DE = 6.0                                # "you already have something close" only at dE2000 <= 6
KIND_LABEL = {"iris_pearl": "Iris pearl cotton", "iris_floss": "Iris floss", "artiste_pearl": "Artiste pearl cotton"}
PRIORITY = ["iris_pearl", "artiste_pearl", "iris_floss"]           # she prefers pearl

# DMC colors the repo's table lacks (published RGB, same caveat as dmc_match.py: confirm on the color card). The repo does
# not record which numbers pearl cotton #5 is made in; these are all long-standing colors in both lines.
DMC_EXTRA = [("907", "Parrot Green Lt", (199, 230, 102)), ("906", "Parrot Green Med", (127, 179, 53)),
             ("905", "Parrot Green Dk", (98, 138, 40)), ("904", "Parrot Green VDk", (85, 120, 34)),
             ("703", "Chartreuse", (123, 181, 71)), ("702", "Kelly Green", (71, 167, 47)), ("701", "Green Lt", (63, 143, 41)),
             ("700", "Green Bright", (7, 115, 27)), ("699", "Green", (5, 101, 23)), ("3346", "Hunter Green", (64, 106, 58)),
             ("3345", "Hunter Green Dk", (27, 89, 21)), ("895", "Hunter Green VDk", (27, 83, 0)),
             ("987", "Forest Green Dk", (88, 113, 65)), ("3347", "Yellow Green Med", (113, 147, 92)),
             ("3819", "Moss Green Lt", (224, 232, 104)), ("472", "Avocado Green UltLt", (216, 228, 152)),
             ("580", "Moss Green Dk", (136, 141, 51)), ("912", "Emerald Green Lt", (27, 157, 107)),
             ("677", "Old Gold VLt", (245, 236, 203)), ("676", "Old Gold Lt", (229, 206, 151)),
             ("729", "Old Gold Med", (208, 165, 62)), ("3822", "Straw Lt", (246, 201, 128)),
             ("3821", "Straw", (243, 206, 117)), ("3045", "Yellow Beige Dk", (188, 150, 106)),
             ("3046", "Yellow Beige Med", (216, 188, 154)), ("738", "Tan VLt", (236, 204, 158))]
DMC = {n: (nm, rgb) for n, nm, rgb in DMC_REPO + [r for r in DMC_EXTRA if r[0] not in {x[0] for x in DMC_REPO}]}

# role, reference color read off the maker's Cotswolds photos, and the REAL DMC number chosen for it (nearest by dE2000 among
# the vivid greens that also keep each other apart; the reference dE is shown on the page). Close pairs (906/704, 704/907)
# are fine because no two neighboring fields may differ by less than dE2000 10.
FIELD_REF = [("bright grass", (112, 176, 46), "906"), ("spring green", (156, 204, 66), "704"), ("mid green", (80, 150, 44), "702"),
             ("deep green", (30, 112, 40), "700"), ("fresh lime", (198, 228, 96), "907"), ("meadow green", (96, 140, 44), "905")]
ACCENT_REF = [("gold wheat", (232, 206, 140), "676"), ("ploughed tan", (196, 160, 118), "3045")]   # at most one field each
HEDGE_REF, LANE_REF = ("hedgerow", (36, 74, 24), "895"), ("gray lane", (206, 206, 202), "415")

# texture families: the mix a good sampler wants (shares of the fields)
CAT = {k: "box" for k in ("scotch", "mosaic", "cushion", "mosaic_square", "double_scotch")}
CAT.update({k: "straight" for k in ("corduroy", "hungarian", "double_brick", "wicker")})
CATS = ("box", "diag", "straight")
SHARE = {"box": (0.25, 0.40), "diag": (0.30, 0.50), "straight": (0.20, 0.30)}
BYZ = {"byzantine", "byzantine_wide", "byzantine_4step", "byzantine_3", "byzantine_classic"}
# The stitch pool is FROZEN to what bg_stitches had on 2026-10-17 so layouts 1-3 and the boxes re-run identically even as
# bg_stitches grows. EXTRA_POOL = newer non-knot stitches (the maker: no French knots), used only by the finer-split variants A and B.
POOL = ['diagonal_cashmere', 'diagonal_scotch', 'corduroy', 'diagonal_milanese', 'woven_trellis', 'cushion', 'souffle',
        'byzantine_scotch', 'double_scotch', 'moorish', 'scotch', 'mosaic', 'diagonal_mosaic', 'byzantine', 'byzantine_wide',
        'byzantine_classic', 'byzantine_3', 'byzantine_4step', 'byzantine_scotch_classic', 'hungarian', 'double_brick', 'wicker',
        'brick', 'parisian', 'hungarian_ground', 'upright_gobelin', 'bargello_flame', 'mosaic_square']
EXTRA_POOL = ['smyrna_2', 'smyrna_4', 'rice_4', 'algerian_eye_2', 'algerian_eye_4', 'upright_cross']    # frozen too; --newest-stitches adds the rest
CAT.update({k: "cross" for k in ("smyrna_2", "smyrna_4", "rice_4", "algerian_eye_2", "algerian_eye_4", "upright_cross")})


def cat(k): return CAT.get(k, "diag")
def tsize(k): r = tile_rows(k); return len(r[0]), len(r)


# ---- threads: DMC (the core) and her owned ones (secondary) ----------------------------------------------------------
def owned_list(mesh):
    """Her owned SOLID threads usable on this mesh (Artiste = 18 only), photo estimates; same rules as post_edit_check.load_owned."""
    out = []
    for t in json.load(open(paths.threads_json())):
        kind = str(t.get("kind", ""))
        if t.get("hidden") or not t.get("rgb") or t.get("variegated") or "metallic" in kind or "variegated" in kind:
            continue
        if isinstance(t.get("mesh"), (list, tuple)) and mesh not in t["mesh"]:
            continue
        out.append(dict(id=t["id"], kind=kind, name=t.get("name") or "", rgb=tuple(t["rgb"])))
    return out


def make_color(role, name, ref, num, owned):
    """A palette color = a real DMC number (rgb from the table); note her closest owned thread if within dE2000 6."""
    c = dict(role=role, name=name, ref=ref, num=num, dname=DMC[num][0], rgb=tuple(DMC[num][1]),
             de_ref=float(de2000_matrix([ref], [DMC[num][1]])[0, 0]), own=None)
    if owned:
        Do = de2000_matrix([c["rgb"]], [t["rgb"] for t in owned])[0]
        ok = [(PRIORITY.index(t["kind"]) if t["kind"] in PRIORITY else 9, float(d), t) for t, d in zip(owned, Do) if d <= OWN_DE]
        if ok:
            _, d, t = min(ok, key=lambda r: (r[0], r[1])); c["own"] = dict(t, de=d)
    return c


def thread_str(c):
    return f'DMC {c["num"]} {c["dname"]}'


def palette(mesh):
    owned = owned_list(mesh)
    P = dict(fields=[make_color("field", n, r, k, owned) for n, r, k in FIELD_REF],
             accents=[make_color("accent", n, r, k, owned) for n, r, k in ACCENT_REF],
             extra=[make_color("field", "light grass", (123, 181, 71), "703", owned), make_color("field", "leaf green", (63, 143, 41), "701", owned)],
             hedge=make_color("hedge", HEDGE_REF[0], HEDGE_REF[1], HEDGE_REF[2], owned), lane=make_color("lane", LANE_REF[0], LANE_REF[1], LANE_REF[2], owned),
             )
    cols = P["fields"] + P["accents"]
    Dh = de2000_matrix([P["hedge"]["rgb"]], [c["rgb"] for c in cols])[0]       # hedges touch every field
    if Dh.min() < NEIGH_DE or len({c["num"] for c in cols}) < len(cols):
        sys.exit(f"hedge color too close to a field color (min dE2000 {Dh.min():.1f}) or a repeated DMC number")
    return P


# ---- fields: tilted guillotine on masks --------------------------------------------------------------------------------
def field_ok(M):
    if M.sum() < MIN_AREA or ndimage.distance_transform_edt(M).max() < MIN_R:
        return False
    ys, xs = np.nonzero(M); bw, bh = np.ptp(xs) + 1, np.ptp(ys) + 1
    return max(bw, bh) / min(bw, bh) <= MAX_AR and M.sum() >= MIN_FILL * bw * bh      # fill test: no triangles / thin wedges


def split(M, n, rng):
    """Cut mask M (a convex polygon's cells) into n fields with tilted lines. -> (fields, hedge masks) or None."""
    if n == 1:
        return ([M], [], None) if field_ok(M) else None
    ys, xs = np.nonzero(M); bw, bh = np.ptp(xs) + 1, np.ptp(ys) + 1
    yy, xx = np.mgrid[0:M.shape[0], 0:M.shape[1]]
    for _ in range(60):
        wide = rng.random() < min(.9, max(.1, .5 + .6 * (bw - bh) / (bw + bh)))     # cut across the longer side more often
        k = min(n - 1, max(1, int(round(n * rng.uniform(.35, .65)))))
        t = np.radians(rng.uniform(*TILT)) * rng.choice([-1, 1])
        ny, nx = (-np.sin(t), np.cos(t)) if wide else (np.cos(t), -np.sin(t))       # unit normal of the cut line
        s = ny * yy + nx * xx
        thr = np.quantile(s[M], min(.75, max(.25, k / n * rng.uniform(.75, 1.3))))
        hw = (abs(ny) + abs(nx)) / 2                                                # supercover: the cut is 4-connected
        A, B, Hm = M & (s < thr - hw), M & (s > thr + hw), M & (np.abs(s - thr) <= hw)
        if not (A.any() and B.any() and field_ok_hint(A, k) and field_ok_hint(B, n - k)):
            continue
        ra = split(A, k, rng)
        if ra is None: continue
        rb = split(B, n - k, rng)
        if rb is None: continue
        # the cut in NORMALIZED form (a*u + b*v = c with u = x/W, v = y/H) so layout1.json can be re-rasterized at any size;
        # ny/nx/thr are the pixel-space values at this size, used to reproduce this exact size bit for bit
        cut = dict(a=float(nx * M.shape[1]), b=float(ny * M.shape[0]), c=float(thr), ny=float(ny), nx=float(nx), thr=float(thr),
                   W0=int(M.shape[1]), H0=int(M.shape[0]))
        return ra[0] + rb[0], [Hm] + ra[1] + rb[1], dict(cut=cut, A=ra[2], B=rb[2])
    return None


def field_ok_hint(M, n): return M.sum() >= n * MIN_AREA


def neighbors(fields, reach=3):
    n = len(fields); adj = [set() for _ in fields]
    grown = [ndimage.binary_dilation(M, structure=np.ones((3, 3), bool), iterations=reach) for M in fields]
    for i in range(n):
        for j in range(i + 1, n):
            if (grown[i] & fields[j]).any(): adj[i].add(j); adj[j].add(i)
    return adj


# ---- stitches ------------------------------------------------------------------------------------------------------
_fit = {}
def fits(M, key, k):
    """room for >= 2 full repeats each way: an axis-aligned 2x2-repeat block fits inside the field."""
    tw, th = tsize(k)
    key = hash(M.tobytes())                                    # one entry per distinct field shape
    if (key, k) not in _fit:
        _fit[key, k] = bool(ndimage.binary_erosion(M, structure=np.ones((2 * th, 2 * tw), bool), border_value=0).any())
    return _fit[key, k]


def mix_penalty(picks):
    n = len(picks); pen = 0.0
    for c in CATS:
        m = sum(cat(k) == c for k in picks); lo, hi = SHARE[c]
        pen += 3 * (max(0, int(np.ceil(lo * n)) - m) + max(0, m - int(np.floor(hi * n + .5))))
    return pen + 4 * max(0, sum(k in BYZ for k in picks) - 1)


def assign(fields, tag, rng, tries=400):
    C = np.full((len(fields), len(POOL)), INF)
    for i, M in enumerate(fields):
        ys, xs = np.nonzero(M); bw, bh = np.ptp(xs) + 1, np.ptp(ys) + 1
        for j, k in enumerate(POOL):
            if STITCHES[k]["mini"].startswith("too big") or not fits(M, (tag, i), k):
                continue
            tw, th = tsize(k)
            C[i, j] = .05 * max(0, max(bw // tw, bh // th) - 10) + (.4 if STITCHES[k]["mini"] == "OK" else 0)
    best = (INF * 10, None)
    for _ in range(tries):
        r, c = linear_sum_assignment(C + rng.uniform(0, .8, C.shape))
        cost = C[r, c].sum()
        if cost >= INF: continue
        picks = [POOL[j] for j in c]; cost += mix_penalty(picks)
        if cost < best[0]: best = (cost, picks)
    return best[1]


def assign_more(fields, fixed_picks, pool, rng, tries=800, pale=None):
    """Stitches for NEW fields next to fields whose stitch is already fixed. Every new field gets a different stitch if the pool
    allows; a stitch already used (by a fixed field or twice among the new ones) costs 6, so reuse is the fewest possible."""
    cols = list(pool) + list(pool); used = set(fixed_picks)
    C = np.full((len(fields), len(cols)), INF)
    for i, M in enumerate(fields):
        ys, xs = np.nonzero(M); bw, bh = np.ptp(xs) + 1, np.ptp(ys) + 1
        for j, k in enumerate(cols):
            if STITCHES[k]["mini"].startswith("too big") or not fits(M, None, k): continue
            if pale and pale[i] and CAT.get(k) == "cross": continue   # thin cross/eyelet lines vanish on a pale thread (907, 704, 676)
            tw, th = tsize(k)
            C[i, j] = (.05 * max(0, max(bw // tw, bh // th) - 10) + (.4 if STITCHES[k]["mini"] == "OK" else 0)
                       + (6 if j >= len(pool) else 0) + (6 if k in used else 0))
    best = (INF * 10, None)
    for _ in range(tries):
        r, c = linear_sum_assignment(C + rng.uniform(0, .8, C.shape))
        cost = C[r, c].sum()
        if cost >= INF: continue
        picks = [cols[j] for j in c]; cost += mix_penalty(list(fixed_picks) + picks)
        if cost < best[0]: best = (cost, picks)
    return best[1]


def color_fields(adj, P, rng, fixed=None, prefer=None, acc_cap=1, extra=False):
    """DSATUR: every neighbor pair differs by dE2000 >= 10; each accent (gold, tan) used at most once; greens least-used first."""
    greens = P["fields"] + (P["extra"] if extra else [])
    cols = greens + P["accents"]; nc = len(cols)
    D = de2000_matrix([c["rgb"] for c in cols], [c["rgb"] for c in cols])
    ok = (D >= NEIGH_DE) | np.eye(nc, dtype=bool) * False
    n = len(adj); col = [-1] * n; used = [0] * nc; cap = [99] * len(greens) + [acc_cap] * len(P["accents"])
    nums = [c["num"] for c in cols]
    for i, c in (fixed or {}).items():                             # fields that keep their layout-1 color
        col[i] = nums.index(c["num"]); used[col[i]] += 1
    for i, c in (prefer or {}).items():                            # the bigger half of a split takes its parent's color first
        pc = nums.index(c["num"])
        if used[pc] < cap[pc] and all(col[j] < 0 or ok[pc, col[j]] for j in adj[i]): col[i] = pc; used[pc] += 1
    while -1 in col:
        i = max((i for i in range(n) if col[i] < 0), key=lambda i: (len({col[j] for j in adj[i] if col[j] >= 0}), len(adj[i]), rng.random()))
        free = [c for c in range(nc) if used[c] < cap[c] and all(col[j] < 0 or ok[c, col[j]] for j in adj[i])]
        if not free: return None
        col[i] = min(free, key=lambda c: (used[c], rng.random())); used[col[i]] += 1
    return [cols[c] for c in col]


# ---- lanes ----------------------------------------------------------------------------------------------------------
def path(pts):
    cells, prev = [], None
    for (y0, x0), (y1, x1) in zip(pts[:-1], pts[1:]):
        n = int(max(abs(y1 - y0), abs(x1 - x0))) * 2 + 2
        for t in np.linspace(0, 1, n):
            c = (int(round(y0 + (y1 - y0) * t)), int(round(x0 + (x1 - x0) * t)))
            if c == prev: continue
            if prev and c[0] != prev[0] and c[1] != prev[1]: cells.append((prev[0], c[1]))     # corner cell: keep it 4-connected
            cells.append(c); prev = c
    return cells


def lane_mask(W, H, rng):
    """Two thin lanes (1 stitch) crossing the map, one roughly left-right, one roughly top-bottom, each with one gentle bend."""
    m = np.zeros((H, W), bool)
    a = [(rng.uniform(.2, .4) * H, 0), (rng.uniform(.3, .7) * H, W * rng.uniform(.4, .6)), (rng.uniform(.55, .8) * H, W - 1)]
    b = [(0, rng.uniform(.25, .45) * W), (H * rng.uniform(.4, .6), rng.uniform(.3, .7) * W), (H - 1, rng.uniform(.55, .8) * W)]
    for pts in (a, b):
        for y, x in path(pts):
            if 0 <= y < H and 0 <= x < W: m[y, x] = True
    return m


def refine(plan, nums, P, seed, label):
    """Split the layout-1 fields numbered `nums` once each with an angled cut, keeping every other field, boundary, stitch and
    color as is. New fields get different stitches (fewest reuses) from the frozen pool + the newer non-knot stitches; the bigger
    half of each split keeps its parent's color. Returns (plan, notes)."""
    global MIN_R, MIN_FILL
    order = field_order(plan); idxs = [order[n - 1] for n in nums]; notes = []; cuts = {}
    for n, i in zip(nums, idxs):
        M = plan["fields"][i]; got = None
        for min_r, fill in ((6.0, .62), (6.0, .5), (5.0, .5)):     # last two tiers relax the shape rules only if no clean cut exists
            MIN_R, MIN_FILL = min_r, fill
            for k in range(400):
                got = split(M, 2, np.random.default_rng(seed * 1000 + i * 37 + k))
                if got: break
            if got:
                if (min_r, fill) != (6.0, .62):
                    notes.append(f"field {n}: relaxed the shape test (" + ("inscribed width 10 instead of 12, " if min_r < 6 else "") + f"fill {fill:g} instead of .62) to fit a cut")
                break
        MIN_R, MIN_FILL = 6.0, .62
        if got: cuts[i] = got
        else: notes.append(f"field {n}: no legal cut found, left whole")
    keep = [i for i in range(len(plan["fields"])) if i not in cuts]
    fields = [plan["fields"][i] for i in keep]; hedge = plan["hedge"].copy()
    fixed = {j: plan["cols"][i] for j, i in enumerate(keep)}; prefer_pos = {}
    for i, got in cuts.items():
        (A, B), hm = got[0], got[1][0]; hedge |= hm
        big, small = (A, B) if A.sum() >= B.sum() else (B, A)
        fields += [big, small]; prefer_pos[len(fields) - 2] = plan["cols"][i]
    nk, nf = len(keep), len(fields); new = [False] * nk + [True] * (nf - nk)
    picks = [plan["picks"][i] for i in keep] + [None] * (nf - nk); mirror = [plan["mirror"][i] for i in keep] + [False] * (nf - nk)
    cols = None
    import itertools
    keys = list(prefer_pos); tries = []                           # prefer the parent's color for as many bigger halves as possible
    for drop in range(len(keys) + 1):
        tries += [({k: prefer_pos[k] for k in keys if k not in dr}, 1, len(dr)) for dr in itertools.combinations(keys, drop)]
    # keep same-ish colors at least 6 stitches apart if possible (not just across a hedge); relax to 5, then 4 (= touching across a hedge junction)
    for reach, pref, cap, dropped in [(r, *t) for r in (6, 5, 4) for t in tries] + [(4, {}, 2, len(keys))]:
        adj = neighbors(fields, reach=reach)
        for t in range(40):
            cols = color_fields(adj, P, np.random.default_rng(seed + t), fixed=fixed, prefer=pref, acc_cap=cap, extra=True)
            if cols: break
        if cols:
            if reach < 6: notes.append(f"colors: same-ish colors kept {reach}+ stitches apart (not 6) so the map still colors with one gold and one tan")
            if dropped: notes.append(f"colors: {len(keys) - dropped} of {len(keys)} split fields kept their parent's color on the bigger half")
            if cap == 2: notes.append("a second gold/tan field was allowed (never adjacent)")
            break
    if not cols: sys.exit(f"{label}: could not color the new fields")
    rng = np.random.default_rng(seed); free = list(range(nk, nf))
    newp = assign_more([fields[i] for i in free], picks[:nk], POOL + EXTRA_POOL, np.random.default_rng(seed), pale=[srgb_to_lab(cols[i]["rgb"])[0] > 74 for i in free]) if free else []
    if free and not newp: sys.exit(f"{label}: no stitches fit the new fields")
    for i, k in zip(free, newp): picks[i] = k; mirror[i] = bool(rng.random() < .5) and cat(k) == "diag"
    reused = sorted({k for k in picks if picks.count(k) > 1})
    if reused: notes.append("stitches used more than once: " + ", ".join(f"{STITCHES[k]['label']} x{picks.count(k)}" for k in reused))
    new_plan = dict(plan, fields=fields, hedge=hedge, picks=picks, cols=cols, mirror=mirror, new=new)
    return new_plan, notes


# ---- best stitch for each field's shape (2026-10-17) -------------------------------------------------------------------
# Every field x stitch pair gets four 0..1 sub-scores; total = 100 * weighted sum. Boundaries, hedges and colors never change.
W_FIT = dict(direction=.35, compensation=.30, scale=.20, readability=.15)
DIRS8 = [(0, 1), (1, 2), (1, 1), (2, 1), (1, 0), (2, -1), (1, -1), (1, -2)]            # (dy, dx); angles in image coords (y down)
ANG8 = [float(np.degrees(np.arctan2(dy, dx)) % 180) for dy, dx in DIRS8]                  # 0 horiz, 45 "\\", 90 vertical, 135 "/"
_sd, _tex, _geo = {}, {}, {}


def angdiff(a, b):
    d = abs(a - b) % 180
    return min(d, 180 - d)


def stitch_dir(k):
    """Dominant direction of a stitch's TILE geometry: the angle (0..180, image coords) along which same-class cells run longest,
    or None (direction-neutral: boxes, checkers, crosses, eyelets) when no direction beats the others by 20%. Upright stitches
    (every class slanted "|") with no geometric direction count as vertical."""
    if k in _sd: return _sd[k]
    st = STITCHES[k]; rows = tile_rows(k); t = np.array([[ord(c) for c in r] for r in rows]); th, tw = t.shape
    kinds = set((st.get("kind") or {}).values())
    if kinds & {"smyrna", "rice", "eyelet", "cross", "knot"} and k not in ("mosaic_square",):
        _sd[k] = None; return None
    r = []
    for dy, dx in DIRS8:
        tot, cap = 0, 3 * max(th, tw)
        for y in range(th):
            for x in range(tw):
                n = 1
                for sg in (1, -1):
                    yy, xx = y, x
                    for _ in range(cap):
                        yy, xx = (yy + sg * dy) % th, (xx + sg * dx) % tw
                        if t[yy, xx] != t[y, x]: break
                        n += 1
                tot += n
        r.append(tot / (th * tw))
    r = np.array(r); b = int(r.argmax())
    far = [i for i in range(8) if angdiff(ANG8[i], ANG8[b]) >= 30]
    out = ANG8[b] if r[b] / max(r[i] for i in far) >= 1.2 else None
    slants = set((st.get("slant") or {}).values())
    if out is None and slants == {"|"}: out = 90.0
    _sd[k] = out; return out


def stitch_texture(k):
    """0..1 busyness (rank among the pool): how often neighboring cells of the tile differ, + a bump for cross/eyelet kinds."""
    if not _tex:
        raw = {}
        for q in POOL + EXTRA_POOL:
            rows = tile_rows(q); t = np.array([[ord(c) for c in r] for r in rows])
            d = (t != np.roll(t, 1, 0)).mean() + (t != np.roll(t, 1, 1)).mean()
            raw[q] = d + (.5 if CAT.get(q) == "cross" else 0)
        order = sorted(raw, key=raw.get)
        for i, q in enumerate(order): _tex[q] = i / (len(order) - 1)
    return _tex[k]


def field_geom(M):
    key = hash(M.tobytes())
    if key in _geo: return _geo[key]
    from scipy.spatial import ConvexHull
    ys, xs = np.nonzero(M); H, W = M.shape; pts = np.c_[xs, ys].astype(float)
    ev, evec = np.linalg.eigh(np.cov(pts.T)); axis = float(np.degrees(np.arctan2(evec[1, 1], evec[0, 1])) % 180)
    elong = float(np.sqrt(ev[1] / max(ev[0], 1e-9)))
    edge, best_len = axis, 0
    try:
        hv = pts[ConvexHull(pts).vertices]
        for a, b in zip(hv, np.roll(hv, -1, 0)):
            if (a[0] == b[0] == 0) or (a[0] == b[0] == W - 1) or (a[1] == b[1] == 0) or (a[1] == b[1] == H - 1): continue   # canvas edge, not a hedge
            L = float(np.hypot(*(b - a)))
            if L > best_len: best_len, edge = L, float(np.degrees(np.arctan2(b[1] - a[1], b[0] - a[0])) % 180)
    except Exception:
        pass
    d = ndimage.distance_transform_edt(np.pad(M, 1)).max()
    _geo[key] = dict(elong=elong, edge=edge, axis=axis, diam=float(2 * d), area=int(M.sum()), ys=ys, xs=xs)
    return _geo[key]


def lstar(rgb): return float(srgb_to_lab(rgb)[0])


def score_pair(M, k, rgb, mirror=None):
    """-> dict(total 0..100, sub-scores, facts). mirror=None picks the better of the stitch and its mirror image."""
    g = field_geom(M); tw, th = tsize(k); th_ = stitch_dir(k)
    s_ = min(1.0, max(0.0, (g["elong"] - 1.1) / .7))                    # how much direction matters: 0 squarish .. 1 clearly elongated
    if th_ is None:
        d_sc, diff, mir = (1 - s_) * 1.0 + s_ * .4, None, False
    else:
        opts = [(angdiff(th_, g["edge"]), False), (angdiff(180 - th_, g["edge"]), True)]
        if mirror is not None: opts = [o for o in opts if o[1] == mirror] or opts
        diff, mir = min(opts)
        d_sc = (1 - s_) * .55 + s_ * float(np.cos(np.radians(diff)) ** 2)
    uid = (g["ys"] // th) * 4096 + g["xs"] // tw
    u, inv, cnt = np.unique(uid, return_inverse=True, return_counts=True)
    frac = float(cnt[inv].__lt__(tw * th).mean())                       # cells whose repeat unit is cut by a hedge or the canvas edge
    c_sc = 1 - frac
    r = g["diam"] / max(tw, th)                                          # repeats across the field's widest inscribed circle
    sc_sc = 1.0 if 3 <= r <= 8 else (max(0.0, r - 2) if r < 3 else max(0.0, 1 - (r - 8) / 8))
    L = lstar(rgb); dark = min(1.0, max(0.0, (55 - L) / 20)); pale = min(1.0, max(0.0, (L - 70) / 10))
    tex = stitch_texture(k); thin = CAT.get(k) == "cross"
    r_sc = max(0.0, 1 - .9 * tex * dark - (.35 + .55 * pale if thin else 0))     # hairline cross/eyelet stitches print faint: always a bit, pale threads a lot
    sub = dict(direction=d_sc, compensation=c_sc, scale=sc_sc, readability=r_sc)
    total = 100 * sum(W_FIT[n] * v for n, v in sub.items())
    return dict(total=total, sub=sub, mirror=mir, diff=diff, frac=frac, r=r, dark=dark, pale=pale, tex=tex, thin=thin,
                elong=g["elong"], edge=g["edge"], sdir=th_)


def orient_name(a):
    a %= 180
    return "horizontal" if a < 22.5 or a >= 157.5 else "vertical" if 67.5 <= a < 112.5 else "diagonal \\" if a < 67.5 else "diagonal /"


def reason(k, sc):
    lab = STITCHES[k]["label"].split(" (")[0]; parts = []
    if sc["sdir"] is None:
        parts.append("compact, squarish field suits a direction-neutral stitch" if sc["elong"] < 1.3 else
                     f"direction-neutral stitch, so the {orient_name(sc['edge'])} long edge dictates nothing")
    elif sc["diff"] <= 25:
        parts.append(f"{orient_name(sc['sdir'] if not sc['mirror'] else 180 - sc['sdir'])} rows run with the field's {orient_name(sc['edge'])} long edge")
    else:
        parts.append(f"{orient_name(sc['sdir'] if not sc['mirror'] else 180 - sc['sdir'])} rows only roughly follow the {orient_name(sc['edge'])} edge" if sc["elong"] >= 1.3
                     else "squarish field, so row direction matters little")
    parts.append(f"{round(100 * sc['frac'])}% of cells in partial units" if sc["frac"] <= .4 else f"{round(100 * sc['frac'])}% partial units (hard to avoid here)")
    parts.append(f"about {sc['r']:.0f} repeats across")
    if sc["dark"] > .4 and sc["tex"] < .5: parts.append("calm texture reads well on a dark green")
    if sc["dark"] > .4 and sc["tex"] >= .75: parts.append("busy texture on a dark green may get lost")
    return f"{lab}: " + "; ".join(parts[:3] + parts[3:4]) + "."


def fit_plan(plan, pool):
    """Optimal one-stitch-per-field assignment (Hungarian) on the 100 - total cost; boundaries, hedges and colors stay fixed.
    The Byzantine family shares one column (at most one Byzantine per layout, as before). -> (new plan, rows)"""
    F = plan["fields"]; n = len(F); cols = [k for k in pool if k not in BYZ] + ["BYZ*"]; S = {}
    cur = [score_pair(F[i], plan["picks"][i], plan["cols"][i]["rgb"], plan["mirror"][i]) for i in range(n)]
    best = np.full((n, len(cols)), INF); pick = {}
    for i in range(n):
        for j, k in enumerate(cols):
            members = [q for q in pool if q in BYZ] if k == "BYZ*" else [k]
            for q in members:
                if STITCHES[q]["mini"].startswith("too big") or not fits(F[i], None, q): continue
                sc = score_pair(F[i], q, plan["cols"][i]["rgb"])
                cost = 100 - sc["total"] + (.5 if sc["thin"] else 0) - (.01 if q == plan["picks"][i] else 0)    # tie-breaks: hairline stitches last, keep the current stitch
                if cost < best[i, j]: best[i, j] = cost; pick[i, j] = (q, sc)
    r, c = linear_sum_assignment(best)
    assert best[r, c].max() < INF, "a field has no feasible stitch"
    picks, mirror, fit = [None] * n, [False] * n, [None] * n
    for i, j in zip(r, c):
        q, sc = pick[i, j]; picks[i], mirror[i], fit[i] = q, sc["mirror"], sc
    return dict(plan, picks=picks, mirror=mirror), cur, fit


# ---- layout1.json: re-fit layout 1 to any canvas size or open-area mask ------------------------------------------------------


def save_layout(plan, fit, path=None):
    path = path or os.path.join(OUTD["data"], "layout1.json")
    """Layout 1's cut tree in normalized coordinates + each field's DMC color (field index = DFS order of the tree = plan order)."""
    doc = dict(format=1, note="Verdant Map layout 1. Each cut is a line a*u + b*v = c in normalized coordinates (u = x/W, v = y/H of the open "
                              "area's bounding box) with a hedge band of half-width (|a|/W + |b|/H)/2 in the 'distance' s = a*x/W + b*y/H; fields are the "
                              "leaves, in order. ny/nx/thr/W0/H0 reproduce the base size exactly.",
               base=dict(W=plan["W"], H=plan["H"], seed=plan["seed"], fields=len(plan["fields"])), tree=plan["tree"],
               colors=[c["num"] for c in plan["cols"]], picks_current=list(plan["picks"]), mirror_current=[bool(m) for m in plan["mirror"]],
               picks_fit=list(fit["picks"]), mirror_fit=[bool(m) for m in fit["mirror"]],
               hedge="895", tonal_lift=None)
    json.dump(doc, open(path, "w"), indent=1)
    return path


def rasterize_layout(tree, W, H, region=None, base=None):
    """Re-draw the cut tree on a W x H grid (restricted to `region` if given). Returns (field masks in leaf order, hedge mask).
    The grid is normalized to the region's bounding box, so a different aspect just stretches the map."""
    region = np.ones((H, W), bool) if region is None else region
    ys, xs = np.nonzero(region); x0, y0, bw, bh = int(xs.min()), int(ys.min()), int(np.ptp(xs) + 1), int(np.ptp(ys) + 1)
    yy, xx = np.mgrid[0:H, 0:W]; hedge = np.zeros((H, W), bool)
    exact = base is not None and (W, H) == (base["W"], base["H"]) and (x0, y0, bw, bh) == (0, 0, W, H)
    def go(node, M):
        if node is None: return [M]
        c = node["cut"]
        if exact: s, thr, hw = c["ny"] * yy + c["nx"] * xx, c["thr"], (abs(c["ny"]) + abs(c["nx"])) / 2      # bit-for-bit at the base size
        else: s, thr, hw = c["a"] * ((xx - x0) / bw) + c["b"] * ((yy - y0) / bh), c["c"], (abs(c["a"]) / bw + abs(c["b"]) / bh) / 2
        A, B, Hm = M & (s < thr - hw), M & (s > thr + hw), M & (np.abs(s - thr) <= hw)
        hedge[Hm] = True
        return go(node["A"], A) + go(node["B"], B)
    return go(tree, region), hedge


def refit_layout(path, W, H, mask, P, tonal, lift, solid_out):
    """layout1.json -> new size / mask: same cuts, same DMC color per field, hedges redrawn (4-connected), then fit_plan re-picks the
    best stitch for each reshaped field. Returns (fit plan, design dict, report lines)."""
    lay = json.load(open(path)); base = lay["base"]
    if mask is not None: H, W = mask.shape
    fields, hedge = rasterize_layout(lay["tree"], W, H, mask, base)
    byn = {c["num"]: c for c in P["fields"] + P["extra"] + P["accents"]}
    cols = [byn[n] for n in lay["colors"]]
    plan = dict(W=W, H=H, fields=fields, hedge=hedge, picks=lay["picks_current"], cols=cols, mirror=lay["mirror_current"],
                lane=lane_mask(W, H, np.random.default_rng(base["seed"])), seed=base["seed"], P=P)
    rep = []
    region = np.ones((H, W), bool) if mask is None else mask
    order = field_order(plan); num = {i: n + 1 for n, i in enumerate(order)}
    for i, M in enumerate(fields):                                 # the size rules, after rescaling
        why = []
        ys, xs = np.nonzero(M)
        if M.sum() < MIN_AREA: why.append(f"area {int(M.sum())} < {MIN_AREA}")
        d = ndimage.distance_transform_edt(np.pad(M, 1)).max()
        if d < MIN_R: why.append(f"inscribed width {2 * d:.1f} < 12")
        bw, bh = np.ptp(xs) + 1, np.ptp(ys) + 1
        if max(bw, bh) / min(bw, bh) > MAX_AR: why.append(f"aspect {max(bw, bh) / min(bw, bh):.1f}:1 > {MAX_AR}")
        if M.sum() < MIN_FILL * bw * bh: why.append(f"fill {M.sum() / (bw * bh):.2f} < {MIN_FILL} (wedge)")
        if why: rep.append(f"field {num[i]} ({cols[i]['num']}): " + "; ".join(why))
    cov = (np.any(fields, axis=0) | hedge) | ~region
    if not cov.all(): rep.append(f"{int((~cov).sum())} open cells belong to no field or hedge")
    comps = ndimage.label(hedge)[1]
    rep.append(f"hedge: {int(hedge.sum())} cells, {comps} connected piece(s)" + ("" if comps == 1 else " (a mask can cut it into several)"))
    adj = neighbors(fields, reach=4)
    lo = min([float(de2000_matrix([cols[i]["rgb"]], [cols[j]["rgb"]])[0, 0]) for i in range(len(fields)) for j in adj[i]] or [99])
    rep.append(f"nearest neighbors by color: dE2000 >= {lo:.1f}" + ("" if lo >= NEIGH_DE else "  <-- TOO CLOSE: two same-ish colors now touch"))
    try:
        fp, cur, fit = fit_plan(plan, POOL + EXTRA_POOL)
    except AssertionError:
        rep.append("no feasible stitch for at least one field (too small for 2 repeats): fix the size rules first"); return None, None, rep
    des = render_plan(fp, False, not solid_out, lift)
    des["fit"] = fit; des["order"] = order; des["num"] = num; des["fp"] = fp
    rep.append(f"best-fit mean score {np.mean([f['total'] for f in fit]):.1f} (was {np.mean([c['total'] for c in cur]):.1f} with layout 1's current stitches)")
    return fp, des, rep


def write_sidecar(stem, plan, mesh):
    """Field-id grid + stitch/color list that a per-field stitch-line printer (build_transfer.py, not yet extended) would read."""
    H, W = plan["H"], plan["W"]; ids = np.zeros((H, W), np.int16); ids[plan["hedge"]] = -1
    order = field_order(plan); fl = []
    for n, i in enumerate(order, 1):
        ids[plan["fields"][i]] = n; c = plan["cols"][i]
        fl.append(dict(id=n, stitch=plan["picks"][i], label=STITCHES[plan["picks"][i]]["label"], mirror=bool(plan["mirror"][i]), dmc=c["num"],
                       rgb=list(c["rgb"]), origin=[0, 0]))
    np.save(stem + "_fields.npy", ids)
    json.dump(dict(W=W, H=H, mesh=mesh, note="field_id grid: 0 bare, -1 hedge (tent), k = field k; stitch tiles are anchored at cell (0, 0) of the design",
                   hedge=dict(dmc=plan["P"]["hedge"]["num"], rgb=list(plan["P"]["hedge"]["rgb"])), fields=fl), open(stem + "_fields.json", "w"), indent=1)


# ---- one variant ------------------------------------------------------------------------------------------------------
def make_plan(W, H, n, seed, P):
    """Layout + stitches + colors for one seed (the same plan renders with or without the lanes)."""
    rng = np.random.default_rng(seed); full = np.ones((H, W), bool)
    for _ in range(300):
        r = split(full, n, rng)
        if r is None: continue
        fields, hedges, tree = r
        picks = assign(fields, seed, np.random.default_rng(seed))
        cols = color_fields(neighbors(fields), P, np.random.default_rng(seed))
        if picks and cols:
            break
    else:
        sys.exit(f"could not fit {n} fields into {W} x {H}; try fewer --fields")
    return dict(W=W, H=H, fields=fields, hedge=np.any(hedges, axis=0), picks=picks, cols=cols, lane=lane_mask(W, H, rng), tree=tree,
                mirror=[bool(rng.random() < .5) and cat(k) == "diag" for k in picks], seed=seed, P=P)


def field_order(plan):
    """field numbers 1..n = reading order (rows of 12 stitches, then left to right); returns plan indices in number order."""
    return sorted(range(len(plan["fields"])), key=lambda i: tuple(int(v) for v in (np.nonzero(plan["fields"][i])[0].mean() // 12, np.nonzero(plan["fields"][i])[1].mean())))


def render_plan(plan, lanes, tonal, lift, sep=None):
    """-> dict(cells = flat design (tonal pair per field), solid = one color per field, cls, parcels)
    cls: 0 bare, 1 field, 2 hedge, 3 lane. (The boxes grid uses the hedge line as its separator too.)"""
    P, W, H = plan["P"], plan["W"], plan["H"]
    cells = np.full((H, W, 3), 255, np.uint8); solid = cells.copy(); cls = np.zeros((H, W), np.uint8)
    hedge = plan["hedge"]
    lane = plan["lane"] if lanes else np.zeros((H, W), bool)
    blank = np.full((1, 1, 3), 255, np.uint8); parcels = []
    for num, i in enumerate(field_order(plan), 1):
        M = plan["fields"][i] & ~lane; k = plan["picks"][i]; c = plan["cols"][i]
        ys, xs = np.nonzero(plan["fields"][i]); y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
        spec = {"shape": "rect", "pattern": "stitch", "stitch": k, "origin": (-y0, -x0), "mirror": plan["mirror"][i], "fill_enclosed": True}
        pal = tonal_pair(c["rgb"], lift) if tonal else [c["rgb"]]
        c1, _ = compose_background(blank, dict(spec, colors=pal), x1 - x0, y1 - y0)
        c2, _ = compose_background(blank, dict(spec, colors=[c["rgb"]]), x1 - x0, y1 - y0)
        m = M[y0:y1, x0:x1]
        cells[y0:y1, x0:x1][m] = c1[m]; solid[y0:y1, x0:x1][m] = c2[m]; cls[y0:y1, x0:x1][m] = 1
        d = ndimage.distance_transform_edt(np.pad(M, 1))[1:-1, 1:-1]; by, bx = np.unravel_index(d.argmax(), d.shape)
        parcels.append(dict(num=num, stitch=k, color=c, spec=dict(spec, colors=[c["rgb"]]), crop=(x0, y0, x1, y1), mask=m, badge=(int(bx), int(by)),
                            n=int(M.sum()), bbox=(int(x1 - x0), int(y1 - y0)), mirror=plan["mirror"][i],
                            new=bool(plan.get("new", [False] * len(plan["fields"]))[i])))
    for mask, col, cl in ((hedge, P["hedge"], 2), (lane, P["lane"], 3)):
        cells[mask] = solid[mask] = col["rgb"]; cls[mask] = cl
    return dict(cells=cells, solid=solid, cls=cls, parcels=parcels)


def grid_png(cells, px, grid=(228, 228, 228)):
    h, w = cells.shape[:2]
    im = Image.fromarray(cells).resize((w * px, h * px), Image.NEAREST); d = ImageDraw.Draw(im)
    for x in range(0, w * px + 1, px): d.line([x, 0, x, h * px], fill=grid)
    for y in range(0, h * px + 1, px): d.line([0, y, w * px, y], fill=grid)
    return im


def font(sz):
    for p in ("/System/Library/Fonts/Helvetica.ttc", "/System/Library/Fonts/Supplemental/Arial Bold.ttf"):
        try: return ImageFont.truetype(p, sz)
        except OSError: pass
    return ImageFont.load_default()


def flat_view(des, px):
    im = grid_png(des["cells"], px); d = ImageDraw.Draw(im); f = font(int(px * 1.5)); r = int(px * 1.25)
    for p in des["parcels"]:
        cx, cy = (p["badge"][0] + .5) * px, (p["badge"][1] + .5) * px
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(255, 255, 255), outline=(60, 60, 60))
        d.text((cx, cy), str(p["num"]), fill=(30, 30, 30), font=f, anchor="mm")
    return im


def lines_view(des, px):
    im = grid_png(des["solid"], px)
    for p in des["parcels"]:
        x0, y0, x1, y1 = p["crop"]
        tile = render_with_lines(des["solid"][y0:y1, x0:x1], p["spec"], p["mask"], px=px)
        m = Image.fromarray(p["mask"].astype(np.uint8) * 255).resize(((x1 - x0) * px, (y1 - y0) * px), Image.NEAREST)
        im.paste(tile, (x0 * px, y0 * px), m)
    return im


def uri(im):
    b = io.BytesIO(); im.save(b, "PNG", optimize=True); return base64.b64encode(b.getvalue()).decode()


# ---- boxes (the fallback, kept for reference) --------------------------------------------------------------------------
def make_boxes(W, H, grid, seed, P):
    best = None
    cands = [grid] if grid else [(c, r) for c in range(2, 7) for r in range(2, 7) if 10 <= c * r <= 15]
    for c, r in cands:
        ws, hs = (W - (c - 1)) // c, (H - (r - 1)) // r
        if min(ws, hs) < 12: continue
        xw = [ws + (i < (W - (c - 1)) % c) for i in range(c)]; yh = [hs + (i < (H - (r - 1)) % r) for i in range(r)]
        xs = np.cumsum([0] + [a + 1 for a in xw]); ys = np.cumsum([0] + [a + 1 for a in yh])
        fields = []
        for j in range(r):
            for i in range(c):
                M = np.zeros((H, W), bool); M[ys[j]:ys[j] + yh[j], xs[i]:xs[i] + xw[i]] = True; fields.append(M)
        picks = assign(fields, ("box", c, r), np.random.default_rng(seed), 200)
        if not picks: continue
        ar = abs(np.log(max(xw) / max(yh)))
        total = mix_penalty(picks) + .8 * ar + .3 * ((W - (c - 1)) % c > 0) + .3 * ((H - (r - 1)) % r > 0) + .4 * abs(c * r - 12)
        if best is None or total < best[0]: best = (total, fields, picks, (c, r))
    if best is None: sys.exit("no box grid fits; give --grid CxR or a bigger canvas")
    _, fields, picks, grid = best
    cols = color_fields(neighbors(fields), P, np.random.default_rng(seed))
    plan = dict(W=W, H=H, fields=fields, hedge=~np.any(fields, axis=0), picks=picks, cols=cols, lane=np.zeros((H, W), bool),
                mirror=[bool(np.random.default_rng(seed + i).random() < .5) and cat(k) == "diag" for i, k in enumerate(picks)], seed=seed, P=P)
    return plan, None, grid


# ---- page -----------------------------------------------------------------------------------------------------------
def sw(rgb): return f'<i style="background:rgb{tuple(int(v) for v in rgb)}"></i>'


def own_note(c):
    o = c["own"]
    return (f'<small>you already have something close: {KIND_LABEL.get(o["kind"], o["kind"])} {o["id"]} {o["name"]} (dE {o["de"]:.1f}, photo estimate)</small>'
            if o else '<small>nothing owned is close</small>')


def legend(des):
    rows = []; cnt = {}
    for p in des["parcels"]: cnt[p["stitch"]] = cnt.get(p["stitch"], 0) + 1
    for p in sorted(des["parcels"], key=lambda p: p["num"]):
        c = p["color"]; st = STITCHES[p["stitch"]]
        rows.append(f'<tr><td>{p["num"]}</td><td>{st["label"]}{"<small> (reversed)</small>" if p["mirror"] else ""}{" <b class=new>new</b>" if p.get("new") else ""}'
                    f'{"<small> (stitch used twice)</small>" if cnt[p["stitch"]] > 1 else ""}</td>'
                    f'<td>{sw(c["rgb"])}<b>{c["num"]}</b> {c["dname"]}<br><small>{c["name"]}</small></td>'
                    f'<td>{p["n"]}<br><small>in a {p["bbox"][0]} x {p["bbox"][1]} box</small></td><td>{own_note(c)}</td></tr>')
    return "<table><tr><th>#</th><th>Stitch</th><th>DMC pearl #5</th><th>Stitches</th><th>Already owned?</th></tr>" + "".join(rows) + "</table>"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--w", type=int, default=116); ap.add_argument("--h", type=int, default=100)
    ap.add_argument("--mesh", type=float, default=18); ap.add_argument("--fields", type=int, default=11)
    ap.add_argument("--seed", type=int, default=3, help="variants use SEED, SEED+1, SEED+2")
    ap.add_argument("--from-layout", help="re-fit a saved layout (layout1.json) to --w/--h or --mask: same map, new size, best-fit stitches")
    ap.add_argument("--mask", help="with --from-layout: a bool .npy (H x W), True = open mesh; cells outside stay bare")
    ap.add_argument("--newest-stitches", action="store_true", help="let variants A/B also use every newer non-knot stitch in bg_stitches")
    ap.add_argument("--lanes", action="store_true", help="bake the gray lanes into _verdant_map_cells.npy")
    ap.add_argument("--grid", help="boxes as COLSxROWS (default: best fit, about 12)")
    ap.add_argument("--solid", action="store_true", help="npy = one flat color per field (default: DMC color + lighter tonal shade)")
    ap.add_argument("--lift", type=float, default=.22, help="tonal shade: how far toward white")
    ap.add_argument("--px", type=int, default=7); ap.add_argument("--dump", help="also save each view as a PNG here")
    ap.add_argument("--png", help="save variant 1's stitch-line view here (a file name, written to the design's source/)")
    ap.add_argument("--design", help="design folder slug: cells go to its cells/, pages to qa/, layout1.json to data/")
    ap.add_argument("--out-dir", help="without --design: put everything here (default: the repo's scratch/stitch_map)")
    a = ap.parse_args(); W, H = a.w, a.h; tonal = not a.solid
    OUTD.update(paths.work_dirs(a.design, a.out_dir, "stitch_map"))
    P = palette(int(a.mesh))
    if a.newest_stitches:
        EXTRA_POOL.extend(k for k in STITCHES if k not in POOL and k not in EXTRA_POOL and "3color" not in k and "knot" not in k)
    if a.from_layout:
        mask = np.load(a.mask).astype(bool) if a.mask else None
        fp, des, rep = refit_layout(a.from_layout, W, H, mask, P, tonal, a.lift, a.solid)
        Wn, Hn = (mask.shape[1], mask.shape[0]) if mask is not None else (W, H)
        tag = f"{Wn}x{Hn}" + ("_masked" if mask is not None else "") + ("_solid" if a.solid else "")
        print(f"re-fit of {os.path.basename(a.from_layout)} to {Wn} x {Hn} stitches ({Wn / a.mesh:.1f} x {Hn / a.mesh:.1f} in on {a.mesh:g} mesh)")
        for r in rep: print("  " + r)
        if des is None: sys.exit(1)
        stem = os.path.join(OUTD["cells"], f"_verdant_map_fit_{tag}")
        np.save(stem + "_cells.npy", des["cells"]); write_sidecar(stem, fp, a.mesh)
        fl, ln = flat_view(des, a.px), lines_view(des, a.px)
        pw = Image.new("RGB", (fl.width + ln.width + 12, fl.height), (250, 248, 245)); pw.paste(fl, (0, 0)); pw.paste(ln, (fl.width + 12, 0))
        png = os.path.join(OUTD["qa"], f"verdant_map_refit_{tag}.png"); pw.save(png)
        for n, i in enumerate(des["order"], 1):
            print(f'  {n:2d} {STITCHES[fp["picks"][i]]["label"][:40]:40s} {fp["cols"][i]["num"]:5s} {int(fp["fields"][i].sum()):5d}  {des["fit"][i]["total"]:.0f}')
        print("wrote", stem + "_cells.npy", "+ _fields.npy/_fields.json,", png)
        return
    out = []                                                       # (key, title, desc, plan, sep)
    for v in range(3):
        out.append((f"v{v + 1}", f"Layout {v + 1}", f"seed {a.seed + v}", make_plan(W, H, a.fields, a.seed + v, P), None))
    va, na = refine(out[0][3], [8, 4, 6], P, a.seed, "A")           # layout 1's field 8 + its 2 largest others (4, 6)
    vb, nb = refine(out[0][3], [8, 4, 6, 2, 1, 9], P, a.seed, "B")  # + the next three largest (2, 1, 9)
    var = [("L1", "Layout 1 (as is)", out[0][3], []), ("A", "Variant A", va, na), ("B", "Variant B", vb, nb)]
    bplan, bsep, grid = make_boxes(W, H, tuple(map(int, a.grid.lower().split("x"))) if a.grid else None, a.seed, P)
    cards, comp, vd, vuse, vimg = [], [], {}, {}, {}
    for key, title, plan, notes in var:                            # the comparison at the top: layout 1 | A | B, no lanes
        d = render_plan(plan, False, tonal, a.lift); vd[key] = d
        if key != "L1":
            np.save(os.path.join(OUTD["cells"], f"_verdant_map_{key.lower()}_cells.npy"), d["cells"])
        fl, ln = flat_view(d, a.px), lines_view(d, a.px); vimg[key] = (fl, ln)
        if a.dump:
            os.makedirs(a.dump, exist_ok=True); fl.save(os.path.join(a.dump, f"cmp_{key}_flat.png")); ln.save(os.path.join(a.dump, f"cmp_{key}_lines.png"))
        u = {}
        for p in d["parcels"]: u[p["color"]["num"]] = u.get(p["color"]["num"], 0) + p["n"]
        u[P["hedge"]["num"]] = int((d["cls"] == 2).sum()); vuse[key] = u
        nn = "".join(f"<p class=d>{t}</p>" for t in notes)
        comp.append(f'<section><h2>{title}: {len(d["parcels"])} fields</h2>{nn}<h4>Flat color</h4><img src="data:image/png;base64,{uri(fl)}">'
                    f'<h4>As printed on the transfer (stitch lines)</h4><img src="data:image/png;base64,{uri(ln)}">{legend(d)}'
                    f'{"" if key == "L1" else f"<p class=d><code>_verdant_map_{key.lower()}_cells.npy</code></p>"}</section>')
    # best stitch for each field's shape: layout 1 and variant A, boundaries / hedges / colors fixed
    fit_cells, fit_summary, fit_tables, fit_console = [], [], [], []
    for key, label, plan, fname in (("L1", "Layout 1", var[0][2], "_verdant_map_fit_cells.npy"), ("A", "Variant A", var[1][2], "_verdant_map_a_fit_cells.npy")):
        fp, cur, fit = fit_plan(plan, POOL + EXTRA_POOL)
        d = render_plan(fp, False, tonal, a.lift); np.save(os.path.join(OUTD["cells"], fname), d["cells"])
        write_sidecar(os.path.join(OUTD["cells"], fname.replace("_cells.npy", "")), fp, a.mesh)
        if key == "L1": save_layout(plan, fp)
        fl, ln = flat_view(d, a.px), lines_view(d, a.px)
        if a.dump: fl.save(os.path.join(a.dump or ".", f"fit_{key}_flat.png")) if a.dump else None; ln.save(os.path.join(a.dump, f"fit_{key}_lines.png")) if a.dump else None
        order = field_order(plan); nfld = len(order)
        mc, mf = float(np.mean([c["total"] for c in cur])), float(np.mean([f["total"] for f in fit]))
        fit_summary.append((label, nfld, mc, mf, sum(c["total"] for c in cur), sum(f["total"] for f in fit)))
        fit_cells.append((label, "current", vimg[key]), ); fit_cells.append((label, "best fit", (fl, ln)))
        def subs(sc): return " &middot; ".join(f"{n[:4]} {round(100 * v)}" for n, v in sc["sub"].items())
        rows = ""
        for n, i in enumerate(order, 1):
            c, f = cur[i], fit[i]; same = plan["picks"][i] == fp["picks"][i]
            rows += (f'<tr><td>{n}</td><td><small>{c["elong"]:.1f}:1, long edge {orient_name(c["edge"])}</small></td>'
                     f'<td>{STITCHES[plan["picks"][i]]["label"]}<br><b>{c["total"]:.0f}</b> <small>{subs(c)}</small></td>'
                     f'<td>{"<small>(kept)</small> " if same else ""}{STITCHES[fp["picks"][i]]["label"]}<br><b>{f["total"]:.0f}</b> <small>{subs(f)}</small></td>'
                     f'<td>{reason(fp["picks"][i], f)}</td></tr>')
            fit_console.append((label, n, STITCHES[plan["picks"][i]]["label"], c["total"], STITCHES[fp["picks"][i]]["label"], f["total"], reason(fp["picks"][i], f)))
        fit_tables.append(f'<h3>{label}: score per field (0-100; dir = direction, comp = compensation, scal = scale, read = readability)</h3>'
                          f'<table><tr><th>#</th><th>Field shape</th><th>Current stitch</th><th>Best-fit stitch</th><th>Why the best fit</th></tr>{rows}'
                          f'<tr><td></td><td></td><td><b>mean {mc:.1f}</b> (sum {sum(c["total"] for c in cur):.0f})</td><td><b>mean {mf:.1f}</b> (sum {sum(f["total"] for f in fit):.0f})</td><td></td></tr></table>')
    srows = "".join(f'<tr><td>{l}</td><td>{n}</td><td>{mc:.1f}</td><td><b>{mf:.1f}</b></td><td>+{mf - mc:.1f}</td><td>{sc:.0f}</td><td>{sf:.0f}</td></tr>' for l, n, mc, mf, sc, sf in fit_summary)
    cellhtml = "".join(f'<div><h4>{l}: {k}</h4><img src="data:image/png;base64,{uri(v[0])}"><img style="margin-top:6px" src="data:image/png;base64,{uri(v[1])}"></div>'
                       for (l, k, v) in (fit_cells[0], fit_cells[1], fit_cells[2], fit_cells[3]))
    wtxt = ", ".join(f"{n} {int(100 * w)}%" for n, w in W_FIT.items())
    fit_html = f'''<section><h2>Does each field have the stitch that suits its shape?</h2>
<p class=d>Same fields, hedges and colors; only which stitch goes where changes (so the DMC shopping list does not move). Each field x stitch pair is scored 0-100 on:
<b>direction</b> (rows should run parallel to the field's long edge; direction-neutral box/cross stitches suit compact, squarish fields), <b>compensation</b> (fewer cells in partial repeat units cut by the hedge),
<b>scale</b> (3-8 full repeats across the field reads best; fewer is lost, more is swamped) and <b>readability</b> (busy stitches get lost on very dark greens such as 700; hairline cross/eyelet stitches print faint, and vanish on pale threads).
Weights: {wtxt}. The best-fit column is the optimal one-stitch-per-field assignment (Hungarian algorithm), from the same pinned pool, one Byzantine at most, no French knots.</p>
<table style="max-width:760px"><tr><th>Layout</th><th>Fields</th><th>Current mean</th><th>Best-fit mean</th><th>Gain</th><th>Current sum</th><th>Best-fit sum</th></tr>{srows}</table>
<div class=fit2>{cellhtml}</div>{''.join(fit_tables)}</section>'''
    for key, title, desc, plan, sep in out + [("boxes", f"Reference: boxes grid ({grid[0]} x {grid[1]} = {grid[0] * grid[1]})",
                                                  "the fallback: equal boxes, each a different stitch, 1-stitch hedge line between", bplan, bsep)]:
        views = {}
        for lanes in ((False, True) if key != "boxes" else (False,)):
            d = render_plan(plan, lanes, tonal, a.lift, sep)
            views[lanes] = (d, flat_view(d, a.px), lines_view(d, a.px))
            if a.dump:
                os.makedirs(a.dump, exist_ok=True); tag = f'{key}{"_lanes" if lanes else ""}'
                views[lanes][1].save(os.path.join(a.dump, tag + "_flat.png")); views[lanes][2].save(os.path.join(a.dump, tag + "_lines.png"))
        d0 = views[False][0]
        if key == "v1":
            np.save(os.path.join(OUTD["cells"], "_verdant_map_cells.npy"), views[a.lanes][0]["cells"])
            np.save(os.path.join(OUTD["cells"], "_verdant_map_lanes_cells.npy"), views[True][0]["cells"])
            np.save(os.path.join(OUTD["cells"], "_verdant_map_classes.npy"), views[a.lanes][0]["cls"])
            if a.png: views[False][2].save(os.path.join(OUTD["source"], a.png))
        elif key in ("v2", "v3"):
            np.save(os.path.join(OUTD["cells"], f"_verdant_map_{key}_cells.npy"), d0["cells"])
        else:
            np.save(os.path.join(OUTD["cells"], "_sampler_boxes_cells.npy"), d0["cells"])
        imgs = "".join(f'<div class="{"lane-on" if l else "lane-off"}"><div class=pair><div><h4>Flat color (what the npy paints)</h4><img src="data:image/png;base64,{uri(v[1])}"></div>'
                       f'<div><h4>As printed on the transfer (stitch lines; hedges and lanes are tent stitch)</h4><img src="data:image/png;base64,{uri(v[2])}"></div></div></div>' for l, v in views.items())
        if key == "v1": title = "Layout 1 again, with the optional-lanes toggle"
        cards.append(f'<section><h2>{title}</h2><p class=d>{desc}. {len(d0["parcels"])} fields. '
                     f'{"" if key == "boxes" else "Files: " + ("<code>_verdant_map_cells.npy</code> (+ <code>_verdant_map_lanes_cells.npy</code>)" if key == "v1" else f"<code>_verdant_map_{key}_cells.npy</code>")}'
                     f'{"<code>_sampler_boxes_cells.npy</code>" if key == "boxes" else ""}</p>{imgs}{legend(d0)}</section>')
    # shopping list: every DMC color the page uses, stitch counts per variant (the lane count is for both lanes)
    lane_n = int((render_plan(out[0][3], True, tonal, a.lift)["cls"] == 3).sum()); rows = ""
    groups = (("field", P["fields"]), ("new green (only in A / B)", P["extra"]), ("accent field", P["accents"]),
              ("hedgerow line", [P["hedge"]]), ("gray lane (optional)", [P["lane"]]))
    for role, group in groups:
        for c in group:
            cnt = [lane_n if c is P["lane"] else vuse[k].get(c["num"], 0) for k in ("L1", "A", "B")]
            if not any(cnt): continue
            rows += (f'<tr><td>{sw(c["rgb"])}<b>DMC {c["num"]}</b> {c["dname"]}</td><td>{c["name"]}<br><small>{role}</small></td>'
                     + "".join(f'<td>{n if n else "-"}</td>' for n in cnt)
                     + f'<td><small>{sw(c["ref"])}reference (dE {c["de_ref"]:.1f})</small></td><td>{own_note(c)}</td></tr>')
    out_html = os.path.join(OUTD["qa"], "verdant_map_options.html")
    open(out_html, "w").write(f"""<!doctype html><html><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>Verdant Map Sampler</title><style>
body{{font:15px/1.4 -apple-system,system-ui,sans-serif;margin:24px;background:#faf8f5;color:#222}}
section{{background:#fff;padding:16px;border-radius:10px;box-shadow:0 1px 3px #0002;margin:0 0 24px}} img{{width:100%;image-rendering:pixelated;display:block;border:1px solid #e6e1d8}}
.cmp{{display:grid;grid-template-columns:repeat(auto-fit,minmax(520px,1fr));gap:24px;align-items:start}} .new{{background:#e6f3c8;color:#42600a;font-size:11px;padding:0 5px;border-radius:6px}}
.fit2{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px;margin-top:14px}} h3{{margin:18px 0 0;font-size:15px}}
.pair{{display:grid;grid-template-columns:repeat(auto-fit,minmax(480px,1fr));gap:16px}}
h2{{margin:0 0 4px}} h4{{margin:10px 0 6px;font-size:13px;color:#555;font-weight:600}} .d{{margin:2px 0;font-size:13px;color:#555}}
table{{border-collapse:collapse;width:100%;margin-top:14px;font-size:13px}} td,th{{padding:4px 6px;border-bottom:1px solid #eee;text-align:left;vertical-align:top}}
small{{color:#777}} i{{display:inline-block;width:12px;height:12px;border-radius:3px;margin-right:6px;vertical-align:-1px;border:1px solid #0003}} code{{font-size:12px;color:#666;margin-right:8px}}
body:not(.lanes) .lane-on{{display:none}} body.lanes .lane-off{{display:none}} label{{font-weight:600}}
</style></head><body><h1>Verdant Map: an aerial patchwork of fields and hedgerows</h1>
<p><b>{W} x {H} stitches = {W / a.mesh:.1f} x {H / a.mesh:.1f} in on {a.mesh:g} mesh</b> (the measured open mesh is about 121 x 105 holes; this leaves a margin for count error).
Each field is a different decorative stitch in one thread; the dark hedgerow lines between fields are plain tent stitch, one stitch wide.
The comparison and shopping list come first, then layouts 1-3 with the lane toggle and the old boxes grid for reference. Numbers on the flat views match each legend.</p>
<p><label><input type=checkbox onchange="document.body.classList.toggle('lanes',this.checked)"> show two thin pale-gray lanes (tent stitch, optional)</label></p>
{fit_html}
<h2 style="margin:24px 0 4px">Compare: layout 1 | a few more fields | many more fields</h2>
<p class=d>Same map, same boundaries: A and B only add angled hedges inside the biggest fields (new fields are marked "new"; unsplit fields keep their stitch and color). Smyrna, rice, Algerian-eye and upright-cross fields draw as thin hairlines in the preview because that is how those stitches are drawn.</p>
<div class=cmp>{''.join(comp)}</div>
<section><h2>Thread shopping list: DMC pearl cotton #5</h2>
<p class=d>Every color is a real DMC number, painted in the design with that DMC rgb (published values; confirm against the color card, and check that each number is made in pearl #5, the repo has no record of that).
Stitch counts per option (the lane count is for both lanes). Owned threads are photo estimates, shown only when within dE2000 {OWN_DE:g}.</p>
<table><tr><th>DMC number and name</th><th>Role</th><th>Layout 1</th><th>Variant A</th><th>Variant B</th><th>Reference (her photos)</th><th>Already owned?</th></tr>{rows}</table></section>
{''.join(cards)}
<script>/* the toggle only swaps which pair of images shows */</script></body></html>""")
    print("wrote", out_html)
    for key, title, desc, plan, sep in out:
        d = render_plan(plan, False, tonal, a.lift)
        print(title, desc)
        for p in sorted(d["parcels"], key=lambda p: p["num"]):
            print(f'  {p["num"]:2d} {STITCHES[p["stitch"]]["label"]:42s} {p["color"]["num"]:5s} {p["color"]["dname"]:20s} {p["n"]:5d} {p["bbox"]}')
    for key, title, plan, notes in var[1:]:
        print(title, len(plan["fields"]), "fields", notes)
        for p in sorted(vd[key]["parcels"], key=lambda p: p["num"]):
            print(f'  {p["num"]:2d} {STITCHES[p["stitch"]]["label"]:42s} {p["color"]["num"]:5s} {p["color"]["dname"]:20s} {p["n"]:5d} {p["bbox"]}{"  new" if p["new"] else ""}')
    for lab, n, c0, t0, c1, t1, why in fit_console: print(f"  FIT {lab} #{n}: {c0[:26]:26s} {t0:5.1f} -> {c1[:26]:26s} {t1:5.1f}  {why}")
    for l, n, mc, mf, sc, sf in fit_summary: print(f"  FIT TOTAL {l}: {n} fields, mean {mc:.1f} -> {mf:.1f}, sum {sc:.0f} -> {sf:.0f}")
    print("palette:", {c["name"]: (c["num"], c["dname"], round(c["de_ref"], 1), c["own"] and c["own"]["id"]) for c in P["fields"] + P["accents"] + [P["hedge"], P["lane"]]})


if __name__ == "__main__":
    main()
