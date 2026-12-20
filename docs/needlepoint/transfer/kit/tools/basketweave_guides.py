#!/usr/bin/env python3
"""Basketweave row lines that tell her WHEN TO CARRY and WHEN TO RESTART (the maker, 2026-12-01: "don't jump when a motif
is in the way -- yes but the stitch should tell us that").

One printed line per diagonal row of the area (rows run on the \\ diagonal, across the / slant of tent), two alternating
colors (blue = poles = downhill, orange = steps = uphill; see memory basketweave-row-lines). New here:
  * CARRY: where a motif interrupts a row for <= MAX_HOP stitches AND the thread can't show through (every hopped stitch is
    stitched and not lighter than the area's thread), the two pieces stay ONE row joined by a DASHED bridge over the motif.
  * RESTART: a longer gap, a hop over bare canvas, or a hop behind lighter stitches = the row stops; the far side is its own
    row (and usually its own patch).
  * PATCHES: area cells joined by rows and carries; each patch gets a START RING at its top-right stitch (where basketweave
    starts). Stitch one patch, end the thread, start the next at its ring.
Writes design.json transfer.guide_lines entries named bw_* (others kept; --remove takes them out) and qa/basketweave_plan.png.

    python -m tools.basketweave_guides <slug> [--color R,G,B | --bare] [--cells PATH] [--max-hop 3] [--flip] [--preview-only]

--bare = the area is the bare-canvas background (white cells), e.g. a basketweave background; --color = one design color.
--flip swaps which parity is blue (check against the blank scan's weave: blue must sit on the poles).
"""
import argparse, datetime, json, os, shutil, sys
import numpy as np

from tools import paths  # noqa: E402

MAX_HOP = 3                       # longest carry behind a motif, in stitches (trainer rule: rows hop behind letters max 3)
SHOW_DL = 8                       # a carry shows through stitches LIGHTER than the thread by more than this L*
COL = {0: (70, 105, 170), 1: (210, 140, 70)}     # A blue, B orange (her two colors)
# her 12/1: no background wash; neighboring patches switch LINE colors instead. Each scheme = (downhill, uphill).
SCHEMES = [((70, 105, 170), (210, 140, 70)),       # blue / orange (the usual)
           ((150, 115, 205), (100, 180, 110)),     # light purple / light green
           ((60, 160, 170), (215, 110, 150))]      # teal / pink, only where a patch touches both others
WIDTH = 0.12
DASH = (0.35, 0.3)                # dash on/off in pitches
TINY = 4                          # patches under 4 stitches = just tent: nothing printed (no lines or ring)


def lstar(rgb):
    c = np.asarray(rgb, float) / 255.0
    c = np.where(c > 0.04045, ((c + 0.055) / 1.055) ** 2.4, c / 12.92)
    y = c[..., 0] * 0.2126 + c[..., 1] * 0.7152 + c[..., 2] * 0.0722
    return np.where(y > 0.008856, 116 * np.cbrt(y) - 16, 903.3 * y)


def plan(area, cells_rgb, thread_rgb, max_hop=MAX_HOP, flip=False):
    """area: HxW bool. Returns (rows, patches): rows = [{"k", "segs": [[(r,c)...], ...], "hops": [[(r,c)...]...]}] one per
    printed row (segs joined by carries); patches = list of sets of row indices, with "start" cell."""
    H, W = area.shape
    bare = (cells_rgb == 255).all(-1)
    L = lstar(cells_rgb); Lt = float(lstar(np.array(thread_rgb)))
    rows = []
    for k in range(-(H - 1), W):
        diag = [(r, r + k) for r in range(H) if 0 <= r + k < W]
        runs, cur = [], []
        for rc in diag:
            if area[rc]:
                cur.append(rc)
            elif cur:
                runs.append(cur); cur = []
        if cur: runs.append(cur)
        if not runs: continue
        row = {"k": k, "segs": [runs[0]], "hops": []}
        for nxt in runs[1:]:
            a, b = row["segs"][-1][-1], nxt[0]
            gap = [(r, r + k) for r in range(a[0] + 1, b[0])]
            ok = len(gap) <= max_hop and all(not bare[g] and L[g] <= Lt + SHOW_DL for g in gap)   # light thread behind darker stitches can't show
            if ok:
                row["hops"].append(gap); row["segs"].append(nxt)
            else:
                rows.append(row); row = {"k": k, "segs": [nxt], "hops": []}
        rows.append(row)
    # patches = stretches you can stitch without stopping: sweep the diagonals from the top-right corner (k high -> low);
    # a row continues the patch of the row before it only when they touch one-to-one. Where an ornament splits the rows,
    # merges them, or a new pocket opens, a NEW patch starts (= stop, end the thread, restart at its ring).
    cells_of = [set(rc for sg in rw["segs"] for rc in sg) for rw in rows]
    by_k = {}
    for i, rw in enumerate(rows): by_k.setdefault(rw["k"], []).append(i)
    def touches(i, j):
        A, B = cells_of[i], cells_of[j]
        return any((r, c + 1) in B or (r - 1, c) in B for r, c in A)
    pid = {}; patches = []
    for k in sorted(by_k, reverse=True):
        prev = by_k.get(k + 1, [])
        claimed = set()
        for i in sorted(by_k[k], key=lambda i: -len(cells_of[i])):       # bigger rows pick first
            up = [pid[j] for j in prev if touches(i, j) and pid[j] not in claimed]
            if up:      # keep going: continue the biggest patch it touches (a split's other side / a rejoin just ends there)
                q = max(up, key=lambda q: patches[q]["size"])
                pid[i] = q; claimed.add(q); patches[q]["rows"].append(i); patches[q]["size"] += len(cells_of[i])
            else:       # nothing above it to continue: stop, start a new patch here
                pid[i] = len(patches); claimed.add(pid[i]); patches.append({"rows": [i], "size": len(cells_of[i])})
    for p in patches:
        cellsp = [rc for i in p["rows"] for rc in cells_of[i]]
        first = rows[p["rows"][0]]
        p["start"] = min((rc for sg in first["segs"] for rc in sg), key=lambda rc: rc[0])   # top end of its first row
        p["n"] = len(cellsp)
    patches.sort(key=lambda p: (p["start"][0], -p["start"][1]))
    return rows, patches


def color_of(k, flip, scheme=0):
    return SCHEMES[scheme][(k % 2) ^ (1 if flip else 0)]


def guide_lines(rows, patches, flip=False, shape=None):
    out = []
    start_row = {}
    for pi, p in enumerate(patches):
        if p['n'] < TINY: continue
        i = next(i for i in p["rows"] if any(p["start"] in sg for sg in rows[i]["segs"]))
        start_row[i] = (pi, p["start"])
    tiny = {i for p in patches if p["n"] < TINY for i in p["rows"]}      # her 12/1: nothing printed where it's just tent
    if shape is None:
        shape = (1 + max(rc[0] for rw in rows for sg in rw["segs"] for rc in sg), 1 + max(rc[1] for rw in rows for sg in rw["segs"] for rc in sg))
    sch = two_color(rows, patches, shape); scheme_of = {i: (sch[pi] or 0) for pi, p in enumerate(patches) for i in p["rows"]}
    for i, rw in enumerate(rows):
        if i in tiny: continue
        col = list(color_of(rw["k"], flip, scheme_of.get(i, 0)))
        for j, sg in enumerate(rw["segs"]):
            g = {"name": f"bw_{rw['k']}_{sg[0][0] + 1}", "points": [[sg[0][0] + 1, sg[0][1] + 1], [sg[-1][0] + 1, sg[-1][1] + 1]],
                 "color": col, "width": WIDTH}
            if len(sg) == 1: g["points"][1] = [sg[0][0] + 1, sg[0][1] + 1]
            if i in start_row and start_row[i][1] in sg:
                g["marker"] = "start"
                st = start_row[i][1]
                if g["points"][0] != [st[0] + 1, st[1] + 1]: g["points"] = g["points"][::-1]
            out.append(g)
        for j, hop in enumerate(rw["hops"]):
            a = rw["segs"][j][-1]; b = rw["segs"][j + 1][0]
            out.append({"name": f"bw_{rw['k']}_carry_{a[0] + 1}", "points": [[a[0] + 1, a[1] + 1], [b[0] + 1, b[1] + 1]],
                        "color": col, "width": WIDTH, "dash": list(DASH)})
    return out




def two_color(rows, patches, shape):
    """A line-color scheme per patch so patches that touch never share one: greedy, biggest first, 2 schemes (a 3rd only
    when a patch touches both). Patches under TINY stitches get None."""
    H, W = shape
    own = -np.ones((H, W), int)
    for pi, p in enumerate(patches):
        for i in p["rows"]:
            for sg in rows[i]["segs"]:
                for rc in sg: own[rc] = pi
    nb = [set() for _ in patches]
    for dr, dc in ((0, 1), (1, 0), (1, 1), (1, -1)):
        a = own[max(0, -dr):H - max(0, dr), max(0, -dc):W - max(0, dc)]
        b = own[max(0, dr):H - max(0, -dr) if dr <= 0 else H, max(0, dc):W - max(0, -dc) if dc <= 0 else W]
        b = own[max(0, dr):H + min(0, dr) if dr < 0 else H, max(0, dc):W + min(0, dc) if dc < 0 else W]
        a = own[max(0, -dr):H - max(0, dr), max(0, -dc):W - max(0, dc)]
        m = (a >= 0) & (b >= 0) & (a != b)
        for x, y in zip(a[m], b[m]): nb[x].add(y); nb[y].add(x)
    col = [None] * len(patches)
    for pi in sorted(range(len(patches)), key=lambda q: -patches[q]["n"]):
        if patches[pi]["n"] < TINY: continue
        used = {col[q] for q in nb[pi]}
        col[pi] = next(k for k in range(len(SCHEMES)) if k not in used) if len(used) < len(SCHEMES) else 0
    return col


def preview(cells_rgb, rows, patches, path, flip=False, px=14, title=None, tint=True):
    from PIL import Image, ImageDraw
    H, W = cells_rgb.shape[:2]
    shown = cells_rgb.astype(float).copy()
    im = Image.fromarray(shown.astype(np.uint8)).resize((W * px, H * px), Image.NEAREST)
    d = ImageDraw.Draw(im)
    for x in range(0, W * px + 1, px): d.line([x, 0, x, H * px], fill=(226, 222, 214))
    for y in range(0, H * px + 1, px): d.line([0, y, W * px, y], fill=(226, 222, 214))
    from tools.field_stitches import draw_guide_lines
    gl = [{"name": g["name"], "cells": [(p[0] - 1, p[1] - 1) for p in g["points"]], "color": tuple(g["color"]),
           "width": g["width"] * 1.6, "dash": g.get("dash"), "marker": g.get("marker")} for g in guide_lines(rows, patches, flip, cells_rgb.shape[:2])]
    draw_guide_lines(d, gl, lambda r, c: (c * px + px / 2, r * px + px / 2), px)
    from PIL import ImageFont
    try: font = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial Bold.ttf", int(px * 1.5))
    except Exception: font = None
    big = [p for p in patches if p['n'] >= TINY]
    for pi, p in enumerate(big):              # preview only: a big green ring + number at each start
        r, c = p["start"]; x, y = c * px + px / 2, r * px + px / 2; R = px * 0.95
        d.ellipse([x - R, y - R, x + R, y + R], outline=(20, 120, 50), width=3)
        tx = min(max(x - px * 2.6, 2), W * px - px * 2); ty = min(max(y - px * 0.8, 2), H * px - px * 2)
        d.text((tx, ty), str(pi + 1), fill=(20, 110, 40), font=font)
    im.save(path)
    return im


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("slug"); ap.add_argument("--color"); ap.add_argument("--bare", action="store_true")
    ap.add_argument("--thread", help="R,G,B of the thread for the area (default: the area color; for --bare give the background thread)")
    ap.add_argument("--cells"); ap.add_argument("--max-hop", type=int, default=MAX_HOP); ap.add_argument("--flip", action="store_true")
    ap.add_argument("--preview-only", action="store_true"); ap.add_argument("--remove", action="store_true")
    ap.add_argument("--out", help="preview PNG path (default qa/basketweave_plan.png)")
    a = ap.parse_args()
    dd = paths.design_dir(a.slug); dj = os.path.join(dd, "design.json"); d = json.load(open(dj))
    t = d.get("transfer") if isinstance(d.get("transfer"), dict) else {}
    keep = [g for g in t.get("guide_lines", []) if not str(g.get("name", "")).startswith("bw_")]
    if a.remove:
        t["guide_lines"] = keep; d["transfer"] = t; json.dump(d, open(dj, "w"), indent=2); print("removed bw_ guide lines"); return
    cells = np.load(a.cells or os.path.join(dd, d["cells"]["primary"]))[..., :3]
    if a.bare:
        area = (cells == 255).all(-1)
    else:
        rgb = tuple(int(v) for v in a.color.split(",")); area = (cells == rgb).all(-1)
    thread = tuple(int(v) for v in a.thread.split(",")) if a.thread else (rgb if not a.bare else (255, 255, 255))
    rows, patches = plan(area, cells, thread, a.max_hop, a.flip)
    carries = sum(len(r["hops"]) for r in rows)
    out = a.out or os.path.join(dd, "qa", "basketweave_plan.png")
    show = cells.copy()
    if a.bare: show[area] = (250, 248, 243)
    preview(show, rows, patches, out, a.flip)
    print(f"{int(area.sum())} stitches, {len(rows)} printed rows, {carries} carries (dashed, <= {a.max_hop} st), "
          f"{sum(p['n'] >= TINY for p in patches)} patches with start rings (+{sum(p['n'] < TINY for p in patches)} tiny spots). preview: {out}")
    for i, p in enumerate(patches[:12]):
        print(f"  patch {i + 1}: starts row {p['start'][0] + 1}, col {p['start'][1] + 1} ({p['n']} stitches)")
    if a.preview_only: return
    os.makedirs(os.path.join(dd, "edits"), exist_ok=True)
    shutil.copy(dj, os.path.join(dd, "edits", f"design_before_basketweave_{datetime.date.today()}.json"))
    t["guide_lines"] = keep + guide_lines(rows, patches, a.flip, area.shape); d["transfer"] = t
    json.dump(d, open(dj, "w"), indent=2); print("wrote", len(t["guide_lines"]) - len(keep), "bw_ guide lines to design.json")


if __name__ == "__main__":
    main()
