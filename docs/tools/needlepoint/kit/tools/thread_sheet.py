#!/usr/bin/env python3
"""thread_sheet.py -- one printable swatch sheet of every unique thread color across one or more designs.

For each color: a big swatch of the design color, the nearest DMC floss (dE2000 against the full published
DMC table in tools/dmc_full.csv, from github.com/lindsaylandry/go-cross-stitch) with its swatch and a runner-up,
the stash thread the design already names (e.g. "(F19 marigold)", swatch = photo estimate from
threads/thread_colors_photo.json), where it is used, stitch counts per piece, and an estimated floss skein count.
Have / Buy boxes for matching against the stash by hand.

Where text comes from designs/<slug>/data/thread_uses.json when present (keys = rgb hex; optional "dmc" pins
her chosen number), else from the palette names in the cells files.

Skein estimate (rule of thumb, not measured): 1.2 yd of working thread per 169 tent stitches (1 sq in at 13
mesh) incl. tails; the most-used color on each back piece (the decorative-stitch robe) x 1.4; working thread
= --strands plies of floss; a DMC floss skein = 8.7 yd x 6 strands; +10% margin, rounded up.

Usage:
    ~/.venvs/needlepoint/bin/python3 -m tools.thread_sheet --title "Nativity" \
        --pieces three-wise-men "cells/three_wise_men_*_front_cells.json" "cells/three_wise_men_*_back_cells.json" \
        --pieces holy-family-set "cells/holy_family_*_cells.json" \
        --out threads/sheets/nativity_thread_sheet.html [--strands 9]
"""
import argparse
import csv
import glob
import html
import json
import math
import os
import re
from collections import defaultdict

from tools import paths
from tools.color_metrics import srgb_to_lab, de2000

SKIP = ("bare canvas", "finishing guide")
YD_PER_STITCH = 1.2 / 169
DECOR = 1.4
SKEIN_STRAND_YD = 8.7 * 6


def load_dmc():
    rows = list(csv.DictReader(open(os.path.join(os.path.dirname(__file__), "dmc_full.csv"))))
    return [(r["id"], r["name"], (int(r["r"]), int(r["g"]), int(r["b"]))) for r in rows]


def load_iris(byid):
    """Iris floss numbers from Iris's own 1-20-2011 Iris->DMC conversion chart (threads/iris_to_dmc_2011.csv),
    each given its DMC equivalent's published rgb. Variegated rows skipped. Only 43 Iris colors are on the chart."""
    out = []
    try:
        rows = list(csv.DictReader(open(os.path.join(paths.threads_dir(), "iris_to_dmc_2011.csv"))))
    except OSError:
        return out
    for r in rows:
        if r.get("note"):
            continue
        d = "B5200" if r["dmc"] == "5200" else r["dmc"]
        if d in byid:
            out.append((r["iris"], d, byid[d][2], srgb_to_lab(byid[d][2])))
    return out


def stash_thumb(t, w=130, h=45):
    """Crop of her own pack photo around the thread's sample point, so she can find the actual skein."""
    import base64
    import io
    from PIL import Image, ImageDraw
    try:
        im = Image.open(os.path.join(paths.threads_dir(), t["photo"])).convert("RGB")
    except (OSError, KeyError, TypeError):
        return None
    x, y = t["xy"]
    box = (max(0, x - w), max(0, y - h), min(im.width, x + w), min(im.height, y + h))
    crop = im.crop(box)
    d = ImageDraw.Draw(crop)
    cx, cy = x - box[0], y - box[1]
    d.ellipse([cx - 10, cy - 10, cx + 10, cy + 10], outline=(255, 0, 90), width=3)
    buf = io.BytesIO()
    crop.resize((crop.width // 2, crop.height // 2)).save(buf, "JPEG", quality=82)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


KIND = {"iris_floss": "Iris floss", "iris_pearl": "Iris pearl", "artiste_pearl": "Artiste pearl", "loops_pearl": "Loops & Threads pearl"}


def hexof(rgb):
    return "#%02x%02x%02x" % tuple(rgb)


def stash_lookup():
    out = {}
    for f in (paths.threads_json(), paths.threads_extra_json()):
        try:
            data = json.load(open(f))
        except (OSError, ValueError):
            continue
        for t in data if isinstance(data, list) else data.get("threads", []):
            if isinstance(t, dict) and t.get("id") and t.get("rgb"):
                out[t["id"]] = t
    return out


def piece_label(fname):
    stem = os.path.basename(fname).replace("_cells.json", "")
    stem = re.sub(r"^(three_wise_men|holy_family)_", "", stem)
    return stem.replace("_", " ").title().replace("Shepherd A", "Shepherd A").strip()


def collect(groups):
    colors = {}
    for slug, globs in groups:
        ddir = paths.design_dir(slug)
        uses = {}
        up = os.path.join(ddir, "data", "thread_uses.json")
        if os.path.exists(up):
            uses = {k.lower(): v for k, v in json.load(open(up)).items() if k.startswith("#")}
        design_name = json.load(open(os.path.join(ddir, "design.json"))).get("name", slug)
        files = sorted({f for g in globs for f in glob.glob(os.path.join(ddir, g))})
        for f in files:
            d = json.load(open(f))
            counts = defaultdict(int)
            for row in d["cells"]:
                for v in row:
                    counts[v] += 1
            pal = d["palette"]
            live = [i for i, p in enumerate(pal) if not p["name"].lower().startswith(SKIP)]
            robe = max(live, key=lambda i: counts[i]) if "back" in os.path.basename(f) and live else None
            for i in live:
                n = counts[i]
                if not n:
                    continue
                p = pal[i]
                h = hexof(p["rgb"])
                c = colors.setdefault(h, dict(rgb=tuple(p["rgb"]), stitches=0, equiv=0.0, where={}, pieces=[],
                                              stash=None, dmc_pin=None, dmc_note=None))
                c["stitches"] += n
                c["equiv"] += n * (DECOR if i == robe else 1)
                c["pieces"].append((piece_label(f), n))
                m = re.search(r"\(((?:[PFAVL]\d\d)[^)]*)\)", p["name"])
                if m and not c["stash"]:
                    c["stash"] = m.group(1)
                u = uses.get(h, {})
                where = u.get("where") or re.sub(r"\s*\([^)]*\)\s*$", "", p["name"])
                c["where"].setdefault(design_name, where)
                if u.get("dmc") and not c["dmc_pin"]:
                    c["dmc_pin"], c["dmc_note"] = u["dmc"], u.get("dmc_note")
    return colors


def skeins(equiv, strands):
    yd = equiv * YD_PER_STITCH
    return yd, max(1, math.ceil(yd * strands * 1.10 / SKEIN_STRAND_YD))


def build(colors, title, strands):
    dmc = load_dmc()
    dlab = [(i, n, rgb, srgb_to_lab(rgb)) for i, n, rgb in dmc]
    byid = {i: (i, n, rgb) for i, n, rgb in dmc}
    stash = stash_lookup()
    iris = load_iris(byid)
    rows, total_sk = [], 0
    for h, c in sorted(colors.items(), key=lambda kv: -kv[1]["stitches"]):
        lab = srgb_to_lab(c["rgb"])
        ranked = sorted((de2000(lab, l), i, n, rgb) for i, n, rgb, l in dlab)
        if c["dmc_pin"] and c["dmc_pin"] in byid:
            i, n, rgb = byid[c["dmc_pin"]]
            pick = (de2000(lab, srgb_to_lab(rgb)), i, n, rgb)
            alt = next(r for r in ranked if r[1] != i)
        else:
            pick, alt = ranked[0], ranked[1]
        yd, sk = skeins(c["equiv"], strands)
        total_sk += sk
        sid = (c["stash"] or "").split(" ")[0]
        st = stash.get(sid)
        ir = min(((de2000(lab, l), i, d, rgb) for i, d, rgb, l in iris), default=None)
        rows.append(dict(hex=h, c=c, pick=pick, alt=alt, yd=yd, sk=sk, stash=c["stash"], stash_rgb=st and st["rgb"],
                         stash_kind=st and KIND.get(st.get("kind"), st.get("kind")), stash_label=st and st.get("label"),
                         stash_img=st and stash_thumb(st),
                         iris=ir if ir and ir[0] <= 10 else None))
    return rows, total_sk


def sw(rgb, cls="sw"):
    return f'<span class="{cls}" style="background:{hexof(rgb)}"></span>'


def page(rows, total_sk, title, strands, sources):
    trs = []
    for n, r in enumerate(rows, 1):
        c, (de, did, dname, drgb), alt = r["c"], r["pick"], r["alt"]
        multi = len({k for r2 in rows for k in r2["c"]["where"]}) > 1
        where = "".join(f"<div>{f'<b>{html.escape(k)}:</b> ' if multi else ''}{html.escape(v)}</div>" for k, v in c["where"].items())
        pieces = ", ".join(f"{html.escape(p)} {q:,}" for p, q in c["pieces"])
        note = f'<div class="note">{html.escape(r["c"]["dmc_note"])}</div>' if c["dmc_note"] else ""
        if r["stash"]:
            sid, _, sname = r["stash"].partition(" ")
            stash = (f'<b>{html.escape(sname.title())}</b><div class="muted">{html.escape(r["stash_kind"] or "")} &middot; our ID {html.escape(sid)}'
                     + (f' &middot; label #{html.escape(str(r["stash_label"]))}' if r["stash_label"] else "") + "</div>"
                     + (f'<img class="thumb" src="{r["stash_img"]}" alt="">' if r["stash_img"] else ""))
        else:
            stash = '<b class="buy">Not in your stash</b>'
        ir = r["iris"]
        iris = (f'{sw(ir[3], "sw sm")}<b>Iris {html.escape(ir[1])}</b><div class="muted">= DMC {html.escape(ir[2])} &middot; dE {ir[0]:.1f}</div>'
                if ir else '<span class="muted">not on the Iris chart</span>')
        trs.append(f"""<tr>
<td class="num">{n}</td>
<td>{sw(c["rgb"], "sw big")}<div class="hex">{r["hex"].upper()}</div></td>
<td>{sw(drgb)}<div class="dmc">DMC {html.escape(did)}</div><div>{html.escape(dname)}</div>
<div class="muted">dE {de:.1f}</div>{note}</td>
<td>{sw(alt[3], "sw sm")}<span>{html.escape(alt[1])} {html.escape(alt[2])}</span> <span class="muted">dE {alt[0]:.1f}</span></td>
<td>{iris}</td>
<td>{stash}</td>
<td class="where">{where}<div class="pieces">{pieces}</div></td>
<td class="num">{c["stitches"]:,}<div class="muted">~{r["yd"]:.0f} yd</div></td>
<td class="num big-n">{r["sk"]}</td>
<td class="box"><span></span> Have<br><span></span> Buy</td>
</tr>""")
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(title)} Thread Sheet</title>
<style>
:root{{--ink:#2b2622;--muted:#7a716a;--line:#e3ddd6;--bg:#fbf9f6}}
*{{box-sizing:border-box}}
body{{margin:0;padding:28px 32px;font:14px/1.4 -apple-system,"Helvetica Neue",Arial,sans-serif;color:var(--ink);background:var(--bg)}}
h1{{font:600 26px/1.2 Georgia,serif;margin:0 0 4px}}
.sub{{color:var(--muted);margin:0 0 18px;max-width:900px}}
table{{border-collapse:collapse;width:100%;background:#fff}}
th{{text-align:left;font-size:11px;letter-spacing:.04em;text-transform:uppercase;color:var(--muted);border-bottom:2px solid var(--ink);padding:6px 8px}}
td{{border-bottom:1px solid var(--line);padding:8px;vertical-align:top}}
tr{{page-break-inside:avoid}}
.sw{{display:inline-block;width:42px;height:30px;border-radius:4px;border:1px solid rgba(0,0,0,.18);vertical-align:middle}}
.sw.big{{width:64px;height:48px}}
.sw.sm{{width:18px;height:14px;margin-right:5px}}
.hex{{font:11px ui-monospace,Menlo,monospace;color:var(--muted);margin-top:3px}}
.dmc{{font-weight:700;font-size:16px;margin-top:3px}}
.muted{{color:var(--muted);font-size:12px}}
.note{{font-size:12px;color:#8a4b2b;margin-top:2px}}
.where div{{margin-bottom:2px}}
.pieces{{color:var(--muted);font-size:12px;margin-top:4px}}
.num{{text-align:right;white-space:nowrap}}
.big-n{{font-size:20px;font-weight:700}}
.box{{white-space:nowrap;font-size:13px;line-height:2}}
.box span{{display:inline-block;width:14px;height:14px;border:1.5px solid var(--ink);border-radius:2px;vertical-align:-2px}}
.thumb{{display:block;width:120px;border-radius:4px;margin-top:5px;border:1px solid var(--line)}}
.buy{{color:#9a2f3a}}
.foot{{color:var(--muted);font-size:12px;margin-top:14px;max-width:900px}}
@media print{{body{{background:#fff;padding:0;font-size:11.5px}} @page{{size:letter landscape;margin:.35in}}
 h1{{font-size:20px}} .sub{{margin-bottom:8px}} td{{padding:4px 6px}} th{{padding:4px 6px}}
 .sw{{width:30px;height:20px}} .sw.big{{width:44px;height:32px}} .dmc{{font-size:13px;margin-top:1px}}
 .thumb{{width:96px;margin-top:3px}} .pieces,.muted,.note{{font-size:10px}} .pieces{{margin-top:2px}}
 .big-n{{font-size:16px}} .box{{line-height:1.7;font-size:11px}} .foot{{font-size:9.5px;margin-top:6px}}
 *{{-webkit-print-color-adjust:exact;print-color-adjust:exact}}}}
</style></head><body>
<h1>{html.escape(title)}: thread sheet</h1>
<p class="sub">{len(rows)} unique colors &middot; DMC six-strand floss &middot; about {total_sk} skeins in all &middot; {html.escape(sources)}</p>
<table><thead><tr><th>#</th><th>Design color</th><th>DMC floss</th><th>Runner-up</th><th>Closest Iris #</th><th>Your thread (circled in your photo)</th>
<th>Where it's used</th><th>Stitches</th><th>Skeins</th><th></th></tr></thead>
<tbody>{"".join(trs)}</tbody></table>
<p class="foot">DMC match = closest published DMC color by dE2000 (under 2 ≈ same, 2–5 close, 5–10 usable, over 10 no real match).
Published DMC values disagree between charts and screens/printers shift color, so match the real skein in daylight.
Closest Iris # = from Iris's own 2011 Iris-to-DMC conversion chart, which lists only 43 solid Iris colors, so many design colors have no
Iris number on it (shown only when within dE 10). Stash swatches are photo estimates. Skeins assume {strands} strands of floss on 13 mesh, about 1.2 yd of working thread per square inch of tent
stitch, decorative back stitches &times;1.4, plus 10%. The light-gray finishing ring and bare canvas are not stitched and not listed.</p>
</body></html>"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--title", required=True)
    ap.add_argument("--pieces", nargs="+", action="append", required=True, metavar=("SLUG", "GLOB"))
    ap.add_argument("--out", required=True, help="path relative to the media folder")
    ap.add_argument("--strands", type=int, default=9)
    a = ap.parse_args()
    groups = [(g[0], g[1:]) for g in a.pieces]
    colors = collect(groups)
    rows, total = build(colors, a.title, a.strands)
    sources = " + ".join(
        f"{json.load(open(os.path.join(paths.design_dir(s), 'design.json'))).get('name', s)} "
        f"({len({f for x in g for f in glob.glob(os.path.join(paths.design_dir(s), x))})} pieces)" for s, g in groups)
    out = os.path.join(paths.media_root(), a.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    open(out, "w").write(page(rows, total, a.title, a.strands, sources))
    for r in rows:
        print(f"{r['hex']}  DMC {r['pick'][1]:<6} {r['c']['stitches']:6,} st  {r['sk']} sk  {r['stash'] or ''}")
    print(f"{len(rows)} colors, ~{total} skeins -> {out}")


if __name__ == "__main__":
    main()
