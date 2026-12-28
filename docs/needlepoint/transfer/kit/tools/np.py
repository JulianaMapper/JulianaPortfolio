#!/usr/bin/env python3
"""np: the one command for the needlepoint pipeline.

    np doctor [--full]                        check your setup (--full also runs a whole practice design, nothing prints)
    np practice                               add the practice needle (photo + scanned canvas) to your designs
    np list                                   designs with status, size, canvas and transfer
    np promote IDEA_FILE "Name"               an idea photo becomes designs/<slug>/
    np chart <design> --size-in W [--mesh N]  source image -> stitch cells (image_to_chart; --resample = chart_resample)
    np review <design>                        states the current size, then opens Stitch Studio AND the background options
    np apply-edits [<design>]                 apply the editor download (versioned, with a before copy)
    np background <design> <number|JSON|none> record the background she picked in design.json
    np canvas <design> SCANFILE               file a canvas scan into the design's canvas/ folder
    np canvas <design> --blank N              give the design numbered blank canvas N (scanned ahead; 3-prick transfer)
    np blanks add SCAN --numbers 1,3 [--mesh 13,18] [--turn ,180]   file a scan of numbered blank canvases
    np blanks list                            the numbered blank canvases: ready or used by which design
    np transfer <design> [--canvas OTHER [--copy]]   build the registration transfer
                                              (1 in canvas min each side; pushed to a corner: --place tl|tr|bl|br|center, --tight)
    np print <design|gang-name>               print at exact size (never Preview)
    np gang a b [c] --out NAME                2-3 transfers on one letter page -> gang/NAME/
    np gang a b --nest --out NAME             2 transfers nested by their ink (staircase cut), when boxes don't fit
    np noscan <design>                        transfer for a canvas that was never scanned
    np carrier [--dry-run]                    DIRECT printing: print the carrier sheet (black box + 4 dots)
    np carrier --calibrate | --pass2 | --measure SCAN   is 4 dots enough for this printer? (grid test page)
    np direct <design> [--print]              DIRECT printing: canvas taped on the carrier, scanned -> <tag>_direct.png
    np print-check <design> [--cells PATH]    will touching colors still READ once pressed? -> qa/print_check.html
    np library                                rebuild Design Library.html
    np status <design> active|done|dropped    set the status (done/dropped designs move to archive/designs/)

Every step reads and writes the design's design.json; nothing is configured by editing code. The media folder (designs,
scans, ideas, transfers) is ~/Needlepoint (made by Setup.command), or $NP_MEDIA. Run `np <command> -h` for a command's options.
"""
import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np

from tools import paths

PY = paths.VENV_PY
IMG = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff", ".heic")


class NpError(Exception):
    """Something the user can fix; the message is plain English and is printed as-is."""


# --------------------------------------------------------------------------- helpers
def opener(path):
    """Open a file for her in the default app (skipped when NP_NO_OPEN=1 or --no-open)."""
    subprocess.run(["open", str(path)], check=False)


def run_module(module, args, quiet=False):
    """Run `python -m tools.<module> ...` from the repo root; stream its output; return the exit code."""
    cmd = [PY, "-m", f"tools.{module}"] + [str(a) for a in args]
    sys.stdout.flush()
    env = dict(os.environ)
    env["PYTHONPATH"] = str(paths.repo_root()) + os.pathsep + env.get("PYTHONPATH", "")
    r = subprocess.run(cmd, cwd=str(paths.repo_root()), env=env)
    return r.returncode


def rebuild_library(quiet=True):
    """Best effort: a library problem must never break a step."""
    try:
        from tools import build_design_library
        if quiet:
            import contextlib
            import io
            with contextlib.redirect_stdout(io.StringIO()):
                build_design_library.build()
            print(f"Design Library rebuilt: {paths.library_html()}")
        else:
            build_design_library.build()
    except Exception as e:                                   # noqa: BLE001
        print(f"[library] not rebuilt ({type(e).__name__}: {e}). Run `np library` to see why.")


def get_design(name):
    slug = paths.resolve_slug(name)
    return slug, paths.load_design(slug)


def grid_of(slug, d):
    """(stitches_w, stitches_h) of the primary cells, or None."""
    p = paths.primary_cells(slug, d)
    if p is None or not Path(p).is_file():
        return None
    try:
        a = np.load(p, mmap_mode="r")
    except (ValueError, OSError):
        return None                                          # not a cells array (e.g. a class-index or pickled file)
    if a.ndim < 2:
        return None
    return int(a.shape[1]), int(a.shape[0])


def pretty_meshes(d):
    ms = d.get("mesh")
    if isinstance(ms, (int, float)):
        return [int(ms)]
    return [int(m) for m in (ms or [])]


def need_primary(slug, d):
    p = paths.primary_cells(slug, d)
    if p is None or not Path(p).is_file():
        raise NpError(f"{slug} has no stitch cells yet. Run `np chart {slug} --size-in W` first (how wide, in inches?).")
    return Path(p)


def safe_name(name, slug):
    s = re.sub(r"[^A-Za-z0-9 ]+", "", str(name)).strip()
    return s or slug.replace("-", " ").title()


def update_size(slug, d):
    """Refresh design.json "size" from the primary cells + mesh (+ background size)."""
    g = grid_of(slug, d)
    if not g:
        return
    ms = pretty_meshes(d)
    size = {"stitches_wh": [g[0], g[1]], "from": "primary cells file"}
    for m in ms:
        size[f"inches_wh_at_mesh_{m}"] = [round(g[0] / m, 2), round(g[1] / m, 2)]
    bg = d.get("background")
    if bg and isinstance(bg.get("size_in"), (int, float, list, tuple)):
        size["with_background_in"] = bg["size_in"]          # one number (circle/square) or [w, h] (oval/rect)
    d["size"] = size


def is_image(p):
    return Path(p).suffix.lower() in IMG


# --------------------------------------------------------------------------- list
def cmd_list(a):
    rows = []
    slugs = paths.list_slugs(include_archive=a.all)
    if not slugs:
        raise NpError(f"No designs found in {paths.designs_dir()}. Is the media folder right? (NP_MEDIA={os.environ.get('NP_MEDIA', 'not set')})")
    for slug in slugs:
        try:
            d = paths.load_design(slug)
        except paths.PathsError as e:
            rows.append((slug, "?", "?", "?", "?", "?", str(e)[:40]))
            continue
        g = grid_of(slug, d)
        ms = pretty_meshes(d)
        if g and ms:
            size = f"{g[0]}x{g[1]} st = " + " / ".join(f"{g[0]/m:.1f}x{g[1]/m:.1f} in @{m}" for m in ms[:2])
        elif g:
            size = f"{g[0]}x{g[1]} st"
        else:
            size = "no cells yet"
        has_canvas = bool(paths.scan_files(slug))
        has_xfer = paths.transfer_dir(slug).is_dir() and any(paths.transfer_dir(slug).glob("*_transfer.png"))
        archived = paths.archive_designs_dir() in paths.design_dir(slug).parents
        rows.append((slug, (d.get("status") or "active") + (" (archive)" if archived else ""), size,
                     "yes" if has_canvas else "needs a canvas", "yes" if has_xfer else "no",
                     "bg" if d.get("background") else "-", ""))
    head = ("design", "status", "size", "canvas", "transfer", "bg")
    widths = [max(len(str(r[i])) for r in rows + [head]) for i in range(6)]
    print("  ".join(h.ljust(w) for h, w in zip(head, widths)))
    for r in rows:
        print("  ".join(str(r[i]).ljust(widths[i]) for i in range(6)) + (f"   {r[6]}" if r[6] else ""))
    print(f"\n{len(rows)} designs in {paths.media_root()}" + ("" if a.all else "  (add --all to include done/dropped)"))


# --------------------------------------------------------------------------- promote
def cmd_promote(a):
    src = Path(a.idea).expanduser()
    if not src.is_file():
        alt = paths.ideas_dir() / a.idea
        if alt.is_file():
            src = alt
        else:
            cands = [p for p in paths.ideas_dir().glob("*") if a.idea.lower() in p.stem.lower()] if paths.ideas_dir().is_dir() else []
            if len(cands) == 1:
                src = cands[0]
            else:
                hint = f" Matches: {', '.join(p.name for p in cands[:6])}." if cands else ""
                raise NpError(f"I can't find the idea file '{a.idea}' (looked in {paths.ideas_dir()}).{hint}")
    slug = paths.slugify(a.name)
    ddir = paths.designs_dir() / slug
    if ddir.exists() or (paths.archive_designs_dir() / slug).exists():
        raise NpError(f"There is already a design called '{slug}'. Pick another name, or work on that one.")
    paths.designs_dir().mkdir(parents=True, exist_ok=True)
    ddir.mkdir()
    paths.ensure_subdirs(slug, ("source", "cells", "canvas", "transfer", "qa", "edits"))
    dest = ddir / "source" / f"source{src.suffix.lower()}"
    shutil.copyfile(src, dest)                                # the idea stays in ideas/
    d = {"name": a.name, "slug": slug, "status": "active", "mesh": [], "size": None, "background": None,
         "finished": None, "finished_files": [], "canvas": [], "thread_swaps": [],
         "source": f"source/{dest.name}", "cells": {"primary": None, "all": []}}
    paths.write_json_atomic(ddir / "design.json", d)
    paths.append_log(slug, f"Promoted from ideas/{src.name} (copy kept in source/{dest.name}; the idea stays in ideas/). "
                           f"Status active; no cells yet.")
    print(f"Created designs/{slug}/ from {src.name}")
    print(f"  source: designs/{slug}/source/{dest.name}   (the idea file stays where it was)")
    print(f"Next: np chart {slug} --size-in W --mesh N   (how wide should it be, and 13 or 18 mesh?)")
    rebuild_library()


# --------------------------------------------------------------------------- import a Stitchly pattern
def cmd_import_stitchly(a):
    """A finished chart from the Stitchly app becomes the design as is: its own size, mesh and DMC colors (no np chart)."""
    from tools import stitchly_import as SI
    from tools.chart_resample import save_cells_json
    src = Path(a.file).expanduser()
    if not src.is_file():
        raise NpError(f"I can't find the Stitchly file {src}.")
    try:
        pat = SI.load(src)
    except ValueError as e:
        raise NpError(f"I couldn't read {src.name}: {e}")
    name = a.name or pat["name"]
    slug = paths.slugify(name)
    ddir = paths.designs_dir() / slug
    if ddir.exists() or (paths.archive_designs_dir() / slug).exists():
        raise NpError(f"There is already a design called '{slug}'. Pick another name, or work on that one.")
    paths.designs_dir().mkdir(parents=True, exist_ok=True)
    ddir.mkdir()
    for sub in ("source", "cells", "canvas", "transfer", "qa", "edits"):
        (ddir / sub).mkdir(exist_ok=True)
    shutil.copyfile(src, ddir / "source" / "pattern.stitchly")
    SI.preview_png(pat["rgb"], ddir / "source" / "source.png")
    fname = safe_name(name, slug).replace(" ", "_")
    SI.preview_png(pat["rgb"], ddir / "qa" / f"{fname}_preview.png")
    npy = ddir / "cells" / f"_{fname.lower()}_cells.npy"
    np.save(npy, pat["rgb"])
    js = ddir / "cells" / f"{fname}_cells.json"
    save_cells_json(js, name, pat["mesh"], pat["cls"], pat["palette"])
    data = json.load(open(js))
    for i, p in enumerate(pat["palette"]):
        if p.get("dmc"):
            data["palette"][i]["dmc"] = p["dmc"]
    json.dump(data, open(js, "w"))
    d = {"name": name, "slug": slug, "status": "active", "mesh": [pat["mesh"]], "size": None, "background": None,
         "finished": None, "finished_files": [], "canvas": [], "thread_swaps": [],
         "source": "source/source.png", "stitchly": "source/pattern.stitchly",
         "cells": {"primary": str(npy.relative_to(ddir)), "all": [str(npy.relative_to(ddir)), str(js.relative_to(ddir))]}}
    paths.write_json_atomic(ddir / "design.json", d)
    d = paths.load_design(slug)
    update_size(slug, d)
    paths.save_design(slug, d)
    h, w = pat["rgb"].shape[:2]
    m = pat["mesh"]
    with open(ddir / "LOG.md", "a") as f:
        f.write(f"- Imported from Stitchly file {src.name}: {w}x{h} stitches on {m} mesh, {len(pat['palette']) - 1} DMC colors.\n")
    print(f"Created designs/{slug}/ from {src.name}: {w} x {h} stitches = {w/m:.1f} x {h/m:.1f} in on {m} mesh, "
          f"{len(pat['palette']) - 1} threads")
    if pat["unknown"]:
        print("WARNING: thread codes I don't know (shown gray): " + ", ".join(pat["unknown"]))
    print(f"Next: np review {slug}")
    rebuild_library()


# --------------------------------------------------------------------------- export a Stitchly pattern
def cmd_export_stitchly(a):
    """The design's chart (latest edits included) as a .stitchly file for the Stitchly app. White touching the edge = bare
    canvas; white inside the design = DMC B5200 stitches. Every other color must have a DMC number."""
    from tools import stitchly_export as SE
    slug, d = get_design(a.design)
    npy = paths.primary_cells(slug, d)
    if not npy or not npy.is_file():
        raise NpError(f"{slug} has no chart yet. Run `np chart {slug} --size-in W --mesh N` first.")
    mesh = (pretty_meshes(d) or [13])[0]
    name = d.get("name") or slug
    import contextlib, io
    from tools import chart_resample as CR
    tmp = paths.qa_dir(slug) / "_stitchly_cells.json"
    with contextlib.redirect_stdout(io.StringIO()):
        CR.npy_to_cells_json(npy, tmp, name, mesh)          # always from the PRIMARY cells, so edits are in it
    chart = json.load(open(tmp))
    whites = set()
    for i, p in enumerate(chart["palette"]):
        if min(p["rgb"]) >= 250:
            whites.add(i)
            p["dmc"] = {"num": "B5200", "dmc_name": "Snow White", "rgb": [255, 255, 255]}
    try:
        data, s = SE.build(chart, blanks=set(), title=name, credit=a.credit or "", outside=whites)
    except SystemExit as e:
        raise NpError(f"Can't make the Stitchly file: {e}")
    out = Path(a.out).expanduser() if a.out else paths.design_dir(slug) / f"{re.sub(r'[^A-Za-z0-9 _-]', '-', name)}-{mesh}mesh.stitchly"
    out.write_bytes(data)
    paths.append_log(slug, f"np export-stitchly: {s['cols']}x{s['rows']} on {s['mesh']} mesh, {len(s['threads'])} threads -> {out.name}")
    print(f"Stitchly file: {out}")
    print(f"  {s['cols']} x {s['rows']} stitches on {s['mesh']} mesh, {len(s['threads'])} DMC threads, {s['blank']} bare squares")


# --------------------------------------------------------------------------- chart
def source_image(slug, d):
    s = d.get("source")
    cands = [s] if isinstance(s, str) else list(s or [])
    for c in cands:
        p = paths.design_dir(slug) / c
        if p.is_file() and is_image(p) and p.suffix.lower() != ".heic":
            return p
    sd = paths.source_dir(slug)
    if sd.is_dir():
        for p in sorted(sd.iterdir()):
            if p.is_file() and is_image(p) and p.suffix.lower() != ".heic" and not p.name.startswith("."):
                return p
    raise NpError(f"{slug} has no source image I can read in {sd} (HEIC photos need converting first).")


def write_side_by_side(picture, npy, out, height=520):
    """The picture beside its stitch chart (what the page shows after charting)."""
    from PIL import Image
    chart = np.load(npy)[:, :, :3].astype("uint8")
    h, w = chart.shape[:2]
    k = max(1, height // h)
    right = Image.fromarray(chart).resize((w * k, h * k), Image.NEAREST)
    left = Image.open(picture).convert("RGB")
    left = left.resize((max(1, round(left.width * right.height / left.height)), right.height), Image.LANCZOS)
    gap = 24
    canvas = Image.new("RGB", (left.width + gap + right.width, right.height), (255, 255, 255))
    canvas.paste(left, (0, 0)); canvas.paste(right, (left.width + gap, 0))
    canvas.save(out)


def cmd_chart(a):
    slug, d = get_design(a.design)
    src = source_image(slug, d)
    ms = pretty_meshes(d)
    mesh = a.mesh or (ms[0] if len(ms) == 1 else None)
    if not mesh:
        raise NpError(f"Which mesh is this canvas, 13 or 18? Run `np chart {slug} --mesh 13 ...`.")
    name = safe_name(d.get("name"), slug)
    paths.ensure_subdirs(slug, ("cells", "qa"))
    cells, qa = paths.cells_dir(slug), paths.qa_dir(slug)
    before = {p: p.stat().st_mtime for p in cells.glob("*")}
    if not a.resample and not a.tool_args:
        from tools import ai_grid
        from PIL import Image
        im = Image.open(src)
        if ai_grid.detect(np.asarray(im.convert("RGB"))):
            print("[grid] This picture is already a stitch chart (a grid of squares, like ChatGPT or Gemini make), "
                  "so I'm reading it square by square instead of resizing it.")
            a.resample = True
        else:
            # big pictures chart just as well smaller, and much faster (a browser is ~8x slower than a Mac)
            need = max(1000, int((a.size_in or 3) * mesh * 12))
            if max(im.size) > need * 1.2:
                k = need / max(im.size)
                small = qa / f"_chart_input{src.suffix.lower() if src.suffix.lower() in ('.png', '.jpg', '.jpeg') else '.png'}"
                im.convert("RGBA" if im.mode in ("RGBA", "LA", "P") else "RGB").resize(
                    (round(im.size[0] * k), round(im.size[1] * k)), Image.LANCZOS).save(small)
                print(f"[chart] working from a {round(im.size[0] * k)} x {round(im.size[1] * k)} copy of the "
                      f"{im.size[0]} x {im.size[1]} picture (plenty of detail for this size)")
                src = small
    if a.resample:
        extra = shlex.split(a.tool_args)
        if "--nc" not in extra and "--box" not in extra:
            # AI grid charts (ChatGPT, Gemini): the size label is often wrong and the grid is uneven. Follow the drawn
            # lines, redraw one flat block per square on an even grid, and read that.
            from tools import ai_grid
            from PIL import Image
            r = ai_grid.rectify(np.asarray(Image.open(src).convert("RGB")))
            if r:
                rect, nc_, nr_, info = r
                flat = qa / "_grid_read.png"
                Image.fromarray(rect).save(flat)
                src = flat
                h_, w_ = rect.shape[:2]
                extra += ["--nc", str(nc_), "--nr", str(nr_), "--box", f"0,0,{w_},{h_}", "--no-legend"]
                print(f"[grid] counted {nc_} x {nr_} squares by following the drawn lines"
                      + (f" (uneven grid: widest square {info['uneven']}x the narrowest)" if info["uneven"] > 1.1 else ""))
        args = [str(src), "--mesh", str(mesh), "--name", name, "--out-dir", qa, "--cells-dir", cells] + extra
        rc = run_module("chart_resample", args)
        tool = "chart_resample"
    else:
        if not a.size_in:
            raise NpError(f"How wide should {d.get('name')} be, in inches? Run `np chart {slug} --size-in 3.5` "
                          f"(or --resample for a Gemini grid chart, which needs no size).")
        args = [str(src), "--size-in", str(a.size_in), "--mesh", str(mesh), "--name", name, "--out-dir", qa,
                "--cells-dir", cells] + shlex.split(a.tool_args)
        rc = run_module("image_to_chart", args)
        tool = "image_to_chart"
    if rc != 0:
        raise NpError(f"{tool} stopped with an error (exit {rc}); nothing was recorded in design.json. Read its message above.")
    stem = name.replace(" ", "_").lower()
    npy = cells / f"_{stem}_cells.npy"
    if not npy.is_file():
        raise NpError(f"{tool} finished but I can't find {npy.name} in {cells}. Check its output above.")
    rel = paths.set_primary_cells(slug, npy)
    if tool == "chart_resample":
        write_side_by_side(source_image(slug, paths.load_design(slug)), npy, qa / f"{name.replace(' ', '_')}_preview.png")
    d = paths.load_design(slug)
    for p in cells.glob("*"):
        r = str(p.relative_to(paths.design_dir(slug)))
        if p.suffix in (".npy", ".json") and r not in d["cells"].setdefault("all", []) and "_check" not in p.name:
            d["cells"]["all"].append(r)
    d["mesh"] = [int(mesh)]
    update_size(slug, d)
    paths.save_design(slug, d)
    g = grid_of(slug, d)
    paths.append_log(slug, f"np chart ({tool}): {g[0]}x{g[1]} stitches on {mesh} mesh from source/{src.name}"
                           + (f", {a.size_in:g} in wide" if a.size_in and not a.resample else "") + f". Primary cells: {rel}.")
    print(f"\nPrimary cells: designs/{slug}/{rel}  ({g[0]}x{g[1]} stitches = {g[0]/mesh:.1f} x {g[1]/mesh:.1f} in on {mesh} mesh)")
    pre = name.replace(" ", "_")
    look = [qa / f"{pre}_qa_ticks.png", qa / f"{pre}_qa_ghost.png", qa / f"{pre}_preview.png"]
    print("LOOK at the QA images before going on (THE RULE): " + ", ".join(str(p) for p in look if p.is_file()))
    print(f"Next: np review {slug}")
    rebuild_library()


# --------------------------------------------------------------------------- review
def render_equals(data, npy):
    """True when an editor cells JSON renders exactly to this design .npy (so the editor shows what will print)."""
    from tools import apply_edits as ae
    try:
        a = ae.render_edit(data)
        b = np.load(npy)
        return a.shape == b.shape and bool((a == b).all())
    except Exception:                                        # noqa: BLE001
        return False


def editor_json(slug, d, npy):
    """The cells JSON the editor opens for the primary cells: an existing one that renders identically, else one
    generated from the .npy (cells/<Name>_editor_cells.json)."""
    from tools import chart_resample as cr
    name = safe_name(d.get("name"), slug)
    keys = {re.sub(r"[^a-z0-9]", "", k.lower()) for k in (slug, d.get("name", ""), paths.tag(slug, d))}
    for p in sorted(paths.cells_dir(slug).glob("*.json")):
        if "edited" in p.name or "editor_cells" in p.name or "_check" in p.name:
            continue
        try:
            data = json.load(open(p))
        except ValueError:
            continue
        if not isinstance(data, dict) or "cells" not in data or "palette" not in data:
            continue
        if re.sub(r"[^a-z0-9]", "", str(data.get("name", "")).lower()) in keys and render_equals(data, npy):
            return p
    mesh = (pretty_meshes(d) or [13])[0]
    out = paths.cells_dir(slug) / f"{name.replace(' ', '_')}_editor_cells.json"
    import contextlib
    import io
    with contextlib.redirect_stdout(io.StringIO()):
        cr.npy_to_cells_json(npy, out, name, mesh)
    return out


def default_bg_size(d, g, mesh):
    bg = d.get("background") or {}
    s = bg.get("size_in")
    if isinstance(s, (int, float)):
        return float(s)
    longest = max(g) / mesh
    return float(np.ceil((longest + 0.15) * 4) / 4)


def cmd_review(a):
    slug, d = get_design(a.design)
    npy = need_primary(slug, d)
    g = grid_of(slug, d)
    ms = pretty_meshes(d) or [13]
    mesh = a.mesh or ms[0]
    paths.ensure_subdirs(slug, ("cells", "qa"))
    tag = paths.tag(slug, d)
    qa = paths.qa_dir(slug)

    print(f"Right now it's {g[0]}x{g[1]} stitches = {g[0]/mesh:.1f} x {g[1]/mesh:.1f} in on {mesh} mesh. "
          f"What final size? What background?")
    others = [m for m in ms if m != mesh]
    if others:
        print("  (also " + ", ".join(f"{g[0]/m:.1f} x {g[1]/m:.1f} in on {m} mesh" for m in others) + ")")

    # 1. Stitch Studio editor on the primary cells
    from tools import preview_backgrounds as pb
    ej = editor_json(slug, d, npy)
    html_editor = qa / f"{tag}_editor.html"
    ecmd = [str(ej), "--out", str(html_editor), "--no-open"]
    chk = qa / f"{re.sub(r'_cells$', '', ej.stem)}_check.json"
    if chk.is_file():
        ecmd += ["--findings", str(chk)]
    rc = run_module("chart_editor", ecmd)
    if rc != 0 or not html_editor.is_file():
        raise NpError(f"The Stitch Studio editor page could not be built (exit {rc}). Read its message above.")

    # 2. background options page (numbered options; the same numbers `np background` takes)
    bg_size = a.bg_size or default_bg_size(d, g, mesh)
    cur = d.get("background") or {}
    if a.oval or (not a.bg_size and cur.get("shape") == "oval"):    # oval page (BA CAT, 2026-11-15)
        from tools.bg_patterns import fit_oval
        bw, bh, offset = fit_oval(np.load(npy), margin=2)     # also tells where the design sits (its "offset")
        if a.oval and a.oval != "fit":
            try:
                w_in, h_in = (float(v) for v in a.oval.lower().replace("x", ",").split(","))
            except ValueError:
                raise NpError(f'--oval takes W,H in inches (e.g. 4,4.5) or "fit"; got "{a.oval}".')
        elif cur.get("shape") == "oval" and not a.oval:
            (w_in, h_in), offset = cur["size_in"], cur.get("offset", offset)
        else:                                                 # fit: smallest oval holding the design + 2 stitches
            w_in, h_in = np.ceil(bw / mesh * 8) / 8, np.ceil(bh / mesh * 8) / 8
        bg_size = {"shape": "oval", "size_in": [float(w_in), float(h_in)], "offset": [int(v) for v in offset]}
    opts_html = qa / f"{tag}_background_options.html"
    setname = a.set if getattr(a, "set", None) else (tag if tag in pb.OPTION_SETS else None)
    pb.render_page(npy, bg_size, float(mesh), tag, opts_html, option_set=setname, current=d.get("background"))

    print(f"\nStitch Studio : {html_editor}")
    print(f"Backgrounds   : {opts_html}   (options are numbered; say the number, then `np background {slug} N`)")
    if not (a.no_open or os.environ.get("NP_NO_OPEN")):
        opener(html_editor)                                   # BOTH open together: fix stitches AND pick the background
        opener(opts_html)
        print("Opened both.")
    bg_txt = (f"{bg_size['size_in'][0]:g} x {bg_size['size_in'][1]:g} in oval" if isinstance(bg_size, dict)
              else f"{bg_size:g} in")
    paths.append_log(slug, f"np review: opened Stitch Studio + background options ({g[0]}x{g[1]} st, {mesh} mesh, "
                           f"{bg_txt} background size).")
    print("\nWhen she's done: 'apply my edits' = `np apply-edits " + slug + "`, and her background pick = "
          f"`np background {slug} <number>`.")


# --------------------------------------------------------------------------- apply-edits
def cmd_apply_edits(a):
    from tools import apply_edits as ae
    argv = []
    if a.design:
        argv.append(a.design)
    if a.file:
        argv += ["--file", str(Path(a.file).expanduser().resolve())]
    if a.mesh:
        argv += ["--mesh", str(a.mesh)]
    if a.dry_run:
        argv.append("--dry-run")
    if a.no_open or os.environ.get("NP_NO_OPEN"):
        argv.append("--no-open")
    if a.downloads:
        argv += ["--downloads", a.downloads]
    rc = ae.main(argv)
    if rc == 0 and not a.dry_run:
        rebuild_library()
    return rc


# --------------------------------------------------------------------------- background
def cmd_background(a):
    slug, d = get_design(a.design)
    npy = need_primary(slug, d)
    tag = paths.tag(slug, d)
    pick = a.pick.strip()
    if pick.lower() in ("none", "off", "no", "0") and not pick.startswith("{"):
        spec, label = None, "no background"
    elif pick.startswith("{"):
        try:
            spec = json.loads(pick)
        except ValueError as e:
            raise NpError(f"That background isn't valid JSON ({e}). Example: '{{\"shape\":\"circle\",\"size_in\":3.5,\"pattern\":\"solid\",\"color\":[255,251,239]}}'")
        if not isinstance(spec, dict) or "shape" not in spec or "size_in" not in spec:
            raise NpError('A background needs at least "shape" (circle, square or rect) and "size_in".')
        label = "custom JSON"
    elif pick.isdigit():
        jf = paths.qa_dir(slug) / f"{tag}_background_options.json"
        if not jf.is_file():
            raise NpError(f"I don't have a numbered options page for {slug} yet. Run `np review {slug}` first.")
        opts = json.load(open(jf))
        hit = [o for o in opts if o["id"] == int(pick)]
        if not hit:
            raise NpError(f"There is no option #{pick}; the page has #{opts[0]['id']} to #{opts[-1]['id']}.")
        spec, label = hit[0]["spec"], f"option #{pick}: {hit[0]['label']}"
    else:
        raise NpError("Give an option number from the background page, a JSON spec, or 'none'.")
    if spec is not None:                                      # prove it composes before recording it
        from tools.bg_patterns import compose_background, normalize_spec
        from tools.bg_stitches import STITCHES
        known = ("solid", "gingham", "stripes", "checker", "dots", "plaid", "confetti", "diagonal_mosaic", "stitch")
        if spec.get("shape") not in ("circle", "oval", "square", "rect"):
            raise NpError('"shape" must be circle, oval, square or rect (oval and rect take "size_in": [w, h]). Nothing was changed.')
        if spec.get("pattern", "solid") not in known:
            raise NpError(f'I don\'t know the pattern "{spec.get("pattern")}". Known: {", ".join(known)}. Nothing was changed.')
        if spec.get("pattern") == "stitch" and spec.get("stitch") not in STITCHES:
            raise NpError(f'I don\'t know the stitch "{spec.get("stitch")}". See tools/bg_stitches.py. Nothing was changed.')
        try:
            des = np.load(npy)
            sp = normalize_spec(spec)
            size = sp["size_in"]
            w_in, h_in = (size, size) if sp["shape"] in ("circle", "square") else size
            mesh = (pretty_meshes(d) or [13])[0]
            compose_background(des, sp, round(w_in * mesh), round(h_in * mesh), (255, 255, 255))
        except Exception as e:                                # noqa: BLE001
            raise NpError(f"That background doesn't compose on {slug} ({type(e).__name__}: {e}). Nothing was changed.")
    d["background"] = spec
    update_size(slug, d)
    paths.save_design(slug, d)
    paths.append_log(slug, f"Background set: {label}.")
    print(f"{slug}: background = {label}")
    if spec:
        print("  " + json.dumps(spec))
    print(f"Next: scan the canvas, `np canvas {slug} SCANFILE`, then `np transfer {slug}`.")
    rebuild_library()


# --------------------------------------------------------------------------- canvas
def next_canvas_name(slug, d, ext):
    base = paths.tag(slug, d) + "_canvas"
    cd = paths.canvas_dir(slug)
    n = 1
    while True:
        name = f"{base}{'' if n == 1 else n}{ext}"
        if not (cd / name).exists():
            return name
        n += 1


def add_canvas_name(d, name):
    c = d.get("canvas")
    if isinstance(c, str):
        d["canvas"] = [c] if c != name else [c]
    d.setdefault("canvas", [])
    if name not in d["canvas"]:
        d["canvas"].append(name)


def cmd_canvas(a):
    if a.blank is not None:
        return use_blank(a)
    if not a.scan:
        raise NpError("Give a scan file (np canvas <design> SCANFILE) or a blank canvas number (--blank N).")
    slug, d = get_design(a.design)
    src = Path(a.scan).expanduser()
    if not src.is_file():
        raise NpError(f"I can't find the scan file {src}.")
    if src.suffix.lower() not in paths.SCAN_EXTS:
        raise NpError(f"{src.name} isn't a PNG/JPEG/TIFF scan. Scan the taped canvas as a 600 DPI image.")
    from PIL import Image
    try:
        with Image.open(src) as im:
            size, dpi = im.size, im.info.get("dpi")
    except Exception as e:                                    # noqa: BLE001
        raise NpError(f"I can't read {src.name} as an image ({e}).")
    paths.ensure_subdirs(slug, ("canvas",))
    name = a.name or next_canvas_name(slug, d, src.suffix.lower())
    dest = paths.canvas_dir(slug) / name
    if dest.exists():
        raise NpError(f"canvas/{name} already exists in {slug}; I never overwrite a scan. Use --name to file it under another name.")
    if a.move:
        shutil.move(str(src), str(dest))
    else:
        shutil.copyfile(src, dest)                            # fresh mtime: the newest scan is the one she just filed
    d = paths.load_design(slug)
    add_canvas_name(d, name)
    paths.save_design(slug, d)
    paths.append_log(slug, f"Canvas scan filed: canvas/{name} (from {src.name}, {size[0]}x{size[1]} px"
                           + (f", {round(dpi[0])} DPI" if dpi else ", no DPI recorded") + ").")
    print(f"Filed {src.name} as designs/{slug}/canvas/{name}  ({size[0]}x{size[1]} px"
          + (f", {round(dpi[0])} DPI)" if dpi else ")"))
    if not dpi:
        print("  WARNING: this scan has no DPI recorded; the transfer needs the real DPI (scan at 600 DPI) to size the sheet.")
    elif round(dpi[0]) < 290:
        print(f"  WARNING: this scan is {round(dpi[0])} DPI; scan at 600 DPI so the holes are sharp.")
    print(f"Next: np transfer {slug}")
    rebuild_library()


def use_blank(a):
    """Numbered blank canvas N -> this design: copy its scan into canvas/, record every pin-prick in scan_config, mark N used."""
    from tools import blank_canvases as bc
    slug, d = get_design(a.design)
    try:
        info = bc.load_blank(a.blank)
    except bc.BlankError as e:
        raise NpError(str(e))
    if info.get("status") == "used" and info.get("used_by") != slug and not a.force:
        raise NpError(f"Blank canvas {a.blank} is already used by {info['used_by']}. Pick another (`np blanks list`), or --force.")
    mesh = paths.design_mesh(d, default=None)
    listed = d.get("mesh") if isinstance(d.get("mesh"), list) else [mesh]
    # a design may list more than one mesh (design.json "mesh": [13, 12]): any listed mesh is fine (2026-12-12)
    if info.get("mesh") and mesh and int(info["mesh"]) not in [int(m) for m in listed if m] and not a.force:
        raise NpError(f"Blank canvas {a.blank} is {info['mesh']} mesh but {slug} is charted for {mesh} mesh.")
    if not info.get("mesh"):
        print(f"  NOTE: canvas {a.blank}'s mesh was never written down (measures ~{info.get('measured_holes_per_in')} holes/in).")
    reds = [p for p in info["pricks"] if p["red_rings"]]
    if len(info["pricks"]) < 3 or not reds:
        raise NpError(f"Blank canvas {a.blank} has {len(info['pricks'])} pin-pricks, {len(reds)} circled in red; a transfer needs 3 with one red.")
    src = paths.blanks_dir() / str(a.blank) / info["scan"]
    paths.ensure_subdirs(slug, ("canvas",))
    name = f"blank_{a.blank}_canvas.png"
    dest = paths.canvas_dir(slug) / name
    if dest.exists() and not a.force:
        raise NpError(f"canvas/{name} already exists in {slug}.")
    shutil.copyfile(src, dest)
    d = paths.load_design(slug)
    add_canvas_name(d, name)
    d["canvas"] = name                                        # pin it: this is the canvas she'll press
    d.setdefault("scan_config", {})[name] = {"pricks": info["pricks"], "blank": a.blank}
    paths.save_design(slug, d)
    info.update(status="used", used_by=slug, used_on=paths.today())
    paths.write_json_atomic(paths.blanks_dir() / str(a.blank) / "canvas.json", info)
    bc.build_page()
    paths.append_log(slug, f"Blank canvas {a.blank} filed as canvas/{name} ({info['size_in'][0]} x {info['size_in'][1]} in, "
                           f"{len(info['pricks'])} pin-pricks, {len(reds)} red).")
    print(f"Blank canvas {a.blank} -> designs/{slug}/canvas/{name}  ({info['size_in'][0]} x {info['size_in'][1]} in, "
          f"{len(info['pricks'])} pin-pricks: " + ", ".join(p["name"] + (f" red x{p['red_rings']}" if p["red_rings"] else "") for p in info["pricks"]) + ")")
    print(f"Next: np transfer {slug}   (it picks the 3 pricks that keep the transfer smallest)")
    rebuild_library()


def cmd_blanks(a):
    from tools import blank_canvases as bc
    rc = bc.main(a.rest)
    if rc:
        raise NpError("np blanks stopped (message above).")


# --------------------------------------------------------------------------- transfer
def reassign_canvas(slug, other, copy):
    """Give `slug` the newest scan of `other`: MOVE it (default) or copy it, and note it in both designs."""
    oslug = paths.resolve_slug(other)
    if oslug == slug:
        raise NpError("That's the same design; its own canvas is already used.")
    od = paths.load_design(oslug)
    scan = paths.newest_canvas(oslug, od)
    if scan is None:
        raise NpError(f"{oslug} has no canvas scan to give away (nothing in {paths.canvas_dir(oslug)}).")
    d = paths.load_design(slug)
    paths.ensure_subdirs(slug, ("canvas",))
    dest = paths.canvas_dir(slug) / scan.name
    if dest.exists():
        raise NpError(f"{slug} already has canvas/{scan.name}; I never overwrite a scan.")
    cfg = (od.get("scan_config") or {}).get(scan.name)
    if copy:
        shutil.copyfile(scan, dest)
        verb = "copied"
    else:
        shutil.move(str(scan), str(dest))
        verb = "moved"
    when = paths.today()
    # new owner
    add_canvas_name(d, scan.name)
    if cfg is not None:
        d.setdefault("scan_config", {})[scan.name] = cfg
    d.setdefault("canvas_log", []).append(f"canvas {verb} here from {oslug} on {when} ({scan.name})")
    paths.save_design(slug, d)
    paths.append_log(slug, f"Canvas {verb} here from {oslug}: canvas/{scan.name}.")
    # old owner
    od = paths.load_design(oslug)
    if not copy:
        c = od.get("canvas")
        od["canvas"] = [n for n in ([c] if isinstance(c, str) else (c or [])) if n != scan.name]
        if cfg is not None:
            od.get("scan_config", {}).pop(scan.name, None)
            if not od["scan_config"]:
                od.pop("scan_config")
    od.setdefault("canvas_log", []).append(f"canvas {verb} to {slug} on {when} ({scan.name})"
                                           + ("" if copy else "; this design now needs a canvas"))
    paths.save_design(oslug, od)
    paths.append_log(oslug, f"Canvas {verb} to {slug}: {scan.name}" + ("" if copy else " (this design now needs a canvas)") + ".")
    print(f"Canvas {verb}: {oslug}/canvas/{scan.name} -> {slug}/canvas/{scan.name}"
          + ("" if copy else f"   ({oslug} now needs a canvas)"))
    return scan.name


def cmd_transfer(a):
    slug, d = get_design(a.design)
    if a.canvas:
        reassign_canvas(slug, a.canvas, a.copy)
    elif a.copy:
        raise NpError("--copy only goes with --canvas OTHER_DESIGN.")
    if paths.newest_canvas(slug, paths.load_design(slug)) is None:
        raise NpError(f"{slug} needs a canvas: nothing in {paths.canvas_dir(slug)}. File the scan with "
                      f"`np canvas {slug} SCANFILE` (or reuse another design's with `np transfer {slug} --canvas OTHER`).")
    need_primary(slug, d)
    tent_gap_gate(slug, d, a.allow_gaps)
    args = [slug] + (["--scan", a.scan] if a.scan else []) + (["--place", a.place] if a.place else []) \
        + (["--tight"] if a.tight else []) + (["--contrast"] if getattr(a, "contrast", False) else [])
    rc = run_module("build_transfer", args)
    if rc != 0:
        raise NpError(f"The transfer build stopped (exit {rc}). Read its message above; nothing was printed.")
    d = paths.load_design(slug)
    tp, qa = paths.transfer_path(slug, d), paths.qa_dir(slug)
    zoom = qa / "_qa_dots_zoom.png"
    print(f"\nTransfer : {tp}")
    print(f"LOOK at {zoom} yourself before printing: every circle must sit on a real pin-prick (a vision model has passed a wrong corner twice).")
    if not (a.no_open or os.environ.get("NP_NO_OPEN")) and zoom.is_file():
        opener(zoom)
    print_check_warning(slug, d)
    print(f"Then: np print {slug}")
    rebuild_library()


def tent_gap_gate(slug, d, allow=False):
    """2026-11-29 (King Arthur ring): lines that step diagonally \\ stitch up with gaps (tent slants /). No transfer while any
    remain, unless --allow-gaps (her OK). Logic: tools/tent_gaps.py; same rule as the Needlepoint Check's tent_gaps."""
    import numpy as np
    from tools import tent_gaps as TG
    lab, bare = TG.labels_from_rgb(np.load(paths.primary_cells(slug, d)))
    gaps = TG.find(lab, bare)
    if not gaps:
        return
    where = ", ".join(f"row {r + 1} col {c + 1}" for r, c, _, _ in gaps[:8]) + (" ..." if len(gaps) > 8 else "")
    msg = (f"{len(gaps)} tent-stitch gap(s) in {slug}: same-color stitches touch only at a \\ corner, and tent stitches slant /, "
           f"so those lines break once stitched ({where}). Join each with one stitch (generators: tools.tent_gaps.fix; or apply the "
           f"Needlepoint Check's 'Gaps in diagonal lines' fixes in Stitch Studio).")
    if allow:
        print("WARNING (--allow-gaps): " + msg)
        return
    raise NpError(msg + " Rerun with --allow-gaps only if she wants the gaps.")


def print_check_warning(slug, d):
    """One non-blocking line: do touching colors still read as PRINTED? Never fails a step."""
    try:
        from tools import print_check
        built = ((d.get("transfer") or {}).get("built") or {})
        cells = paths.cells_dir(slug) / built["cells"] if built.get("cells") else paths.primary_cells(slug, d)
        if cells and Path(cells).is_file():
            print(print_check.summary_line(print_check.check_file(cells, paths.design_dir(slug))).replace("<design>", slug))
    except Exception as ex:               # noqa: BLE001 - a warning must never break the build
        print(f"[print-check] skipped ({type(ex).__name__}: {ex})")


def cmd_print_check(a):
    slug, d = get_design(a.design)
    if a.cells:
        cp = Path(a.cells).expanduser()
        if not cp.is_absolute():
            cp = paths.design_dir(slug) / cp if (paths.design_dir(slug) / cp).is_file() else paths.cells_dir(slug) / cp
        if not cp.is_file():
            raise NpError(f"I can't find the cells file {a.cells}.")
    else:
        cp = need_primary(slug, d)
    out = Path(a.out).expanduser() if a.out else paths.qa_dir(slug) / "print_check.html"
    from tools import print_check
    res, out = print_check.write_report(cp, out, paths.design_dir(slug), title=d.get("name") or slug)
    print_check._print_summary(res, out)


# --------------------------------------------------------------------------- print / gang / noscan
def cmd_print(a):
    try:
        target = paths.find_printable(a.name)
    except paths.PathsError as e:
        raise NpError(str(e))
    try:                                                      # the reminder is the rule: look at the dots zoom first
        slug = paths.resolve_slug(a.name.split(":")[0])
        zoom = paths.qa_dir(slug) / "_qa_dots_zoom.png"
        if zoom.is_file():
            stale = target.stat().st_mtime - zoom.stat().st_mtime > 600
            print(f"Reminder: you looked at {zoom} first (every circle on a real pin-prick)?"
                  + ("  NOTE: that QA image is older than this transfer; rebuild or re-check it." if stale else ""))
        else:
            print(f"WARNING: no {zoom}; this transfer was not built by `np transfer`. Look at its pinholes before printing.")
    except paths.PathsError:
        pass                                                  # a gang sheet: its pieces were checked when built
    args = [target] + (["--dry-run"] if a.dry_run else []) + ["--color", a.color]
    return run_module("print_transfer", args)


def cmd_gang(a):
    if not 2 <= len(a.designs) <= 3:
        raise NpError("A gang sheet takes 2 or 3 transfers, e.g. `np gang ndlpt pumpkin-pie --out ndlpt_pie`.")
    if a.nest and len(a.designs) != 2:
        raise NpError("--nest takes exactly 2 transfers (one piece tucks into the other's empty corners).")
    if a.nest:
        rc = run_module("build_gang_nest", list(a.designs) + ["--out", a.out])
    else:
        rc = run_module("build_gang_sheet", list(a.designs) + ["--out", a.out])
        if rc != 0 and len(a.designs) == 2:                   # rectangles don't fit: try nesting by ink
            print("Rectangles don't fit; trying a nested layout (staircase cut, all rings kept)...")
            rc = run_module("build_gang_nest", list(a.designs) + ["--out", a.out])
    if rc == 0:
        print(f"Next: np print {a.out}")
    return rc


def cmd_noscan(a):
    args = [a.design]
    if a.hpi:
        args += ["--hpi", a.hpi]
    if a.nominal:
        args.append("--nominal")
    if a.trace:
        args.append("--trace")
    if a.background:
        args += ["--background", a.background]
    rc = run_module("build_noscan_transfer", args)
    if rc == 0:
        rebuild_library()
    return rc


# --------------------------------------------------------------------------- direct printing (no transfer, no press)
DIRECT_PRINTER = "HP_ENVY_5000_series"


def cmd_carrier(a):
    args = ["--printer", a.printer] + (["--dry-run"] if a.dry_run else [])
    args += (["--calibrate"] if a.calibrate else []) + (["--pass2"] if a.pass2 else [])
    args += (["--measure", str(Path(a.measure).expanduser().resolve())] if a.measure else [])
    return run_module("carrier", args)


def cmd_direct(a):
    slug, d = get_design(a.design)
    out = paths.transfer_dir(slug) / f"{paths.tag(slug, d)}_direct.png"
    if a.print:
        if not out.is_file():
            raise NpError(f"No direct print yet for {slug}. Build it first: np direct {slug}")
        print(f"Reminder: you looked at {paths.qa_dir(slug) / 'direct' / '_qa_direct_on_scan.png'} first? "
              "Put the carrier (canvas taped on) in the tray canvas side UP for this printer, TOP edge first.")
        return run_module("print_transfer", [str(out), "--printer", a.printer] + (["--dry-run"] if a.dry_run else []))
    if paths.newest_canvas(slug, paths.load_design(slug)) is None:
        raise NpError(f"{slug} needs a scan of the canvas taped on the carrier sheet: `np canvas {slug} SCANFILE`.")
    need_primary(slug, d)
    rc = run_module("build_transfer", [slug, "--direct"] + (["--scan", a.scan] if a.scan else [])
                    + (["--place", a.place] if a.place else []) + (["--tight"] if a.tight else []))
    if rc != 0:
        raise NpError(f"The direct build stopped (exit {rc}). Read its message above; nothing was printed.")
    qa = paths.qa_dir(slug) / "direct"
    print(f"\nDirect print : {out}")
    print(f"LOOK at {qa / '_qa_direct_on_scan.png'} (the print laid back over the scan: every square on a crossing) "
          f"and {qa / '_qa_carrier.png'} (4 green circles on the 4 dots, pink on the small one).")
    if not (a.no_open or os.environ.get("NP_NO_OPEN")) and (qa / "_qa_direct_on_scan.png").is_file():
        opener(qa / "_qa_direct_on_scan.png")
    print(f"Then: np direct {slug} --print")


def cmd_library(a):
    from tools import build_design_library
    build_design_library.build()


# --------------------------------------------------------------------------- status
def cmd_status(a):
    slug, d = get_design(a.design)
    cur = paths.design_dir(slug)
    d["status"] = a.status
    paths.save_design(slug, d)
    target_base = paths.designs_dir() if a.status == "active" else paths.archive_designs_dir()
    dest = target_base / slug
    moved = ""
    if cur.parent != target_base:
        if dest.exists():
            raise NpError(f"{dest} already exists; I can't move {slug} there.")
        target_base.mkdir(parents=True, exist_ok=True)
        shutil.move(str(cur), str(dest))
        moved = f" and moved the folder to {dest.relative_to(paths.media_root())}"
    paths.append_log(slug, f"Status set to {a.status}.")
    print(f"{slug}: status {a.status}{moved}")
    rebuild_library()


def cmd_doctor(a):
    from tools import doctor
    return doctor.cmd_doctor(a.full)


def cmd_practice(a):
    from tools import doctor
    return doctor.cmd_practice()


# --------------------------------------------------------------------------- argparse
def build_parser():
    ap = argparse.ArgumentParser(prog="np", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", metavar="command")

    p = sub.add_parser("doctor", help="check your setup (start here if anything seems wrong)")
    p.add_argument("--full", action="store_true", help="also run a whole practice design in a throwaway folder (nothing prints)")
    p.set_defaults(fn=cmd_doctor)

    p = sub.add_parser("practice", help="add the practice needle design (photo + scanned canvas)")
    p.set_defaults(fn=cmd_practice)

    p = sub.add_parser("list", help="designs with status, size, canvas, transfer")
    p.add_argument("--all", action="store_true", help="include done and dropped designs")
    p.set_defaults(fn=cmd_list)

    p = sub.add_parser("promote", help="turn an idea photo into a design")
    p.add_argument("idea", metavar="IDEA_FILE", help="a file in ideas/ (name or part of it) or a path")
    p.add_argument("name", help='the design name, e.g. "Little Bear"')
    p.set_defaults(fn=cmd_promote)

    p = sub.add_parser("import-stitchly", help="use a finished Stitchly chart (.stitchly) as a design, no charting")
    p.add_argument("file", metavar="FILE.stitchly")
    p.add_argument("--name", help="design name (default: the pattern's own name)")
    p.set_defaults(fn=cmd_import_stitchly)

    p = sub.add_parser("export-stitchly", help="save the design's chart as a .stitchly file (Stitchly app)")
    p.add_argument("design")
    p.add_argument("-o", "--out", help="where to write it (default: the design folder)")
    p.add_argument("--credit", help="a line for the pattern notes")
    p.set_defaults(fn=cmd_export_stitchly)

    p = sub.add_parser("chart", help="source image -> stitch cells")
    p.add_argument("design")
    p.add_argument("--size-in", type=float, help="finished width in inches (image_to_chart)")
    p.add_argument("--mesh", type=int, help="canvas mesh (13 or 18)")
    p.add_argument("--resample", action="store_true", help="use chart_resample (a Gemini grid chart) instead of image_to_chart")
    p.add_argument("--tool-args", default="", help='extra flags passed to the tool as one quoted string, e.g. "--box 217,215,916,810 --nc 40"')
    p.set_defaults(fn=cmd_chart)

    p = sub.add_parser("review", help="state the size, open Stitch Studio AND the background options")
    p.add_argument("design")
    p.add_argument("--mesh", type=int, help="mesh to state the size for (default: design.json)")
    p.add_argument("--bg-size", type=float, help="background size in inches for the options page")
    p.add_argument("--set", choices=["generic", "decorative"], help="which ideas: patterns (generic) or decorative stitches")
    p.add_argument("--oval", nargs="?", const="fit", default=None,
                   help='show the options as ovals: W,H in inches, or no value = the smallest oval that holds the design')
    p.add_argument("--no-open", action="store_true")
    p.set_defaults(fn=cmd_review)

    p = sub.add_parser("apply-edits", help="apply the Stitch Studio download")
    p.add_argument("design", nargs="?")
    p.add_argument("--file")
    p.add_argument("--mesh", type=int)
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--no-open", action="store_true")
    p.add_argument("--downloads", help=argparse.SUPPRESS)
    p.set_defaults(fn=cmd_apply_edits)

    p = sub.add_parser("background", help="record the background she picked")
    p.add_argument("design")
    p.add_argument("pick", help="an option number from the review page, a JSON spec, or none")
    p.set_defaults(fn=cmd_background)

    p = sub.add_parser("canvas", help="file a canvas scan into a design")
    p.add_argument("design")
    p.add_argument("scan", metavar="SCANFILE", nargs="?")
    p.add_argument("--name", help="file name inside canvas/ (default <tag>_canvas.<ext>)")
    p.add_argument("--move", action="store_true", help="move the scan instead of copying it")
    p.add_argument("--blank", type=int, help="use numbered blank canvas N (np blanks list)")
    p.add_argument("--force", action="store_true", help="with --blank: reuse a canvas already marked used")
    p.set_defaults(fn=cmd_canvas)

    p = sub.add_parser("blanks", help="numbered blank canvases: add SCAN --numbers 1,3 | list", add_help=False)
    p.add_argument("rest", nargs=argparse.REMAINDER)
    p.set_defaults(fn=cmd_blanks)

    p = sub.add_parser("transfer", help="build the registration transfer")
    p.add_argument("design")
    p.add_argument("--canvas", metavar="OTHER_DESIGN", help="use OTHER_DESIGN's canvas: its newest scan MOVES here")
    p.add_argument("--copy", action="store_true", help="with --canvas: copy instead of move (same kind of canvas only)")
    p.add_argument("--scan", help="a specific scan file name in canvas/")
    p.add_argument("--place", choices=("tl", "tr", "bl", "br", "center"),
                   help="corner the design is pushed into (default design.json transfer.place, else tl); center = old behavior")
    p.add_argument("--tight", action="store_true", help="press it even with less than 1 in of canvas on a side")
    p.add_argument("--contrast", action="store_true",
                   help="print-only contrast boost for touching colors that would print alike (threads unchanged)")
    p.add_argument("--allow-gaps", action="store_true",
                   help="build even with tent-stitch gaps (\\ corner-only lines); only with the maker's OK")
    p.add_argument("--no-open", action="store_true")
    p.set_defaults(fn=cmd_transfer)

    p = sub.add_parser("print", help="print a design's transfer or a gang sheet at exact size")
    p.add_argument("name", help="design slug, gang name, or slug:tag")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--color", choices=("airprint", "profile", "epson"), default="airprint",
                   help="airprint = old path; profile = Hiipoo profile via the Epson driver; epson = Epson driver color")
    p.set_defaults(fn=cmd_print)

    p = sub.add_parser("gang", help="2-3 transfers on one letter page")
    p.add_argument("designs", nargs="+", metavar="design")
    p.add_argument("--out", required=True, help="gang name -> gang/<NAME>/")
    p.add_argument("--nest", action="store_true",
                   help="2 transfers packed by their ink (rings tuck into empty corners), staircase cut")
    p.set_defaults(fn=cmd_gang)

    p = sub.add_parser("noscan", help="transfer for a canvas that was never scanned")
    p.add_argument("design")
    p.add_argument("--hpi", type=float, help="measured holes per inch")
    p.add_argument("--nominal", action="store_true", help="accept the stated mesh as the holes/in")
    p.add_argument("--background", help="background spec JSON (default: design.json)")
    p.add_argument("--trace", action="store_true", help="trace sheet: not mirrored, plain paper, goes under the canvas")
    p.set_defaults(fn=cmd_noscan)

    p = sub.add_parser("carrier", help="DIRECT printing: the carrier sheet, or the grid calibration test")
    p.add_argument("--dry-run", action="store_true", help="make the file, don't print")
    p.add_argument("--calibrate", action="store_true", help="grid test page, pass 1 (black dots)")
    p.add_argument("--pass2", action="store_true", help="grid test page, pass 2 (red dots) on the SAME sheet")
    p.add_argument("--measure", metavar="SCAN", help="measure the scanned calibration sheet")
    p.add_argument("--printer", default=DIRECT_PRINTER, help=f"regular-ink printer queue (default {DIRECT_PRINTER})")
    p.set_defaults(fn=cmd_carrier)

    p = sub.add_parser("direct", help="DIRECT printing: build (or --print) the face-up print for the canvas on the carrier")
    p.add_argument("design")
    p.add_argument("--scan", help="a specific scan file name in canvas/")
    p.add_argument("--print", action="store_true", help="print the built direct page (no rebuild)")
    p.add_argument("--printer", default=DIRECT_PRINTER, help=f"regular-ink printer queue (default {DIRECT_PRINTER})")
    p.add_argument("--dry-run", action="store_true", help="with --print: build the PDF, don't send it")
    p.add_argument("--place", choices=("tl", "tr", "bl", "br", "center"),
                   help="corner the design is pushed into (default design.json transfer.place, else tl); center = old behavior")
    p.add_argument("--tight", action="store_true", help="press it even with less than 1 in of canvas on a side")
    p.add_argument("--no-open", action="store_true")
    p.set_defaults(fn=cmd_direct)

    p = sub.add_parser("print-check", help="predict the printed colors and flag touching pairs that will blur together")
    p.add_argument("design")
    p.add_argument("--cells", help="a cells .npy (path, or a file in the design's cells/ folder); default: the primary cells")
    p.add_argument("--out", help="report path (default: qa/print_check.html)")
    p.set_defaults(fn=cmd_print_check)

    p = sub.add_parser("library", help="rebuild Design Library.html")
    p.set_defaults(fn=cmd_library)

    p = sub.add_parser("status", help="set a design's status")
    p.add_argument("design")
    p.add_argument("status", choices=["active", "done", "dropped"])
    p.set_defaults(fn=cmd_status)
    return ap


def main(argv=None):
    try:
        sys.stdout.reconfigure(line_buffering=True)          # our lines and the tools' lines come out in order
    except (AttributeError, ValueError):
        pass
    ap = build_parser()
    a = ap.parse_args(argv)
    if not getattr(a, "fn", None):
        ap.print_help()
        return 0
    try:
        rc = a.fn(a)
        return rc or 0
    except (NpError, paths.PathsError) as e:
        print(f"np: {e}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("np: stopped.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
