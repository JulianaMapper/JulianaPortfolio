"""Read a .stitchly pattern (Stitchly app) into our chart format.

Format (see designs/_shared/stitchly_export.py, which writes the same thing):
  outer = XML plist {PatternData: <data>}
  inner = binary plist, NSKeyedArchiver archive of an SLPattern
  width, height, fabricCount (mesh), patternName, layerCodes = one code per stitch, row by row:
  "D<dmc>" (D310, DBLANC, DB5200) or "empty" (bare canvas).

load(path) -> dict(name, mesh, rgb (H,W,3 uint8; bare = white), cls (H,W int), palette [..], unknown [codes])
"""
import csv
import plistlib
from pathlib import Path

import numpy as np

DMC_CSV = Path(__file__).with_name("dmc_full.csv")


def dmc_table():
    out = {}
    with open(DMC_CSV) as f:
        for r in csv.DictReader(f):
            out[r["id"].strip().upper()] = (r["name"].strip(), (int(r["r"]), int(r["g"]), int(r["b"])))
    # a chart is stored as plain RGB and named again by its color, so use the very colors dmc_match names from
    from tools.dmc_match import DMC_ALL
    out.update({num.upper(): (name, tuple(rgb)) for num, name, rgb in DMC_ALL})
    out.setdefault("BLANC", ("White", (255, 255, 255)))
    return out


def _archive(path):
    raw = Path(path).read_bytes()
    try:
        outer = plistlib.loads(raw)
    except Exception as e:                                   # noqa: BLE001
        raise ValueError(f"this doesn't look like a Stitchly file ({e})")
    inner = outer.get("PatternData") if isinstance(outer, dict) else None
    if inner is None:
        raise ValueError("this doesn't look like a Stitchly file (no PatternData inside)")
    arch = plistlib.loads(inner)
    objs = arch["$objects"]
    root = objs[arch["$top"]["root"].data]

    def deref(v):
        while isinstance(v, plistlib.UID):
            v = objs[v.data]
        return v

    return root, deref


def load(path):
    root, deref = _archive(path)
    get = lambda k, default=None: deref(root.get(k, default))
    w, h = int(get("width")), int(get("height"))
    mesh = get("fabricCount") or 13
    mesh = int(mesh) if float(mesh).is_integer() else float(mesh)
    name = get("patternName") or Path(path).stem
    codes_obj = get("layerCodes")
    codes = [deref(c) for c in (codes_obj or {}).get("NS.objects", [])]
    if len(codes) != w * h:
        raise ValueError(f"the stitch list ({len(codes)}) doesn't match {w} x {h}; is this a full-stitch pattern?")
    table = dmc_table()
    palette = [{"name": "Bare canvas", "rgb": [255, 255, 255]}]
    index, unknown = {}, set()
    cls = np.zeros(w * h, dtype=int)
    for i, c in enumerate(codes):
        c = str(c or "empty")
        if c == "empty":
            continue
        if c not in index:
            num = c[1:] if c[:1] == "D" else c
            hit = table.get(num.upper())
            if not hit:
                unknown.add(c)
                hit = (f"Unknown {c}", (128, 128, 128))
            nm, rgb = hit
            index[c] = len(palette)
            palette.append({"name": f"DMC {num}", "rgb": list(rgb),
                            "dmc": {"num": num, "dmc_name": nm, "rgb": list(rgb)}})
        cls[i] = index[c]
    cls = cls.reshape(h, w)
    rgb = np.array([p["rgb"] for p in palette], dtype=np.uint8)[cls]
    return {"name": str(name), "mesh": mesh, "rgb": rgb, "cls": cls, "palette": palette, "unknown": sorted(unknown)}


def preview_png(rgb, out, max_px=900):
    from PIL import Image
    h, w = rgb.shape[:2]
    s = max(1, min(24, max_px // max(w, h)))
    Image.fromarray(rgb).resize((w * s, h * s), Image.NEAREST).save(out)
    return out
