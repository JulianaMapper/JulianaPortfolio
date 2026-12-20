"""Tent-stitch gaps (2026-11-29, King Arthur ring; her: "how can we add that as a rule moving forward").

Tent stitches all slant /. Two stitches of one color that touch ONLY at a \\ corner (row r col c and row r+1 col c+1, the other
two cells another color) do not meet once stitched: the line shows a gap. "/" corner touches are fine. A flat chart hides
this; only the stitched look (or her canvas) shows it.

Single source of truth for:
  tools/needlepoint_check.py  check "tent_gaps" (recommended tier -> counts toward the 0-recommended gate)
  np transfer                 refuses to build while gaps remain (override: --allow-gaps, only with her OK)
  generators                  fix(grid, bare) joins every gap with one stitch

Skipped on purpose: checkerboard fields (gingham/plaid: corner touches ARE the pattern) and crossings where the other two cells are
one thin line (the / line, which joins, cuts this one).
"""
import numpy as np
from scipy import ndimage


def thin_cells(m):
    nr, nc = m.shape
    q = np.pad(m, 1)
    blk = q[:-1, :-1] & q[:-1, 1:] & q[1:, :-1] & q[1:, 1:]
    thick = np.zeros_like(m)
    for dr in (0, 1):
        for dc in (0, 1):
            thick |= blk[dr:dr + nr, dc:dc + nc]
    return m & ~thick


LINE_MIN = 5   # only LINES count: both stitches 1-stitch-wide in their color, on a thin run of >= this many stitches (8-connected).
               # Shading / texture speckle that happens to touch at corners is not a line and is left alone.


def find(G, bare, keep=None, line_min=LINE_MIN):
    """G: 2-D int labels; bare: bool per label (True = unstitched). keep: optional bool mask; gaps with both ends inside are skipped.
    Returns [(r, c, (fill_r, fill_c), k)]: stitches (r,c) and (r+1,c+1) of label k, and the side cell proposed to join them
    (a side cell that is not itself a thin line, else the one whose color fills more of the 5x5 around it)."""
    G = np.asarray(G)
    nr, nc = G.shape
    def at(r, c):
        return int(G[r, c]) if 0 <= r < nr and 0 <= c < nc else -1
    def checker(r, c):
        a, b, cc, d = at(r, c), at(r, c + 1), at(r + 1, c), at(r + 1, c + 1)
        return min(a, b, cc, d) >= 0 and a == d and b == cc and a != b
    thin, runs, out = {}, {}, []
    for r in range(nr - 1):
        for c in range(nc - 1):
            k = int(G[r, c])
            if bare[k] or G[r + 1, c + 1] != k or G[r, c + 1] == k or G[r + 1, c] == k:
                continue
            if keep is not None and keep[r, c] and keep[r + 1, c + 1]:
                continue
            if checker(r, c) and (checker(r, c + 1) or checker(r + 1, c) or checker(r, c - 1) or checker(r - 1, c)):
                continue
            j0, j1 = int(G[r, c + 1]), int(G[r + 1, c])
            for j in {k, j0, j1}:
                if j not in thin:
                    thin[j] = thin_cells(G == j)
                    lab_, _ = ndimage.label(thin[j], structure=np.ones((3, 3)))
                    sizes = np.bincount(lab_.ravel()); sizes[0] = 0
                    runs[j] = sizes[lab_]
            if runs[k][r, c] < line_min or not (thin[k][r, c] and thin[k][r + 1, c + 1]):
                continue
            if j0 == j1 and not bare[j0] and thin[j0][r, c + 1] and thin[j0][r + 1, c]:
                continue
            cand = []
            for (qr, qc) in ((r, c + 1), (r + 1, c)):
                j = int(G[qr, qc])
                local = int((G[max(0, qr - 2):qr + 3, max(0, qc - 2):qc + 3] == j).sum())
                cand.append((bool(thin[j][qr, qc]) and not bare[j], -local, (qr, qc)))
            cand.sort()
            out.append((r, c, cand[0][2], k))
    return out


def fix(G, bare, keep=None, prefer=None, rounds=5):
    """Join every gap in place (G is modified). prefer(r, c) -> sort key, lower = fill this side cell first (e.g. outside a ring);
    default = find()'s choice. Returns the number of stitches added."""
    n = 0
    for _ in range(rounds):
        gaps = find(G, bare, keep)
        if not gaps:
            break
        for r, c, f, k in gaps:
            if G[r, c] != k or G[r + 1, c + 1] != k or G[r, c + 1] == k or G[r + 1, c] == k:
                continue                      # an earlier fill this round already joined it
            if prefer is not None:
                f = min([(r, c + 1), (r + 1, c)], key=lambda q: prefer(*q))
            G[f] = k
            n += 1
    return n


def labels_from_rgb(rgb):
    """RGB cells (.npy) -> (labels, bare-per-label); pure white = bare canvas."""
    flat = rgb.reshape(-1, rgb.shape[-1])[:, :3]
    cols, lab = np.unique(flat, axis=0, return_inverse=True)
    bare = np.array([bool((c >= 250).all()) for c in cols])
    return lab.reshape(rgb.shape[:2]), bare
