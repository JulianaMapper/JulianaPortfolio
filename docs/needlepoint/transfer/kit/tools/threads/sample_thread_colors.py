#!/usr/bin/env python3
"""sample_thread_colors.py -- read each skein's hex/RGB off a photo of a thread pack.

PHOTO ESTIMATES ONLY (the maker, 2026-10-10: "be conservative"). These are store product
photos, lit and color-graded by the store (pack 3 is even shot through the plastic bag),
so the values are a starting list, never a basis for auto-swapping a design color. A scan
of the real skeins (dark backing + a white sheet of paper for balance) replaces them.

How: one sample point per skein, placed BY EYE on the middle of the skein, then nudged up to 12 px to the most uniform window (an automatic
row/column split was tried first and was unreliable on wavy skeins: it cut skeins in two
and merged neighbours). Each sample = the median of a 31x31 px window. The sheet
(`thread_colors_photo_sheet.png`) shows every window on its photo next to its swatch,
so a wrong point is easy to see. Label numbers are recorded only where the paper label
clearly lines up with the skein; anything else is null (pearl Craft Thread labels are blank).

After sampling, her hand-added threads and hidden ids from my_threads_extra.json are MERGED into
thread_colors_photo.json (extras appended, hidden ones flagged "hidden": true, never deleted).
See thread_extras.py; add_thread.py edits that file; build_my_threads_page.py draws the page.

Run: ~/.venvs/needlepoint/bin/python3 -m tools.threads.sample_thread_colors
"""
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from tools.threads.thread_extras import ThreadDataError, apply_extras, load_extras

from tools import paths
HALF = 15  # window = 31x31 px
# Which canvas mesh each thread suits (the maker). None = not stated yet; ask, don't guess.
MESH_FIT = {"artiste_pearl": [18],   # 2026-10-10: "really only good for 18" (thin)
            "artiste_metallic": [18],   # same Artiste weight; metallic (sparkle) = accent only
            "iris_pearl": None, "iris_floss": None}

# photo -> (kind, [(x, y, color name, label or None), ...]) in reading order
POINTS = {
    "iris_pack_photo_2026-10-10.png": ("iris_floss", [
        (700, 100, "dark teal", None), (650, 185, "light blue", None, 3),
        (700, 240, "light aqua", None), (700, 320, "sage", "316"),
        (700, 410, "light peach", "303"), (700, 495, "mustard", "306"),
        (700, 585, "dusty pink", "309"), (700, 688, "coral", "312"),
        (700, 780, "cream", None), (700, 850, "dark teal 2", None),
        (700, 932, "light blue 2", None), (700, 1040, "light aqua 2", None),
        (700, 1130, "light aqua 3", None)]),
    "iris_pack_photo_2_2026-10-10.png": ("iris_floss", [
        (700, 120, "rust brown", "270"), (700, 230, "gray brown", None),
        (900, 305, "chartreuse", "289"), (700, 370, "olive", "282"),
        (700, 460, "light tan", "291"), (700, 550, "marigold", None),
        (700, 640, "deep teal", None), (700, 710, "orange", None),
        (650, 790, "light terracotta", "273"), (700, 860, "raspberry", "261"),
        (700, 930, "brick red", "268"), (700, 1020, "burgundy", None),
        (700, 1120, "burgundy 2", None)]),
    "iris_pack_photo_3_2026-10-10.png": ("iris_floss", [
        (120, 550, "gray green", "912"), (205, 550, "gray green 2", "912"),
        (265, 550, "dusty rose", None), (330, 550, "dusty rose 2", None),
        (385, 550, "sea teal", "914"), (445, 550, "sea teal 2", None),
        (495, 550, "apricot tan", "908"), (545, 550, "blue gray", "902"),
        (600, 550, "greige", "910"), (665, 550, "greige 2", None),
        (735, 550, "charcoal", None), (810, 550, "copper", "273"),
        (870, 550, "copper 2", "273")]),
    "pearl_pack_photo_2026-10-10.png": ("iris_pearl", [
        (90, 700, "ochre", None), (190, 700, "orange", None),
        (305, 700, "light yellow", None), (445, 700, "lime", None),
        (565, 700, "jade", None), (655, 700, "white", None),
        (740, 700, "sky blue", None), (845, 700, "beige", None),
        (950, 700, "peach", None), (1050, 700, "light pink", None),
        (1160, 700, "hot pink", None), (1250, 700, "magenta", None)]),
    "pearl_pack_photo_2_2026-10-10.png": ("iris_pearl", [
        (66, 850, "magenta", None, 4), (120, 650, "black", None),
        (220, 650, "royal blue", None), (320, 650, "purple", None),
        (400, 850, "red", None), (455, 650, "hot pink", None),
        (550, 650, "orange", None), (650, 650, "light yellow", None),
        (750, 650, "apricot", None), (850, 650, "caramel", None),
        (950, 650, "lime green", None), (1050, 650, "kelly green", None),
        (1150, 650, "brown", None), (1235, 600, "black 2", None),
        (1240, 180, "white", None)]),
    "artiste_pearl_photo_2026-10-10.png": ("artiste_pearl", [
        (115, 172, "row 1 ball 1", None),
        (335, 172, "row 1 ball 2", None),
        (545, 172, "row 1 ball 3", None),
        (760, 172, "row 1 ball 4", None),
        (970, 172, "row 1 ball 5", None),
        (1190, 172, "row 1 ball 6", None),
        (115, 362, "row 2 ball 1", None),
        (335, 362, "row 2 ball 2", None),
        (545, 362, "row 2 ball 3", None),
        (760, 362, "row 2 ball 4", None),
        (970, 362, "row 2 ball 5", None),
        (1190, 362, "row 2 ball 6", None),
        (115, 557, "row 3 ball 1", None),
        (335, 557, "row 3 ball 2", None),
        (545, 557, "row 3 ball 3", None),
        (760, 557, "row 3 ball 4", None),
        (970, 557, "row 3 ball 5", None),
        (1190, 557, "row 3 ball 6", None),
        (115, 748, "row 4 ball 1", None),
        (335, 748, "row 4 ball 2", None),
        (545, 748, "row 4 ball 3", None),
        (760, 748, "row 4 ball 4", None),
        (970, 748, "row 4 ball 5", None),
        (1190, 748, "row 4 ball 6", None),
        (115, 800, "row 5 ball 1", None),
        (335, 935, "row 5 ball 2", None),
        (545, 935, "row 5 ball 3", None),
        (760, 935, "row 5 ball 4", None),
        (970, 935, "row 5 ball 5", None),
        (1190, 935, "row 5 ball 6", None)]),
    "artiste_metallic_photo_2026-10-10.png": ("artiste_metallic", [
        (225, 200, "white sparkle", None), (225, 262, "gold", None),
        (225, 548, "silver", None), (225, 830, "champagne", None),
        (225, 1110, "silver white", None)]),
}

# Variegated balls (multicolor along the strand): no single hex. Each ball gets its 2-4 main
# colors with their share, from k-means over the thread above + below the paper label.
# Not for color matching; kept for later (e.g. a variegated background fill). Artiste = 18 mesh.
VARIEGATED = {
    "artiste_variegated_photo_2026-10-10.png": ("artiste_variegated",
        [130, 378, 625, 862, 1105],                                   # ball centers x
        [((10, 50), (158, 200)), ((215, 250), (378, 412)), ((425, 460), (585, 605))]),  # y bands per row
}
MESH_FIT["artiste_variegated"] = [18]


def variegated_palette(a, x, bands, half_w=80, k=4):
    import warnings
    from sklearn.cluster import KMeans
    warnings.filterwarnings("ignore", category=RuntimeWarning)  # spurious numpy/Accelerate matmul noise (see CLAUDE.md)
    px = np.concatenate([a[y0:y1, x - half_w:x + half_w].reshape(-1, 3) for y0, y1 in bands])
    px = px[px.sum(axis=1) > 150]                      # drop the dark box/label edge
    km = KMeans(n_clusters=k, n_init=4, random_state=0).fit(px)
    share = np.bincount(km.labels_, minlength=k) / len(px)
    out = [(share[i], km.cluster_centers_[i]) for i in np.argsort(-share) if share[i] >= 0.08]
    return [{"hex": "#%02X%02X%02X" % tuple(c.round().astype(int)), "rgb": [int(v) for v in c.round()],
             "share": round(float(sh), 2)} for sh, c in out]


def main():
    results, rows = [], []
    for fname, (kind, pts) in POINTS.items():
        im = Image.open(paths.threads_dir() / fname).convert("RGB")
        a = np.asarray(im).astype(float)
        crops = []
        for k, (x, y, name, label, *opt) in enumerate(pts, 1):
            half = opt[0] if opt else HALF   # small window = thin visible sliver, no nudge
            # nudge (+/-12 px) to the most uniform window so it sits inside one skein
            if not opt:
                best = None
                for dy in range(-12, 13, 3):
                    for dx in range(-12, 13, 3):
                        w = a[y + dy - half:y + dy + half + 1, x + dx - half:x + dx + half + 1].reshape(-1, 3)
                        sc = w.std(axis=0).sum()
                        if best is None or sc < best[0]:
                            best = (sc, x + dx, y + dy)
                x, y = best[1], best[2]
            win = a[y - half:y + half + 1, x - half:x + half + 1].reshape(-1, 3)
            rgb = np.median(win, axis=0).round().astype(int)
            hexv = "#%02X%02X%02X" % tuple(rgb)
            tid = {"iris_pearl": "P", "iris_floss": "F", "artiste_pearl": "A", "artiste_metallic": "M"}[kind] + f"{len([r for r in results if r['kind'] == kind]) + 1:02d}"
            results.append({"id": tid, "kind": kind, "name": name, "label": label, "hex": hexv,
                            "rgb": [int(v) for v in rgb], "photo": fname, "xy": [x, y],
                            "mesh": MESH_FIT.get(kind),
                            "source": "product photo (estimate, not for auto-swap)"})
            crop = im.crop((x - 60, y - 60, x + 60, y + 60)).resize((120, 120))
            d = ImageDraw.Draw(crop)
            d.rectangle([60 - half, 60 - half, 60 + half, 60 + half], outline=(0, 0, 0), width=2)
            crops.append((crop, tuple(int(v) for v in rgb), f"{tid} {name}", f"{hexv}" + (f"  #{label}" if label else "")))
        rows.append((fname, crops))
    for fname, (kind, xs, rowbands) in VARIEGATED.items():
        im = Image.open(paths.threads_dir() / fname).convert("RGB")
        a = np.asarray(im).astype(float)
        crops = []
        for r, bands in enumerate(rowbands, 1):
            for c, x in enumerate(xs, 1):
                pal = variegated_palette(a, x, bands)
                tid = f"V{len([q for q in results if q['kind'] == kind]) + 1:02d}"
                results.append({"id": tid, "kind": kind, "name": f"row {r} ball {c}", "label": None,
                                "hex": None, "variegated": True, "palette": pal, "photo": fname,
                                "xy": [x, bands[0][0]], "mesh": MESH_FIT.get(kind),
                                "source": "product photo (estimate, not for auto-swap)"})
                y0, y1 = bands[0][0], bands[1][1]
                crop = im.crop((x - 80, y0, x + 80, y1)).resize((120, 120))
                crops.append((crop, pal, f"{tid} variegated", " ".join(p["hex"] for p in pal[:2])))
        rows.append((fname, crops))
    cw, ch = 130, 210
    W = cw * max(len(c) for _, c in rows) + 10
    sheet = Image.new("RGB", (W, len(rows) * (ch + 30) + 10), "white")
    d = ImageDraw.Draw(sheet)
    y = 10
    for fname, crops in rows:
        d.text((10, y), fname, fill=(0, 0, 0))
        for i, (crop, rgb, t1, t2) in enumerate(crops):
            x = 10 + i * cw
            sheet.paste(crop, (x, y + 16))
            if isinstance(rgb, list):                     # variegated: one bar per color, width = share
                x0 = x
                for i2, p in enumerate(rgb):
                    x1 = x + 119 if i2 == len(rgb) - 1 else x0 + round(119 * p["share"] / sum(q["share"] for q in rgb))
                    d.rectangle([x0, y + 140, x1, y + 180], fill=tuple(p["rgb"]))
                    x0 = x1
                d.rectangle([x, y + 140, x + 119, y + 180], outline=(0, 0, 0))
            else:
                d.rectangle([x, y + 140, x + 119, y + 180], fill=rgb, outline=(0, 0, 0))
            d.text((x, y + 184), t1[:20], fill=(0, 0, 0))
            d.text((x, y + 198), t2, fill=(0, 0, 0))
        y += ch + 30
    sheet.save(paths.threads_dir() / "thread_colors_photo_sheet.png")
    try:
        results = apply_extras(results, load_extras(paths.threads_dir()))   # her hand-added threads + hidden ids
    except ThreadDataError as e:
        raise SystemExit(f"PROBLEM in my_threads_extra.json: {e}\nthread_colors_photo.json was NOT updated.")
    (paths.threads_dir() / "thread_colors_photo.json").write_text(json.dumps(results, indent=1))
    for kind in ("artiste_pearl", "artiste_metallic", "artiste_variegated", "iris_pearl", "iris_floss"):
        n = sum(r["kind"] == kind for r in results)
        print(f"{kind}: {n} skeins")
    n_extra = sum(bool(r.get("extra")) for r in results)
    n_hid = sum(bool(r.get("hidden")) for r in results)
    if n_extra or n_hid:
        print(f"merged my_threads_extra.json: {n_extra} added, {n_hid} hidden")
    print("-> thread_colors_photo.json + thread_colors_photo_sheet.png")


if __name__ == "__main__":
    main()
