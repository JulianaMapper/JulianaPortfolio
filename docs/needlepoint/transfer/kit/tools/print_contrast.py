#!/usr/bin/env python3
"""print_contrast.py -- PRINT-ONLY contrast boost for touching colors (the maker, 2026-12-12).

Painted canvases exaggerate the difference between neighboring threads so each area reads clearly ("they actually increase
the contrast between two threads ... it just becomes really clear what it is"). Our transfers print much darker after the
press (see tools/print_check.py / PRESS LESSONS), so two touching colors that are distinct as THREADS can print alike.

`boost(cells)` finds every pair of touching painted colors whose PREDICTED PRINTED dE2000 (tools/press_model.py) is below
TRIGGER_DE, then moves the lighter one lighter and/or the darker one darker in L* (hue kept, chroma pulled in only to stay in
gamut: print_check._shift_L), one step at a time, until the pair reaches TARGET_DE or a color has moved MAX_SHIFT L*. A step
is refused if it would pull ANY other touching pair involving that color closer while that pair is under TARGET_DE, or drop
a pair that was at/over TARGET_DE below it. Threads and cells never change: only the colors PRINTED on the transfer.

Used by build_transfer when design.json `transfer.contrast` is true (or a dict of overrides) or `np transfer --contrast`.
"""
import numpy as np

from tools.press_model import get_model
from tools.print_check import _lab, _shift_L, count_adjacent_pairs, painted_colors

TRIGGER_DE = 10.0     # printed dE2000 under this = the pair gets boosted
TARGET_DE = 12.0      # ... until it reaches this
MAX_SHIFT = 15.0      # most L* any one color may move
STEP = 1.0            # L* per step
BARE = (255, 255, 255)


def _settings(cfg):
    cfg = cfg if isinstance(cfg, dict) else {}
    return (float(cfg.get("trigger_de", TRIGGER_DE)), float(cfg.get("target_de", TARGET_DE)),
            float(cfg.get("max_shift", MAX_SHIFT)))


def boost(cells, model=None, cfg=None):
    """-> (mapping {orig rgb: print rgb} for colors that moved, report dict). cells: H x W x 3 uint8, white = bare."""
    trigger, target, max_shift = _settings(cfg)
    model = model or get_model()
    cells = np.asarray(cells)
    edges = count_adjacent_pairs(cells)
    colors = list(painted_colors(cells))
    shift = {c: 0.0 for c in colors}
    cache = {}

    def printed(c, s):
        key = (c, round(s, 3))
        if key not in cache:
            rgb = _shift_L(c, s) if s else tuple(c)
            p = model.predict(np.array(rgb, float))
            cache[key] = (rgb, p, _lab(p))
        return cache[key]

    def pde(c1, s1, c2, s2):
        from tools.color_metrics import rgb_de2000
        return float(rgb_de2000(printed(c1, s1)[1], printed(c2, s2)[1]))

    nbrs = {c: [] for c in colors}
    for (a, b) in edges:
        nbrs[a].append(b)
        nbrs[b].append(a)
    before = {k: pde(k[0], 0.0, k[1], 0.0) for k in edges}
    targets = [k for k, v in before.items() if v < trigger]
    blocked = {}
    for _ in range(int(4 * max_shift / STEP) * max(1, len(targets))):
        moved = False
        for k in sorted(targets, key=lambda k: pde(k[0], shift[k[0]], k[1], shift[k[1]])):
            a, b = k
            cur = pde(a, shift[a], b, shift[b])
            if cur >= target:
                continue
            # lighter AS PRINTED goes up, darker goes down
            if printed(a, shift[a])[2][0] < printed(b, shift[b])[2][0]:
                a, b = b, a
            best = None
            for c, d in ((a, +STEP), (b, -STEP)):
                ns = shift[c] + d
                if abs(ns) > max_shift + 1e-9 or (shift[c] and np.sign(ns) != np.sign(shift[c]) and abs(shift[c]) > 0):
                    continue
                newrgb = printed(c, ns)[0]
                if newrgb == BARE or any(newrgb == printed(o, shift[o])[0] for o in colors if o != c):
                    continue
                other = b if c == a else a
                gain = pde(c, ns, other, shift[other]) - cur
                if gain <= 0:
                    continue
                ok = True
                for o in nbrs[c]:
                    if o == other:
                        continue
                    old = pde(c, shift[c], o, shift[o])
                    new = pde(c, ns, o, shift[o])
                    if (old < target and new < old - 1e-6) or (old >= target > new):
                        ok = False
                        break
                if ok and (best is None or gain > best[0]):
                    best = (gain, c, ns)
            if best:
                shift[best[1]] = best[2]
                moved = True
            else:
                blocked[k] = True
        if not moved:
            break
    mapping = {c: tuple(int(v) for v in printed(c, s)[0]) for c, s in shift.items() if s}
    rows = []
    for k in targets:
        a, b = k
        rows.append({"a": list(a), "b": list(b), "edges": int(edges[k]), "printed_de_before": round(before[k], 1),
                     "printed_de_after": round(pde(a, shift[a], b, shift[b]), 1),
                     "shift_a": shift[a], "shift_b": shift[b],
                     "print_a": list(mapping.get(a, a)), "print_b": list(mapping.get(b, b))})
    worse = [{"a": list(k[0]), "b": list(k[1]), "before": round(before[k], 1),
              "after": round(pde(k[0], shift[k[0]], k[1], shift[k[1]]), 1)}
             for k in edges if k not in targets and pde(k[0], shift[k[0]], k[1], shift[k[1]]) < min(before[k], target) - 0.05]
    return mapping, {"pairs": rows, "shifts": {str(c): s for c, s in shift.items() if s}, "collapsed": worse,
                     "trigger_de": trigger, "target_de": target, "max_shift": max_shift}


def apply(cells, mapping):
    """cells with every mapped color replaced (a copy)."""
    out = np.array(cells, copy=True)
    if not mapping:
        return out
    src = np.asarray(cells)
    for o, n in mapping.items():
        out[np.all(src == np.array(o, src.dtype), axis=2)] = n
    return out


def report_lines(rep):
    hx = lambda c: "#%02x%02x%02x" % tuple(c)   # noqa: E731
    if not rep["pairs"]:
        return [f"[contrast] no touching pair prints under dE {rep['trigger_de']:g}; nothing moved."]
    out = [f"[contrast] print-only boost (threads unchanged): {len(rep['pairs'])} touching pair(s) under printed dE "
           f"{rep['trigger_de']:g}, target {rep['target_de']:g}, max {rep['max_shift']:g} L* per color"]
    for r in rep["pairs"]:
        out.append(f"  {hx(r['a'])} {r['shift_a']:+.0f} L* -> {hx(r['print_a'])}  vs  {hx(r['b'])} {r['shift_b']:+.0f} L* -> "
                   f"{hx(r['print_b'])}: printed dE {r['printed_de_before']} -> {r['printed_de_after']} ({r['edges']} edges)"
                   + ("" if r["printed_de_after"] >= rep["target_de"] else "  (capped: max shift or a neighbor would collapse)"))
    if rep["collapsed"]:
        out.append(f"  WARNING: {len(rep['collapsed'])} other pair(s) got closer: {rep['collapsed']}")
    return out
