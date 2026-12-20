#!/usr/bin/env python3
"""Build "Design Library.html": a self-contained visual catalog of every needlepoint DESIGN.

Run (any time, idempotent):
    np library            # or: ~/.venvs/needlepoint/bin/python3 -m tools.build_design_library

Reads MEDIA/designs/*/design.json (active designs) and MEDIA/archive/designs/*/design.json (done and dropped) and
writes MEDIA/Design Library.html. The Ideas tab reads MEDIA/ideas/. Thumbnails are base64 and embedded, so the page
works by double-click (file://) with no server.

RULES: a card's face is the image we sublimate. Priority: real photo of the finished piece (design.json "finished" /
finished_files) > flat "Print image" built from the cells grid (solid square per cell, edge to edge, face up, not
mirrored, nearest-neighbor, no mesh/grid/frame/dots/key) > the source / AI "Design image" (only for designs with no stitch
grid yet) > a neutral tile. The face is never a *_clean.png / *_chart_with_swatches.png chart (retired black-box format), a
yarn render, or a canvas-texture render. Each card also shows the finished size in inches.
design.json "background" (the same spec build_transfer uses, colors as [r,g,b]) is composed onto the print image with
bg_patterns.compose_background at the design's first mesh, and the size shown is the size with the background.
Status (active / done / dropped) lives in design.json; the card buttons only change the browser's localStorage and the
page's "Copy for Claude" button copies `Update design status: Name -> done`, which `np status` applies.
"""
import base64
import datetime as dt
import io
import json
import os
import re
import urllib.parse
from pathlib import Path

import numpy as np
from PIL import Image

from tools import paths

IMG_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".tif", ".tiff"}
SCAN_EXT = IMG_EXT
OLD_CHART_RE = re.compile(
    r"(_clean\b|_clean\.|chart_with_swatches|[ _]chart\.|_legend|master_grid|print_page|print2up|_print\b)", re.I)
MESH_RE = re.compile(r"(?<!\d)(1[0-9]|2[0-4])\s*mesh", re.I)
THUMB = 400
KNOWN_SUBDIRS = {"source", "cells", "canvas", "transfer", "finished", "qa", "edits", "scripts", "data", "variants"}


def with_background(a, spec, mesh):
    """Design cells + design.json background, exactly as the transfer composes it (nominal mesh)."""
    from tools.bg_patterns import compose_background
    tup = lambda v: tuple(v) if isinstance(v, list) and len(v) == 3 and all(isinstance(x, (int, float)) for x in v) else v
    spec = {k: ({kk: tup(vv) for kk, vv in v.items()} if isinstance(v, dict) else
                [tup(c) for c in v] if k == "colors" else tup(v)) for k, v in spec.items()}
    size = spec.get("size_in", 3.5)
    w_in, h_in = (size, size) if spec.get("shape", "circle") in ("circle", "square") else size
    cells, _ = compose_background(a, spec, round(w_in * mesh), round(h_in * mesh), (255, 255, 255))
    return cells


def rel(p):
    return os.path.relpath(p, paths.media_root()).replace(os.sep, "/")


def is_skipped(r):
    """Debug/QA/proof output: never listed anywhere."""
    base = os.path.basename(r).lower()
    if "_qa_" in base or base.startswith("_qa") or "_qa." in base:
        return True
    if base.endswith("_proof.png"):  # proof format retired 2026-10-01
        return True
    if base in (".ds_store",) or base.endswith(".bak") or base.startswith("."):
        return True
    return False


def is_old_chart(r):
    return bool(OLD_CHART_RE.search(os.path.basename(r)))


# ---------------------------------------------------------------- cells
def load_cells(p):
    """Return an (H, W, 3) uint8 RGB array or None if the format is unclear. `p` is an absolute path."""
    p = str(p)
    try:
        if p.endswith(".npy"):
            a = np.load(p, allow_pickle=False)
            if a.ndim == 3 and a.shape[2] in (3, 4) and a.shape[0] > 1 and a.shape[1] > 1:
                a = a[..., :3]
                if a.dtype != np.uint8:
                    a = a.astype(float)
                    if a.max() <= 1.0:
                        a = a * 255
                    a = np.clip(a, 0, 255).astype(np.uint8)
                return a
            return None
        if p.endswith(".json"):
            d = json.load(open(p))
            if not isinstance(d, dict) or "palette" not in d or "cells" not in d:
                return None                      # a sidecar (fields, check), not a cells file
            pal = [tuple(c["rgb"][:3]) if isinstance(c, dict) else tuple(c[:3]) for c in d["palette"]]
            cells = d["cells"]
            h, w = len(cells), len(cells[0])
            a = np.full((h, w, 3), 255, np.uint8)
            for y, row in enumerate(cells):
                for x, v in enumerate(row):
                    if isinstance(v, int) and 0 <= v < len(pal):
                        a[y, x] = pal[v]
            return a
    except Exception as e:  # unclear format: skip gracefully
        print(f"  (cells skipped: {p}: {e})")
    return None


def print_image_png(a, long_side=640):
    """The image we sublimate, flat: each cell a solid color square, edge to edge, face up (not
    mirrored), nearest-neighbor scaled. No mesh, grid, frame, dots or key. White = white."""
    H, W = a.shape[:2]
    S = int(min(24, max(4, round(long_side / max(H, W)))))
    im = Image.fromarray(a).resize((W * S, H * S), Image.NEAREST)
    buf = io.BytesIO()
    im.save(buf, "PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


# ---------------------------------------------------------------- thumbs
def thumb_uri(p, size=THUMB):
    try:
        Image.MAX_IMAGE_PIXELS = None
        im = Image.open(str(p))
        im.draft("RGB", (size * 2, size * 2))
        im = im.convert("RGBA") if im.mode in ("P", "LA", "RGBA") or "transparency" in im.info else im.convert("RGB")
        if im.mode == "RGBA":
            bg = Image.new("RGB", im.size, (255, 255, 255))
            bg.paste(im, mask=im.split()[3])
            im = bg
        im.thumbnail((size, size), Image.LANCZOS if max(im.size) > size * 1.5 else Image.NEAREST)
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=84, optimize=True)
        return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
    except Exception as e:
        print(f"  (thumb failed: {p}: {e})")
        return ""


def file_url(p):
    return "file://" + urllib.parse.quote(str(p))


def mdate(p):
    try:
        return os.path.getmtime(str(p))
    except OSError:
        return 0


# ---------------------------------------------------------------- one design
def kind_of(sub, p):
    """File kind for the expanded card, from the design subfolder it sits in."""
    ext = os.path.splitext(p)[1].lower()
    if sub == "source":
        return "source", 0
    if sub == "cells":
        return "cells", 1
    if sub == "transfer":
        return "transfer", 2
    if sub == "finished":
        return "finished", 3
    if is_old_chart(p):
        return "oldchart", 9
    if sub == "canvas":
        return "scan", 7
    if sub == "qa" and ext == ".html":
        return "page", 5
    if sub in ("variants",) and ext in IMG_EXT:
        return "image", 4
    if ext in IMG_EXT:
        return "image", 6
    if ext in (".py", ".html", ".md"):
        return "script", 8
    return "other", 8


def notes_of(ddir, d):
    """design.json notes/note/picked, else the 'Notes' section of LOG.md (what the old catalog's notes became)."""
    for k in ("notes", "note"):
        if isinstance(d.get(k), str) and d[k].strip():
            return d[k].strip()
    log = ddir / "LOG.md"
    if log.is_file():
        try:
            txt = log.read_text()
            m = re.search(r"^## Notes[^\n]*\n(.*?)(?=^## |\Z)", txt, re.S | re.M)
            if m and m.group(1).strip():
                return m.group(1).strip()
        except OSError:
            pass
    return (d.get("picked") or "").strip()


def design_entry(slug, ddir, d, idx, archived):
    name = d.get("name") or slug
    files = []                                   # (subfolder, absolute path)
    for sub in ("source", "cells", "transfer", "finished", "variants", "canvas", "qa"):
        sd = ddir / sub
        if not sd.is_dir():
            continue
        for p in sorted(sd.iterdir(), key=lambda q: q.name.lower()):
            if not p.is_file() or is_skipped(p.name):
                continue
            ext = p.suffix.lower()
            if sub == "cells" and ext not in (".npy", ".json"):
                continue
            if sub == "qa" and ext != ".html":
                continue                         # QA images are never listed; the options pages are
            if sub == "canvas" and ext not in SCAN_EXT:
                continue
            files.append((sub, p))

    cells_all = (d.get("cells") or {}).get("all") or []
    prim_rel = (d.get("cells") or {}).get("primary")
    ordered = ([prim_rel] if prim_rel else []) + [c for c in cells_all if c != prim_rel]
    cell_paths = []
    for c in ordered:
        p = ddir / c
        if p.is_file() and p.suffix.lower() in (".npy", ".json") and p not in cell_paths:
            cell_paths.append(p)
    for sub, p in files:                          # cells files nobody listed still show up in the file list, last
        if sub == "cells" and p.suffix.lower() == ".npy" and p not in cell_paths and not cell_paths:
            cell_paths.append(p)

    primary, dims, loaded = None, None, {}
    for p in cell_paths:
        a = load_cells(p)
        if a is not None:
            loaded[p] = a
            if primary is None:
                primary, dims = p, (a.shape[1], a.shape[0])
    ready = primary is not None
    meshes = [int(m) for m in (d.get("mesh") or []) if isinstance(m, (int, float))] if isinstance(d.get("mesh"), list) \
        else ([int(d["mesh"])] if isinstance(d.get("mesh"), (int, float)) else [])
    if primary is not None and d.get("background"):
        try:
            loaded[primary] = with_background(loaded[primary], d["background"], (meshes or [13])[0])
            dims = (loaded[primary].shape[1], loaded[primary].shape[0])
        except Exception as e:
            print(f"  WARNING: {name}: background not composed: {e}")
    transferred = any(sub == "transfer" and p.name.endswith("_transfer.png") for sub, p in files)
    mesh_found = []
    if not meshes:
        mesh_found = sorted({int(m.group(1)) for _, p in files for m in [MESH_RE.search(p.name)] if m})
        for p in cell_paths:
            try:
                if p.suffix == ".json":
                    m = json.load(open(p)).get("mesh")
                    if isinstance(m, int) and 10 <= m <= 24 and m not in mesh_found:
                        mesh_found.append(m)
            except Exception:
                pass
        mesh_found.sort()

    flist = []
    for sub, p in files:
        k, order = kind_of(sub, str(p))
        extra = ""
        if p in loaded:
            extra = f"{loaded[p].shape[1]}×{loaded[p].shape[0]}" + (" (primary)" if p == primary else "")
        flist.append({"path": rel(p), "url": file_url(p), "kind": k, "order": order, "extra": extra})
    flist.sort(key=lambda f: (f["order"], f["path"].lower()))

    variants = []
    if len(loaded) > 1:
        for p in [primary] + [c for c in cell_paths if c in loaded and c != primary]:
            lab = p.name
            lab = re.sub(r"_cells\.(npy|json)$", "", lab[1:] if lab.startswith("_") else lab).replace("_", " ")
            v = loaded[p]
            variants.append({"label": lab, "dims": f"{v.shape[1]}×{v.shape[0]}", "primary": p == primary,
                             "img": print_image_png(v, 220), "url": file_url(p)})
    newest = max([mdate(p) for _, p in files] + [mdate(ddir / "design.json")] or [0])

    # card face: finished photo > flat print image from the cells > source/AI design image > neutral tile
    art, face = "", "none"
    finished = None
    for cand in ([d["finished"]] if d.get("finished") else []) + list(d.get("finished_files") or []):
        if not isinstance(cand, str):   # "finished" can also be a finishing spec (pillow window/fabric), not a photo
            continue
        for base in (ddir / "finished", ddir):
            q = base / cand
            if q.is_file() and q.suffix.lower() in IMG_EXT and not is_old_chart(q.name):
                finished = q
                break
        if finished:
            break
    if finished:
        art, face = thumb_uri(finished, 640), "photo"
    elif primary:
        art, face = print_image_png(loaded[primary]), "print"
    else:
        srcs = d.get("source")
        srcs = [srcs] if isinstance(srcs, str) else list(srcs or [])
        for s_ in srcs:
            q = ddir / s_
            if q.is_file() and q.suffix.lower() in IMG_EXT and not is_old_chart(q.name):
                art = thumb_uri(q, 640)
                if art:
                    face = "design"
                    break
    sizes, size_note = [], ""
    if dims:
        mm = meshes or mesh_found
        if not mm:
            mm, size_note = [13, 18], "common"
        sizes = [{"mesh": m, "txt": f"{dims[0]/m:.1f} × {dims[1]/m:.1f} in"} for m in mm]
    status = d.get("status", "done" if archived else "active")
    if status not in ("active", "done", "dropped"):
        print(f"  WARNING: {name}: unknown status {status!r}, using active")
        status = "active"
    return {
        "id": "d%d" % idx, "slug": slug, "name": name, "status": status, "ready": ready,
        "transferred": transferred, "dims": f"{dims[0]}×{dims[1]}" if dims else "",
        "sizes": sizes, "sizeNote": size_note, "mtime": newest, "art": art, "face": face, "orig": "", "needsGrid": not ready,
        "files": flist, "variants": variants, "notes": notes_of(ddir, d),
    }


def loose_files(ddir):
    """Images lying directly in a design folder (not in a known subfolder): the library's 'Unsorted'."""
    out = []
    for p in sorted(ddir.iterdir(), key=lambda q: q.name.lower()):
        if p.is_file() and p.suffix.lower() in IMG_EXT and not is_skipped(p.name):
            out.append(p)
    return out


# ---------------------------------------------------------------- build
def build(out=None):
    media = paths.media_root()
    out = out or paths.library_html()
    designs, unsorted = [], []
    for base, archived in ((paths.designs_dir(), False), (paths.archive_designs_dir(), True)):
        if not base.is_dir():
            continue
        for ddir in sorted(p for p in base.iterdir() if p.is_dir() and (p / "design.json").is_file()):
            try:
                d = json.load(open(ddir / "design.json"))
            except ValueError as e:
                print(f"  WARNING: {ddir.name}: design.json is not valid JSON ({e}); skipped")
                continue
            designs.append(design_entry(ddir.name, ddir, d, len(designs), archived))
            for p in loose_files(ddir):
                unsorted.append({"name": p.name, "path": rel(p), "url": file_url(p), "mtime": mdate(p),
                                 "art": "" if is_old_chart(p.name) else thumb_uri(p, 240), "oldchart": is_old_chart(p.name)})

    ideas = []
    idir = paths.ideas_dir()
    if idir.is_dir():
        for fp in sorted(idir.iterdir(), key=lambda q: q.name.lower()):
            if fp.suffix.lower() not in IMG_EXT or not fp.is_file() or is_skipped(fp.name):
                continue
            ideas.append({"name": fp.stem, "path": "ideas/" + fp.name, "mtime": mdate(fp),
                          "url": file_url(fp), "art": thumb_uri(fp, THUMB)})

    now = dt.datetime.now()
    payload = {"designs": designs, "unsorted": unsorted, "working": [], "ideas": ideas,
               "generated": now.strftime("%b %d, %Y %I:%M %p").replace(" 0", " ")}
    html = TEMPLATE.replace("__DATA__", json.dumps(payload).replace("</", "<\\/"))
    out = Path(out)
    with open(out, "w", encoding="utf-8") as f:
        f.write(html)
    size = os.path.getsize(out) / 1e6
    print(f"Wrote {out}  ({size:.1f} MB)")
    print(f"  designs: {len(designs)}  ready: {sum(d['ready'] for d in designs)}  "
          f"transferred: {sum(d['transferred'] for d in designs)}  "
          f"done: {sum(d['status']=='done' for d in designs)}  dropped: {sum(d['status']=='dropped' for d in designs)}")
    print(f"  ideas: {len(ideas)}  loose files: {len(unsorted)}")
    for u in unsorted:
        print("   loose:", u["path"])
    return out


def cli():
    build()


TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Needlepoint Design Library</title>
<link rel="icon" type="image/svg+xml" href="data:image/svg+xml,%3Csvg%20xmlns%3D%22http%3A//www.w3.org/2000/svg%22%20viewBox%3D%220%200%2064%2064%22%3E%3Crect%20width%3D%2264%22%20height%3D%2264%22%20rx%3D%2214%22%20fill%3D%22%238a3b22%22/%3E%3Cpath%20d%3D%22M14%2050%20C%206%2040%2C%2018%2030%2C%2026%2038%20S%2040%2050%2C%2034%2056%22%20fill%3D%22none%22%20stroke%3D%22%23f2c14e%22%20stroke-width%3D%223.5%22%20stroke-linecap%3D%22round%22/%3E%3Cg%20transform%3D%22rotate%2845%2032%2032%29%22%3E%3Cpath%20d%3D%22M29%206%20h6%20v44%20l-3%2010%20l-3%20-10%20z%22%20fill%3D%22%23f7f1e6%22/%3E%3Crect%20x%3D%2230.6%22%20y%3D%2210%22%20width%3D%222.8%22%20height%3D%2210%22%20rx%3D%221.4%22%20fill%3D%22%238a3b22%22/%3E%3C/g%3E%3C/svg%3E">
<style>
:root{
  --bg:#faf5ec; --card:#fffdf8; --ink:#3a2e28; --muted:#6b5b50; --line:#e4d9c8;
  --accent:#8f4326; --accent-ink:#ffffff; --chip:#efe6d6; --chip-on:#3a2e28;
  --ready-bg:#e1eed8; --ready-ink:#274d1c; --xfer-bg:#f8e0cc; --xfer-ink:#6e3210;
  --mesh-bg:#ebe4d8; --mesh-ink:#45392f; --warn-bg:#fff0c9; --focus:#1d5fa8;
}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.45 -apple-system,BlinkMacSystemFont,"Segoe UI",Helvetica,Arial,sans-serif}
header{padding:28px 32px 8px;max-width:1500px;margin:0 auto}
h1{font:600 34px/1.15 Georgia,"Iowan Old Style",serif;margin:0 0 6px;letter-spacing:.2px}
.sub{color:var(--muted);margin:0 0 18px;max-width:70ch}
.controls{display:flex;flex-wrap:wrap;gap:12px 16px;align-items:center;margin-bottom:6px}
.search{flex:1 1 260px;max-width:380px;padding:10px 14px;border:1.5px solid var(--line);border-radius:999px;background:#fff;font:inherit;color:var(--ink)}
.chips{display:flex;flex-wrap:wrap;gap:8px}
.chip{border:1.5px solid var(--line);background:var(--chip);color:var(--ink);padding:7px 14px;border-radius:999px;font:inherit;font-size:15px;cursor:pointer}
.chip[aria-pressed=true]{background:var(--chip-on);color:#fff;border-color:var(--chip-on)}
.chip .n{opacity:.8;margin-left:4px;font-size:13px}
.sort{display:flex;align-items:center;gap:8px;color:var(--muted);font-size:15px;margin-left:auto}
select{padding:8px 10px;border-radius:8px;border:1.5px solid var(--line);background:#fff;font:inherit;color:var(--ink)}
button:focus-visible,input:focus-visible,select:focus-visible,summary:focus-visible,a:focus-visible{outline:3px solid var(--focus);outline-offset:2px}
main{max-width:1500px;margin:0 auto;padding:10px 32px 110px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(235px,1fr));gap:18px}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;box-shadow:0 1px 3px rgba(80,55,30,.08);display:flex;flex-direction:column;overflow:hidden}
.card.open{grid-column:1/-1}
.card.open .media{aspect-ratio:auto;height:420px}
.media img.art{border-radius:2px}
.media img.art.px{image-rendering:pixelated}
.notile{width:100%;height:100%;display:flex;align-items:center;justify-content:center;background:#efe7d9;color:#5b4d43;font-size:15px;position:relative;border:0}
.notile .orig{position:absolute;right:8px;bottom:8px;width:30%;max-height:42%;object-fit:contain;opacity:.5;filter:grayscale(.7);border-radius:4px}
.facelabel{position:absolute;left:8px;bottom:8px;background:rgba(58,46,40,.88);color:#fff;font-size:12px;padding:2px 8px;border-radius:999px}
.size{padding:0 14px 4px;font-weight:700;font-size:15.5px;color:#6a2a10;line-height:1.35}
.size .mm{font-weight:600}
.size small{display:block;font-weight:400;font-size:12.5px;color:var(--muted)}
.main{all:unset;display:block;cursor:pointer;padding:0}
.main:focus-visible{outline:3px solid var(--focus);outline-offset:-3px}
.media{position:relative;aspect-ratio:4/3;background:#f4ece0;display:flex;align-items:center;justify-content:center;border-bottom:1px solid var(--line)}
.media img.art{max-width:100%;max-height:100%;object-fit:contain;display:block}
.media .noart{color:var(--muted);font-size:14px;text-align:center;padding:16px}
.title{padding:10px 14px 4px;display:flex;align-items:flex-start;gap:8px}
.title h3{margin:0;flex:1;font:600 19px/1.25 Georgia,"Iowan Old Style",serif;user-select:text;-webkit-user-select:text;cursor:text}
.cpy{flex:none;margin-top:1px;border:1.5px solid var(--line);background:#fff;color:var(--ink);border-radius:7px;padding:2px 9px;font:inherit;font-size:13px;cursor:pointer}
.cpy:hover{border-color:var(--accent);color:var(--accent)}
.cpy:focus-visible{outline:3px solid var(--focus);outline-offset:1px}
.badges{display:flex;flex-wrap:wrap;gap:6px;padding:4px 14px 10px}
.b{font-size:13px;padding:2px 9px;border-radius:999px;background:var(--mesh-bg);color:var(--mesh-ink);white-space:nowrap}
.b.ready{background:var(--ready-bg);color:var(--ready-ink);font-weight:600}
.b.xfer{background:var(--xfer-bg);color:var(--xfer-ink);font-weight:600}
.b.state{background:#d9d2c8;color:#2f2620;font-weight:600}
.b.pend{background:var(--warn-bg);color:#5c4300}
.actions{display:flex;gap:8px;padding:0 14px 12px;margin-top:auto}
.btn{border:1.5px solid var(--line);background:#fff;color:var(--ink);border-radius:8px;padding:5px 11px;font:inherit;font-size:14px;cursor:pointer}
.btn:hover{border-color:var(--accent);color:var(--accent)}
.btn.primary{background:var(--accent);color:var(--accent-ink);border-color:var(--accent)}
.btn.primary:hover{color:#fff;filter:brightness(1.1)}
.card.hidden-status{background:#f1ebe1}
.card.hidden-status .media img.art{filter:grayscale(.85);opacity:.6}
.details{display:none;padding:6px 18px 18px;border-top:1px solid var(--line)}
.card.open .details{display:grid;grid-template-columns:minmax(220px,300px) 1fr;gap:6px 26px}
.details h4{margin:10px 0 6px;font:600 16px Georgia,serif}
.bigprev{max-width:100%;border:1px solid var(--line);border-radius:6px;image-rendering:pixelated;background:#fff}
.flist{list-style:none;margin:0;padding:0;font-size:14.5px}
.vars-wrap{grid-column:1/-1}.vars{display:grid;grid-template-columns:repeat(auto-fill,minmax(210px,1fr));gap:14px}
.var{margin:0;font-size:13.5px}.var img{display:block;width:100%;height:auto;image-rendering:pixelated;border:1px solid var(--line);background:#fff}
.var.prim img{outline:2px solid #7a3418;outline-offset:1px}
.flist li{display:flex;gap:10px;align-items:baseline;padding:3px 0;border-bottom:1px dotted var(--line)}
.flist a{color:#7a3418;word-break:break-word}
.tag{flex:none;font-size:12px;border-radius:999px;padding:1px 8px;background:var(--mesh-bg);color:var(--mesh-ink);min-width:78px;text-align:center}
.tag.source{background:var(--ready-bg);color:var(--ready-ink)}
.tag.transfer{background:var(--xfer-bg);color:var(--xfer-ink)}
.tag.cells{background:#dfe8f3;color:#1d3a5c}
.tag.finished{background:var(--ready-bg);color:var(--ready-ink)}
.tag.oldchart{background:#e9e2e2;color:#5b3a3a;text-decoration:line-through}
.note{color:var(--muted);font-size:14px;margin:6px 0 0}
h2{font:600 24px Georgia,serif;margin:34px 0 4px}
.ucards{display:grid;grid-template-columns:repeat(auto-fill,minmax(160px,1fr));gap:12px;margin-top:12px}
.u{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:8px;font-size:13px;word-break:break-word}
.u .t{aspect-ratio:1;background:#f4ece0;display:flex;align-items:center;justify-content:center;margin-bottom:6px;border-radius:6px;overflow:hidden;color:var(--muted);text-align:center;padding:6px}
.u img{max-width:100%;max-height:100%}
.u a{color:#7a3418}
.empty{padding:40px 0;color:var(--muted)}
details.working{margin-top:16px}details.working summary{cursor:pointer;color:var(--muted)}
footer{max-width:1500px;margin:0 auto;padding:10px 32px 40px;color:var(--muted);font-size:14px}
code{background:#efe6d6;padding:1px 6px;border-radius:5px;font-size:13px}
.bar{position:fixed;left:0;right:0;bottom:0;background:#3a2e28;color:#fff;padding:12px 24px;display:none;gap:14px;align-items:center;justify-content:center;flex-wrap:wrap;z-index:5;box-shadow:0 -2px 10px rgba(0,0,0,.25)}
.bar.on{display:flex}
.bar .btn{border-color:#fff}
.toast{position:fixed;left:50%;top:18px;transform:translateX(-50%);background:#274d1c;color:#fff;padding:8px 18px;border-radius:999px;display:none;z-index:9}
@media (max-width:760px){.card.open .details{grid-template-columns:1fr}header,main,footer{padding-left:16px;padding-right:16px}.sort{margin-left:0}}
</style>
</head>
<body>
<header>
  <h1>Needlepoint Design Library</h1>
  <p class="sub">Every design with work already done on it, shown as the image we sublimate. Pick one for the blank canvas you just scanned, click its card for files, then use <b>Copy name</b> to paste it to Claude.</p>
  <div class="controls">
    <input id="q" class="search" type="search" placeholder="Search designs or file names" aria-label="Search designs">
    <div class="chips" id="chips" role="group" aria-label="Filter"></div>
    <label class="sort">Sort <select id="sort"><option value="recent">Recent</option><option value="az">A&ndash;Z</option></select></label>
  </div>
</header>
<main id="main"></main>
<footer>Generated <span id="gen"></span> &middot; rerun <code>np library</code> &middot; each design is a folder in <code>designs/</code> with a <code>design.json</code></footer>
<div class="bar" id="bar" role="status"><span id="barmsg"></span><button class="btn primary" id="copychg">Copy for Claude</button><button class="btn" id="undo" style="background:transparent;color:#fff">Undo changes</button></div>
<div class="toast" id="toast" role="status"></div>
<script>
const DATA = __DATA__;
const KEY = "nplib_status_overrides";
let mem = {};
function load(){ try{ const v = localStorage.getItem(KEY); return v ? JSON.parse(v) : {}; }catch(e){ return mem; } }
function save(o){ mem = o; try{ localStorage.setItem(KEY, JSON.stringify(o)); }catch(e){} }
let ov = load();
// design.json wins: drop overrides that now match it
(function(){ let ch=false; for(const d of DATA.designs){ if(ov[d.name]!==undefined && ov[d.name]===d.status){ delete ov[d.name]; ch=true; } }
  const names = new Set(DATA.designs.map(d=>d.name)); for(const k of Object.keys(ov)){ if(!names.has(k)){ delete ov[k]; ch=true; } }
  if(ch) save(ov); })();
const eff = d => ov[d.name] !== undefined ? ov[d.name] : d.status;
const LABEL = {done:"Done", dropped:"Not doing", active:"Active"};
let filter = "active", sort = "recent", q = "", open = null;
const $ = s => document.querySelector(s);
const esc = s => String(s).replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
function fmtDate(t){ if(!t) return ""; return new Date(t*1000).toLocaleDateString("en-US",{month:"short",day:"numeric",year:"numeric"}); }
function matches(d){ if(!q) return true; const h=(d.name+" "+d.files.map(f=>f.path).join(" ")).toLowerCase(); return q.split(/\s+/).every(w=>h.includes(w)); }
function umatch(u){ return !q || (u.path.toLowerCase().includes(q)); }
function counts(){
  const A=DATA.designs.filter(d=>eff(d)==="active");
  return {active:A.length, ready:A.filter(d=>d.ready).length, transferred:A.filter(d=>d.transferred).length, nogrid:A.filter(d=>d.needsGrid).length,
    done:DATA.designs.filter(d=>eff(d)==="done").length, dropped:DATA.designs.filter(d=>eff(d)==="dropped").length,
    unsorted:DATA.unsorted.length+DATA.working.length, all:DATA.designs.length, ideas:(DATA.ideas||[]).length};
}
const CHIPS=[["ideas","Ideas"],["active","Active"],["ready","Ready"],["transferred","Transferred"],["nogrid","Needs a stitch grid"],["done","Done"],["dropped","Not doing"],["unsorted","Unsorted"],["all","Show all"]];
function renderChips(){
  const c=counts();
  $("#chips").innerHTML = CHIPS.map(([k,l])=>`<button class="chip" data-f="${k}" aria-pressed="${filter===k}">${l}<span class="n">${c[k]}</span></button>`).join("");
}
function visible(){
  let L = DATA.designs.filter(d=>{
    const s=eff(d);
    if(filter==="active") return s==="active";
    if(filter==="ready") return s==="active"&&d.ready;
    if(filter==="transferred") return s==="active"&&d.transferred;
    if(filter==="nogrid") return s==="active"&&d.needsGrid;
    if(filter==="done") return s==="done";
    if(filter==="dropped") return s==="dropped";
    if(filter==="unsorted"||filter==="ideas") return false;
    return true;
  }).filter(matches);
  L.sort(sort==="az" ? (a,b)=>a.name.localeCompare(b.name) : (a,b)=>b.mtime-a.mtime);
  return L;
}
function badges(d){
  const s=eff(d), b=[];
  if(s!=="active") b.push(`<span class="b state">${LABEL[s]}</span>`);
  if(ov[d.name]!==undefined) b.push(`<span class="b pend">unsaved</span>`);
  if(d.face==="photo") b.push(`<span class="b">Photo of finished piece</span>`);
  if(d.face==="print") b.push(`<span class="b">Print image</span>`);
  if(d.face==="design") b.push(`<span class="b">Design image</span>`);
  if(d.needsGrid) b.push(`<span class="b">Needs a stitch grid</span>`);
  if(d.ready) b.push(`<span class="b ready">Ready for a canvas</span>`);
  if(d.transferred) b.push(`<span class="b xfer">Transferred</span>`);
  if(d.dims) b.push(`<span class="b">${d.dims} stitches</span>`);
  if(d.mtime) b.push(`<span class="b">${fmtDate(d.mtime)}</span>`);
  return b.join("");
}
const KL={source:"Original art",cells:"Stitch cells",transfer:"Transfer",image:"Version",scan:"Canvas scan",script:"Script",page:"Options page",finished:"Finished photo",other:"File",oldchart:"Old chart"};
function sizeHtml(d){
  if(!d.sizes.length) return "";
  if(d.sizes.length===1 && !d.sizeNote) return `<div class="size">${d.sizes[0].txt} on ${d.sizes[0].mesh} mesh</div>`;
  const lines=d.sizes.map(z=>`<div><span class="mm">${z.mesh} mesh:</span> ${z.txt}</div>`).join("");
  return `<div class="size">${lines}${d.sizeNote?`<small>mesh not recorded: common options</small>`:""}</div>`;
}
function card(d){
  const s=eff(d), hid=s!=="active", isOpen=open===d.id;
  let media;
  if(d.face!=="none") media=`<img class="art${d.face==="print"?" px":""}" src="${d.art}" alt="${esc(d.name)} on canvas">`;
  else media=`<div class="notile"><span>No image yet</span></div>`;
  const acts = hid ? `<button class="btn" data-act="set" data-s="active" data-id="${d.id}">Restore</button>`
    : `<button class="btn" data-act="set" data-s="done" data-id="${d.id}">Mark done</button><button class="btn" data-act="set" data-s="dropped" data-id="${d.id}">Not doing</button>`;
  let det="";
  if(isOpen){
    det=`<div class="details">${d.variants&&d.variants.length?`<div class="vars-wrap"><h4>Variations (${d.variants.length})</h4><div class="vars">${d.variants.map(v=>`<figure class="var${v.primary?" prim":""}"><img class="px" src="${v.img}" alt="${esc(v.label)}"><figcaption>${esc(v.label)}<br><span class="note">${esc(v.dims)}${d.sizes&&d.sizes.length?` = ${(+v.dims.split("\u00d7")[0]/d.sizes[0].mesh).toFixed(1)} \u00d7 ${(+v.dims.split("\u00d7")[1]/d.sizes[0].mesh).toFixed(1)} in on ${d.sizes[0].mesh}`:""}${v.primary?" (card face)":""}</span></figcaption></figure>`).join("")}</div></div>`:""}<div>${d.notes?`<h4>Status / next steps</h4><p class="note">${esc(d.notes)}</p>`:""}<h4>Finished size</h4>${sizeHtml(d)||'<p class="note">Unknown until there is a stitch grid.</p>'}
      ${d.dims?`<p class="note">${esc(d.dims)} stitches &divide; mesh, to the nearest 0.1 in.</p>`:""}
      <p><button class="btn primary" data-act="copy" data-id="${d.id}">Copy name</button></p>
      <p class="note">Pastes: <code>Design: ${esc(d.name)}</code></p></div>
      <div><h4>Files (${d.files.length})</h4><ul class="flist">${d.files.map(f=>`<li><span class="tag ${f.kind}">${KL[f.kind]}</span><span><a href="${f.url}" target="_blank" rel="noopener">${esc(f.path)}</a>${f.extra?` <span class="note">${esc(f.extra)}</span>`:""}</span></li>`).join("")}</ul>
      <p class="note">Old charts (struck through) are the retired black-box format; they are listed for reference only.</p></div>
</div>`;
  }
  return `<article class="card${isOpen?" open":""}${hid?" hidden-status":""}" data-id="${d.id}">
    <div class="main" role="button" tabindex="0" data-act="toggle" data-id="${d.id}" aria-expanded="${isOpen}"><div class="media">${media}</div><div class="title"><h3>${esc(d.name)}</h3><button class="cpy" data-act="copyname" data-id="${d.id}" aria-label="Copy name: ${esc(d.name)}" title="Copy name">Copy</button></div>${sizeHtml(d)}<div class="badges">${badges(d)}</div></div>
    <div class="actions">${acts}</div>${det}</article>`;
}
function renderMain(){
  const L=visible(); let h="";
  h += L.length ? `<div class="grid">${L.map(card).join("")}</div>` : (["unsorted","ideas"].includes(filter)?"":`<p class="empty">Nothing here. Try another filter or clear the search.</p>`);
  if(["active","all","unsorted"].includes(filter)){
    const U=DATA.unsorted.filter(umatch), W=DATA.working.filter(umatch);
    if(U.length||W.length){
      h+=`<h2>Unsorted (${U.length+W.length})</h2><p class="note">Image files sitting loose in a design folder (not in source/, cells/, canvas/, transfer/, finished/, qa/ or variants/). Move them into the right subfolder to tidy this up.</p>`;
      const uc=u=>`<div class="u"><div class="t">${u.art?`<img src="${u.art}" alt="">`:(u.oldchart?"old chart (not shown)":"")}</div><a href="${u.url}" target="_blank" rel="noopener">${esc(u.path)}</a></div>`;
      if(U.length) h+=`<div class="ucards">${U.map(uc).join("")}</div>`;
      if(W.length) h+=`<details class="working"${filter==="unsorted"?" open":""}><summary>Other loose files (${W.length})</summary><div class="ucards">${W.map(uc).join("")}</div></details>`;
    }
  }
  if(filter==="ideas"){
    const I=(DATA.ideas||[]).filter(u=>!q||u.name.toLowerCase().includes(q));
    h+=`<h2>Ideas (${I.length})</h2><p class="note">Inspiration, not designs yet. When one is ready to become a canvas, tell Claude "promote &lt;name&gt;".</p>`;
    h+=I.length?`<div class="ucards">${I.map(u=>`<div class="u"><div class="t"><img src="${u.art}" alt=""></div><a href="${u.url}" target="_blank" rel="noopener">${esc(u.name)}</a></div>`).join("")}</div>`:`<p class="empty">No ideas yet. Drop photos into Needlepoint/ideas/.</p>`;
  }
  $("#main").innerHTML=h;
}
function renderBar(){
  const ks=Object.keys(ov), bar=$("#bar");
  if(!ks.length){ bar.classList.remove("on"); return; }
  $("#barmsg").textContent=`${ks.length} change${ks.length>1?"s":""} not saved to design.json.`;
  bar.classList.add("on");
}
function render(){ renderChips(); renderMain(); renderBar(); }
function toast(m){ const t=$("#toast"); t.textContent=m; t.style.display="block"; setTimeout(()=>t.style.display="none",1800); }
function copyText(txt,msg){
  const done=()=>toast(msg||"Copied");
  const fallback=()=>{ const ta=document.createElement("textarea"); ta.value=txt; ta.style.position="fixed"; ta.style.opacity="0"; document.body.appendChild(ta); ta.select(); try{document.execCommand("copy");}catch(e){} ta.remove(); done(); };
  try{ if(navigator.clipboard&&navigator.clipboard.writeText){ navigator.clipboard.writeText(txt).then(done,fallback); } else fallback(); }catch(e){ fallback(); }
}
document.addEventListener("click",e=>{
  const chip=e.target.closest(".chip"); if(chip){ filter=chip.dataset.f; render(); return; }
  const b=e.target.closest("[data-act]"); if(!b) return;
  const d=DATA.designs.find(x=>x.id===b.dataset.id);
  if(b.dataset.act==="copyname"){ copyText(d.name,"Copied: "+d.name); return; }
  if(b.dataset.act==="toggle"){ if(e.target.closest(".title h3")) return;  // the name is for selecting/copying, not opening
    const sel=window.getSelection(); if(sel&&!sel.isCollapsed&&b.contains(sel.anchorNode)) return;
    open = open===d.id ? null : d.id; const y=window.scrollY; renderMain(); if(open){ const el=document.querySelector(`[data-id="${d.id}"]`); if(el) el.scrollIntoView({block:"nearest"}); } return; }
  if(b.dataset.act==="copy"){ copyText("Design: "+d.name,"Copied: Design: "+d.name); return; }
  if(b.dataset.act==="set"){
    const s=b.dataset.s; if(s===d.status) delete ov[d.name]; else ov[d.name]=s;
    save(ov); if(open===d.id) open=null; render();
  }
});
document.addEventListener("keydown",e=>{
  const m=e.target.closest&&e.target.closest('.main[data-act="toggle"]');
  if(m&&e.target===m&&(e.key==="Enter"||e.key===" ")){ e.preventDefault(); m.click(); }
});
$("#copychg").onclick=()=>{
  const parts=Object.keys(ov).map(n=>`${n} → ${ov[n]}`);
  copyText("Update design status: "+parts.join("; "),"Copied. Paste it to Claude");
};
$("#undo").onclick=()=>{ ov={}; save(ov); render(); };
$("#q").addEventListener("input",e=>{ q=e.target.value.trim().toLowerCase(); renderMain(); });
$("#sort").addEventListener("change",e=>{ sort=e.target.value; renderMain(); });
$("#gen").textContent=DATA.generated;
render();
</script>
</body>
</html>
"""

if __name__ == "__main__":
    cli()
