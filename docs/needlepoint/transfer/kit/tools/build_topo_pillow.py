#!/usr/bin/env python3
"""Topographic "agate" pillows (2026-10-20): real elevation turned into wavy concentric green bands, her original.

Inspired by an agate-style needlepoint pillow (reference/agate_pillow_inspiration.png): wavy bands a few stitches wide, thin pale
stripes between some bands, a bullseye "eye" where the bands close up. NOT a copy: every shape comes from USGS 3DEP bare-earth
elevation of a real square of ground (equal meters both ways, north up, east right), so a square pillow is undistorted.

    ~/.venvs/needlepoint/bin/python3 -m tools.build_topo_pillow [--place old_town|smith_mountain] [--size 182] [--bands 9]
        [--center LAT,LON] [--extent-m 2800] [--sigma 1.6] [--min-island 10] [--refetch]

A PLACE preset (PLACES below) holds the center, extent, DEM cache, landmarks and the variants to render. The raw DEM is fetched ONCE
from the 3DEP ImageServer (EPSG:26918, square meters) and cached to <design>/data/<place>_dem.npy + .json; later runs never re-download, and a
smaller --extent-m just crops the cached window (the cache may be larger than the pillow). Re-running reproduces the same files.

Method: DEM -> (lake mask, lake places only) -> area-average (PIL BOX) to the stitch grid -> Gaussian smooth (sigma in stitches)
-> bands by QUANTILE edges (every band about the same area: the dense wavy agate look; computed on LAND only when there is a lake,
so the lake does not eat the band budget) or EQUAL-INTERVAL meters -> cleanup (4-connected fragments under --min-island stitches
merge into the neighbor they share the longest border with) -> 1-stitch pale lines on every other band edge, drawn on the upper
band's side and made 4-connected so they stitch as continuous lines. Colors are real DMC numbers (published rgb, same caveat as
dmc_match.py); neighbors differ by dE2000 >= 8 (checked, the run says so); her own threads are only a secondary note (dE2000 <= 6).

Writes _<tag>_<variant>_<size>_cells.npy (H x W x 3 uint8, face up, not mirrored), the 130 version of the first
variant, a flat PNG of the first variant (--png, into the design's source/) and <tag>_options.html in qa/ (one self-contained page).
Pass --design SLUG to work inside a design folder; otherwise everything goes to --out-dir (default scratch/topo).
"""
import argparse, base64, io, json, math, os, sys, urllib.request, datetime
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage
from tools import paths
# Where things go: set in main() from --design SLUG (the design folder's cells/, qa/, data/, source/) or --out-dir DIR.
DIRS = {"cells": None, "qa": None, "data": None, "source": None}
from tools.color_metrics import de2000_matrix
from tools.stitch_map_sampler import DMC as DMC_SAMPLER, owned_list, OWN_DE, PRIORITY

MESH, NEIGH_DE, LINE_PX, MAX_PX = 13, 8.0, 2.0, 2400   # pillow mesh; neighbor dE2000 >= 8; DEM pixel m (the server refuses > ~2000-2500 px, so big areas get coarser pixels)
URL = ("https://elevation.nationalmap.gov/arcgis/rest/services/3DEPElevation/ImageServer/exportImage?bbox={w},{s},{e},{n}"
       "&bboxSR={epsg}&imageSR={epsg}&size={px},{px}&format=tiff&pixelType=F32&interpolation=RSP_BilinearInterpolation&f=image")

# DMC greens (and a few pale/blue extras) the repo's tables lack: published rgb, confirm on the color card.
DMC_EXTRA = [("890", "Pistachio Green UltDk", (27, 83, 47)), ("319", "Pistachio Green VDk", (32, 95, 46)),
             ("367", "Pistachio Green Dk", (97, 123, 92)), ("320", "Pistachio Green Med", (105, 136, 90)),
             ("368", "Pistachio Green Lt", (166, 194, 152)), ("369", "Pistachio Green VLt", (215, 237, 204)),
             ("772", "Yellow Green VLt", (228, 236, 212)), ("3813", "Blue Green Lt", (178, 212, 189)),
             ("503", "Blue Green Med", (123, 172, 148)), ("3362", "Pine Green Dk", (94, 107, 71)),
             ("3363", "Pine Green Med", (114, 130, 86)), ("3364", "Pine Green", (131, 151, 95)),
             ("3811", "Turquoise VLt", (188, 221, 227)), ("598", "Turquoise Lt", (144, 195, 204)),
             ("519", "Sky Blue", (126, 177, 200)), ("518", "Wedgewood Lt", (73, 144, 163)),
             ("3810", "Turquoise Dk", (72, 142, 154)), ("501", "Blue Green Dk", (57, 111, 90)),
             ("3815", "Celadon Green Dk", (71, 123, 100)), ("562", "Jade Med", (83, 151, 110)),
             ("3817", "Celadon Green Lt", (153, 195, 170))]
DMC = dict(DMC_SAMPLER); DMC.update({n: (nm, rgb) for n, nm, rgb in DMC_EXTRA if n not in DMC})
GREENS = ["890", "501", "3362", "3815", "3363", "562", "989", "3817", "369"]   # dark forest -> pale mint (found by search: every neighbor dE2000 >= 11)
LINE_CANDIDATES = ["712", "369"]                                              # pale line: cream, or mint where cream would vanish

# smoothing ladder (2026-10-20, "the bands are too jagged and busy"): DEM sigma (stitches), label-blur sigma, label-blur passes, min island.
# s0 = the original defaults (no label blur, no thin-piece removal). Quantile edges are cut AFTER the DEM smoothing, so no band collapses.
LEVELS = {"s0": dict(sigma=1.6, label_sigma=0.0, label_iters=1, min_island=10, thin=False),
          "s1": dict(sigma=3.0, label_sigma=1.5, label_iters=1, min_island=25, thin=True),
          "s2": dict(sigma=4.5, label_sigma=2.5, label_iters=2, min_island=50, thin=True),
          "s3": dict(sigma=6.5, label_sigma=3.5, label_iters=2, min_island=90, thin=True)}

PLACES = {
    "old_town": dict(
        name="Old Town Alexandria", tag="old_town_topo", dem="old_town_dem", center=(38.8060, -77.0555), extent=3000,
        fetch_extent=3000, lake=None, bands=9, blend=0.3,
        variants=[("agate", "A  Agate: quantile bands + pale lines", "quantile", True, None),
                  ("bands", "B  Solid bands: quantile, no pale lines", "quantile", False, None),
                  ("equal", "C  Equal interval: even meters + pale lines", "equal", True, None)],
        landmarks=[("King St Metro", 38.8063, -77.0608), ("Masonic Memorial (Shuter's Hill)", 38.8076, -77.0660),
                   ("Market Sq / City Hall", 38.8047, -77.0430), ("Waterfront / Torpedo Factory", 38.8048, -77.0396)]),
    "smith_mountain": dict(
        name="Smith Mountain Fire Tower", tag="smith_mountain_topo", dem="smith_mountain_dem", center=(32.8047, -85.8448), fetch_center=(32.8011, -85.8491),
        extent=3000, fetch_extent=6000, lake="auto", bands=9, blend=0.3,
        variants=[("agate", "A  Agate: greens, lake darkest green, pale lines", "quantile", True, None),
                  ("lakeblue", "B  Same, lake in one soft blue", "quantile", True, "518"),
                  ("bands", "C  Solid bands, no pale lines", "quantile", False, None)],
        # tower = USGS GNIS "Smith Mountain" summit (Tallapoosa Co.), the tower stands on it; islands = GNIS points
        # (GNIS also has Youngs Island 32.8246,-85.8558 and Woods Island 32.8249,-85.8908: both outside the 3 km square)
        landmarks=[("Smith Mountain Fire Tower", 32.81008, -85.83836)]),
    # same lake, same DEM cache, but the square is centered ON the tower so the summit is the bullseye (the maker, 2026-10-20)
    "smith_mountain_center": dict(
        name="Smith Mountain Fire Tower, centered", tag="smith_mountain_center_topo", dem="smith_mountain_dem",
        center=(32.81008, -85.83836), fetch_center=(32.8011, -85.8491), extent=3000, fetch_extent=6000, lake="auto", bands=9, blend=0.3,
        variants=[("agate", "A  Agate: greens, lake darkest green, pale lines", "quantile", True, None),
                  ("lakeblue", "B  Same, lake in one soft blue", "quantile", True, "518"),
                  ("bands", "C  Solid bands, no pale lines", "quantile", False, None)],
        landmarks=[("Smith Mountain Fire Tower", 32.81008, -85.83836)]),
}


# ---- ground: UTM 18N (Krueger series), so a "square" really is equal meters --------------------------------------------
def utm_zone(lon): return int((lon + 180) // 6 + 1)


def utm_fwd(lat, lon, lon0=None):
    """UTM easting/northing in the zone of the point itself (a place never straddles zones)."""
    lon0 = -183 + 6 * utm_zone(lon) if lon0 is None else lon0
    a, f, k0 = 6378137.0, 1 / 298.257222101, 0.9996
    n = f / (2 - f); A = a / (1 + n) * (1 + n ** 2 / 4 + n ** 4 / 64)
    al = [n / 2 - 2 * n ** 2 / 3 + 5 * n ** 3 / 16, 13 * n ** 2 / 48 - 3 * n ** 3 / 5, 61 * n ** 3 / 240]
    e = math.sqrt(f * (2 - f)); ph, la = math.radians(lat), math.radians(lon - lon0)
    t = math.sinh(math.atanh(math.sin(ph)) - e * math.atanh(e * math.sin(ph)))
    xi, eta = math.atan2(t, math.cos(la)), math.atanh(math.sin(la) / math.sqrt(1 + t * t))
    x, y = eta, xi
    for j, aj in enumerate(al, 1):
        y += aj * math.sin(2 * j * xi) * math.cosh(2 * j * eta); x += aj * math.cos(2 * j * xi) * math.sinh(2 * j * eta)
    return 500000 + k0 * A * x, k0 * A * y


def load_dem(P, center, extent, refetch):
    """Cached raw DEM (float32, north up). Fetch once from 3DEP; later runs crop the requested window out of the cache."""
    os.makedirs(DIRS["data"], exist_ok=True)
    npy, js = (os.path.join(DIRS["data"], P["dem"] + ext) for ext in (".npy", ".json"))
    if refetch or not (os.path.exists(npy) and os.path.exists(js)):
        fe = P["fetch_extent"]; E, N = utm_fwd(*P.get("fetch_center", P["center"])); h = fe / 2
        px = min(int(round(fe / LINE_PX)), MAX_PX); bbox = (E - h, N - h, E + h, N + h)
        epsg = 26900 + utm_zone(P.get("fetch_center", P["center"])[1])
        url = URL.format(w=bbox[0], s=bbox[1], e=bbox[2], n=bbox[3], px=px, epsg=epsg)
        print("fetching 3DEP", url)
        im = Image.open(io.BytesIO(urllib.request.urlopen(url, timeout=300).read())); a = np.array(im).astype(np.float32)
        np.save(npy, a)
        json.dump(dict(source_url=url, source="USGS 3DEP ImageServer (bare earth)", bbox_utm=bbox, crs=f"EPSG:{epsg}",
                       pixel_m=fe / px, size_px=px, center_latlon=P.get("fetch_center", P["center"]), extent_m=fe,
                       fetched=datetime.date.today().isoformat(), min_elev=float(np.nanmin(a)), max_elev=float(np.nanmax(a))),
                  open(js, "w"), indent=1)
    meta = json.load(open(js)); a = np.load(npy)
    pm = meta["pixel_m"]; E, N = utm_fwd(*center); n = int(round(extent / pm))
    x0 = int(round((E - extent / 2 - meta["bbox_utm"][0]) / pm)); y0 = int(round((meta["bbox_utm"][3] - (N + extent / 2)) / pm))
    if x0 < 0 or y0 < 0 or x0 + n > a.shape[1] or y0 + n > a.shape[0]:
        sys.exit(f"window not inside cached DEM {npy}; use --refetch with a larger fetch_extent or another --center")
    win = a[y0:y0 + n, x0:x0 + n]
    bbox = (meta["bbox_utm"][0] + x0 * pm, meta["bbox_utm"][3] - (y0 + n) * pm, meta["bbox_utm"][0] + (x0 + n) * pm,
            meta["bbox_utm"][3] - y0 * pm)
    return win, dict(meta, window_bbox_utm=bbox, window_px=n, window_m=n * pm)


def lake_mask(z, pm):
    """Hydro-flattened water: the dominant flat low level, big connected pieces only."""
    lo = float(np.percentile(z, 0.5)); bins = np.arange(lo, lo + 40, 0.2)
    hist, edges = np.histogram(z, bins=bins); lvl = edges[int(np.argmax(hist))] + 0.1
    sd = np.sqrt(np.maximum(ndimage.uniform_filter(z * z, 5) - ndimage.uniform_filter(z, 5) ** 2, 0))
    m = (np.abs(z - lvl) <= 0.6) & (sd < 0.12)
    m = ndimage.binary_closing(m, np.ones((5, 5)))
    lab, k = ndimage.label(m); area = ndimage.sum(m, lab, range(1, k + 1))
    keep = np.isin(lab, 1 + np.flatnonzero(area >= 0.004 * z.size))
    keep = ndimage.binary_fill_holes(keep)
    return keep, lvl


# ---- elevation -> stitch grid -> bands -------------------------------------------------------------------------------
def to_grid(a, S):
    return np.array(Image.fromarray(a.astype(np.float32)).resize((S, S), Image.BOX))


def grid_fields(z, water, S, sigma):
    """Stitch-grid land elevation (smoothed) + water cells. Land cells at the shore average land pixels only."""
    if water is None:
        return ndimage.gaussian_filter(to_grid(z, S), sigma, mode="nearest"), np.zeros((S, S), bool)
    wf = to_grid(water.astype(np.float32), S); lf = 1 - wf
    zl = to_grid(np.where(water, 0, z), S) / np.maximum(lf, 1e-6)
    isw = wf >= 0.5
    idx = ndimage.distance_transform_edt(isw, return_distances=False, return_indices=True)
    zl = zl[tuple(idx)]                                    # lake cells take the nearest shore value (only for smoothing)
    return ndimage.gaussian_filter(zl, sigma, mode="nearest"), isw


def make_labels(zs, isw, L, mode, blend=0.0):
    """Label 0 = lake (if any), land bands 1..L (0..L-1 with no lake). Returns labels, edges (m, land only).
    blend 0 = pure quantile (equal AREA per band); > 0 mixes in equal-interval meters so a tall hilltop gets several bands."""
    land = zs[~isw]
    if mode == "quantile":
        q = np.quantile(land, np.linspace(0, 1, 2001))                      # z at each 0.05% of the land area
        t = (1 - blend) * np.linspace(0, 1, 2001) + blend * (q - q[0]) / (q[-1] - q[0])    # blended 0..1 "band coordinate"
        edges = np.interp(np.arange(1, L) / L, t, q)
    else:
        edges = np.linspace(land.min(), land.max(), L + 1)[1:-1]
    lab = np.digitize(zs, edges)
    if isw.any(): lab = lab + 1; lab[isw] = 0
    return lab, edges


def cleanup(lab, min_island, protect=()):
    """Merge 4-connected fragments smaller than min_island into the neighbor label sharing the longest border."""
    lab = lab.copy(); merged = 0; H, W = lab.shape
    while True:
        best = None
        for v in np.unique(lab):
            if v in protect: continue                       # protected labels (cream lines) are never merged away
            cc, k = ndimage.label(lab == v)
            if k == 0: continue
            sizes = ndimage.sum(np.ones_like(cc), cc, range(1, k + 1))
            for i in np.flatnonzero(sizes < min_island):
                if best is None or sizes[i] < best[0]: best = (sizes[i], v, cc == i + 1)
        if best is None: return lab, merged
        _, v, m = best
        cnt = {}
        for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            sh = np.zeros_like(m)
            ys, xs = slice(max(dy, 0), H + min(dy, 0)), slice(max(dx, 0), W + min(dx, 0))
            yd, xd = slice(max(-dy, 0), H + min(-dy, 0)), slice(max(-dx, 0), W + min(-dx, 0))
            sh[yd, xd] = m[ys, xs]                          # m shifted so sh marks the neighbor cell of each m cell
            for u in np.unique(lab[sh & ~m]): cnt[u] = cnt.get(u, 0) + int((lab[sh & ~m] == u).sum())
        free = {u: c for u, c in cnt.items() if u not in protect}
        if free: cnt = free                                  # prefer a real band over a line when both border the piece
        if not cnt:
            lab[m] = lab[~m][0] if (~m).any() else v; merged += 1; continue
        lab[m] = max(cnt, key=lambda u: (cnt[u], -abs(int(u) - int(v)))); merged += 1


def smooth_labels(lab, sigma, iters):
    """Round off staircase corners and fingers: blur each band's one-hot mask and take the argmax, `iters` times."""
    vals = np.unique(lab)
    for _ in range(iters):
        stack = np.stack([ndimage.gaussian_filter((lab == v).astype(np.float32), sigma, mode="nearest") for v in vals])
        lab = vals[np.argmax(stack, axis=0)]
    return lab


def remove_thin(lab, passes=2):
    """Drop band pieces narrower than 2 stitches (anything outside a 2 x 2 block of its own label) into the nearest wider band."""
    sq = np.ones((2, 2), bool)
    for _ in range(passes):
        keep = np.zeros(lab.shape, bool)
        for v in np.unique(lab):
            m = lab == v
            keep |= ndimage.binary_dilation(ndimage.binary_erosion(m, sq, border_value=1), sq, origin=-1) & m
        if keep.all(): break
        idx = ndimage.distance_transform_edt(~keep, return_distances=False, return_indices=True)
        lab = lab[tuple(idx)]
    return lab


def line_cells(lab, j):
    """Cells of label j that touch a lower label (4-neighbor), plus connectors so the line is 4-connected."""
    H, W = lab.shape; p = np.pad(lab, 1, constant_values=lab.max() + 1)
    low = np.zeros(lab.shape, bool)
    for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        low |= p[1 + dy:1 + dy + H, 1 + dx:1 + dx + W] < j
    B = (lab == j) & low
    add = np.zeros_like(B)
    ys, xs = np.nonzero(B)
    for y, x in zip(ys, xs):
        for dy, dx in ((1, 1), (1, -1)):
            y2, x2 = y + dy, x + dx
            if 0 <= y2 < H and 0 <= x2 < W and B[y2, x2] and not B[y, x2] and not B[y2, x]:
                for cy, cx in ((y, x2), (y2, x)):
                    if lab[cy, cx] == j: add[cy, cx] = True; break
    return B | add


# ---- colors --------------------------------------------------------------------------------------------------------------
def pick_palette(n):
    idx = np.round(np.linspace(0, len(GREENS) - 1, n)).astype(int)
    return [GREENS[i] for i in idx]


def de(a, b): return float(de2000_matrix([DMC[a][1]], [DMC[b][1]])[0, 0])


def line_color_for(j, lab_nums):
    """Cream, or mint where cream is too close to a neighbor band; best min dE2000 against the two bands the line sits between."""
    best = max(LINE_CANDIDATES, key=lambda c: min(de(c, lab_nums[j - 1]), de(c, lab_nums[j])))
    return best


# ---- images --------------------------------------------------------------------------------------------------------------
def b64png(im):
    b = io.BytesIO(); im.save(b, "PNG"); return base64.b64encode(b.getvalue()).decode()


def flat(cells, cell):
    return Image.fromarray(cells).resize((cells.shape[1] * cell, cells.shape[0] * cell), Image.NEAREST)


def font(sz):
    for f in ("/System/Library/Fonts/Helvetica.ttc", "/System/Library/Fonts/Supplemental/Arial.ttf"):
        try: return ImageFont.truetype(f, sz)
        except Exception: pass
    return ImageFont.load_default()


def hillshade(z, pm, exag):
    gy, gx = np.gradient(z * exag, pm); sl = np.arctan(np.hypot(gx, gy)); asp = np.arctan2(-gx, gy)
    az, alt = np.radians(315), np.radians(40)
    return np.clip(np.sin(alt) * np.cos(sl) + np.cos(alt) * np.sin(sl) * np.cos(az - asp), 0, 1)


def reference_panel(z, meta, lab, landmarks, lakemask, P, px=None):
    """Hillshade of the same square + band edges + landmark dots (placed from lat/lon via UTM)."""
    px = px or lab.shape[0] * 3                           # integer upscale of the stitch grid so band edges stay crisp
    zz = to_grid(z, px); pm = meta["window_m"] / px
    hs = (hillshade(zz, pm, 3.0 if P["lake"] is None else 1.5) * 255).astype(np.uint8)
    im = Image.fromarray(hs).convert("RGB")
    up = np.array(Image.fromarray(lab.astype(np.uint8)).resize((px, px), Image.NEAREST))
    edge = (up != np.roll(up, -1, 0)) | (up != np.roll(up, -1, 1))
    a = np.array(im); a[edge] = (30, 110, 70); im = Image.fromarray(a)
    d = ImageDraw.Draw(im); f = font(14)
    x0, y0, x1, y1 = meta["window_bbox_utm"]
    placed = []
    for nm, lat, lon in landmarks:
        E, N = utm_fwd(lat, lon)
        x, y = (E - x0) / (x1 - x0) * px, (y1 - N) / (y1 - y0) * px
        if not (0 <= x < px and 0 <= y < px): print("  landmark outside the square:", nm); continue
        d.ellipse([x - 5, y - 5, x + 5, y + 5], fill=(214, 40, 57), outline="white", width=2)
        tw = d.textlength(nm, f)
        for dx, dy in ((9, -9), (-9 - tw, -9), (9, 8), (-9 - tw, 8), (9, -26), (-9 - tw, -26), (9, 25), (-9 - tw, 25)):
            box = (x + dx, y + dy, x + dx + tw, y + dy + 16)
            if box[0] < 2 or box[2] > px - 2 or box[1] < 2 or box[3] > px - 2: continue
            if any(not (box[2] < o[0] or box[0] > o[2] or box[3] < o[1] or box[1] > o[3]) for o in placed): continue
            placed.append(box); break
        d.text((box[0] + 1, box[1] + 1), nm, fill="white", font=f); d.text((box[0], box[1]), nm, fill=(20, 20, 20), font=f)
    d.text((8, 6), "N", fill=(20, 20, 20), font=font(18)); d.polygon([(14, 30), (8, 44), (20, 44)], fill=(20, 20, 20))
    return im


# ---- one design ----------------------------------------------------------------------------------------------------------
def design(zfine, water, S, P, mode, lines, lake_dmc, bands, sigma, min_island, blend=0.0, label_sigma=0.0, label_iters=1, thin=False):
    zs, isw = grid_fields(zfine, water, S, sigma)
    has_lake = bool(isw.any())
    L = bands - 1 if has_lake else bands
    lab0, edges = make_labels(zs, isw, L, mode, blend)
    if label_sigma > 0: lab0 = smooth_labels(lab0, label_sigma, label_iters)
    lab, merged = cleanup(lab0, min_island)
    if thin:                                                # no band piece under 2 stitches wide, so lines never zigzag or double up
        lab, m2 = cleanup(remove_thin(lab), min_island); merged += m2
    nums = pick_palette(bands)                              # dark -> pale; lake takes the darkest when there is one
    all_nums = ([lake_dmc or nums[0]] + nums[1:]) if has_lake else nums
    first = 1 if has_lake else 0
    fl = lab.copy(); entries = [(n, "band") for n in all_nums]      # fl indexes entries; line cells get their own entries
    if lines:
        for j in range(first + 1, first + L, 2):              # every other edge, starting at the second land band
            cl = line_cells(lab, j)
            c = line_color_for(j, all_nums)
            entries.append((c, "line")); fl[cl] = len(entries) - 1
    if lines and thin:                                      # a line can cut a sliver off its band: fold slivers back in (lines stay)
        fl, m3 = cleanup(fl, min(min_island, 12), protect=tuple(range(len(all_nums), len(entries)))); merged += m3
    cells = np.array([DMC[n][1] for n, _ in entries], np.uint8)[fl]
    return dict(cells=cells, lab=lab, fl=fl, entries=entries, edges=edges, merged=merged, first=first, has_lake=has_lake, zs=zs, isw=isw, L=L,
                nums=all_nums)


def legend(D, owned):
    """Rows: (rgb, 'n name', elevation text, stitch count, her thread note); one row per band, one per distinct line color."""
    cnt = np.bincount(D["fl"].ravel(), minlength=len(D["entries"])); z, lab, first, e = D["zs"], D["lab"], D["first"], D["edges"]
    rows, line_rows = [], {}
    for i, (n, role) in enumerate(D["entries"]):
        if role == "line": line_rows[n] = line_rows.get(n, 0) + int(cnt[i]); continue
        m = lab == i
        if i == 0 and D["has_lake"]: rng = "lake (flat water)"
        else:
            k = i - first
            lo = f"{e[k - 1]:.1f}" if k > 0 else f"{z[m].min():.1f}"; hi = f"{e[k]:.1f}" if k < len(e) else f"{z[m].max():.1f}"
            rng = f"{lo} to {hi} m"
        rows.append((n, rng, int(cnt[i])))
    rows += [(n, "pale line", c) for n, c in line_rows.items()]
    out = []
    for n, rng, c in rows:
        rgb, own = DMC[n][1], None
        if owned:
            Do = de2000_matrix([rgb], [t["rgb"] for t in owned])[0]
            ok = [(PRIORITY.index(t["kind"]) if t["kind"] in PRIORITY else 9, float(d), t) for t, d in zip(owned, Do) if d <= OWN_DE]
            if ok:
                _, d, t = min(ok, key=lambda r: (r[0], r[1])); own = f'{t["id"]} {t["name"]} (dE {d:.1f})'
        out.append((rgb, f"{n} {DMC[n][0]}", rng, c, own))
    return out


def card(key, title, S, D, mesh_owned, cell=5):
    rows = legend(D, mesh_owned)
    tr = "".join(f"<tr><td><span style='background:rgb{tuple(r[0])}'></span></td><td>DMC {r[1]}</td><td>{r[2]}</td>"
                 f"<td class=n>{r[3]:,}</td><td class=o>{r[4] or ''}</td></tr>" for r in rows)
    tot = int(sum(r[3] for r in rows))
    return f"""<figure><img src="data:image/png;base64,{b64png(flat(D['cells'], cell))}" style="width:{S * cell}px;max-width:100%">
<figcaption><b>{title}</b><br>{S} x {S} stitches = {S / MESH:.1f} x {S / MESH:.1f} in on {MESH} mesh, {tot:,} stitches, {len(set(n for n, _ in D['entries']))} colors
<table><tr><th></th><th>Thread</th><th>Elevation</th><th>Stitches</th><th>Her thread (photo estimate)</th></tr>{tr}</table></figcaption></figure>"""


CSS = """body{font:15px system-ui;background:#faf8f4;color:#222;margin:24px}
.row{display:flex;gap:28px;flex-wrap:wrap;align-items:flex-start}figure{margin:0;max-width:100%}img{display:block;border:1px solid #ccc;image-rendering:pixelated}
img.ref{image-rendering:auto}table{border-collapse:collapse;margin:8px 0;font-size:14px}td,th{padding:2px 10px 2px 0;text-align:left}th{font-weight:600;color:#555}
td span{display:inline-block;width:18px;height:14px;vertical-align:middle;border:1px solid #999}td.n{text-align:right}td.o{color:#666}
footer{margin-top:28px;color:#666;font-size:13px}"""


def patch_stats(cells):
    """(colors, separate 4-connected color patches, smallest band patch in stitches, smallest patch of any color). Cream lines are
    the only cells of their color, so they are left out of the band minimum."""
    cols = np.unique(cells.reshape(-1, 3), axis=0); n, small_band, small_all = 0, 10 ** 9, 10 ** 9
    for c in cols:
        cc, k = ndimage.label(np.all(cells == c, axis=2))
        sz = ndimage.sum(np.ones_like(cc), cc, range(1, k + 1)); n += k
        small_all = min(small_all, int(sz.min()))
        if tuple(c) != tuple(DMC["712"][1]): small_band = min(small_band, int(sz.min()))
    return len(cols), n, small_band, small_all


def run_level(z, water, P, tag, level, want, bands, blend, size, owned):
    """One rung of the smoothing ladder: writes _<tag>_<variant>_<level>_<size>_cells.npy for each wanted variant."""
    L = LEVELS[level]
    for key, title, mode, lines, lake_dmc in P["variants"]:
        if key not in want: continue
        D = design(z, water, size, P, mode, lines, lake_dmc, bands, L["sigma"], L["min_island"], blend, L["label_sigma"], L["label_iters"], L["thin"])
        out = os.path.join(DIRS["cells"], f"_{tag}_{key}_{level}_{size}_cells.npy"); np.save(out, D["cells"])
        nc, npatch, sb, sa = patch_stats(D["cells"])
        gone = [n for i, (n, r) in enumerate(D["entries"]) if r == "band" and not (D["fl"] == i).any()]
        bad = [(D["nums"][i], D["nums"][i + 1]) for i in range(len(D["nums"]) - 1) if de(D["nums"][i], D["nums"][i + 1]) < NEIGH_DE
               and not (D["has_lake"] and i == 0)]
        print(f"[{key} {level}] {out}\n  {L}\n  colors {nc}, patches {npatch}, smallest band patch {sb}, smallest any {sa}, merged {D['merged']}, "
              f"missing bands {gone or 'none'}, neighbor dE<{NEIGH_DE}: {bad or 'none'}")


# rows of the smoothing comparison page: (heading, tag, [(label, cells key)]) ; files that do not exist yet are skipped
SMOOTH_ROWS = [("Old Town Alexandria", "old_town_topo", "agate", [("CURRENT", "agate", "s0"), ("s1", "agate_s1", "s1"), ("s2", "agate_s2", "s2"), ("s3", "agate_s3", "s3")]),
               ("Smith Mountain Fire Tower", "smith_mountain_topo", "agate", [("CURRENT", "agate", "s0"), ("s1", "agate_s1", "s1"), ("s2", "agate_s2", "s2"), ("s3", "agate_s3", "s3")]),
               ("Smith Mountain Fire Tower, lake in blue", "smith_mountain_topo", "lakeblue", [("CURRENT", "lakeblue", "s0")] + [(f"s{i}", f"lakeblue_s{i}", f"s{i}") for i in (1, 2, 3)]),
               ("Smith Mountain, centered on the tower", "smith_mountain_center_topo", "agate", [(f"s{i}" if i else "s0 (default smoothing)", f"agate_s{i}", f"s{i}") for i in range(4)]),
               ("Smith Mountain, centered on the tower, lake in blue", "smith_mountain_center_topo", "lakeblue", [(f"s{i}", f"lakeblue_s{i}", f"s{i}") for i in range(4)])]


def build_page(size=182, cell=3):
    cols = []
    rows_html = []
    for head, tag, _v, items in SMOOTH_ROWS:
        figs = []
        for label, key, lv in items:
            f = os.path.join(DIRS["cells"], f"_{tag}_{key}_{size}_cells.npy")
            if not os.path.exists(f): continue
            cells = np.load(f); nc, npatch, sb, sa = patch_stats(cells); L = LEVELS[lv]
            st = (f"DEM sigma {L['sigma']}, label blur {L['label_sigma']} x{L['label_iters']}, min island {L['min_island']}, thin pieces removed"
                  if L["label_sigma"] else f"DEM sigma {L['sigma']}, no label blur, min island {L['min_island']}")
            figs.append(f"""<figure><img src="data:image/png;base64,{b64png(flat(cells, cell))}" style="width:{size * cell}px;max-width:100%">
<figcaption><b>{label}</b><br>{st}<br>{nc} colors, <b>{npatch} separate patches</b><br>smallest band patch: {sb} stitches</figcaption></figure>""")
        if figs: rows_html.append(f"<h2>{head}</h2><div class=\"row\">{''.join(figs)}</div>")
    html = f"""<!doctype html><meta charset="utf-8"><title>Topo Smoothing</title><style>{CSS}h2{{margin:30px 0 8px}}</style>
<h1>Topo pillows: how smooth?</h1><p>{size} x {size} stitches = {size / MESH:.0f} x {size / MESH:.0f} in on {MESH} mesh, variant A (cream lines) unless a row says lake in blue. Same scale in every picture.
Fewer patches = fewer separate pieces of color to stitch (less fiddly).</p>{''.join(rows_html)}
<footer>Elevation: USGS 3DEP. DMC colors are published values; confirm against a color card.</footer>"""
    out = os.path.join(DIRS["qa"], "topo_smoothing_options.html")
    with open(out, "w") as fh: fh.write(html)
    print("wrote", out)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--place", default="old_town", choices=sorted(PLACES))
    ap.add_argument("--design", help="design folder slug: cells go to its cells/, pages to qa/, the DEM cache to data/, the --png to source/")
    ap.add_argument("--out-dir", help="without --design: put everything here (default: the repo's scratch/topo)")
    ap.add_argument("--size", type=int, default=182, help="stitches per side (182 = 14 in on 13 mesh)")
    ap.add_argument("--bands", type=int, help="colors in the gradient (lake, if any, takes the first); preset default 9")
    ap.add_argument("--center", help="LAT,LON of the square's center (preset default)")
    ap.add_argument("--extent-m", type=float, help="side of the square in meters (preset default)")
    ap.add_argument("--sigma", type=float, default=1.6, help="Gaussian smoothing in stitches (tuned by eye)")
    ap.add_argument("--blend", type=float, help="0 = pure quantile bands; up to 1 = equal-interval meters (preset default)")
    ap.add_argument("--min-island", type=int, default=10, help="merge fragments smaller than this many stitches (spec ~6; 10 reads cleaner)")
    ap.add_argument("--small", type=int, default=130, help="also write this size of the first variant (0 = skip)")
    ap.add_argument("--tag", help="override the output tag (for alternate windows)")
    ap.add_argument("--refetch", action="store_true", help="download the DEM again")
    ap.add_argument("--png", help="flat PNG of the first variant written in the project root (intake source)")
    ap.add_argument("--debug", help="write extra QA images here")
    ap.add_argument("--level", choices=sorted(LEVELS), help="one smoothing rung (s0 = defaults): writes _<tag>_<variant>_<level>_<size>_cells.npy only")
    ap.add_argument("--ladder", action="store_true", help="run s1, s2, s3 (see LEVELS) for --variants, then rebuild the smoothing page")
    ap.add_argument("--variants", help="comma list of variant keys for --level/--ladder (default: the first, agate)")
    ap.add_argument("--page", action="store_true", help="only rebuild topo_smoothing_options.html (in qa/) from the cells on disk")
    a = ap.parse_args()
    DIRS.update(paths.work_dirs(a.design, a.out_dir, "topo"))
    if a.page: build_page(); return
    P = PLACES[a.place]; tag = a.tag or P["tag"]
    center = tuple(float(v) for v in a.center.split(",")) if a.center else P["center"]
    extent = a.extent_m or P["extent"]; bands = a.bands or P["bands"]; blend = P["blend"] if a.blend is None else a.blend
    z, meta = load_dem(P, center, extent, a.refetch)
    pm = meta["window_m"] / z.shape[0]
    print(f"{P['name']}: DEM {z.shape[1]}x{z.shape[0]} px at {pm:.2f} m = {meta['window_m']:.0f} m square, elev {z.min():.1f} to {z.max():.1f} m")
    water, lvl = (None, None)
    if P["lake"]:
        water, lvl = lake_mask(z, pm)
        print(f"lake level {lvl:.1f} m, water {100 * water.mean():.1f}% of the square")
    else:
        print(f"water / near-zero (< 0.3 m): {100 * (z < 0.3).mean():.1f}% of the square")
    owned = owned_list(MESH)
    if a.level or a.ladder:
        want = a.variants.split(",") if a.variants else [P["variants"][0][0]]
        for lv in ([a.level] if a.level else ["s1", "s2", "s3"]): run_level(z, water, P, tag, lv, want, bands, blend, a.size, owned)
        build_page(); return
    cards, first = [], None
    for key, title, mode, lines, lake_dmc in P["variants"]:
        D = design(z, water, a.size, P, mode, lines, lake_dmc, bands, a.sigma, a.min_island, blend)
        out = os.path.join(DIRS["cells"], f"_{tag}_{key}_{a.size}_cells.npy"); np.save(out, D["cells"])
        bad = [(D["nums"][i], D["nums"][i + 1], de(D["nums"][i], D["nums"][i + 1])) for i in range(len(D["nums"]) - 1)]
        bad = [b for b in bad if b[2] < NEIGH_DE and not (D["has_lake"] and b[0] == D["nums"][0])]
        print(f"[{key}] {out}\n  edges (m): {np.round(D['edges'], 2).tolist()}  islands merged: {D['merged']}  neighbor dE<{NEIGH_DE}: {bad or 'none'}")
        for r in legend(D, owned): print("   ", r[1], "|", r[2], "|", r[3], "|", r[4] or "")
        cards.append(card(key, title, a.size, D, owned))
        if first is None: first = D
    if a.small:
        k, t, mode, lines, lake_dmc = P["variants"][0]
        D = design(z, water, a.small, P, mode, lines, lake_dmc, bands, a.sigma, a.min_island, blend)
        out = os.path.join(DIRS["cells"], f"_{tag}_{k}_{a.small}_cells.npy"); np.save(out, D["cells"])
        print(f"[{k} {a.small}] {out}  islands merged: {D['merged']}")
        cards.append(card(k, f"{t} (smaller: {a.small / MESH:.0f} x {a.small / MESH:.0f} in)", a.small, D, owned, cell=6))
    if a.png:
        flat(first["cells"], 6).save(os.path.join(DIRS["source"], a.png)); print("wrote", os.path.join(DIRS["source"], a.png))
    ref = reference_panel(z, meta, first["lab"], P["landmarks"], water, P)
    if a.debug:
        os.makedirs(a.debug, exist_ok=True); ref.save(os.path.join(a.debug, f"{tag}_ref.png"))
        for i, c in enumerate(cards): pass
    box = meta["window_m"]; lat, lon = center
    sub = (f"{box / 1000:.1f} km square, north up, centered {lat:.4f}, {lon:.4f}; elevation {z.min():.0f} to {z.max():.0f} m "
           f"({P['name']}). Bands come from real elevation; {'quantile = every band covers about the same area' }.")
    html = f"""<!doctype html><meta charset="utf-8"><title>{P['name']} Topo Pillow</title><style>{CSS}</style>
<h1>{P['name']}: topographic agate pillow, pick a variant</h1><p>{sub}</p>
<div class="row"><figure><img class="ref" src="data:image/png;base64,{b64png(ref)}" style="width:600px;max-width:100%">
<figcaption><b>Where it is</b><br>Hillshade of the same square, band edges in green, landmarks as red dots.</figcaption></figure></div>
<div class="row">{''.join(cards)}</div>
<footer>Elevation: USGS 3DEP. DMC colors are published values; confirm against a color card. Her threads are photo estimates.</footer>"""
    out = os.path.join(DIRS["qa"], f"{tag}_options.html")
    with open(out, "w") as f: f.write(html)
    print("wrote", out)


if __name__ == "__main__":
    main()
