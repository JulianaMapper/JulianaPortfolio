"""What the web pages show: the picture beside its chart, and one complete list of threads."""
import json

import numpy as np

from tools import paths

WHITE = (255, 255, 255)
STITCHED_WHITE = ("B5200", "Snow White")       # the same thread the Stitchly export uses for white inside a design


def _chart(slug):
    d = paths.load_design(slug)
    return d, np.load(paths.primary_cells(slug, d))[:, :, :3].astype("uint8")


def _trim(im, tol=14):
    """Cut plain margins off the picture, so it shows about as big as its chart."""
    from PIL import Image, ImageChops
    plain = Image.new("RGB", im.size, im.getpixel((0, 0)))
    box = ImageChops.difference(im, plain).convert("L").point(lambda v: 255 if v > tol else 0).getbbox()
    if not box:
        return im
    pad = round(max(im.size) * 0.02)
    return im.crop((max(0, box[0] - pad), max(0, box[1] - pad), min(im.width, box[2] + pad), min(im.height, box[3] + pad)))


def pictures(slug, out="/tmp", side=720):
    """Writes _web_chart.png (a line every stitch, a darker one every 10) and, when there is one, _web_picture.png.
    Returns "both" or "chart"."""
    from PIL import Image, ImageDraw
    d, a = _chart(slug)
    h, w = a.shape[:2]
    k = max(3, side // max(h, w))
    im = Image.fromarray(a).resize((w * k, h * k), Image.NEAREST)
    g = ImageDraw.Draw(im)
    for every, color in ((1, (214, 214, 214)), (10, (120, 126, 150))):
        if k < 6 and every == 1:
            continue
        for x in range(0, w + 1, every):
            g.line([min(x * k, w * k - 1), 0, min(x * k, w * k - 1), h * k], fill=color)
        for y in range(0, h + 1, every):
            g.line([0, min(y * k, h * k - 1), w * k, min(y * k, h * k - 1)], fill=color)
    im.save(f"{out}/_web_chart.png")
    if d.get("stitchly") and not d.get("source_photo"):
        return "chart"
    from tools import np as npc
    try:
        src = Image.open(npc.source_image(slug, d)).convert("RGB")
    except (npc.NpError, OSError):
        return "chart"
    painted = np.argwhere(~np.all(a == 255, axis=2))
    if len(painted) and painted.min() <= 1 and h - painted[:, 0].max() <= 2 and w - painted[:, 1].max() <= 2:
        src = _trim(src)                       # the chart runs edge to edge, so frame the picture the same way
    src.thumbnail((side, side))
    src.save(f"{out}/_web_picture.png")
    return "both"


def threads(slug, background=False):
    """JSON: every thread to buy, [{num, name, rgb, n, where}]. where = design | white | background | both."""
    import contextlib
    import io
    from tools import chart_resample as CR
    from tools.bg_patterns import compose_background, normalize_spec, outside_blank
    d, a = _chart(slug)
    npy = paths.primary_cells(slug, d)
    with contextlib.redirect_stdout(io.StringIO()):
        CR.npy_to_cells_json(npy, "/tmp/_pal.json", "x", 13)
    with open("/tmp/_pal.json") as f:
        pal = json.load(f)["palette"]
    count = lambda arr, rgb: int(np.all(arr == np.array(rgb, dtype=np.uint8), axis=2).sum())
    out = []
    for p in pal[1:]:
        dmc = p.get("dmc") or {}
        out.append({"num": dmc.get("num") or "?", "name": dmc.get("dmc_name") or "", "rgb": p["rgb"], "n": count(a, p["rgb"]), "where": "design"})
    blank = np.all(a == 255, axis=2)
    inner = int((blank & ~outside_blank(blank)).sum())
    if inner:
        out.append({"num": STITCHED_WHITE[0], "name": STITCHED_WHITE[1], "rgb": list(WHITE), "n": inner, "where": "white"})
    spec = d.get("background") if background else None
    if spec:
        from tools.dmc_match import nearest_dmc
        sp = normalize_spec(spec)
        mesh = (d.get("mesh") or [13])[0]
        size = sp["size_in"]
        w, h = (size, size) if sp["shape"] in ("circle", "square") else size
        full, _ = compose_background(a, sp, round(w * mesh), round(h * mesh), WHITE)
        new = {}
        for rgb in {tuple(int(v) for v in c) for c in full.reshape(-1, 3)} - {WHITE}:
            n = count(full, rgb) - count(a, rgb)
            if n <= 0:
                continue
            # one thread printed in two shades (the lighter one only shows where each stitch goes)
            thread = tuple(int(v) for v in sp["tonal"]) if sp.get("tonal") else rgb
            new[thread] = new.get(thread, 0) + n
        for rgb, n in sorted(new.items(), key=lambda kv: -kv[1]):
            _, num, name, _ = nearest_dmc(rgb, 1)[0]
            same = next((t for t in out if str(t["num"]) == str(num)), None)
            if same:
                same["n"] += n; same["where"] = "both"
            else:
                out.append({"num": num, "name": name, "rgb": list(rgb), "n": n, "where": "background"})
    return json.dumps(out)
