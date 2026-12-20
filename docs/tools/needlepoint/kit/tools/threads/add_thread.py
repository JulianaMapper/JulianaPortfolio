#!/usr/bin/env python3
"""add_thread.py -- add a thread to the maker's stash, or hide / unhide ones in it. Quick CLI.

THE FLOW IN PLAIN WORDS
  1. She uses "My Threads.html" (double-click) to add or hide threads, then presses
     "Copy for Claude" and pastes the line to Claude, e.g.
        Update my threads: hide F13, F26; add Loops & Threads pearl "sky blue" #7AA7D1 mesh 13
  2. Claude turns that line into the commands below. This script writes the change into
     my_threads_extra.json (her hand-kept notebook), merges it into thread_colors_photo.json
     (WITHOUT re-sampling the photos) and rebuilds "My Threads.html". Nothing is ever deleted:
     "hide" only flags a thread, and "unhide" brings it back.

COMMANDS (run with ~/.venvs/needlepoint/bin/python3 -m tools.threads.add_thread ...)
  --kind loops_pearl --name "sky blue" --hex "#7AA7D1" [--mesh 13 18] [--label 123] [--source typed]
        next free id for that kind (loops_pearl -> L01, L02 ...)
        kinds: artiste_pearl A, artiste_metallic M, artiste_variegated V, iris_pearl P, iris_floss F,
               loops_pearl L, loops_floss LF, dmc_pearl D, dmc_floss DF
        a kind not in that list needs --prefix X (ask the maker which letter she wants)
        --source is typed (default), scan or "store listing"
  --hide F13 F26      mark threads as hidden (duplicates, used up)
  --unhide F13        bring them back
  --dir PATH          work on a different threads folder (used for testing on a copy)
Bad input (unknown id, bad color, duplicate id) stops with a plain message and changes nothing.
"""
import argparse
import sys
from pathlib import Path

from tools import paths
from tools.threads import build_my_threads_page
from tools.threads import thread_extras as te


def existing_ids(d):
    import json
    p = Path(d) / "thread_colors_photo.json"
    base = [r["id"] for r in json.loads(p.read_text()) if not r.get("extra")] if p.exists() else []
    return base


def main(argv=None):
    ap = argparse.ArgumentParser(description="Add / hide / unhide threads in the maker's stash.")
    ap.add_argument("--kind")
    ap.add_argument("--name")
    ap.add_argument("--hex")
    ap.add_argument("--mesh", nargs="+", type=int, help="canvas mesh(es) it suits, e.g. 13 18")
    ap.add_argument("--label", help="the number printed on the label, if any")
    ap.add_argument("--source", default="typed", choices=te.SOURCES)
    ap.add_argument("--prefix", help="id letter(s) for a kind not in the built-in list")
    ap.add_argument("--hide", nargs="+", metavar="ID")
    ap.add_argument("--unhide", nargs="+", metavar="ID")
    ap.add_argument("--dir", default=None, help="threads folder (default: threads/ in the media folder)")
    a = ap.parse_args(argv)
    d = Path(a.dir) if a.dir else paths.threads_dir()
    adding = any([a.kind, a.name, a.hex])
    if not (adding or a.hide or a.unhide):
        ap.error("nothing to do: give --kind/--name/--hex to add a thread, or --hide / --unhide ids")
    try:
        data = te.load_extras(d)
        base_ids = existing_ids(d)
        all_ids = base_ids + [t["id"] for t in data["threads"]]
        msgs = []
        if adding:
            if not (a.kind and a.name and a.hex):
                ap.error("to add a thread give all of --kind, --name and --hex")
            kind = a.kind.strip().lower().replace(" ", "_")
            prefix = a.prefix or te.KIND_PREFIX.get(kind)
            if not prefix:
                raise te.ThreadDataError(
                    f'I do not know an id letter for kind "{kind}". Ask the maker which letter to use, '
                    f"then add --prefix X. Known kinds: {', '.join(te.KIND_PREFIX)}.")
            if not prefix.isalpha():
                raise te.ThreadDataError("--prefix must be letters only, like X.")
            prefix = prefix.upper()
            tid = te.next_id(prefix, all_ids)
            data["threads"].append({"id": tid, "kind": kind, "name": a.name.strip(),
                                    "hex": te.normalize_hex(a.hex), "mesh": te.validate_mesh(a.mesh, "--mesh"),
                                    "source": a.source, **({"label": str(a.label)} if a.label else {})})
            msgs.append(f'added {tid}: {kind} "{a.name.strip()}" {te.normalize_hex(a.hex)}')
        hidden = list(data["hidden"])
        known = set(all_ids) | {t["id"] for t in data["threads"]}
        for ids, hide in ((a.hide, True), (a.unhide, False)):
            for i in ids or []:
                i = i.strip().upper()
                if i not in known:
                    raise te.ThreadDataError(f'there is no thread "{i}". Ids look like F13 or P03 (see My Threads.html).')
                if hide and i not in hidden:
                    hidden.append(i)
                    msgs.append(f"hid {i}")
                elif not hide and i in hidden:
                    hidden.remove(i)
                    msgs.append(f"unhid {i}")
                else:
                    msgs.append(f"{i} was already {'hidden' if hide else 'visible'}")
        data["hidden"] = hidden
        # validate the whole notebook BEFORE writing anything
        import json
        te.apply_extras(json.loads((d / "thread_colors_photo.json").read_text()), data)
        te.save_extras(d, data)
        merged = te.merge_into_json(d)
    except te.ThreadDataError as e:
        sys.exit(f"PROBLEM: {e}\nNothing was changed.")
    out = build_my_threads_page.build(d)
    print("\n".join(msgs))
    print(f"{len(merged)} threads in thread_colors_photo.json; rebuilt {out.name}")


if __name__ == "__main__":
    main()
