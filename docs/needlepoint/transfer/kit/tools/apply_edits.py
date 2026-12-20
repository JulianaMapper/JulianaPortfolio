#!/usr/bin/env python3
"""apply_edits.py: the "after I edit" step (2026-10-10; per-design layout 2026-10-21). the maker downloads from the Stitch
Studio editor, says "apply my edits", and Claude runs:

    np apply-edits [DESIGN] [--file PATH] [--mesh N] [--dry-run] [--no-open]

What it does, in order (it refuses plainly instead of guessing):
  1. finds the newest editor download in ~/Downloads (`<Name>_<nc>x<nr>_<date>_<HHMM>_cells_edited.json`, or the old
     `<Name>_cells_edited.json` / `... (1).json`), or uses --file. DESIGN narrows it (case/space/underscore-insensitive).
  2. matches it to a design folder (designs/<slug>/) and to that design's PRIMARY cells file (design.json cells.primary).
     REFUSES if the grid size differs (the truck is 52x44 in one file and 38x32 in another; never apply one to the other)
     or no design matches.
  3. files it as designs/<slug>/edits/v<N>_<date>_<HHMM>.json and saves the primary npy as edits/v<N>_before.npy
     BEFORE changing anything. Nothing is ever overwritten.
  4. exports through tools.chart_resample --from-cells (a subprocess) straight over the primary npy.
  5. verifies (same grid size, file really rewritten) and counts "N stitches changed"; on any failure it restores
     v<N>_before.npy and leaves the download where it was.
  6. only then moves the download out of ~/Downloads, runs the post-edit check (tools.post_edit_check) and writes
     edits/v<N>_check.html (opened unless --no-open), and appends a line to edits/LOG.md and the design's LOG.md.
It does NOT rebuild the transfer: say `np transfer <design>` / "print" separately.

--dry-run: find + match + diff only, changes nothing. --downloads points at another downloads folder (tests use a fake one);
the media folder comes from NP_MEDIA (tests use a fake tree).
"""
import argparse
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np

from tools import paths

VENV_PY = paths.VENV_PY


class Refuse(Exception):
    """A plain-English reason we are not applying anything."""


def norm(s):
    return re.sub(r"[^a-z0-9]", "", str(s).lower())


def export_stem(name):
    """Exactly how chart_resample.export_design names the npy: _<stem>_cells.npy."""
    return str(name).replace(" ", "_").lower()


def pretty(name):
    return re.sub(r"[_\s]+", " ", str(name)).strip()


# --------------------------------------------------------------------------- finding the download
def read_edit(path):
    """The editor JSON, or None if it is not one (unreadable, no grid)."""
    try:
        d = json.load(open(path))
        nc, nr = int(d["nc"]), int(d["nr"])
        if len(d["cells"]) != nc * nr and not (len(d["cells"]) == nr and all(len(r) == nc for r in d["cells"])):
            return None
        d["palette"]
        return d
    except Exception:
        return None


def candidates(downloads):
    files = [p for p in Path(downloads).glob("*_cells_edited*.json") if p.is_file()]
    files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    out = []
    for p in files:
        d = read_edit(p)
        if d is not None:
            out.append((p, d))
    return out


def matches_design(design, path, data):
    n = norm(design)
    return bool(n) and (n in norm(data.get("name", "")) or n in norm(Path(path).name))


def pick_download(args, downloads):
    if args.file:
        p = Path(args.file).expanduser()
        if not p.is_file():
            raise Refuse(f"I can't find {p}.")
        d = read_edit(p)
        if d is None:
            raise Refuse(f"{p.name} doesn't look like a Stitch Studio editor download (no grid or cells), so I'm not applying it.")
        if args.design and not matches_design(args.design, p, d):
            raise Refuse(f"{p.name} is for '{d.get('name')}', not '{args.design}' - not applying.")
        return p, d, []
    cands = candidates(downloads)
    if args.design:
        cands = [(p, d) for p, d in cands if matches_design(args.design, p, d)]
    if not cands:
        what = f" for '{args.design}'" if args.design else ""
        raise Refuse(f"No editor download{what} found in {downloads} (looking for *_cells_edited*.json). "
                     f"Download from the editor first, or pass --file.")
    if args.design:
        names = sorted({norm(d.get("name", "")) for _, d in cands})
        if len(names) > 1:
            listing = "; ".join(sorted({str(d.get("name")) for _, d in cands}))
            raise Refuse(f"'{args.design}' matches more than one design ({listing}). Say which one (or pass --file).")
    p, d = cands[0]
    others = [q.name for q, _ in cands[1:]]
    return p, d, others


# --------------------------------------------------------------------------- matching to a design
def find_design(data, path, hint=None):
    """(slug, design.json dict, primary npy path) this edit belongs to, or raises Refuse. Never guesses."""
    name = data.get("name") or re.sub(r"(_\d+x\d+_\d{4}-\d{2}-\d{2}_\d{4})?_cells_edited.*$", "", Path(path).stem)
    slugs = paths.list_slugs()
    info = {}
    for s_ in slugs:
        try:
            info[s_] = paths.load_design(s_)
        except paths.PathsError:
            continue

    def keys(s_):
        d = info[s_]
        return {norm(s_), norm(d.get("name", "")), norm(paths.tag(s_, d))}

    hits = [s_ for s_ in info if norm(name) in keys(s_)]
    if len(hits) != 1 and hint:
        h = norm(hint)
        exact = [s_ for s_ in info if h in keys(s_)]
        part = [s_ for s_ in info if h and any(h in k for k in keys(s_))]
        hits = exact if len(exact) == 1 else (part if len(part) == 1 else hits)
    if len(hits) > 1:
        raise Refuse(f"'{pretty(name)}' matches more than one design ({', '.join(sorted(hits))}). Tell me which one.")
    if not hits:
        raise Refuse(f"I can't match '{pretty(name)}' to a design folder (looked for a slug, name or tag like "
                     f"'{export_stem(name)}' in {paths.designs_dir()}). Nothing was changed.")
    slug = hits[0]
    npy = paths.primary_cells(slug, info[slug])
    if npy is None or not Path(npy).is_file():
        raise Refuse(f"{slug} has no primary cells file yet (design.json cells.primary). Run `np chart {slug}` first. "
                     f"Nothing was changed.")
    return slug, info[slug], Path(npy)


def render_edit(data):
    """The design npy chart_resample would export for this edit (same near-white rule), for the dry-run diff."""
    nc, nr = int(data["nc"]), int(data["nr"])
    cls = np.array(data["cells"], dtype=int).reshape(nr, nc)
    pal = []
    for p in data["palette"]:
        rgb = np.array(p["rgb"], dtype=float)
        pal.append((255, 255, 255) if np.all(rgb >= 245) else tuple(int(v) for v in rgb))
    return np.array(pal, dtype=np.uint8)[cls]


def count_changed(a, b):
    return int(np.any(a != b, axis=2).sum())


# --------------------------------------------------------------------------- versions, log, background
def next_version(edits_dir):
    top = 0
    if edits_dir.exists():
        for p in edits_dir.iterdir():
            m = re.match(r"v(\d+)_", p.name)
            if m:
                top = max(top, int(m.group(1)))
    return top + 1


def read_background(d):
    """The background spec recorded in design.json, or None."""
    bg = d.get("background")
    return bg if isinstance(bg, dict) and bg.get("shape") else None


def append_log(edits_dir, line):
    log = edits_dir / "LOG.md"
    new = not log.exists()
    with open(log, "a") as f:
        if new:
            f.write(f"# Edit log: {edits_dir.name}\n\nOne line per apply_edits.py run (newest last). Versions: v<N>_<date>_<HHMM>.json "
                    f"= the editor download as filed, v<N>_before.npy = the installed design just before it was applied.\n\n")
        f.write(line.rstrip() + "\n")


def run_check(before_npy, filed_json, mesh, background, out_html):
    """post_edit_check.run_post_edit_check, if it exists. Returns (result dict or None, note)."""
    try:
        from tools.post_edit_check import run_post_edit_check as fn
    except ImportError:
        print("post-edit check not available yet")
        return None, "not available yet"
    try:
        res = fn(str(before_npy), str(filed_json), mesh, background=background, out_html=str(out_html))
        return res, None
    except Exception as e:
        print(f"post-edit check failed ({type(e).__name__}: {e}); the edit itself is applied")
        return None, f"failed: {type(e).__name__}"


def export_cmd(filed, mesh, name, npy, qa_dir):
    """The subprocess that turns the filed editor JSON into the primary npy (tests replace this to inject failures)."""
    return [VENV_PY, "-m", "tools.chart_resample", "--from-cells", str(filed), "--mesh", str(mesh), "--name", name,
            "--out-npy", str(npy), "--out-dir", str(qa_dir)]


def run_export(cmd):
    """subprocess.run(cmd) -- except in the browser (Pyodide has no processes), where the module runs in this process."""
    if sys.platform != "emscripten":
        return subprocess.run(cmd, cwd=str(paths.repo_root()), capture_output=True, text=True)
    import contextlib, io, runpy, types
    mod, argv = cmd[2], cmd[3:]
    out, old = io.StringIO(), sys.argv
    code = 0
    try:
        sys.argv = [mod] + argv
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            runpy.run_module(mod, run_name="__main__", alter_sys=False)
    except SystemExit as e:
        code = e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
        if not isinstance(e.code, (int, type(None))):
            out.write(str(e.code))
    finally:
        sys.argv = old
    return types.SimpleNamespace(returncode=code, stdout=out.getvalue(), stderr="")


# --------------------------------------------------------------------------- main
def apply(args):
    downloads = Path(args.downloads).expanduser() if args.downloads else Path.home() / "Downloads"
    dl, data, others = pick_download(args, downloads)
    nc, nr = int(data["nc"]), int(data["nr"])
    slug, design, npy = find_design(data, dl, args.design)
    ddir = paths.design_dir(slug)
    rel = lambda p: Path(p).relative_to(ddir)          # noqa: E731
    name = data.get("name") or design.get("name") or slug
    before = np.load(npy)
    inr, inc = before.shape[:2]
    if (inc, inr) != (nc, nr):
        raise Refuse(f"This edit is {nc}x{nr} but the {pretty(name)} design installed now is {inc}x{inr} - not applying. "
                     f"({dl.name}; the installed file is {rel(npy)}.) Nothing was changed.")
    mesh = args.mesh or data.get("mesh") or paths.design_mesh(design)
    if not mesh:
        raise Refuse("I can't tell the mesh from the file or design.json. Re-run with --mesh N.")
    mesh = int(mesh)

    print(f"Edit file : {dl.name}  ({dt.datetime.fromtimestamp(dl.stat().st_mtime):%Y-%m-%d %H:%M})")
    if data.get("edited_at"):
        print(f"            edited_at {data['edited_at']}  source {data.get('editor_source')}")
    if others:
        print(f"            (older editor downloads also in the folder, not applied: {', '.join(others[:4])}{' ...' if len(others) > 4 else ''})")
    print(f"Design    : {pretty(name)}  ({slug})  {nc}x{nr}  mesh {mesh}  (installed {rel(npy)})")

    preview = render_edit(data)
    would = count_changed(before, preview)
    edits_dir = paths.edits_dir(slug)
    ver = next_version(edits_dir)
    if args.dry_run:
        print(f"DRY RUN: would file this as edits/v{ver}_<date>_<time>.json and change {would} stitch(es). Nothing was changed.")
        if would == 0:
            print("         (0 stitches would change: this file matches the installed design already.)")
        return 0

    now = dt.datetime.now()
    filed = edits_dir / f"v{ver}_{now:%Y-%m-%d_%H%M}.json"
    before_copy = edits_dir / f"v{ver}_before.npy"
    check_html = edits_dir / f"v{ver}_check.html"
    edits_dir.mkdir(parents=True, exist_ok=True)
    for p in (filed, before_copy):
        if p.exists():
            raise Refuse(f"{p} already exists; I never overwrite a version. Nothing was changed.")
    sha = hashlib.sha256(dl.read_bytes()).hexdigest()
    for old in edits_dir.glob("v*_*.json"):
        if hashlib.sha256(old.read_bytes()).hexdigest() == sha:
            print(f"NOTE: this file is identical to {old.name}, which was already applied. Applying again anyway.")
            break

    shutil.copy2(npy, before_copy)                 # the pre-edit copy, BEFORE anything changes
    shutil.copy2(dl, filed)

    def rollback(why):
        shutil.copy2(before_copy, npy)
        filed.unlink(missing_ok=True)
        before_copy.unlink(missing_ok=True)
        append_log(edits_dir, f"- {now:%Y-%m-%d %H:%M} | {dl.name} | ROLLED BACK, nothing applied: {why}")
        raise Refuse(f"{why} I restored the design exactly as it was (and left {dl.name} in {downloads}). Nothing was applied.")

    qa = paths.qa_dir(slug)
    qa.mkdir(exist_ok=True)
    cmd = export_cmd(filed, mesh, name, npy, qa)
    m0 = npy.stat().st_mtime_ns
    try:
        r = run_export(cmd)
    except Exception as e:
        rollback(f"The export could not start ({type(e).__name__}: {e}).")
    if r.returncode != 0:
        tail = "\n".join((r.stdout + r.stderr).strip().splitlines()[-8:])
        rollback(f"The export failed (exit {r.returncode}):\n{tail}\n")
    after = np.load(npy) if npy.exists() else None
    if after is None:
        rollback("The export finished but the installed design file is missing.")
    if after.shape != before.shape:
        rollback(f"The export produced a {after.shape[1]}x{after.shape[0]} grid but the design was {inc}x{inr}.")
    if npy.stat().st_mtime_ns == m0:
        rollback("The export did not rewrite the installed design file.")
    changed = count_changed(before, after)

    try:
        dl.unlink()                                  # a move: the download leaves ~/Downloads only now that the export worked
        moved = f"moved out of {downloads}"
    except OSError as e:
        moved = f"still in {downloads} ({e})"

    res, note = run_check(before_copy, filed, mesh, read_background(design), check_html)
    opened = False
    if check_html.exists() and not args.no_open:
        subprocess.run(["open", str(check_html)], check=False)
        opened = True
    edited_at = f" | edited_at {data['edited_at']}" if data.get("edited_at") else ""
    append_log(edits_dir, f"- {now:%Y-%m-%d %H:%M} | {dl.name} -> {filed.name} (v{ver}) | {changed} stitches changed | "
                          f"{nc}x{nr} mesh {mesh}{edited_at}")
    try:
        paths.append_log(slug, f"Applied editor download as edits/v{ver}: {changed} stitches changed ({nc}x{nr}, mesh {mesh}).")
    except OSError:
        pass

    print("")
    print(f"Applied {dl.name} as v{ver} ({moved}).")
    print(f"  filed     : {rel(filed)}")
    print(f"  before    : {rel(before_copy)}   (to undo: copy it back over {rel(npy)})")
    print(f"  changed   : {changed} stitches changed ({nc}x{nr}, installed {rel(npy)})")
    if changed == 0:
        print("  NOTE: 0 stitches changed. This edit matched what was already installed.")
    pc = (res or {}).get("print_contrast") if isinstance(res, dict) else None
    if pc and pc.get("flagged"):
        print("  " + pc["warning"].replace("`np print-check <design>`", f"`np print-check {slug}`"))
    if check_html.exists():
        print(f"  check     : {rel(check_html)}{' (opened)' if opened else ''}")
    else:
        print(f"  check     : none ({note or 'no report written'})")
    print(f"  log       : edits/LOG.md")
    print(f"Next: say 'print' / 'rebuild the transfer' when you're happy (not done here).")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("design", nargs="?", default=None, help="design name or folder to match (case/space/underscore-insensitive), e.g. truck")
    ap.add_argument("--file", default=None, help="apply this editor download instead of the newest in ~/Downloads")
    ap.add_argument("--mesh", type=int, default=None, help="canvas count (default: the JSON's, then design.json's)")
    ap.add_argument("--dry-run", action="store_true", help="find + match + diff only; change nothing")
    ap.add_argument("--no-open", action="store_true", help="don't open the check report")
    ap.add_argument("--downloads", default=None, help="downloads folder (default ~/Downloads; tests use a fake one)")
    args = ap.parse_args(argv)
    try:
        return apply(args)
    except (Refuse, paths.PathsError) as e:
        print(f"NOT APPLIED: {e}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
