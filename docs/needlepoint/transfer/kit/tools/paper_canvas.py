#!/usr/bin/env python3
"""A paper practice canvas: print it, cut it out, and run it through the transfer maker instead of real canvas.

    python3 -m tools.paper_canvas OUT.pdf [--mesh 13|18]

One letter page, drawn as vectors: a pretend canvas (dark holes, white threads), its edges already "taped", with the four
pin-prick marks already colored in and one circled. The grid is bent a little on purpose, because real canvas is never
even and fitting an uneven grid is exactly what the tool is for. Standard library only."""
import argparse
import math

PT = 72.0
W, H = 8.5, 11.0
CANVAS = (0.85, 0.95, 7.65, 8.95)      # x0 y0 x1 y1 in inches from the top left: fits the marked sheet's 7 x 9.4 box
TAPE = 0.37                            # narrow, so a 3 in design in its 3.75 in circle still has 1 in of open mesh around it
HOLE = 0.56                            # hole width / thread spacing
INK = (0.10, 0.10, 0.11)


def bend(x, y):
    """Where a point of a perfect grid really sits (inches): up to about a third of a 13 mesh hole off."""
    u, v = (x - CANVAS[0]) / (CANVAS[2] - CANVAS[0]), (y - CANVAS[1]) / (CANVAS[3] - CANVAS[1])
    return x + 0.022 * math.sin(math.pi * v) + 0.008 * math.sin(5 * u), y + 0.018 * math.sin(math.pi * u) - 0.010 * math.sin(4 * v)


def draw(mesh=13):
    o = []
    X, Y = (lambda x: f"{x * PT:.2f}"), (lambda y: f"{(H - y) * PT:.2f}")
    rgb = lambda c, op: o.append("%.3f %.3f %.3f %s" % (*c, op))

    def circle(x, y, r, op):
        k = 0.5523 * r
        o.append(f"{X(x + r)} {Y(y)} m")
        for a, b, c, d, e, f in ((r, k, k, r, 0, r), (-k, r, -r, k, -r, 0), (-r, -k, -k, -r, 0, -r), (k, -r, r, -k, r, 0)):
            o.append(f"{X(x + a)} {Y(y + b)} {X(x + c)} {Y(y + d)} {X(x + e)} {Y(y + f)} c")
        o.append(op)

    def text(x, y, size, s, bold=False):
        s = s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        o.append(f"BT /F{2 if bold else 1} {size} Tf {X(x)} {Y(y)} Td ({s}) Tj ET")

    x0, y0, x1, y1 = CANVAS
    # holes, clipped by simply leaving out any that would touch the tape
    p, h = 1 / mesh, HOLE / mesh / 2
    rgb(INK, "rg")
    nx, ny = int((x1 - x0) * mesh), int((y1 - y0) * mesh)
    for j in range(ny):
        for i in range(nx):
            cx, cy = x0 + (i + .5) * p, y0 + (j + .5) * p
            if not (x0 + TAPE + h < cx < x1 - TAPE - h and y0 + TAPE + h < cy < y1 - TAPE - h):
                continue
            q = [bend(cx + a * h, cy + b * h) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
            o.append(" ".join(f"{X(a)} {Y(b)} {'l' if n else 'm'}" for n, (a, b) in enumerate(q)) + " f")
    # the tape's inner edge, faint; the cutting line, dashed, outside
    rgb((.82, .82, .82), "RG")
    t = TAPE - 0.03
    o.append(f"0.6 w {X(x0 + t)} {Y(y1 - t)} {(x1 - x0 - 2 * t) * PT:.2f} {(y1 - y0 - 2 * t) * PT:.2f} re S")
    rgb((.45, .45, .45), "RG")
    o.append(f"[5 4] 0 d 1 w {X(x0)} {Y(y1)} {(x1 - x0) * PT:.2f} {(y1 - y0) * PT:.2f} re S [] 0 d")
    # the four marks: pink, with a dark prick in the middle; bottom left is the one that's circled
    m = 0.22
    for n, (x, y) in enumerate(((x0 + m, y0 + m), (x1 - m, y0 + m), (x1 - m, y1 - m), (x0 + m, y1 - m))):
        rgb((1, .74, .84), "rg"); circle(x, y, 0.05, "f")
        rgb((.12, .10, .12), "rg"); circle(x, y, 0.018, "f")
        if n == 3:
            rgb((.10, .45, .85), "RG"); o.append("2.2 w"); circle(x, y, 0.13, "S")
    rgb((.13, .17, .34), "rg")
    text(1.0, 0.55, 15, "Paper practice canvas", True)
    text(1.0, 0.78, 9.5, f"{mesh} mesh. Print on regular paper at 100% (\"Actual size\"), then cut along the dashed line.")
    # a 1 inch check, so a page that printed small is caught before the scan
    rgb((.13, .17, .34), "RG")
    o.append(f"1 w {X(6.5)} {Y(.62)} m {X(7.5)} {Y(.62)} l {X(6.5)} {Y(.56)} m {X(6.5)} {Y(.68)} l {X(7.5)} {Y(.56)} m {X(7.5)} {Y(.68)} l S")
    text(6.5, 0.50, 8, "This line is 1 inch")
    for k, (b, s) in enumerate((
            ("Print it:", "tape this to the marked sheet, scan the whole sheet, and print your design on top."),
            ("Sublimate it:", "scan this with black paper behind it. Print the transfer on regular paper, not sublimation"),
            ("", "paper, and hold the two up to a window, printed sides together. Don't heat-press paper."),
            ("Trace it:", "you don't need this. Your trace sheet already prints on regular paper."))):
        y = 9.35 + k * 0.21
        if b:
            text(1.0, y, 10, b, True)
        text(1.95, y, 10, s)
    text(1.0, 10.38, 8.5, "The threads are a little uneven on purpose, like real canvas. The marks are already on it. julianamapper.com/needlepoint")
    return "\n".join(o)


def pdf(mesh=13):
    s = draw(mesh).encode("latin-1")
    import zlib
    z = zlib.compress(s, 9)
    objs = [b"<</Type/Catalog/Pages 2 0 R/ViewerPreferences<</PrintScaling/None>>>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
            b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Contents 4 0 R/Resources<</Font<</F1 5 0 R/F2 6 0 R>>>>>>",
            b"<</Length %d/Filter/FlateDecode>>\nstream\n" % len(z) + z + b"\nendstream",
            b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>", b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica-Bold>>"]
    out, at = b"%PDF-1.4\n", []
    for n, b in enumerate(objs, 1):
        at.append(len(out)); out += b"%d 0 obj\n" % n + b + b"\nendobj\n"
    x = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % a for a in at)
    return out + b"trailer\n<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, x)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out"); ap.add_argument("--mesh", type=int, choices=(13, 18), default=13)
    a = ap.parse_args()
    open(a.out, "wb").write(pdf(a.mesh)); print(f"saved {a.out}")
