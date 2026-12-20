#!/usr/bin/env python3
"""print_check.py -- will neighboring colors still READ on the pressed canvas? (2026-10-24)

The print is only the stitching guide (thread covers it), but she stitches from it. After sublimation colors print much darker
with a weak-yellow cast (campfire 9/29, Little Blue Truck, Caspar of three-wise-men), so neighbors that were distinct as THREAD
colors can collapse as PRINTED colors. This check predicts the printed color of every design color (tools/press_model.py), finds
every pair of different painted colors that touch (4-neighbors), and flags pairs whose PRINTED contrast is below the bar.

    PYTHONPATH=. ~/.venvs/needlepoint/bin/python3 -m tools.np print-check <design> [--cells PATH] [--out PATH]

Writes a self-contained HTML report (default: <design>/qa/print_check.html). Suggested print-only nudges are REPORTED, never applied
(thread colors never change; substituting print colors inside build_transfer is a separate, later job).
"""
import argparse
import base64
import html
import io
import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from tools.color_metrics import rgb_de2000, srgb_to_lab
from tools.press_model import get_model, lab_to_srgb, leave_one_out

# --- THE BAR: measured AS PRINTED, from the maker's own Caspar canvas (2026-10-24) -------------------------------------------------
# Red robe vs deep robe reads clearly on her pressed canvas (printed dE2000 22.7, dL* 28). Beard vs deep robe (dE 12.6, dL 4.8) is hard to
# see; hood teal vs hair (7.6 / 10.2) and gold vs red (8.3 / 6.6) are also poor. A pair that must read needs BOTH.
MIN_PRINTED_DE = 20.0     # printed CIEDE2000 between the two colors
MIN_PRINTED_DL = 15.0     # printed |difference in L*| (lightness beats hue: a gray photo of the canvas must still separate them)
LOW_PRIORITY_EDGES = 3    # pairs touching on fewer shared stitch edges are listed but marked low priority
BARE = (255, 255, 255)    # bare canvas in a cells .npy
NUDGE_STEP = 2.0          # L* per nudge step
NUDGE_MAX_STEPS = 35      # up to ~70 L* of total movement before giving up


# ------------------------------------------------------------------------------------------------ analysis
def count_adjacent_pairs(cells):
    """{(rgbA, rgbB): shared 4-neighbor edges} for every pair of different painted (non-bare) colors. Keys sorted."""
    cells = np.asarray(cells)
    if cells.ndim != 3 or cells.shape[2] != 3:
        raise ValueError(f"cells must be H x W x 3, got shape {cells.shape}")
    key = (cells[..., 0].astype(np.int64) << 16) | (cells[..., 1].astype(np.int64) << 8) | cells[..., 2].astype(np.int64)
    bare = (BARE[0] << 16) | (BARE[1] << 8) | BARE[2]
    out = Counter()
    for a, b in ((key[:, :-1], key[:, 1:]), (key[:-1, :], key[1:, :])):
        m = (a != b) & (a != bare) & (b != bare)
        if m.any():
            lo, hi = np.minimum(a[m], b[m]), np.maximum(a[m], b[m])
            for (x, y), n in Counter(zip(lo.tolist(), hi.tolist())).items():
                out[(x, y)] += n
    unpack = lambda k: ((k >> 16) & 255, (k >> 8) & 255, k & 255)   # noqa: E731
    return {(unpack(x), unpack(y)): n for (x, y), n in out.items()}


def painted_colors(cells):
    """{rgb: stitch count} for non-bare colors."""
    flat = np.asarray(cells).reshape(-1, 3)
    u, n = np.unique(flat, axis=0, return_counts=True)
    return {tuple(int(v) for v in c): int(k) for c, k in zip(u, n) if tuple(c) != BARE}


def _lab(rgb):
    return srgb_to_lab(np.asarray(rgb, float))


def pair_metrics(ca, cb, model):
    """design + predicted-printed dE2000 and |dL*| for two design colors."""
    pa, pb = model.predict(np.array(ca, float)), model.predict(np.array(cb, float))
    la, lb = _lab(ca), _lab(cb)
    pla, plb = _lab(pa), _lab(pb)
    return {"design_de": float(rgb_de2000(np.array(ca, float), np.array(cb, float))), "design_dl": float(abs(la[0] - lb[0])),
            "printed_de": float(rgb_de2000(pa, pb)), "printed_dl": float(abs(pla[0] - plb[0])),
            "printed_a": [int(round(v)) for v in pa], "printed_b": [int(round(v)) for v in pb]}


def clears_bar(m):
    return m["printed_de"] >= MIN_PRINTED_DE and m["printed_dl"] >= MIN_PRINTED_DL


def _shift_L(rgb, dL):
    """Design color with L* moved by dL, same hue (a*, b* kept; chroma pulled in only as far as needed to stay in the sRGB gamut)."""
    L, a, b = _lab(rgb)
    L2 = float(np.clip(L + dL, 2.0, 98.0))
    for s in np.linspace(1.0, 0.0, 41):
        c = lab_to_srgb(np.array([L2, a * s, b * s]))
        if np.all(c >= -0.5) and np.all(c <= 255.5):
            return tuple(int(v) for v in np.clip(np.rint(c), 0, 255))
    return tuple(int(v) for v in np.clip(np.rint(lab_to_srgb(np.array([L2, 0.0, 0.0]))), 0, 255))


def suggest_nudge(ca, cb, model, all_colors=None, pair_edges=None):
    """PRINT-ONLY color nudge for a pair that fails the bar. ca = the member that prints lighter. Moves ca lighter and/or cb darker
    in L* (hue kept), always taking whichever move widens the printed pair more, until the pair clears the bar.
    Returns dict(a, b (suggested print RGB), da, db (L* moved), metrics (predicted printed), cleared, side_effects)."""
    cur_a, cur_b, da, db = tuple(ca), tuple(cb), 0.0, 0.0
    best = pair_metrics(cur_a, cur_b, model)
    for _ in range(NUDGE_MAX_STEPS):
        if clears_bar(best):
            break
        cand = []
        for which in ("a", "b"):
            if which == "a":
                na, nb, nda, ndb = _shift_L(ca, da + NUDGE_STEP), cur_b, da + NUDGE_STEP, db
            else:
                na, nb, nda, ndb = cur_a, _shift_L(cb, db - NUDGE_STEP), da, db - NUDGE_STEP
            m = pair_metrics(na, nb, model)
            # progress toward both bars (capped so one bar does not mask the other)
            score = min(m["printed_de"] / MIN_PRINTED_DE, 1.0) + min(m["printed_dl"] / MIN_PRINTED_DL, 1.0) + 0.001 * (m["printed_de"] + m["printed_dl"])
            cand.append((score, na, nb, nda, ndb, m))
        cand.sort(key=lambda t: -t[0])
        _, cur_a, cur_b, da, db, best = cand[0]
    side = []
    if all_colors:
        for other in all_colors:
            for mine, new, old in ((ca, cur_a, ca), (cb, cur_b, cb)):
                if other == tuple(mine):
                    continue
                key = tuple(sorted((tuple(mine), other)))
                if pair_edges is not None and key not in pair_edges:
                    continue
                before, after = pair_metrics(old, other, model), pair_metrics(new, other, model)
                if clears_bar(before) and not clears_bar(after):
                    side.append({"color": list(mine), "other": list(other), "printed_de": after["printed_de"], "printed_dl": after["printed_dl"]})
    return {"a": list(cur_a), "b": list(cur_b), "da": da, "db": db, "metrics": best, "cleared": clears_bar(best), "side_effects": side}


def names_for(design_dir, cells_path=None):
    """{rgb: name} from design.json thread_swaps + every cells JSON palette in the design's cells/ folder (same-stem JSON wins)."""
    names = {}
    ddir = Path(design_dir)
    try:
        for s in json.loads((ddir / "design.json").read_text()).get("thread_swaps", []):
            nm = s.get("palette_name") or ""
            if s.get("thread"):
                nm += f" ({s['thread']} {s.get('thread_name', '')})".replace(" )", ")")
            names[tuple(s["rgb"])] = nm.strip()
    except (OSError, ValueError, KeyError):
        pass
    jsons = sorted((ddir / "cells").glob("*.json")) if (ddir / "cells").is_dir() else []
    stem = Path(cells_path).stem.replace("_cells", "") if cells_path else ""
    jsons.sort(key=lambda p: (stem and not p.stem.replace("_cells", "").startswith(stem.split("_gap")[0]), p.name))
    for jp in reversed(jsons):                 # reversed so the best match is written last and wins
        try:
            for p in json.loads(jp.read_text()).get("palette", []):
                t = tuple(p["rgb"])
                if p.get("name") and t != BARE:
                    names[t] = p["name"]
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return names


def hexof(rgb):
    return "#%02x%02x%02x" % tuple(int(v) for v in rgb)


def analyze(cells, names=None, model=None):
    """The whole check. Returns dict(colors, pairs (sorted worst first), flagged, low_priority, model_loo)."""
    model = model or get_model()
    names = names or {}
    cells = np.asarray(cells)
    edges = count_adjacent_pairs(cells)
    colors = painted_colors(cells)
    pairs = []
    for (c1, c2), n in edges.items():
        m = pair_metrics(c1, c2, model)
        a, b = (c1, c2) if _lab(m["printed_a"])[0] >= _lab(m["printed_b"])[0] else (c2, c1)   # a = lighter AS PRINTED
        if a != c1:
            m = pair_metrics(a, b, model)
        row = {"a": list(a), "b": list(b), "a_name": names.get(a) or hexof(a), "b_name": names.get(b) or hexof(b), "edges": int(n), **m}
        row["flagged"] = not clears_bar(m)
        row["reasons"] = ([f"printed color difference {m['printed_de']:.1f} < {MIN_PRINTED_DE:g}"] if m["printed_de"] < MIN_PRINTED_DE else []) + \
                         ([f"printed lightness gap {m['printed_dl']:.1f} < {MIN_PRINTED_DL:g}"] if m["printed_dl"] < MIN_PRINTED_DL else [])
        row["low_priority"] = n < LOW_PRIORITY_EDGES
        pairs.append(row)
    pairs.sort(key=lambda r: (not r["flagged"], r["low_priority"], -r["edges"] if r["flagged"] else 0, r["printed_de"]))
    edge_keys = set(edges)
    for r in pairs:
        if r["flagged"]:
            r["nudge"] = suggest_nudge(tuple(r["a"]), tuple(r["b"]), model, list(colors), edge_keys)
    flagged = [r for r in pairs if r["flagged"]]
    return {"colors": colors, "pairs": pairs, "flagged": flagged, "important": [r for r in flagged if not r["low_priority"]],
            "low_priority": [r for r in flagged if r["low_priority"]]}


def summary_line(res):
    """One non-blocking line for other commands to print."""
    imp, low = len(res["important"]), len(res["low_priority"])
    if not imp and not low:
        return "[print-check] every touching pair should still read as printed."
    return (f"[print-check] WARNING: {imp} touching color pair(s) are likely to blur together on the pressed canvas"
            + (f" (+{low} tiny contacts)" if low else "") + "; run `np print-check <design>` for the report. Not blocking.")


def check_file(cells_path, design_dir=None):
    cells = np.load(cells_path)
    names = names_for(design_dir, cells_path) if design_dir else {}
    return analyze(cells, names)


# ------------------------------------------------------------------------------------------------ report
def _png64(img):
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def _scale_for(w, target=430):
    return max(4, int(round(target / max(w, 1))))


def _render(cells, model, mode):
    """mode design | printed | gray -> PIL image, 1 px per cell (bare = white)."""
    cells = np.asarray(cells)
    flat = cells.reshape(-1, 3)
    u, inv = np.unique(flat, axis=0, return_inverse=True)
    if mode == "design":
        pal = u.astype(float)
    else:
        pal = model.predict(u.astype(float))
        if mode == "gray":
            L = srgb_to_lab(pal)[:, 0]
            g = lab_to_srgb(np.stack([L, 0 * L, 0 * L], -1))[:, 0]
            pal = np.repeat(np.clip(g, 0, 255)[:, None], 3, axis=1)
    bare = np.all(u == np.array(BARE), axis=1)
    pal[bare] = 255
    return Image.fromarray(np.clip(np.rint(pal[inv.reshape(-1)]), 0, 255).astype(np.uint8).reshape(cells.shape))


def _flag_map(cells, model, res, scale):
    """Predicted print, big, with every flagged contact edge drawn in hot pink."""
    img = _render(cells, model, "printed").resize((cells.shape[1] * scale, cells.shape[0] * scale), Image.NEAREST)
    d = ImageDraw.Draw(img)
    bad = {tuple(sorted((tuple(r["a"]), tuple(r["b"])))): r for r in res["flagged"]}
    H, W = cells.shape[:2]
    t = [tuple(int(v) for v in x) for x in cells.reshape(-1, 3)]
    at = lambda r, c: t[r * W + c]   # noqa: E731
    w = max(2, scale // 3)
    for r in range(H):
        for c in range(W):
            if c + 1 < W and tuple(sorted((at(r, c), at(r, c + 1)))) in bad:
                d.rectangle([(c + 1) * scale - w // 2, r * scale, (c + 1) * scale + w // 2, (r + 1) * scale - 1], fill=(255, 0, 140))
            if r + 1 < H and tuple(sorted((at(r, c), at(r + 1, c)))) in bad:
                d.rectangle([c * scale, (r + 1) * scale - w // 2, (c + 1) * scale - 1, (r + 1) * scale + w // 2], fill=(255, 0, 140))
    return img


def e(s):
    return html.escape(str(s))


def sw(rgb):
    return f'<span class="sw" style="background:{hexof(rgb)}" title="{hexof(rgb)}"></span>'


def _row(r, low):
    n = r.get("nudge")
    if n:
        m = n["metrics"]
        if n["cleared"]:
            verdict = f'<span class="ok">clears the bar</span> (printed {m["printed_de"]:.0f} / {m["printed_dl"]:.0f})'
        else:
            verdict = f'<span class="bad">still short</span> (printed {m["printed_de"]:.0f} / {m["printed_dl"]:.0f}): printing alone cannot fix it, change the design or the threads'
        moves = []
        if n["da"]:
            moves.append(f'lighten {e(r["a_name"])} by {n["da"]:.0f}')
        if n["db"]:
            moves.append(f'darken {e(r["b_name"])} by {abs(n["db"]):.0f}')
        side = ""
        if n["side_effects"]:
            side = '<div class="def">Careful: this would blur it against ' + ", ".join(
                f'{sw(s["other"])}{hexof(s["other"])}' for s in n["side_effects"]) + ".</div>"
        sugg = (f'{sw(n["a"])}<code>{tuple(n["a"])}</code> &nbsp; {sw(n["b"])}<code>{tuple(n["b"])}</code><div class="def">print colors: '
                f'{" and ".join(moves) or "no change"} (L*, same hue)</div><div>{verdict}</div>{side}')
    else:
        sugg = ""
    reason = "; ".join(r["reasons"])
    return (f'<tr class="{"low" if low else ""}"><td>{sw(r["a"])}{e(r["a_name"])}<br>{sw(r["b"])}{e(r["b_name"])}</td>'
            f'<td class="num">{r["edges"]}</td>'
            f'<td class="num">{r["design_de"]:.0f} / {r["design_dl"]:.0f}</td>'
            f'<td class="num"><b>{r["printed_de"]:.0f} / {r["printed_dl"]:.0f}</b><div class="def">{e(reason)}</div></td>'
            f'<td><div class="pp">{sw(r["printed_a"])}{sw(r["printed_b"])}</div></td><td>{sugg}</td></tr>')


CSS = """
:root{--bg:#f6f4ef;--card:#fff;--ink:#23272b;--mute:#5d666e;--line:#e1ddd3;--ok:#1f6a46;--bad:#a8420a}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",Helvetica,Arial,sans-serif}
main{max-width:1180px;margin:0 auto;padding:28px 24px 80px}h1{font-size:28px;margin:0 0 4px}h2{font-size:21px;margin:38px 0 6px;padding-top:6px;border-top:2px solid var(--line)}
p{margin:6px 0 10px}.lead{color:var(--mute);margin-top:0}.pics{display:flex;flex-wrap:wrap;gap:24px;align-items:flex-start;margin-top:12px}
.pics figure{margin:0}.pics img{display:block;max-width:100%;height:auto;image-rendering:pixelated;border:1px solid var(--line);background:#fff}
figcaption{font-size:14px;color:var(--mute);margin-top:6px;max-width:430px}
.sw{display:inline-block;width:22px;height:22px;border-radius:4px;border:1px solid rgba(0,0,0,.35);vertical-align:-6px;margin-right:6px}
table{border-collapse:collapse;width:100%;background:var(--card);border:1px solid var(--line);font-size:15px}
th,td{border-bottom:1px solid var(--line);padding:8px 10px;text-align:left;vertical-align:top}th{background:#efece4;font-size:14px}
td.num{white-space:nowrap}.def{font-size:13px;color:var(--mute)}.ok{color:var(--ok);font-weight:600}.bad{color:var(--bad);font-weight:600}
tr.low td{color:#4b535a;background:#faf9f5}.pp .sw{margin-right:2px}.pill{display:inline-block;background:var(--card);border:1px solid var(--line);border-radius:999px;padding:4px 14px;margin:0 8px 8px 0}
.note{background:var(--card);border:1px solid var(--line);border-left:5px solid #b9a24a;border-radius:8px;padding:10px 16px;margin:14px 0}code{font-size:13px}
"""


def build_html(title, cells, res, model, loo, cells_name):
    cells = np.asarray(cells)
    scale = _scale_for(cells.shape[1])
    big = lambda im: im.resize((im.width * scale, im.height * scale), Image.NEAREST)   # noqa: E731
    figs = [
        ("As designed", _png64(big(_render(cells, model, "design"))), "The colors we chose (thread colors)."),
        ("As it will probably print", _png64(big(_render(cells, model, "printed"))), "Our best guess of the pressed canvas, measured from the Caspar canvas only (reds, golds and darks). Blues, greens and grays are a rough guess until a test press is measured."),
        ("As printed, in black and white", _png64(big(_render(cells, model, "gray"))), "If two neighbors look the same gray here, they will blur on the canvas."),
        ("Where the trouble is", _png64(_flag_map(cells, model, res, scale)), "Pink lines mark every place two touching colors fall below the bar."),
    ]
    imp, low = res["important"], res["low_priority"]
    nbar = len(res["pairs"])
    head = (f'<span class="pill"><b>{len(res["colors"])}</b> colors</span><span class="pill"><b>{nbar}</b> touching pairs</span>'
            f'<span class="pill"><b>{len(imp)}</b> will probably blur</span><span class="pill"><b>{len(low)}</b> tiny contacts</span>')
    th = ('<tr><th>Touching colors</th><th>Where they touch<br><span class="def">shared stitch edges</span></th><th>As designed<br><span class="def">difference / lightness gap</span></th>'
          '<th>As printed<br><span class="def">difference / lightness gap</span></th><th>Printed look</th><th>Suggested print colors</th></tr>')
    body_imp = "".join(_row(r, False) for r in imp) or '<tr><td colspan="6" class="ok">Nothing flagged: every touching pair should still read.</td></tr>'
    body_low = "".join(_row(r, True) for r in low)
    ok_pairs = [r for r in res["pairs"] if not r["flagged"]]
    body_ok = "".join(f'<tr><td>{sw(r["a"])}{e(r["a_name"])}<br>{sw(r["b"])}{e(r["b_name"])}</td><td class="num">{r["edges"]}</td>'
                      f'<td class="num">{r["design_de"]:.0f} / {r["design_dl"]:.0f}</td><td class="num">{r["printed_de"]:.0f} / {r["printed_dl"]:.0f}</td><td></td><td></td></tr>' for r in ok_pairs)
    fig_html = "".join(f'<figure><img src="{src}" alt="{e(cap)}" width="{cells.shape[1] * scale}"><figcaption><b>{e(t)}</b>. {e(cap)}</figcaption></figure>' for t, src, cap in figs)
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Print check: {e(title)}</title><style>{CSS}</style></head><body><main>
<h1>Print check: {e(title)}</h1>
<p class="lead">Will neighboring colors still read after pressing? Cells file: <code>{e(cells_name)}</code>. {cells.shape[1]} x {cells.shape[0]} stitches.</p>
<div>{head}</div>
<div class="note"><b>The bar (from her own Caspar canvas):</b> two colors that touch must print at least <b>{MIN_PRINTED_DE:g}</b> apart in color difference
and <b>{MIN_PRINTED_DL:g}</b> apart in lightness. Her red robe and deep robe passed (23 / 28). Her beard and deep robe did not (13 / 5), and neither did the hood teal against the hair (8 / 10) or the gold against the red (8 / 7).</div>
<h2>What it looks like</h2><div class="pics">{fig_html}</div>
<h2>Pairs that will probably blur together</h2>
<p>Worst and biggest contacts first. The suggested print colors change only what the printer lays down, never the thread colors. They are a starting point: each one was tested against the press guess, but not pressed.</p>
<table>{th}{body_imp}</table>
{"<h2>Tiny contacts (fewer than %d shared edges)</h2><p>Probably not worth fixing, but listed so nothing is hidden.</p><table>%s%s</table>" % (LOW_PRIORITY_EDGES, th, body_low) if low else ""}
<h2>Pairs that look fine</h2><table>{th}{body_ok or '<tr><td colspan="6">None.</td></tr>'}</table>
<h2>How this guess was made</h2>
<p>A simple color map fitted to colors measured on pressed canvases ({loo["n"]} measured colors so far, all from Caspar). For a color it has not measured, the printed color is
off by about {loo["mean"]:.0f} color-difference units on average (worst case {loo["max"]:.0f}), so treat borderline pairs (printed difference 15 to 25) as a coin flip and the clear failures as real.
Anything new gets a scrap test press. Add a scanned canvas's measurements to <code>tools/press_data/press_pairs.json</code> and the guess improves.</p>
</main></body></html>"""


def write_report(cells_path, out_path, design_dir=None, title=None):
    cells = np.load(cells_path)
    names = names_for(design_dir, cells_path) if design_dir else {}
    model = get_model()
    res = analyze(cells, names, model)
    loo = leave_one_out()
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(build_html(title or (Path(design_dir).name if design_dir else Path(cells_path).stem), cells, res, model, loo, Path(cells_path).name), encoding="utf-8")
    return res, out


def _print_summary(res, out):
    print(f"[print-check] {len(res['colors'])} colors, {len(res['pairs'])} touching pairs: {len(res['important'])} flagged, "
          f"{len(res['low_priority'])} tiny-contact flags")
    for r in res["flagged"]:
        n = r["nudge"]
        print(f"  {'(tiny) ' if r['low_priority'] else ''}{r['a_name']} {tuple(r['a'])}  vs  {r['b_name']} {tuple(r['b'])}  edges {r['edges']}  "
              f"printed dE {r['printed_de']:.1f} dL {r['printed_dl']:.1f} (design {r['design_de']:.1f}/{r['design_dl']:.1f})  "
              f"nudge -> {tuple(n['a'])} / {tuple(n['b'])} ({'clears' if n['cleared'] else 'STILL SHORT'} {n['metrics']['printed_de']:.0f}/{n['metrics']['printed_dl']:.0f})")
    print(f"[print-check] report: {out}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cells", help="cells .npy (H x W x 3)")
    ap.add_argument("--design-dir", help="design folder (for color names)")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    res, out = write_report(a.cells, a.out, a.design_dir)
    _print_summary(res, out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
