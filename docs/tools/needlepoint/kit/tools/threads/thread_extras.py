#!/usr/bin/env python3
"""thread_extras.py -- shared helpers for the maker's hand-added threads (no need to run this one).

THE FLOW IN PLAIN WORDS
  * thread_colors_photo.json is the big list of every thread she owns. The photo sampler
    (sample_thread_colors.py) makes the first 116 of them from store photos.
  * my_threads_extra.json is her own notebook: threads she adds by hand (a Loops & Threads
    color she typed in, a scan, a store listing) plus a list of "hidden" ids (duplicates, or
    threads that are used up). Nothing is ever deleted: a hidden thread just gets "hidden": true.
  * "Merging" = take the sampler's list, add the notebook's threads at the end, and mark the
    hidden ones. It is safe to merge again and again (the result is always the same).
  * add_thread.py edits the notebook and merges; build_my_threads_page.py draws "My Threads.html".

This file holds the rules (what a valid thread looks like) and the merge. If anything in the
notebook is wrong (duplicate id, bad color, a hidden id that does not exist) it stops with a
plain-English message and changes nothing.
"""
import json
import re
from pathlib import Path

# kind -> id prefix. A kind not listed here needs an explicit --prefix (ask the maker which letter).
KIND_PREFIX = {"artiste_pearl": "A", "artiste_metallic": "M", "artiste_variegated": "V",
               "iris_pearl": "P", "iris_floss": "F", "loops_pearl": "L", "loops_floss": "LF",
               "dmc_pearl": "D", "dmc_floss": "DF"}
# Display names, in HER priority order (pearl first; Loops & Threads, then Iris, then the rest).
KIND_LABEL = {"loops_pearl": "Loops & Threads pearl", "iris_pearl": "Iris pearl",
              "artiste_pearl": "Artiste pearl", "artiste_metallic": "Artiste metallic",
              "artiste_variegated": "Artiste variegated", "dmc_pearl": "DMC pearl",
              "loops_floss": "Loops & Threads floss", "iris_floss": "Iris floss",
              "dmc_floss": "DMC floss"}
SOURCES = ("typed", "scan", "store listing")
DEFAULT_NOTES = ("the maker's hand-added threads and hidden ids. Edit with add_thread.py "
                 "(or by hand), then rerun sample_thread_colors.py or add_thread.py to merge.")
HEX_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


class ThreadDataError(ValueError):
    """Bad input in my_threads_extra.json or on the command line (message is plain English)."""


def extras_path(d):
    return Path(d) / "my_threads_extra.json"


def normalize_hex(s):
    s = str(s).strip()
    if not s.startswith("#"):
        s = "#" + s
    if re.fullmatch(r"#[0-9A-Fa-f]{3}", s):
        s = "#" + "".join(c * 2 for c in s[1:])
    if not HEX_RE.match(s):
        raise ThreadDataError(f'"{s}" is not a color like #7AA7D1 (a # and 6 letters/numbers).')
    return s.upper()


def load_extras(d, create=True):
    p = extras_path(d)
    if not p.exists():
        data = {"threads": [], "hidden": [], "notes": DEFAULT_NOTES}
        if create:
            save_extras(d, data)
        return data
    try:
        data = json.loads(p.read_text())
    except json.JSONDecodeError as e:
        raise ThreadDataError(f"{p.name} is not valid JSON ({e}). Fix or restore it; nothing was changed.")
    if not isinstance(data, dict):
        raise ThreadDataError(f'{p.name} must look like {{"threads": [], "hidden": [], "notes": ""}}.')
    data.setdefault("threads", [])
    data.setdefault("hidden", [])
    data.setdefault("notes", DEFAULT_NOTES)
    return data


def save_extras(d, data):
    extras_path(d).write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def validate_mesh(mesh, where="mesh"):
    if mesh is None:
        return None
    if (not isinstance(mesh, list) or not mesh
            or any(isinstance(m, bool) or not isinstance(m, int) or m <= 0 for m in mesh)):
        raise ThreadDataError(f"{where}: mesh must be a list of whole numbers like [13, 18], or null.")
    return sorted(set(mesh))


def validate_extras(data, base_ids=()):
    """Return the list of clean extra threads, or raise ThreadDataError with a plain message."""
    if not isinstance(data.get("threads"), list) or not isinstance(data.get("hidden"), list):
        raise ThreadDataError('my_threads_extra.json: "threads" and "hidden" must both be lists.')
    seen, clean = set(base_ids), []
    for i, t in enumerate(data["threads"], 1):
        if not isinstance(t, dict):
            raise ThreadDataError(f"my_threads_extra.json: thread #{i} is not an object.")
        tid = t.get("id")
        where = f'thread "{tid}"' if tid else f"thread #{i}"
        if not isinstance(tid, str) or not re.fullmatch(r"[A-Za-z]+\d+", tid):
            raise ThreadDataError(f'{where}: id must be letters then numbers, like L01.')
        if tid in seen:
            raise ThreadDataError(f'{where}: id "{tid}" is already used by another thread. Ids must be unique.')
        seen.add(tid)
        if not isinstance(t.get("kind"), str) or not t["kind"].strip():
            raise ThreadDataError(f"{where}: missing kind (like loops_pearl).")
        if not isinstance(t.get("name"), str) or not t["name"].strip():
            raise ThreadDataError(f"{where}: missing name (like sky blue).")
        if t.get("hex") is None:
            raise ThreadDataError(f"{where}: missing hex color (like #7AA7D1).")
        hexv = normalize_hex(t["hex"]) if isinstance(t["hex"], str) else None
        if hexv is None:
            raise ThreadDataError(f"{where}: hex must be text like #7AA7D1.")
        if t.get("source") not in SOURCES:
            raise ThreadDataError(f'{where}: source must be one of: {", ".join(SOURCES)}.')
        label = t.get("label")
        clean.append({"id": tid, "kind": t["kind"].strip(), "name": t["name"].strip(),
                      "label": None if label in (None, "") else str(label), "hex": hexv,
                      "mesh": validate_mesh(t.get("mesh"), where), "source": t["source"]})
    hid = data["hidden"]
    if any(not isinstance(h, str) for h in hid) or len(set(hid)) != len(hid):
        raise ThreadDataError('"hidden" must be a list of unique ids like ["F13", "F26"].')
    known = seen
    missing = [h for h in hid if h not in known]
    if missing:
        raise ThreadDataError("hidden has ids that are not in the thread list: " + ", ".join(missing)
                              + ". Check the spelling (ids look like F13 or P03).")
    return clean


def apply_extras(results, data):
    """Merge notebook into the sampler's list. Idempotent: earlier merges are stripped first."""
    base = [{k: v for k, v in r.items() if k != "hidden"} for r in results if not r.get("extra")]
    clean = validate_extras(data, base_ids=[r["id"] for r in base])
    out = list(base)
    for t in clean:
        rgb = [int(t["hex"][i:i + 2], 16) for i in (1, 3, 5)]
        out.append({"id": t["id"], "kind": t["kind"], "name": t["name"], "label": t["label"],
                    "hex": t["hex"], "rgb": rgb, "photo": None, "xy": None, "mesh": t["mesh"],
                    "source": t["source"], "extra": True})
    hidden = set(data["hidden"])
    for r in out:
        if r["id"] in hidden:
            r["hidden"] = True
    return out


def merge_into_json(d):
    """Re-merge the notebook into thread_colors_photo.json without re-sampling photos."""
    p = Path(d) / "thread_colors_photo.json"
    results = json.loads(p.read_text())
    merged = apply_extras(results, load_extras(d))
    p.write_text(json.dumps(merged, indent=1))
    return merged


def next_id(prefix, used_ids):
    n = max([int(m.group(1)) for i in used_ids if (m := re.fullmatch(re.escape(prefix) + r"(\d+)", i))] or [0])
    return f"{prefix}{n + 1:02d}"
