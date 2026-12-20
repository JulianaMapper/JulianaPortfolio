"""Print a sublimation transfer at EXACT size, no print dialog, no scaling.

    np print pumpkin-pie                 # a design's transfer (designs/<slug>/transfer/)
    np print ndlpt_truck                 # a gang sheet (gang/<name>/)
    np print pumpkin-pie --dry-run       # build the PDF, don't print
    np print pumpkin-pie --color profile # Hiipoo color profile through the Epson driver (see below)
    (underneath: ~/.venvs/needlepoint/bin/python3 -m tools.print_transfer NAME_OR_PNG [--dry-run] [--color ...])

Why: Preview defaults images to "Scale to Fit" (97% on the Epson), which shrinks the sheet
and breaks the 1:1 pinhole registration. This wraps the PNG in a Letter-size PDF page at the
file's own DPI and sends it with lp + print-scaling=none, so it can only print at 100%.
When the maker says "print", run this (the maker, 2026-09-28).

Color (2026-10-24): three pressed canvases came out dark with weak yellow (grays purple, gold rusty) on a clean nozzle
check. The default AirPrint queue lets the Epson convert colors as if it held Epson ink and has no way to turn that off.
--color profile converts the sheet to the Hiipoo ink + Hiipoo paper + ET-2800 profile (relative colorimetric + black
point compensation; never absolute, it grays the whites) and sends it to the Epson-driver queue with "Color Settings:
Off (No Color Adjustment)", so the colors are converted once. --color epson = the Epson driver's own color (no profile).
Default stays "airprint" (the old path) until the fabric test sheet (Needlepoint/calibration/) shows which is right.
"""
import argparse
import subprocess
import sys
from pathlib import Path

from PIL import Image

from tools import paths

PRINTER = paths.kit_config().get("printer", "EPSON_ET_2800_Series")   # your sublimation printer queue (kit-config.json)
EPSON_PPD_MARK = "EPIJ_CMat"               # an option only the Epson driver's PPD has
PROFILE = paths.media_root() / paths.kit_config().get("color_profile", "calibration/profiles/Hiipoo ink & Hiipoo Paper & Epson ET-2800.icc")
PAGE_IN = (8.5, 11.0)
# Epson driver options (from its PPD): US Letter, Standard (not borderless), Advanced mode, High Quality.
EPSON_BASE = ["EPIJ_Size=4", "EPIJ_PSrc=2", "EPIJ_Mode=3", "EPIJ_Qual=306", "EPIJ_Hori=0"]
EPSON_MEDIA = "EPIJ_Medi=12"               # Premium Presentation Paper Matte, the usual pick in sublimation guides


def epson_queue():
    """The CUPS queue that uses Epson's own ET-2800 driver (not AirPrint), or None."""
    out = subprocess.run(["lpstat", "-p"], capture_output=True, text=True).stdout
    for line in out.splitlines():
        parts = line.split()
        if len(parts) > 1 and parts[0] == "printer" and "2800" in parts[1]:
            opts = subprocess.run(["lpoptions", "-p", parts[1], "-l"], capture_output=True, text=True).stdout
            if EPSON_PPD_MARK in opts:
                return parts[1]
    return None


def to_profile(im):
    """sRGB -> Hiipoo device RGB (relative colorimetric + black point compensation)."""
    from PIL import ImageCms
    if not PROFILE.is_file():
        sys.exit(f"ABORT: color profile missing: {PROFILE}")
    t = ImageCms.buildTransform(ImageCms.createProfile("sRGB"), ImageCms.getOpenProfile(str(PROFILE)), "RGB", "RGB",
                                renderingIntent=ImageCms.Intent.RELATIVE_COLORIMETRIC,
                                flags=ImageCms.Flags.BLACKPOINTCOMPENSATION)
    return ImageCms.applyTransform(im.convert("RGB"), t)


def pick(arg):
    p = Path(arg).expanduser()
    if p.suffix.lower() == ".png" and p.exists():
        return p.resolve()
    try:
        return paths.find_printable(arg)
    except paths.PathsError as e:
        sys.exit(f"ABORT: {e}")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("name", help="a design (its transfer), a gang sheet name, or a path to a _transfer.png")
    ap.add_argument("--dry-run", action="store_true", help="build the PDF but don't send it")
    ap.add_argument("--color", choices=("airprint", "profile", "epson"), default="airprint",
                    help="airprint = old path; profile = Hiipoo profile + Epson driver, no color adjustment; "
                         "epson = Epson driver's own color")
    ap.add_argument("--printer", default=PRINTER,
                    help=f"CUPS queue (default {PRINTER}); direct printing uses a regular-ink printer, e.g. HP_ENVY_5000_series")
    a = ap.parse_args(argv)
    if a.printer != PRINTER and a.color != "airprint":
        sys.exit("ABORT: --color profile/epson are for the ET-2800 sublimation queue only")

    png = pick(a.name)
    im = Image.open(png)
    dpi = im.info.get("dpi")
    if not dpi:
        sys.exit(f"ABORT: {png.name} has no DPI metadata; rebuild it with `np transfer`")
    dpi = round(dpi[0])
    size_in = (im.width / dpi, im.height / dpi)
    if any(abs(s - p) > 0.01 for s, p in zip(size_in, PAGE_IN)):
        sys.exit(f"ABORT: {png.name} is {size_in[0]:.2f}x{size_in[1]:.2f} in, not 8.5x11; "
                 "it would not print 1:1")

    pdf = png.with_name(png.stem + ("_print.pdf" if a.color == "airprint" else f"_print_{a.color}.pdf"))
    (to_profile(im) if a.color == "profile" else im.convert("RGB")).save(pdf, "PDF", resolution=dpi)
    print(f"transfer : {png.name}  ({im.width}x{im.height} @ {dpi} DPI = 8.5x11 in)")
    print(f"color    : {a.color}" + (f"  ({PROFILE.name})" if a.color == "profile" else ""))
    print(f"pdf      : {pdf.name}")

    common = ["-o", "media=Letter", "-o", "print-scaling=none", "-o", "fit-to-page=false"]
    if a.color == "airprint":
        cmd = ["lp", "-d", a.printer, *common, "-o", "cupsPrintQuality=High", "-o", "ColorModel=RGB"]
    else:
        q = epson_queue()
        if not q:
            sys.exit("ABORT: no ET-2800 queue uses Epson's own driver yet. Add the printer in System Settings > "
                     "Printers & Scanners and pick the EPSON ET-2800 Series driver (not AirPrint).")
        cmat = "EPIJ_CMat=3" if a.color == "profile" else "EPIJ_CMat=0"
        cmd = ["lp", "-d", q, *common, *sum((["-o", o] for o in EPSON_BASE + [EPSON_MEDIA, cmat]), [])]
    cmd += ["-t", png.stem, str(pdf)]
    if a.dry_run:
        print("dry run  : " + " ".join(cmd))
        return
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        sys.exit(f"ABORT: lp failed: {r.stderr.strip()}")
    print(f"sent     : {r.stdout.strip()}")
    print("check    : measure ring-to-ring on the print vs dot-to-dot on the canvas; they must match")


if __name__ == "__main__":
    main()
