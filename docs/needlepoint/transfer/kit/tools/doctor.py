"""np doctor / np practice: the newcomer's safety net.

    np doctor              check that everything is set up (Python, packages, folders, printer, np itself)
    np doctor --full       ...and run the whole pipeline on the practice needle in a throwaway folder
    np practice            put the practice needle (photo + scanned canvas) into your designs, ready for np chart

Every check prints OK / FIX with a plain-English next step. Nothing here prints or changes your designs
(except `np practice`, which only adds designs/practice-needle).
"""
import argparse
import importlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from tools import paths

KIT = paths.repo_root()
PRACTICE = KIT / "practice"
PRACTICE_SLUG = "practice-needle"
# The practice scan's pin-pricks: the bottom-left one is the circled (orientation) prick, and two corners need a hand fix,
# exactly the kind of fix you'll sometimes make on your own scans (see START HERE, "When a circle misses a pin-prick").
PRACTICE_SCAN_CONFIG = {"orient": "BL", "dot_override": {"BL": [231.4, 1147.7], "BR": [918.5, 1018.5]}}
PACKAGES = ["numpy", "PIL", "scipy", "sklearn", "skimage"]
FOLDERS = ("designs", "ideas", "gang", "threads", "archive/designs")

ok_count = 0
fix_count = 0


def ok(msg):
    global ok_count
    ok_count += 1
    print(f"  OK   {msg}")


def fix(msg, how):
    global fix_count
    fix_count += 1
    print(f"  FIX  {msg}\n       -> {how}")


def check_python():
    print("1. Python")
    if sys.version_info < (3, 9):
        fix(f"Python {sys.version.split()[0]} is too old", "run Setup.command again (it needs Python 3.9 or newer)")
    else:
        ok(f"Python {sys.version.split()[0]}")
    missing = []
    for m in PACKAGES:
        try:
            importlib.import_module(m)
        except ImportError:
            missing.append(m)
    if missing:
        fix(f"missing packages: {', '.join(missing)}", "double-click Setup.command again")
    else:
        ok("image packages (numpy, Pillow, scipy, scikit-learn, scikit-image)")


def check_folders():
    print("2. Your Needlepoint folder")
    m = paths.media_root()
    if not m.is_dir():
        fix(f"{m} does not exist", "double-click Setup.command (it makes the folder)")
        return
    ok(f"folder: {m}")
    miss = [f for f in FOLDERS if not (m / f).is_dir()]
    if miss:
        fix(f"missing inside it: {', '.join(miss)}", "double-click Setup.command again")
    else:
        ok("designs / ideas / gang / threads folders")
    if (m / "CLAUDE.md").is_file():
        ok("CLAUDE.md (Claude's instructions) is in the folder")
    else:
        fix("CLAUDE.md is missing, so Claude won't know the process", "double-click Setup.command again")
    t = m / "threads" / "thread_colors_photo.json"
    if not t.is_file():
        t.parent.mkdir(parents=True, exist_ok=True)
        t.write_text("[]")
        ok("made an empty thread list (threads/thread_colors_photo.json)")


def check_printer():
    print("3. Sublimation printer")
    cfg = paths.kit_config()
    q = cfg.get("printer")
    try:
        out = subprocess.run(["lpstat", "-p"], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.TimeoutExpired):
        fix("can't ask macOS about printers", "skip this for now; printing can be done later")
        return
    queues = [ln.split()[1] for ln in out.splitlines() if ln.startswith("printer ")]
    if not q:
        fix("no printer picked yet", "run Setup.command again and pick your sublimation printer from the list "
            f"(printers on this Mac: {', '.join(queues) or 'none'})")
    elif q not in queues:
        fix(f"the printer '{q}' isn't on this Mac", f"turn the printer on, or run Setup.command again (found: {', '.join(queues) or 'none'})")
    else:
        ok(f"printer: {q}")


def check_np():
    print("4. The np command")
    found = shutil.which("np")
    if found:
        ok(f"np works from any folder ({found})")
    else:
        fix("typing np in Terminal won't work yet", "close Terminal and open a new window (Setup added np to your PATH); "
            "if it still fails, run Setup.command again")


def run(cmd, env):
    r = subprocess.run(cmd, cwd=str(KIT), env=env, capture_output=True, text=True)
    return r.returncode, (r.stdout + r.stderr)


def check_full():
    print("5. Full practice run (throwaway folder; nothing prints)")
    tmp = Path(tempfile.mkdtemp(prefix="np_doctor_"))
    try:
        for f in FOLDERS:
            (tmp / f).mkdir(parents=True)
        (tmp / "threads" / "thread_colors_photo.json").write_text("[]")
        env = dict(os.environ, NP_MEDIA=str(tmp), NP_NO_OPEN="1", PYTHONPATH=str(KIT))
        npc = [sys.executable, "-m", "tools.np"]
        steps = [
            ("set up the practice design", npc + ["practice"]),
            ("chart the photo (1.5 in on 18 mesh)", npc + ["chart", PRACTICE_SLUG, "--size-in", "1.5", "--mesh", "18"]),
            ("build the transfer on the scanned canvas", npc + ["transfer", PRACTICE_SLUG, "--no-open", "--place", "center", "--tight"]),
            ("make the print file (not sent)", npc + ["print", PRACTICE_SLUG, "--dry-run"]),
        ]
        for label, cmd in steps:
            rc, out = run(cmd, env)
            if rc:
                fix(f"{label}: failed", "copy the text below to Claude, or send it to whoever gave you this kit\n"
                    + "\n".join("         " + ln for ln in out.strip().splitlines()[-12:]))
                return
            ok(label)
        from PIL import Image
        png = tmp / "designs" / PRACTICE_SLUG / "transfer" / "practice_needle_transfer.png"
        im = Image.open(png)
        dpi = round(im.info.get("dpi", (0,))[0])
        if dpi and abs(im.width / dpi - 8.5) < 0.01 and abs(im.height / dpi - 11) < 0.01:
            ok(f"transfer is exactly 8.5 x 11 in at {dpi} DPI")
        else:
            fix("transfer is not letter size", "send this output to whoever gave you this kit")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def cmd_doctor(full=False):
    global ok_count, fix_count
    ok_count = fix_count = 0
    print("np doctor: checking your setup\n")
    check_python()
    check_folders()
    check_printer()
    check_np()
    if full:
        check_full()
    print()
    if fix_count:
        print(f"{fix_count} thing(s) to fix (see FIX above). {ok_count} OK.")
        return 1
    print(f"All {ok_count} checks OK. You're ready." + ("" if full else "  (Run `np doctor --full` to test a whole design end to end.)"))
    return 0


def cmd_practice():
    """designs/practice-needle with the photo, the scanned canvas and the scan's pin-prick fixes."""
    ddir = paths.designs_dir() / PRACTICE_SLUG
    if ddir.exists():
        print(f"designs/{PRACTICE_SLUG} is already there. To start over, delete that folder and run np practice again.")
        return 0
    for f in ("needle.jpeg", "needle_canvas_scan.png"):
        if not (PRACTICE / f).is_file():
            print(f"np practice: {PRACTICE / f} is missing from the kit.", file=sys.stderr)
            return 2
    for sub in ("source", "cells", "canvas", "transfer", "qa", "edits"):
        (ddir / sub).mkdir(parents=True, exist_ok=True)
    shutil.copyfile(PRACTICE / "needle.jpeg", ddir / "source" / "source.jpeg")
    scan = "practice_needle_canvas.png"
    shutil.copyfile(PRACTICE / "needle_canvas_scan.png", ddir / "canvas" / scan)
    d = {"name": "Practice Needle", "slug": PRACTICE_SLUG, "status": "active", "mesh": [18], "size": None, "background": None,
         "finished": None, "finished_files": [], "canvas": scan, "thread_swaps": [], "source": "source/source.jpeg",
         "cells": {"primary": None, "all": []}, "scan_config": {scan: PRACTICE_SCAN_CONFIG}}
    paths.write_json_atomic(ddir / "design.json", d)
    (ddir / "LOG.md").write_text("# Practice Needle\n\nPractice design from the kit (photo + scanned 18-mesh canvas).\n")
    print(f"Made designs/{PRACTICE_SLUG}: the needle photo + a real scanned 18-mesh canvas (4 pin-pricks, bottom-left circled).")
    print(f"Next: np chart {PRACTICE_SLUG} --size-in 1.5 --mesh 18")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="np doctor")
    ap.add_argument("what", nargs="?", default="doctor", choices=["doctor", "practice"])
    ap.add_argument("--full", action="store_true")
    a = ap.parse_args(argv)
    return cmd_practice() if a.what == "practice" else cmd_doctor(a.full)


if __name__ == "__main__":
    sys.exit(main())
