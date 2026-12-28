"""Preview background options for a design BEFORE the canvas scan (2026-10-09).

Renders the design centered in the background shape at a NOMINAL mesh (the real run
re-sizes at the scan's measured holes/in, so stitch counts can shift by 1-3), one tile
per option, into ONE self-contained HTML page (images embedded). Each tile carries an option number; the options are also
written next to the page as <name>_background_options.json so `np background <design> <number>` can apply the pick.

    np review <design>            # opens this page together with the Stitch Studio editor
    ~/.venvs/needlepoint/bin/python3 -m tools.preview_backgrounds \
        CELLS.npy --size 3.5 --mesh 13 --name pumpkin_pie --out options.html

The option list is OPTION_SETS[--set or --name] (curated, hand-picked colors for designs we already did), else GENERIC.
Each option is exactly the dict `np background` writes into design.json "background".
"""
import argparse
import base64
import io
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from tools.bg_patterns import compose_background, outside_blank
from tools.dmc_match import nearest_dmc
from tools.color_metrics import rgb_de2000

BG = (255, 255, 255)
TAN = (228, 187, 142)      # DMC 437 Tan Lt
CREAM = (255, 251, 239)    # DMC 712 Cream
BEIGE = (182, 155, 126)    # DMC 841 Beige Brown Lt
BROWN = (107, 87, 67)      # DMC 3781 Mocha Brown Dk
KHAKI = (185, 185, 130)    # DMC 3013 Khaki Green Lt
AVOCADO = (114, 132, 60)   # DMC 469 Avocado Green
RED = (199, 43, 59)        # DMC 321 Christmas Red
YELLOW = (255, 231, 147)   # DMC 744 Yellow Pale
GREEN = (141, 166, 117)    # DMC 989 Forest Green
LTGREEN = (204, 217, 177)  # DMC 3348 Yellow Green Lt

GINGHAM = {"pattern": "gingham", "colors": [CREAM, TAN], "width": 3}
PUMPKIN_PIE = [
    ("PICKED: gingham tan/cream, 3-stitch", GINGHAM),
    ("Gingham + 1-stitch brown border", {**GINGHAM, "border": {"width": 1, "color": BROWN}}),
    ("Gingham + 2-stitch tan border", {**GINGHAM, "border": {"width": 2, "color": TAN}}),
    ("Birthday plaid 7/28, pie neutrals", {"pattern": "plaid", "birthday": "7/28",
                                           "colors": [TAN, CREAM, BROWN]}),
    ("Birthday plaid 7/28 at half size, tan/cream/beige", {"pattern": "plaid",
        "birthday": "7/28", "scale": 0.5, "colors": [TAN, CREAM, BEIGE]}),
    ("Birthday plaid 7/28 at half size, greens + cream", {"pattern": "plaid",
        "birthday": "7/28", "scale": 0.5, "colors": [KHAKI, CREAM, AVOCADO]}),
    ("Birthday plaid 7/28, greens + cream", {"pattern": "plaid", "birthday": "7/28",
                                             "colors": [KHAKI, CREAM, AVOCADO]}),
    ("Birthday plaid 4/8/1, Masters greens", {"pattern": "plaid", "birthday": "4/8/1",
                                               "colors": [KHAKI, AVOCADO, CREAM]}),
    ("Birthday plaid 4/8/1, pie neutrals", {"pattern": "plaid", "birthday": "4/8/1",
                                            "colors": [TAN, CREAM, BROWN]}),
    ("Fall tartan (tan, cream, brown, khaki)", {"pattern": "plaid",
        "sett": [(TAN, 4), (CREAM, 2), (BROWN, 1), (CREAM, 2), (KHAKI, 2)]}),
    ("Buffalo check tan/brown", {"pattern": "plaid", "sett": [(TAN, 3), (BROWN, 3)]}),
    ("Confetti on cream", {"pattern": "confetti", "colors": [CREAM, TAN, KHAKI, BROWN],
                           "density": 0.07}),
]

# Little Blue Truck: the books' barn red / sunny yellow / grass green, none of which
# touch the truck's blues and grays. The source art draws a plain tan ring.
LITTLE_BLUE_TRUCK = [
    ("Like the source: cream + 2-stitch tan ring", {"pattern": "solid", "color": CREAM,
        "border": {"width": 2, "color": TAN}}),
    ("Barn-red gingham, 3-stitch", {"pattern": "gingham", "colors": [CREAM, RED], "width": 3}),
    ("Sunny yellow gingham, 3-stitch", {"pattern": "gingham", "colors": [CREAM, YELLOW], "width": 3}),
    ("Grass green gingham, 3-stitch", {"pattern": "gingham", "colors": [CREAM, GREEN], "width": 3}),
    ("Tan gingham (matches Pumpkin Pie)", GINGHAM),
    ("Red + cream diagonal stripes", {"pattern": "stripes", "direction": "diagonal",
        "width": 2, "gap": 3, "colors": [CREAM, RED]}),
    ("Red dots on cream", {"pattern": "dots", "width": 4, "colors": [CREAM, RED]}),
    ("Farm confetti (red, yellow, green)", {"pattern": "confetti",
        "colors": [CREAM, RED, YELLOW, GREEN], "density": 0.08}),
    ("Barn tartan (red, cream, yellow, green)", {"pattern": "plaid",
        "sett": [(RED, 4), (CREAM, 2), (YELLOW, 1), (CREAM, 2), (GREEN, 2)]}),
    ("Birthday plaid 7/28 half size, red/cream/green", {"pattern": "plaid",
        "birthday": "7/28", "scale": 0.5, "colors": [RED, CREAM, GREEN]}),
    ("Yellow + 2-stitch red ring", {"pattern": "solid", "color": YELLOW,
        "border": {"width": 2, "color": RED}}),
    ("Light green + 1-stitch green ring", {"pattern": "solid", "color": LTGREEN,
        "border": {"width": 1, "color": GREEN}}),
]


# Pink Phone TTYL (2026-10-10): flip-phone pinks/grays/red, so the backgrounds stay out of
# pink and lean Y2K (lavender, baby blue, mint, lime, black). Tall design (20x44), so the
# shape is a 2.5 x 4.25 in rectangle (about 32x55 stitches at 13 mesh).
LAVENDER = (227, 203, 227)  # DMC 211 Lavender Lt
BABYBLUE = (184, 210, 230)  # DMC 3325 Baby Blue
MINT = (162, 214, 173)      # DMC 955 Nile Green Lt
LIME = (158, 207, 52)       # DMC 704 Chartreuse Bright
BLACK = (0, 0, 0)           # DMC 310 Black
PHONE_RECT = {"shape": "rect", "size_in": (2.5, 4.25)}
PINK_PHONE = [
    ("Cream + 2-stitch black ring", {**PHONE_RECT, "pattern": "solid", "color": CREAM,
        "border": {"width": 2, "color": BLACK}}),
    ("Black + cream checker, 2-stitch (Y2K)", {**PHONE_RECT, "pattern": "checker",
        "width": 2, "colors": [CREAM, BLACK]}),
    ("Lavender gingham, 3-stitch", {**PHONE_RECT, "pattern": "gingham",
        "colors": [CREAM, LAVENDER], "width": 3}),
    ("Baby blue gingham, 3-stitch", {**PHONE_RECT, "pattern": "gingham",
        "colors": [CREAM, BABYBLUE], "width": 3}),
    ("Lavender + cream diagonal stripes", {**PHONE_RECT, "pattern": "stripes",
        "direction": "diagonal", "width": 2, "gap": 3, "colors": [CREAM, LAVENDER]}),
    ("Mint dots on cream", {**PHONE_RECT, "pattern": "dots", "width": 4,
        "colors": [CREAM, MINT]}),
    ("Lime + cream checker, 2-stitch", {**PHONE_RECT, "pattern": "checker",
        "width": 2, "colors": [CREAM, LIME]}),
    ("Y2K confetti (lavender, mint, blue, lime)", {**PHONE_RECT, "pattern": "confetti",
        "colors": [CREAM, LAVENDER, MINT, BABYBLUE, LIME], "density": 0.08}),
    ("Birthday plaid 7/28 half size, lavender/cream/blue", {**PHONE_RECT,
        "pattern": "plaid", "birthday": "7/28", "scale": 0.5,
        "colors": [LAVENDER, CREAM, BABYBLUE]}),
    ("Solid lavender + 1-stitch black ring", {**PHONE_RECT, "pattern": "solid",
        "color": LAVENDER, "border": {"width": 1, "color": BLACK}}),
]

# Libby Icon (2026-10-16): the app's teal + garnet/plum + magenta, so the backgrounds echo
# those as thin rings and otherwise stay in soft cream, butter yellow, blush and lavender.
# 23x23 stitches = 1.8 in at 13 mesh; previewed in the 3.6 in circle (Circle_3.6in_13mesh.pdf).
GARNET = (100, 36, 44)      # the icon's own dark color (~DMC 902)
TEAL = (116, 220, 196)      # the icon's own teal
BLUSH = (255, 223, 217)     # DMC 818 Baby Pink
LIBBY = [
    ("Cream + 2-stitch garnet ring", {"pattern": "solid", "color": CREAM,
        "border": {"width": 2, "color": GARNET}}),
    ("Cream + 2-stitch teal ring", {"pattern": "solid", "color": CREAM,
        "border": {"width": 2, "color": TEAL}}),
    ("Butter yellow gingham, 3-stitch", {"pattern": "gingham", "colors": [CREAM, YELLOW], "width": 3}),
    ("Blush gingham, 3-stitch", {"pattern": "gingham", "colors": [CREAM, BLUSH], "width": 3}),
    ("Lavender gingham, 3-stitch", {"pattern": "gingham", "colors": [CREAM, LAVENDER], "width": 3}),
    ("Book-spine plaid (yellow, blush, lavender, mint)", {"pattern": "plaid",
        "sett": [(CREAM, 2), (YELLOW, 2), (CREAM, 1), (BLUSH, 2), (CREAM, 1), (LAVENDER, 2),
                 (CREAM, 1), (MINT, 2)]}),
    ("Yellow dots on cream", {"pattern": "dots", "width": 4, "colors": [CREAM, YELLOW]}),
    ("Confetti (yellow, blush, lavender) on cream", {"pattern": "confetti",
        "colors": [CREAM, YELLOW, BLUSH, LAVENDER], "density": 0.08}),
    ("Birthday plaid 7/28 half size, blush/cream/lavender", {"pattern": "plaid",
        "birthday": "7/28", "scale": 0.5, "colors": [BLUSH, CREAM, LAVENDER]}),
    ("Solid butter yellow + 1-stitch garnet ring", {"pattern": "solid", "color": YELLOW,
        "border": {"width": 1, "color": GARNET}}),
]

# NDLPT (2026-10-16): lavender/pink/green/blue/light-pink letters for a pink + bright green
# 2007 bag. White or cream inside so every letter reads; the bag's pink and green as rings,
# gingham and stripes. A 17x18 block fits a 25-stitch circle but touches a ring; 27 stitches
# (2.25 in at 12 mesh, 1.5 in at 18) leaves room.
W = BG                      # white inside = bare canvas, stitched white
HOTPINK = (244, 124, 180)   # the D's pink
BAGGREEN = (124, 220, 140)  # the L's green
NDLPT = [
    ("White + 2-stitch hot pink ring", {"pattern": "solid", "color": W,
        "border": {"width": 2, "color": HOTPINK}}),
    ("White + 2-stitch green ring", {"pattern": "solid", "color": W,
        "border": {"width": 2, "color": BAGGREEN}}),
    ("Cream + 1-stitch hot pink ring", {"pattern": "solid", "color": CREAM,
        "border": {"width": 1, "color": HOTPINK}}),
    ("Pink gingham, 2-stitch", {"pattern": "gingham", "colors": [W, BLUSH], "width": 2}),
    ("Green gingham, 2-stitch", {"pattern": "gingham", "colors": [W, LTGREEN], "width": 2}),
    ("Pink + green stripes", {"pattern": "plaid", "sett": [(W, 2), (BLUSH, 1), (W, 2), (LTGREEN, 1)]}),
    ("Solid blush + 1-stitch green ring", {"pattern": "solid", "color": BLUSH,
        "border": {"width": 1, "color": BAGGREEN}}),
]

# Needle (2026-10-17): slim gray needle + blue thread on a 25-stitch circle (1.39 in, 18 mesh).
# She wants a FUN STITCH for the background: each option is the print that guides one decorative
# stitch (blocks/dots/stripes mark where the stitch units go). Small repeats only (25-stitch circle
# cut up by 1-stitch lines); fill_enclosed so the needle's eye shows the background.
NEEDLE_STITCHES = [
    ("Checkered Scotch: 3x3 Scotch blocks (blush) + tent blocks (cream)", {"pattern": "checker",
        "colors": [CREAM, BLUSH], "width": 3, "fill_enclosed": True}),
    ("Tomato pincushion: red + Smyrna crosses (or French knots) at the cream dots",
        {"pattern": "dots", "colors": [RED, CREAM], "width": 3, "fill_enclosed": True}),
    # Diagonal mosaic (checked against Coco Frank Studio's diagram 2026-10-17): stitches slant /, over 1 then 2
    # intersections, rows run \ (top-left to bottom-right). One row covers exactly 3 diagonal lines of
    # cells (long = lines d and d+2, short = d+1), so a two-color version needs 3 + 3 bands, not 2 + 2.
    ("Diagonal mosaic, 2 colors: one 3-wide band = one stitch row", {"pattern": "diagonal_mosaic",
        "colors": [CREAM, LAVENDER], "fill_enclosed": True}),
    ("Gingham in mosaic stitch, 4-stitch checks (2 mosaic units each), mint", {"pattern": "gingham",
        "colors": [CREAM, MINT], "width": 4, "fill_enclosed": True}),
    ("Mosaic stitch, one color: pale yellow", {"pattern": "solid", "color": YELLOW, "fill_enclosed": True}),
    ("Brick stitch, one color: linen (looks like fabric)", {"pattern": "solid", "color": TAN,
        "fill_enclosed": True}),
]

# Needle, round 2 (2026-10-17): she picked DIAGONAL MOSAIC; colors from her Artiste pearl (Hobby Lobby,
# 18 mesh only). Hex = store-photo ESTIMATES (threads/thread_colors_photo.json), real balls run lighter.
# Skipped: A12/A29 (too close to the gray needle), A19 sage (close to the blue thread).
A05, A15, A17, A23, A24, A27, A30 = ((219, 164, 72), (195, 105, 94), (170, 151, 171), (216, 179, 189),
                                     (199, 187, 166), (178, 86, 108), (200, 169, 103))
def _dm(*cols): return {"pattern": "diagonal_mosaic", "colors": list(cols), "fill_enclosed": True}
P20, P23 = (246, 218, 145), (136, 175, 93)   # Iris pearl light yellow, lime green (photo estimates)
# PICKED 2026-10-17 ("Preppy"): thread P11 hot pink + needle A22 baked into _needle_cells.npy; paste into BACKGROUND:
NEEDLE_PICKED = {"shape": "circle", "size_in": 1.5,  # 27 st on 18 mesh = same size as NDLPT
                 "pattern": "diagonal_mosaic", "colors": [P23, P20],
                 "fill_enclosed": True}
NEEDLE = [
    ("PICKED: Preppy, P23 lime + P20 light yellow", NEEDLE_PICKED),
    ("A23 blush + A24 cream", _dm(A23, A24)),
    ("A23 blush + A17 lavender", _dm(A23, A17)),
    ("A15 coral + A23 blush", _dm(A15, A23)),
    ("A27 rose + A23 blush", _dm(A27, A23)),
    ("A05 gold + A24 cream", _dm(A05, A24)),
    ("A05 gold + A30 light gold (tonal)", _dm(A05, A30)),
    ("A23 blush only (texture, no stripes)", _dm(A23)),
    ("A15 coral only (texture, no stripes)", _dm(A15)),
]

# Needle, round 3 (2026-10-17): she switched to BYZANTINE SCOTCH, CLASSIC (over-4 ground). Colors: white (printed as a
# light gray guide, because white is bare canvas and white lines vanish) + bright green = NDLPT's bag green, so the two
# minis match. Tile classes: A = over-4 Byzantine ground, B = Scotch boxes.
WGUIDE = (210, 210, 210)    # stitch it WHITE (P06 / P27 pearl); gray only so the lines show on the canvas
def _bz(ground, boxes): return {"pattern": "stitch", "stitch": "byzantine_scotch_classic",
                                "colors": [ground, boxes], "fill_enclosed": True}
NEEDLE_BYZ = [
    ("White ground (gray guide) + bright green Scotch boxes", _bz(WGUIDE, BAGGREEN)),
    ("Bright green ground + white Scotch boxes (gray guide)", _bz(BAGGREEN, WGUIDE)),
    ("All bright green: one thread, light/dark shades only mark the units",
     {"pattern": "stitch", "stitch": "byzantine_scotch_classic", "tonal": BAGGREEN, "fill_enclosed": True}),
    ("White ground + P23 lime boxes (lime you own)", _bz(WGUIDE, P23)),
    ("Bright green ground + hot pink boxes", _bz(BAGGREEN, HOTPINK)),
]

# FAST backgrounds (2026-10-17, the maker on the truck: "that is so much background ... what would go incredibly quickly?").
# Ranked by stitch count (needle in-and-outs) with debug/stitch_patterns/speed_rank.py: the truck's background is 854 tent
# stitches; these need 33-58% as many. One thread (tonal: the two shades only show you the units), her picked green + ring.
TRUCK_GREEN, TRUCK_RING = (204, 217, 177), (141, 166, 117)
def _fast(st, base, **kw): return {"pattern": "stitch", "stitch": st, "tonal": base, "fill_enclosed": False, **kw}
TRUCK_FAST = [
    ("Now: tent / basketweave, 854 stitches", {"pattern": "solid", "color": TRUCK_GREEN,
        "border": {"width": 2, "color": TRUCK_RING}}),
    ("Byzantine, classic (over 4): 311 stitches, 36%", _fast("byzantine_classic", TRUCK_GREEN, border={"width": 2, "color": TRUCK_RING})),
    ("Double Brick (upright pairs over 4): 283 stitches, 33%", _fast("double_brick", TRUCK_GREEN, border={"width": 2, "color": TRUCK_RING})),
    ("Bargello flame (over 4): 282 stitches, 33%", _fast("bargello_flame", TRUCK_GREEN, border={"width": 2, "color": TRUCK_RING})),
    ("Wide Byzantine (over 3): 381 stitches, 45%", _fast("byzantine_wide", TRUCK_GREEN, border={"width": 2, "color": TRUCK_RING})),
    ("Brick (upright over 2): 475 stitches, 56%, almost no fiddly bits", _fast("brick", TRUCK_GREEN, border={"width": 2, "color": TRUCK_RING})),
    ("Byzantine (over 2): 497 stitches, 58%, almost no fiddly bits", _fast("byzantine", TRUCK_GREEN, border={"width": 2, "color": TRUCK_RING})),
]

# NDLPT cool stitch (2026-10-17): the pink is baked into _ndlpt_pink_circle_cells.npy, so these use
# debug/ndlpt/_ndlpt_letters_guide_cells.npy (letters = light gray guide, stitch them WHITE; pink -> background).
# One hot pink thread (tonal), 27-stitch circle like the Needle.
NDLPT_STITCH = [
    ("Now: solid hot pink, tent, 475 stitches", {"pattern": "solid", "color": HOTPINK, "fill_enclosed": True}),
    ("Byzantine Scotch, classic: matches the Needle, 237 stitches", {**_fast("byzantine_scotch_classic", HOTPINK), "fill_enclosed": True}),
    ("Smyrna Cross (over 2): little raised bumps, 253 stitches", {**_fast("smyrna_2", HOTPINK), "fill_enclosed": True}),
    ("Bargello flame: zigzag flames, 174 stitches", {**_fast("bargello_flame", HOTPINK), "fill_enclosed": True}),
    ("Byzantine (over 2): ribbon stairs, 295 stitches", {**_fast("byzantine", HOTPINK), "fill_enclosed": True}),
    ("Hungarian: little diamonds, 220 stitches", {**_fast("hungarian", HOTPINK), "fill_enclosed": True}),
    ("Diagonal mosaic: fine diagonal texture, 356 stitches", {"pattern": "diagonal_mosaic", "tonal": HOTPINK, "fill_enclosed": True}),
]

# Buffalo plaid shirt (2026-10-19): 43 x 40 on 18 mesh; 3.0 x 2.8 in rect = 54 x 50, about 5 stitches around it.
HUNTER = (27, 83, 47)      # DMC 890 Pistachio Green Ult Dk
PALEGRAY = (236, 236, 236) # DMC 762 Pearl Gray VLt
SHIRT_RECT = {"shape": "rect", "size_in": (3.75, 4.0)}   # v2 shirt 57 x 63 (was 3.0 x 2.8 for v1 43 x 40)
BUFFALO_SHIRT = [
    ("Cream, solid", {**SHIRT_RECT, "pattern": "solid", "color": CREAM}),
    ("Cream + 2-stitch hunter green border", {**SHIRT_RECT, "pattern": "solid", "color": CREAM,
        "border": {"width": 2, "color": HUNTER}}),
    ("Hunter green, solid (Christmas)", {**SHIRT_RECT, "pattern": "solid", "color": HUNTER}),
    ("Hunter green + cream snow dots", {**SHIRT_RECT, "pattern": "dots", "colors": [HUNTER, CREAM], "width": 3}),
    ("Tan (cabin), solid", {**SHIRT_RECT, "pattern": "solid", "color": TAN}),
    ("Pale gray, solid", {**SHIRT_RECT, "pattern": "solid", "color": PALEGRAY}),
    ("4.5 in circle, cream + hunter ring", {"shape": "circle", "size_in": 4.5, "pattern": "solid",
        "color": CREAM, "border": {"width": 2, "color": HUNTER}}),
]

# Buffalo shirt v2 decorative stitches (2026-10-19): 57 x 63 shirt (3.2 x 3.5 in) on a 3.75 x 4.0 in rect (68 x 72).
# One thread each (tonal pair only shows the stitch units; tan, since a cream pair is invisible on screen). Woven/fabric stitches suit a flannel shirt.
SHIRT_RECT2 = {"shape": "rect", "size_in": (3.75, 4.0)}
def _sr(st, base, **kw): return {**SHIRT_RECT2, **_fast(st, base), **kw}
BUFFALO_STITCHES = [
    ("Tent / basketweave, cream (plain, for comparison)", {**SHIRT_RECT2, "pattern": "solid", "color": CREAM}),
    ("Woven trellis, tan: looks like woven fabric", _sr("woven_trellis", TAN)),
    ("Wicker, tan: cabin basket", _sr("wicker", TAN)),
    ("Brick, tan: like linen, fast", _sr("brick", TAN)),
    ("Corduroy, tan: soft vertical ribs", _sr("corduroy", TAN)),
    ("Scotch boxes, tan: echoes the checks", _sr("scotch", TAN)),
    ("Alternating Scotch, cream", _sr("alternating_scotch", TAN)),
    ("Diagonal mosaic, tan", {**SHIRT_RECT2, "pattern": "diagonal_mosaic", "tonal": TAN, "fill_enclosed": False}),
    ("Hungarian, tan: little diamonds", _sr("hungarian", TAN)),
    ("Byzantine classic, tan: ribbon stairs", _sr("byzantine_classic", TAN)),
    ("Smyrna cross, tan: raised bumps like snow", _sr("smyrna_2", TAN)),
    ("Woven trellis, hunter green (Christmas)", _sr("woven_trellis", HUNTER)),
    ("Byzantine classic, hunter green", _sr("byzantine_classic", HUNTER)),
]

# Candle crown (2026-10-20): 84 x 32 = 6.5 x 2.5 in on 13 mesh; 7.25 x 3.25 in rect = 94 x 42, about 5 stitches around.
# Gender-neutral, her Iris pearls. "outside only" = fill_enclosed False: the crown's inside stays white like the inspiration.
CROWN_RECT = {"shape": "rect", "size_in": (7.25, 3.25)}
P07, P15, P20, P24, P17, P05, P02 = (114, 148, 172), (21, 48, 119), (246, 218, 145), (54, 107, 66), (189, 69, 71), (96, 172, 150), (215, 135, 89)
CANDLE_CROWN = [
    ("Cream, outside only (crown stays white inside)", {**CROWN_RECT, "pattern": "solid", "color": CREAM}),
    ("Cream everywhere, inside too", {**CROWN_RECT, "pattern": "solid", "color": CREAM, "fill_enclosed": True}),
    ("P07 sky blue gingham, 3-stitch, outside only", {**CROWN_RECT, "pattern": "gingham", "colors": [CREAM, P07], "width": 3}),
    ("P20 yellow gingham, 3-stitch, outside only", {**CROWN_RECT, "pattern": "gingham", "colors": [CREAM, P20], "width": 3}),
    ("Rainbow confetti on cream, outside only", {**CROWN_RECT, "pattern": "confetti",
        "colors": [CREAM, P17, P02, P20, P24, P07], "density": 0.07}),
    ("Rainbow confetti on cream, everywhere", {**CROWN_RECT, "pattern": "confetti",
        "colors": [CREAM, P17, P02, P20, P24, P07], "density": 0.06, "fill_enclosed": True}),
    ("P05 jade + cream diagonal stripes, outside only", {**CROWN_RECT, "pattern": "stripes", "direction": "diagonal",
        "width": 2, "gap": 3, "colors": [CREAM, P05]}),
    ("P15 royal blue, solid, outside only (crown pops)", {**CROWN_RECT, "pattern": "solid", "color": P15}),
    ("P24 kelly green, solid, outside only", {**CROWN_RECT, "pattern": "solid", "color": P24}),
]

# Generic options for a design with no curated set (np review): neutrals that sit behind almost any art. The colors are
# starting points; the maker picks a look, then a swap to her own threads happens after (np background takes any JSON).
SAGE, DUSTYBLUE = (190, 205, 175), (170, 195, 215)
GENERIC = [
    ("Cream, solid", {"pattern": "solid", "color": CREAM}),
    ("Cream + 2-stitch tan ring", {"pattern": "solid", "color": CREAM, "border": {"width": 2, "color": TAN}}),
    ("Tan + cream gingham", {"pattern": "gingham", "colors": [CREAM, TAN]}),
    ("Sage + cream gingham", {"pattern": "gingham", "colors": [CREAM, SAGE]}),
    ("Dusty blue + cream gingham", {"pattern": "gingham", "colors": [CREAM, DUSTYBLUE]}),
    ("Diagonal stripes, cream + tan", {"pattern": "stripes", "direction": "diagonal", "width": 2, "gap": 3, "colors": [CREAM, TAN]}),
    ("Checker, 3-stitch, cream + sage", {"pattern": "checker", "width": 3, "colors": [CREAM, SAGE]}),
    ("Dots on cream", {"pattern": "dots", "width": 4, "colors": [CREAM, TAN]}),
    ("Confetti on cream", {"pattern": "confetti", "colors": [CREAM, TAN, SAGE, DUSTYBLUE], "density": 0.07}),
    ("Diagonal mosaic, tonal tan", {"pattern": "diagonal_mosaic", "tonal": TAN}),
    ("Byzantine Scotch, tonal sage", {"pattern": "stitch", "stitch": "byzantine_scotch_classic", "tonal": SAGE}),
    ("Brick stitch, tonal tan", {"pattern": "stitch", "stitch": "brick", "tonal": TAN}),
    ("Hungarian, tonal dusty blue", {"pattern": "stitch", "stitch": "hungarian", "tonal": DUSTYBLUE}),
]

# Decorative stitches (12/20, web tool "Want help with a background?"): the lazy, forgiving fills she likes, diagonal
# and box stitches (no upright stitches: they cover poorly). Each is one thread color, so the printed lines guide the stitch.
_ds = lambda key, color: {"pattern": "stitch", "stitch": key, "tonal": color}
DECORATIVE = [
    ("Plain basketweave, cream (for comparison)", {"pattern": "solid", "color": CREAM}),
    ("Brick, cream: fast, looks like linen", _ds("brick", CREAM)),
    ("Mosaic, tan: tiny boxes", _ds("mosaic", TAN)),
    ("Diagonal mosaic, sage", {"pattern": "diagonal_mosaic", "tonal": SAGE}),
    ("Cashmere, dusty blue: little slanted blocks", _ds("cashmere", DUSTYBLUE)),
    ("Scotch boxes, tan", _ds("scotch", TAN)),
    ("Alternating Scotch, sage: checkerboard texture", _ds("alternating_scotch", SAGE)),
    ("Hungarian, dusty blue: little diamonds", _ds("hungarian", DUSTYBLUE)),
    ("Byzantine, sage: ribbon stairs", _ds("byzantine_classic", SAGE)),
    ("Jacquard, tan: zigzag stairs", _ds("jacquard", TAN)),
    ("Woven trellis, cream: looks woven", _ds("woven_trellis", CREAM)),
    ("Smyrna cross, cream: raised bumps", _ds("smyrna_2", CREAM)),
]

OPTION_SETS = {"decorative": DECORATIVE, "candle_crown": CANDLE_CROWN, "buffalo_shirt": BUFFALO_SHIRT, "buffalo_shirt_stitches": BUFFALO_STITCHES, "pumpkin_pie": PUMPKIN_PIE, "little_blue_truck": LITTLE_BLUE_TRUCK,
               "pink_phone_ttyl": PINK_PHONE, "libby_icon": LIBBY,
               "ndlpt_12mesh": NDLPT, "ndlpt_18mesh": NDLPT,
               "needle": NEEDLE, "needle_stitches": NEEDLE_STITCHES,
               "needle_byzantine": NEEDLE_BYZ,
               "truck_fast": TRUCK_FAST, "ndlpt_stitch": NDLPT_STITCH, "generic": GENERIC}
SIZE_NOTES = {"buffalo_shirt_stitches": "57 x 63 stitch shirt (3.2 x 3.5 in, 5-stitch checks) on a 3.75 x 4.0 in rectangle (68 x 72)", "buffalo_shirt": "57 x 63 stitch shirt (3.2 x 3.5 in) on 3.75 x 4.0 in rectangles (68 x 72), or a 4.5 in circle", "pink_phone_ttyl": "2.5 x 4.25 in rectangle around the 20 x 44 stitch phone "
              "(1.5 x 3.4 in at 13 mesh)"}


def base_shape(size_in):
    """The page's default shape: one number = a circle that wide, (w, h) = an oval, or a dict = that base spec
    (e.g. {"shape": "oval", "size_in": [4.5, 4.75], "offset": [-3, 0]}; BA CAT, 2026-11-15)."""
    if isinstance(size_in, dict):
        return dict(size_in)
    if isinstance(size_in, (tuple, list)):
        return {"shape": "oval", "size_in": [float(size_in[0]), float(size_in[1])]}
    return {"shape": "circle", "size_in": size_in}


def shape_note(size_in, mesh):
    kind = "oval"
    if isinstance(size_in, dict):
        kind = {"rect": "rectangle"}.get(size_in.get("shape"), size_in.get("shape", "oval"))
        size_in = size_in["size_in"]
    if isinstance(size_in, (tuple, list)):
        w, h = size_in
        return f"{w:g} x {h:g} in {kind} ({round(w * mesh)} x {round(h * mesh)} stitches)"
    return f"{size_in}in circle ({round(size_in * mesh)} stitches across)"


def compose(des, spec, size_in, mesh):
    spec = {**base_shape(size_in), **spec}
    size = spec["size_in"]                   # (w, h) for "rect", same as build_transfer.py
    w_in, h_in = (size, size) if spec["shape"] in ("circle", "square") else size
    bw, bh = round(w_in * mesh), round(h_in * mesh)
    cells, rep = compose_background(des, spec, bw, bh, BG)
    return cells, f"{spec['shape']} {bw}x{bh}", rep["outside"]


CANVAS_GRAY = (168, 178, 200)


def tile(cells, px=14):
    h, w = cells.shape[:2]
    cells = cells.copy()
    cells[outside_blank(np.all(cells == np.array(BG), axis=2))] = CANVAS_GRAY      # so a cream or white fill shows up
    im = Image.fromarray(cells).resize((w * px, h * px), Image.NEAREST)
    d = ImageDraw.Draw(im)
    for x in range(0, w * px + 1, px):          # faint mesh so stitches read as stitches
        d.line([x, 0, x, h * px], fill=(225, 225, 225))
    for y in range(0, h * px + 1, px):
        d.line([0, y, w * px, y], fill=(225, 225, 225))
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return base64.b64encode(buf.getvalue()).decode()


def render_page(npy, size_in, mesh, name, out_html, option_set=None, current=None, size_note=None):
    """Write the background-options page for a design .npy and return the option list [{id, label, spec}].
    current = the design's existing background (design.json), shown first as 'Current pick'. Ids are 1-based."""
    des = np.load(npy)
    design_cols = {tuple(int(v) for v in c) for c in des.reshape(-1, 3)} - {BG}
    options = list(OPTION_SETS.get(option_set or name, GENERIC))
    if current:
        options = [("Current pick (design.json)", current)] + options
    options = [("No background: the bare design", None)] + options
    cards, listing = [], []
    for i, (label, spec) in enumerate(options):
        if spec is None:
            cells, bw, n_out = des, "bare design", 0
            bg_cols = set()
        else:
            cells, bw, n_out = compose(des, spec, size_in, mesh)
            bg_cols = {tuple(int(v) for v in c) for c in cells.reshape(-1, 3)} - design_cols - {BG}
        rows = []
        if spec and spec.get("tonal"):            # one thread; the lighter print shade only guides the stitches
            bg_cols = {tuple(int(v) for v in spec["tonal"])}
        for c in sorted(bg_cols):
            de, num, nm, _ = nearest_dmc(c, 1)[0]
            near = min(rgb_de2000(c, d) for d in design_cols) if design_cols else 99
            warn = " \u26a0 close to a design color" if near < 10 else ""
            rows.append(f'<li><span class="sw" style="background:rgb{c}"></span>'
                        f'DMC {num} {nm} <small>(dE {de:.1f}; {near:.0f} from nearest design color){warn}</small></li>')
        cards.append(f'<figure><img src="data:image/png;base64,{tile(cells)}" alt="{label}">'
                     f'<figcaption><b>#{i} &nbsp;{label}</b><ul>{"".join(rows)}</ul></figcaption></figure>')
        listing.append({"id": i, "label": label,
                        "spec": None if spec is None else {**base_shape(size_in), **spec}})
        print(f"#{i} {label}: {bw} st, {n_out} design stitches past edge, bg colors {sorted(bg_cols)}")

    html = f"""<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{name} backgrounds</title><style>
body{{font:15px/1.4 -apple-system,system-ui,sans-serif;margin:24px;background:#faf8f5;color:#222}}
h1{{font-size:22px}} .grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(320px,1fr));gap:24px}}
figure{{margin:0;background:#fff;padding:12px;border-radius:8px;box-shadow:0 1px 3px #0002}}
img{{width:100%;image-rendering:pixelated}} ul{{padding-left:0;list-style:none;margin:6px 0 0}}
.sw{{display:inline-block;width:14px;height:14px;border:1px solid #999;vertical-align:-2px;margin-right:6px}}
small{{color:#666}}</style></head><body>
<h1>{name.replace('_', ' ').replace('-', ' ').title()}: background options, {mesh:g}-mesh</h1>
<p>{size_note or SIZE_NOTES.get(name, shape_note(size_in, mesh))}</p>
<p>Tell Claude the number of the one you like (or describe changes). One square = one stitch. White enclosed by the design stays bare canvas (stitch it white).
Final stitch counts are set from the canvas scan's measured mesh.</p>
<div class="grid">{''.join(cards)}</div></body></html>"""
    out_html = Path(out_html)
    out_html.parent.mkdir(parents=True, exist_ok=True)
    out_html.write_text(html)
    out_html.with_suffix(".json").write_text(json.dumps(listing, indent=1))
    print("wrote", out_html)
    return listing


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("npy")
    ap.add_argument("--size", type=float, default=3.5)
    ap.add_argument("--mesh", type=float, default=13)
    ap.add_argument("--name", default="design")
    ap.add_argument("--set", default=None, help="option set name in OPTION_SETS (default: --name, else generic)")
    ap.add_argument("--out", required=True, help="output .html (the options .json is written beside it)")
    a = ap.parse_args()
    render_page(a.npy, a.size, a.mesh, a.name, a.out, option_set=a.set)


if __name__ == "__main__":
    main()
