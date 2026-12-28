#!/usr/bin/env python3
"""dmc_match.py -- map a chart's fitted palette to real DMC floss numbers.

Consumes a `<name>_cells.json` written by chart_resample.py and reports, for
each palette color, the nearest DMC thread with its perceptual distance.

METHOD NOTE (why Lab and not RGB):
    Matching is done in CIE Lab with dE2000, following the precedent set in
    docs/PROCESS-RUNBOOK.md. Nearest-RGB picks
    visibly wrong threads because RGB distance is not perceptual -- equal RGB
    steps in dark reds and light grays are nothing alike to the eye.

ACCURACY CAVEAT (quoted from docs/PROCESS-RUNBOOK.md):
    "Published DMC RGB charts disagree badly -- 921 Copper is listed with
    blue=24 and blue=91 by two reputable charts, 3782 spans a 42-point range.
    Fine for picking thread off a card, disqualifying when the printed dot has
    to match the floss. Scan the actual threads when it matters."
    The table below is published values, used as a STATED ASSUMPTION. Treat the
    output as a shopping shortlist to confirm against a physical color card,
    not as a settled palette.

dE2000 reading guide (rule of thumb for floss):
    < 2   effectively the same color
    2-5   close; a good match
    5-10  usable, visibly different side by side
    > 10  no real match in the table -- the design color is outside DMC's gamut
          for that family, or the table is missing that family

Usage:
    ~/.venvs/needlepoint/bin/python3 -m tools.dmc_match "<name>_cells.json"
        [--max-de 10] [--write-palette OUT.json]

    --write-palette emits a chart_resample.py --palette file with DMC names
    baked into the swatch legend, so the printed chart names real threads.
"""

import argparse
import csv
import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np

# ---------------------------------------------------------------------------
# DMC 6-strand cotton floss, published RGB values.
# Curated to the color families this folder's designs actually use (neutrals,
# grays, blue-grays, denim blues, reds/garnets, skin tones, browns, olives).
# NOT the full ~490-color line -- a match at dE > 10 usually means the needed
# family is missing here, not that DMC lacks the color. Add rows as needed.
# ---------------------------------------------------------------------------
DMC = [
    # --- whites / creams / beige-grays ---
    ("B5200", "Snow White",            (255, 255, 255)),
    ("White", "White",                 (252, 251, 248)),
    ("3865", "Winter White",           (249, 247, 241)),
    ("712",  "Cream",                  (255, 251, 239)),
    ("822",  "Beige Gray Lt",          (231, 226, 211)),
    ("644",  "Beige Gray Med",         (221, 216, 203)),
    ("642",  "Beige Gray Dk",          (164, 152, 120)),
    ("640",  "Beige Gray VDk",         (133, 123,  97)),
    ("3787", "Brown Gray Dk",          ( 98,  93,  80)),
    ("3021", "Brown Gray VDk",         ( 79,  75,  65)),
    ("3024", "Brown Gray VLt",         (235, 234, 231)),
    ("3023", "Brown Gray Lt",          (177, 170, 151)),
    ("3022", "Brown Gray Med",         (142, 144, 120)),
    # --- neutral grays ---
    ("762",  "Pearl Gray VLt",         (236, 236, 236)),
    ("415",  "Pearl Gray",             (211, 211, 214)),
    ("318",  "Steel Gray Lt",          (171, 171, 171)),
    ("414",  "Steel Gray Dk",          (140, 140, 140)),
    ("317",  "Pewter Gray",            (108, 108, 108)),
    ("413",  "Pewter Gray Dk",         ( 86,  86,  86)),
    ("3799", "Pewter Gray VDk",        ( 66,  66,  66)),
    ("310",  "Black",                  (  0,   0,   0)),
    ("535",  "Ash Gray VLt",           ( 99, 100,  88)),
    ("169",  "Pewter Lt",           (132, 132, 132)),
    ("168",  "Pewter VLt",             (196, 196, 196)),
    # --- gray-greens / blue-grays ---
    ("928",  "Gray Green VLt",         (219, 226, 226)),
    ("927",  "Gray Green Lt",          (189, 203, 203)),
    ("926",  "Gray Green Med",         (152, 174, 174)),
    ("3768", "Gray Green Dk",          ( 99, 124, 124)),
    ("924",  "Gray Green VDk",         ( 86, 106, 106)),
    ("3752", "Antique Blue VLt",       (199, 209, 219)),
    ("932",  "Antique Blue Lt",        (162, 181, 198)),
    ("931",  "Antique Blue Med",       (106, 133, 158)),
    ("930",  "Antique Blue Dk",        ( 69,  92, 113)),
    ("3750", "Antique Blue VDk",       ( 56,  76,  94)),
    # --- blues / denim ---
    ("3325", "Baby Blue Lt",           (184, 210, 230)),
    ("334",  "Baby Blue Med",          (115, 159, 193)),
    ("322",  "Baby Blue Dk",           ( 60, 106, 146)),
    ("312",  "Baby Blue VDk",          ( 53,  86, 120)),
    ("803",  "Baby Blue UltVDk",       ( 44,  89, 124)),
    ("336",  "Navy Blue",              ( 23,  48,  83)),
    ("311",  "Navy Blue Med",          ( 28,  56,  84)),
    ("823",  "Navy Blue Dk",           ( 28,  44,  79)),
    ("826",  "Blue Med",               (107, 158, 191)),
    ("825",  "Blue Dk",                ( 71, 129, 165)),
    ("824",  "Blue VDk",               ( 57, 105, 135)),
    ("518",  "Wedgewood Lt",           ( 73, 144, 163)),
    ("517",  "Wedgewood Dk",           ( 59, 118, 143)),
    ("3760", "Wedgewood Med",          ( 52, 127, 158)),
    # --- reds / garnets ---
    ("666",  "Christmas Red Bright",   (227,  29,  66)),
    ("321",  "Christmas Red",          (199,  43,  59)),
    ("304",  "Christmas Red Med",      (183,  31,  51)),
    ("498",  "Christmas Red Dk",       (167,  19,  43)),
    ("349",  "Coral Dk",               (210,  16,  53)),
    ("350",  "Coral Med",              (224,  72,  72)),
    ("351",  "Coral",                  (233, 106, 103)),
    ("817",  "Coral Red VDk",          (187,   5,  31)),
    ("816",  "Garnet",                 (151,  11,  35)),
    ("815",  "Garnet Med",             (135,   7,  31)),
    ("814",  "Garnet Dk",              (123,   0,  27)),
    ("902",  "Garnet VDk",             ( 99,   1,  28)),
    ("3721", "Shell Pink Dk",          (144,  72,  72)),
    ("3722", "Shell Pink Med",         (188, 108, 100)),
    # --- skin tones / desert sand / tan ---
    ("3856", "Mahogany UltVLt",        (255, 211, 181)),
    ("951",  "Tawny Lt",               (255, 226, 207)),
    ("945",  "Tawny",                  (251, 213, 187)),
    ("950",  "Desert Sand Lt",         (238, 211, 196)),
    ("3064", "Desert Sand",            (196, 142, 112)),
    ("407",  "Desert Sand Dk",         (187, 129,  97)),
    ("3773", "Desert Sand Med",        (182, 117,  91)),
    ("3772", "Desert Sand VDk",        (160, 108,  80)),
    ("632",  "Desert Sand UltVDk",     (135,  85,  57)),
    ("437",  "Tan Lt",                 (228, 187, 142)),
    ("436",  "Tan",                    (203, 144,  81)),
    ("435",  "Brown VLt",              (184, 119,  72)),
    ("434",  "Brown Lt",               (152,  94,  51)),
    ("422",  "Hazelnut Brown Lt",      (198, 159, 123)),
    ("3828", "Hazelnut Brown",         (183, 139,  97)),
    ("420",  "Hazelnut Brown Dk",      (160, 112,  66)),
    ("869",  "Hazelnut Brown VDk",     (131,  94,  57)),
    ("977",  "Golden Brown Lt",        (220, 156,  86)),
    ("976",  "Golden Brown Med",       (194, 129,  66)),
    ("3826", "Golden Brown",           (173, 114,  57)),
    # --- browns / coffee ---
    ("433",  "Brown Med",              (122,  69,  31)),
    ("801",  "Coffee Brown Dk",        (101,  57,  25)),
    ("898",  "Coffee Brown VDk",       ( 73,  42,  19)),
    ("938",  "Coffee Brown UltDk",     ( 54,  31,  14)),
    ("3371", "Black Brown",            ( 30,  17,   8)),
    ("400",  "Mahogany Dk",            (143,  67,  15)),
    ("3781", "Mocha Brown Dk",         (107,  87,  67)),
    ("3782", "Mocha Brown Lt",         (177, 155, 135)),
    ("841",  "Beige Brown Lt",         (182, 155, 126)),
    ("840",  "Beige Brown Med",        (154, 124,  92)),
    ("839",  "Beige Brown Dk",         (103,  85,  65)),
    ("838",  "Beige Brown VDk",        ( 89,  73,  55)),
    ("3863", "Mocha Beige Med",        (164, 131,  92)),
    ("3862", "Mocha Beige Dk",         (138, 110,  78)),
    # --- olives / khaki / avocado ---
    ("834",  "Golden Olive VLt",       (219, 190, 127)),
    ("833",  "Golden Olive Lt",        (188, 160,  93)),
    ("832",  "Golden Olive",           (189, 155,  85)),
    ("831",  "Golden Olive Med",       (170, 143,  86)),
    ("830",  "Golden Olive Dk",        (142, 120,  71)),
    ("3013", "Khaki Green Lt",         (185, 185, 130)),
    ("3012", "Khaki Green Med",        (166, 167,  93)),
    ("3011", "Khaki Green Dk",         (137, 138,  88)),
    ("471",  "Avocado Green VLt",      (174, 191, 121)),
    ("470",  "Avocado Green Lt",       (148, 171,  79)),
    ("469",  "Avocado Green",          (114, 132,  60)),
    ("937",  "Avocado Green Med",      ( 98, 113,  51)),
    ("581",  "Moss Green",             (167, 174,  44)),
    ("734",  "Olive Green Lt",         (199, 192, 119)),
    ("733",  "Olive Green Med",        (188, 178, 105)),
    # --- yellows / bright greens (added 2026-10-09 for background fills) ---
    ("727",  "Topaz VLt",              (255, 241, 175)),
    ("744",  "Yellow Pale",            (255, 231, 147)),
    ("3348", "Yellow Green Lt",        (204, 217, 177)),
    ("704",  "Chartreuse Bright",      (158, 207,  52)),
    ("989",  "Forest Green",           (141, 166, 117)),
    ("988",  "Forest Green Med",       (115, 139,  91)),
    # --- purples (small accents) ---
    ("3836", "Grape Lt",               (186, 145, 170)),
    ("3835", "Grape Med",              (148,  96, 138)),
    ("3834", "Grape Dk",               (114,  55, 93)),
    ("327",  "Violet Dk",              ( 99,  54, 102)),
    ("553",  "Violet",                 (152,  84, 145)),
    ("554",  "Violet Lt",              (219, 179, 203)),
]


# ---------------------------------------------------------------------------
# sRGB -> Lab (D65) and CIEDE2000
# ---------------------------------------------------------------------------
# DELIBERATE DUPLICATION (2026-09-15): color_metrics.py now carries the
# vectorized version of this math, and chart_resample.py uses it for palette
# discovery, cell classification and the close-pair guard. The scalar
# implementation below is intentionally NOT replaced by an import: it is the
# independent oracle that color_metrics.py's self-test checks itself against
# (`python3 -m tools.color_metrics` asserts exact agreement over 400 random sRGB
# pairs). Import it here and that test becomes a tautology. If you change the
# color math, change it in color_metrics.py and let the self-test tell you
# whether it still matches this.
# ---------------------------------------------------------------------------
def srgb_to_lab(rgb):
    rgb = np.asarray(rgb, dtype=np.float64) / 255.0
    lin = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
    m = np.array([[0.4124564, 0.3575761, 0.1804375],
                  [0.2126729, 0.7151522, 0.0721750],
                  [0.0193339, 0.1191920, 0.9503041]])
    xyz = lin @ m.T
    white = np.array([0.95047, 1.00000, 1.08883])
    t = xyz / white
    eps, kappa = 216.0 / 24389.0, 24389.0 / 27.0
    f = np.where(t > eps, np.cbrt(t), (kappa * t + 16.0) / 116.0)
    return np.array([116.0 * f[1] - 16.0,
                     500.0 * (f[0] - f[1]),
                     200.0 * (f[1] - f[2])])


def de2000(lab1, lab2):
    L1, a1, b1 = lab1
    L2, a2, b2 = lab2
    C1, C2 = np.hypot(a1, b1), np.hypot(a2, b2)
    Cb = 0.5 * (C1 + C2)
    G = 0.5 * (1 - np.sqrt(Cb ** 7 / (Cb ** 7 + 25.0 ** 7))) if Cb > 0 else 0.0
    a1p, a2p = (1 + G) * a1, (1 + G) * a2
    C1p, C2p = np.hypot(a1p, b1), np.hypot(a2p, b2)
    h1p = np.degrees(np.arctan2(b1, a1p)) % 360.0
    h2p = np.degrees(np.arctan2(b2, a2p)) % 360.0
    dLp = L2 - L1
    dCp = C2p - C1p
    if C1p * C2p == 0:
        dhp = 0.0
    else:
        dh = h2p - h1p
        dhp = dh - 360.0 if dh > 180 else (dh + 360.0 if dh < -180 else dh)
    dHp = 2 * np.sqrt(C1p * C2p) * np.sin(np.radians(dhp) / 2)
    Lbp = 0.5 * (L1 + L2)
    Cbp = 0.5 * (C1p + C2p)
    if C1p * C2p == 0:
        hbp = h1p + h2p
    else:
        s = h1p + h2p
        if abs(h1p - h2p) > 180:
            hbp = (s + 360.0) / 2 if s < 360 else (s - 360.0) / 2
        else:
            hbp = s / 2
    T = (1 - 0.17 * np.cos(np.radians(hbp - 30))
           + 0.24 * np.cos(np.radians(2 * hbp))
           + 0.32 * np.cos(np.radians(3 * hbp + 6))
           - 0.20 * np.cos(np.radians(4 * hbp - 63)))
    dTh = 30 * np.exp(-(((hbp - 275) / 25) ** 2))
    Rc = 2 * np.sqrt(Cbp ** 7 / (Cbp ** 7 + 25.0 ** 7)) if Cbp > 0 else 0.0
    Sl = 1 + (0.015 * (Lbp - 50) ** 2) / np.sqrt(20 + (Lbp - 50) ** 2)
    Sc = 1 + 0.045 * Cbp
    Sh = 1 + 0.015 * Cbp * T
    Rt = -np.sin(np.radians(2 * dTh)) * Rc
    return float(np.sqrt((dLp / Sl) ** 2 + (dCp / Sc) ** 2 + (dHp / Sh) ** 2
                         + Rt * (dCp / Sc) * (dHp / Sh)))




def full_table():
    """The whole DMC line: the curated rows above first (their RGB wins), then every other thread in dmc_full.csv.
    A chart is stored as plain RGB, so a thread is recognized again by its color: two threads that share one RGB are
    nudged one step apart, or a picked thread could come back as its twin."""
    out, seen, have = [], set(), {"BLANC"}
    rows = list(DMC)
    path = Path(__file__).with_name("dmc_full.csv")
    if path.is_file():
        with open(path) as fh:
            rows += [(r["id"].strip(), r["name"].strip(), (int(r["r"]), int(r["g"]), int(r["b"]))) for r in csv.DictReader(fh)]
    for num, name, rgb in rows:
        if num.upper() in have:
            continue
        have.add(num.upper())
        rgb = tuple(rgb)
        while rgb in seen:
            rgb = (rgb[0], rgb[1], rgb[2] - 1 if rgb[2] else 1) if rgb[2] != 1 else (rgb[0], rgb[1] + (1 if rgb[1] < 128 else -1), rgb[2])
        seen.add(rgb)
        out.append((num, name, rgb))
    return out


DMC_ALL = full_table()
DMC_LAB = [(num, name, rgb, srgb_to_lab(rgb)) for num, name, rgb in DMC_ALL]


def nearest_dmc(rgb, n=3):
    lab = srgb_to_lab(rgb)
    scored = sorted(((de2000(lab, dl), num, name, drgb)
                     for num, name, drgb, dl in DMC_LAB), key=lambda r: r[0])
    return scored[:n]


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cells_json")
    ap.add_argument("--max-de", type=float, default=10.0,
                    help="flag matches worse than this dE2000 (default 10)")
    ap.add_argument("--write-palette", metavar="OUT.json",
                    help="emit a chart_resample.py --palette file named by DMC")
    args = ap.parse_args()

    with open(args.cells_json) as fh:
        doc = json.load(fh)
    palette = doc["palette"]
    cells = np.asarray(doc["cells"])
    counts = Counter(cells.ravel().tolist())
    total = int(cells.size)

    print(f"\n{doc.get('name', '?')} -- {doc['nc']}x{doc['nr']} = {total} stitches, "
          f"{len(palette)} palette colors, {doc.get('mesh', '?')}-mesh\n")
    print(f"{'#':>3}  {'design RGB':>15}  {'hex':>8}  {'stitches':>8}  {'%':>5}   "
          f"{'DMC':>6}  {'name':<22}  {'dE':>5}   alt 1 / alt 2")
    print("-" * 118)

    rows, by_dmc = [], {}
    for idx, entry in enumerate(palette):
        rgb = tuple(entry["rgb"] if isinstance(entry, dict) else entry)
        cnt = counts.get(idx, 0)
        if cnt == 0:
            continue
        top = nearest_dmc(rgb, 3)
        de, num, name, drgb = top[0]
        flag = "  <-- WEAK" if de > args.max_de else ""
        alts = " / ".join(f"{t[1]} ({t[0]:.1f})" for t in top[1:])
        print(f"{idx + 1:>3}  {str(rgb):>15}  #{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}  "
              f"{cnt:>8}  {100 * cnt / total:>4.1f}%   {num:>6}  {name:<22}  "
              f"{de:>5.1f}   {alts}{flag}")
        rows.append((idx, rgb, cnt, num, name, drgb, de))
        by_dmc.setdefault(num, []).append((idx + 1, cnt))

    # palette colors that collapse onto one thread == a real merge signal
    dupes = {k: v for k, v in by_dmc.items() if len(v) > 1}
    if dupes:
        print("\nCOLLAPSE: these palette colors match the SAME DMC thread -- in floss they")
        print("are one color, so the chart can drop to fewer threads with no visible loss:")
        for num, members in dupes.items():
            name = next(n for nn, n, _ in DMC if nn == num)
            ids = ", ".join(f"#{i} ({c} st)" for i, c in members)
            print(f"    DMC {num} {name}: {ids}")

    weak = [r for r in rows if r[6] > args.max_de]
    if weak:
        print(f"\n{len(weak)} weak match(es) (dE > {args.max_de:g}) -- the needed family may be")
        print("missing from this table; add rows to DMC[] or pick from a physical card:")
        for idx, rgb, cnt, num, name, drgb, de in weak:
            print(f"    #{idx + 1} {rgb} -> best was {num} {name} at dE {de:.1f}")

    print(f"\nDistinct DMC threads needed: {len(by_dmc)}  ({len(rows)} palette colors)")
    print("Skein counts are NOT estimated here -- yardage per stitch depends on mesh,")
    print("stitch type (continental vs basketweave burns ~1.5x more) and how many of")
    print("the 6 strands you lay. Decide those first, then do the math on stitch counts.")
    print("\nREMINDER: published DMC RGB values disagree between charts (see this")
    print("folder's PROCESS.md). Confirm against a real color card before buying.")

    if args.write_palette:
        out = [{"name": f"{num} {name}", "rgb": list(rgb)}
               for _, rgb, _, num, name, _, _ in rows]
        with open(args.write_palette, "w") as fh:
            json.dump(out, fh, indent=2)
        print(f"\n[write] {args.write_palette} ({len(out)} entries) -- re-render with:")
        print(f"  chart_resample.py \"<image>\" --mesh {doc.get('mesh', 13)} "
              f"--palette {args.write_palette}")


if __name__ == "__main__":
    sys.exit(main())
