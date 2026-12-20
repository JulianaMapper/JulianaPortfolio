#!/usr/bin/env python3
"""Turn one of our *_cells.json charts into a .stitchly file (Stitchly app pattern).

Format learned from Chart Studio (chartstudio.thestitchladi.com) export code, 12/11/2026:
  outer = XML plist {PatternData: <data>}
  inner = binary plist, NSKeyedArchiver archive of an SLPattern object
  layerCodes = one code per cell, row by row: "D<dmc>" (DMC310, DBLANC, DB5200) or "empty"

Usage:
  python3 stitchly_export.py CELLS.json [-o OUT.stitchly] [--blank 0 [--blank 3]]
          [--title "..."] [--credit "..."] [--no-preview]
--blank N    palette index N is bare canvas everywhere.
--outside N  palette index N is bare canvas only where it touches the chart edge (white outside a round;
             white inside the design stays stitched).
"""
import argparse, json, plistlib, uuid, zlib, struct, re, sys
from datetime import datetime, timezone
from pathlib import Path

APPLE_EPOCH = 978307200
UID = plistlib.UID
SYMBOLS = "ABCDEFGHIJKLMNPQRSTUVWXYZ123456789abcdefghijklmnopqrstuvwxyz"

# (field, kind, default) -- copied in order from Chart Studio's SLPattern template
T = [("highlightedLayerCode","null"),("currentSectionIndex","int",9223372036854775807),("initialDropCount","int",0),("inputZoomScale","real",0),("imageBrightness","real",0),("customDiamondSizeSquare","real",0),("diyKitHighlightSymbols","bool",False),("boardSize","int",30),("diyKitCentralise","bool",False),("imageExportSliderValue","real",0),("patternID","dynamic"),("wordChartBottomTop","bool",False),("exportInEnglish","bool",False),("workModeSectionSize","int",30),("showStoreDetails","bool",True),("imageData","dynamic"),("yarnGaugeStitchCount","real",0),("offsetIndexes","null"),("completedSectionIndexes","null"),("hasSelectedLettersForCodes","bool",False),("createdAppVersion","string","3.14.4"),("hasResetSymbolsForCodes","bool",True),("originalImageType","int",2),("boardConfig","int",3),("traceImagePosition","int",0),("workModeCurrentRow","int",0),("workModeCurrentColumn","int",0),("traceTilesLeft","real",0),("imageSharpness","real",0),("diyKitSingleBoardLayout","bool",False),("isCustomBrickStitchDrop","bool",False),("pdfScaleType","int",0),("traceOffsetY","real",0),("pdfName","null"),("highlightedLayerIndex","int",9223372036854775807),("imageExportShowBoards","bool",False),("editPalette","int",5),("symbolsForCodes","dynamic"),("wordChartDirectionSymbolType","int",0),("hasAddedText","bool",False),("canvasCode","string","100"),("outputZoomScale","real",1),("patternName","dynamic"),("hasPromptedFitToContents","bool",False),("orientation","int",0),("workMode","bool",False),("thickGridLineColour","int",0),("sectionMiddleCol","int",0),("detailLevel","int",2),("generatedColourCodes","dynamic"),("originalFringe","int",0),("customSizeIsWidth","bool",False),("patternSubtype","int",0),("completedShapeStitches","null"),("hideCoverImage","bool",False),("pdfBlackWhiteBackstitches","bool",False),("pdfPageIndex","int",0),("pdfColourListStyle","int",0),("imageSymbolType","int",3),("notes","dynamic"),("hasPromptedAspectRatio","bool",False),("appearanceVisibility","int",1),("sectionStartCol","int",0),("singleCellStitchType","int",0),("shouldPromptCrop","bool",False),("pdfSymbolType","int",1),("completedTileColour","int",0),("diyKitShowFooter","bool",False),("editFilterActive","bool",False),("workModeCurrentIsActive","bool",False),("fringeHeight","int",0),("sectionEndCol","int",0),("hasEdits","bool",True),("needsPointStitchCheck","int",1),("lineStitches","emptyDict"),("imageCropRect","dynamic"),("customPaperSize","string","{0, 0}"),("isLandscapeSplitImagePattern","bool",False),("gridSectionSize","int",5),("viewSize","string","{440, 956}"),("clipboardInsertRect","string","{{0, 0}, {0, 0}}"),("selectedRows","null"),("wordChartStartBead","int",0),("outputOffsetX","real",0),("gridStartPosition","int",0),("inputOffsetY","real",0),("pdfAnnotations","null"),("sectionStartRow","int",0),("cornerStitches","emptyDict"),("hasPromptedRemoveBackground","bool",True),("imageBackgroundRemoved","bool",True),("imageExportDefaultsSet","bool",False),("fabricCount","dynamic"),("autoSizeLevel","int",0),("dither","bool",False),("boardType","int",1),("svgVersion","int",0),("traceOffsetX","real",0),("splitImageProcess","bool",False),("diyKitShowGridLines","bool",False),("textPositions","emptyArray","NSMutableArray"),("thumbImageName","null"),("strandCount","int",2),("hasBeenExported","bool",False),("traceZoomScale","real",1),("pdfExportAppearance","int",2),("selectedColourCodes","dynamic"),("lassoCutCopy","bool",False),("fitToPaperSize","int",0),("traceImageData","null"),("mirrorImageExport","bool",False),("pdfPrinterType","int",1),("createdAppName","string","stitchly"),("blendingLevel","int",1),("pdfPaperSize","int",1),("sectionSpecialCodes","null"),("originalOrientation","int",0),("keepCurrentSymbols","bool",True),("originalBoardLayout","int",0),("createdDate","dynamic"),("width","dynamic"),("traceAngle","real",0),("startWithDrop","bool",False),("numberOfColours","dynamic"),("pdfData","null"),("wordChartShowEmptyBeads","int",0),("mediumBoardSize","int",0),("sectionMiddleRow","int",0),("fullScreenEditing","bool",True),("isSavedExamplePattern","bool",False),("traceTilesAbove","real",0),("eraserSize","int",3),("imageContrast","real",1),("diamondSize","int",0),("imageExportAddBorder","bool",False),("completedTileIndexes","null"),("symbolType","int",1),("diyKitPaperSize","int",1),("yarnC2CChangeDirection","bool",False),("diamondSizeSquare","int",0),("boardLayout","int",1),("pdfPageType","int",1),("imageExportAppearance","int",2),("pdfPageMargin","int",0),("pdfBlackWhiteCoverImage","bool",False),("wordChartChangeDirection","bool",False),("customDiamondSizeRound","real",0),("highlightedPointStitchID","null"),("hideGrid","bool",False),("hasResizedImage","bool",False),("inputOffsetX","real",0),("shapeStitches","emptyDict"),("showHoop","bool",False),("brushSize","int",4),("tileType","int",1),("brushMode","int",0),("workModeViewType","int",2),("backstitches","emptyArray","NSMutableArray"),("highlightedBackstitchID","null"),("clipboardLassoSelection","bool",False),("wordChartCombineRows","bool",False),("yarnTechnique","int",0),("lineStitchesOrder","emptyArray","NSArray"),("layerCodes","dynamic"),("processStage","int",4),("thickDiagonalStitches","bool",False),("pointStitches","emptyArray","NSMutableArray"),("createdOnPlatform","string","ios"),("outputOffsetY","real",0),("originalHeight","int",0),("imageCropCircular","bool",False),("pdfBackgroundColour","int",0),("thickLineStitches","bool",False),("originalWidth","int",0),("sectionCrossIndex","int",0),("pdfHideTopLayers","bool",False),("measuredLayerIndex","int",9223372036854775807),("smallBoardSize","int",0),("showNotes","bool",True),("dropCount","int",0),("imageName","null"),("selectedColumns","null"),("traceMode","bool",False),("traceImageName","null"),("pdfFooterVisibility","int",0),("hasPromptedPDFFile","bool",False),("hasEnteredName","bool",True),("hasBeenPrinted","bool",False),("autoSize","bool",True),("automaticStitchPosition","bool",False),("showWordChart","bool",False),("pdfHighlightSymbols","bool",False),("height","dynamic"),("clipboardShowTopLayers","bool",True),("patternType","int",1),("symbolsVisibility","int",2),("pdfTilesPerPage","int",1),("sectionTileIndexes","null"),("pdfAnnotationsUsePageSpace","bool",False),("generatePalette","int",5),("freehandBackstitch","bool",False),("$class","class"),("workModeMatchWordChart","bool",True),("customSize","int",0),("yarnGaugeRowCount","real",0),("needsBackstitchCheck","int",1),("replacedColourCodes","emptyDict"),("pdfTilesPerPageCustom","string","{0, 0}"),("lettersForCodes","null"),("imageSaturation","real",1),("sectionEndRow","int",0),("currentSectionPattern","null"),("yarnRowByRowChangeDirection","bool",False),("colourLimit","dynamic"),("imageCropAngle","int",0),("userColourData","null"),("traceAlpha","real",0),("wordChartLeftRight","bool",False),("normalIndexes","null"),("largeBoardSize","int",0),("pdfShowBackstitchSymbols","bool",False)]

CLASSES = {"SLPattern":["SLPattern","NSObject"],"NSMutableArray":["NSMutableArray","NSArray","NSObject"],
           "NSArray":["NSArray","NSObject"],"NSMutableDictionary":["NSMutableDictionary","NSDictionary","NSObject"],
           "NSDictionary":["NSDictionary","NSObject"],"NSMutableData":["NSMutableData","NSData","NSObject"],
           "NSDate":["NSDate","NSObject"]}


class Archive:
    def __init__(self):
        self.objects, self.strings, self.classes, self.ids = ["$null"], {}, {}, {}
    def string(self, s):
        if s not in self.strings:
            self.strings[s] = len(self.objects); self.objects.append(s)
        return UID(self.strings[s])
    def cls(self, name):
        if name not in self.classes:
            self.classes[name] = len(self.objects)
            self.objects.append({"$classname": name, "$classes": list(CLASSES[name])})
        return UID(self.classes[name])
    def alloc(self, ident=None):
        i = len(self.objects); self.objects.append(None)
        if ident: self.ids[ident] = i
        return i
    def array(self, items, klass, ident=None):
        if ident and ident in self.ids: return UID(self.ids[ident])
        i = self.alloc(ident)
        self.objects[i] = {"NS.objects": [self.string(x) for x in items], "$class": self.cls(klass)}
        return UID(i)
    def dictionary(self, pairs, klass, ident=None):
        if ident and ident in self.ids: return UID(self.ids[ident])
        i = self.alloc(ident)
        self.objects[i] = {"NS.keys": [self.string(k) for k, _ in pairs],
                           "NS.objects": [self.string(v) for _, v in pairs], "$class": self.cls(klass)}
        return UID(i)
    def data(self, b):
        i = self.alloc(); self.objects[i] = {"NS.data": b, "$class": self.cls("NSMutableData")}; return UID(i)
    def date(self, secs):
        i = self.alloc(); self.objects[i] = {"NS.time": float(secs), "$class": self.cls("NSDate")}; return UID(i)


def png(cols, rows, scale, rgbs):
    w, h = cols * scale, rows * scale
    raw = bytearray()
    for r in range(rows):
        line = bytearray([0])
        for c in range(cols):
            px = rgbs[r * cols + c]
            line += (bytes(px) + b"\xff" if px else b"\xff\xff\xff\x00") * scale
        raw += bytes(line) * scale
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(raw), 9)) + chunk(b"IEND", b"")), w, h


def dmc_code(num):
    t = str(num or "").strip()
    if re.fullmatch(r"\d{1,5}", t): return "D" + t
    if t.upper() in ("BLANC", "B5200"): return "D" + t.upper()
    return None


def build(chart, blanks=(), title=None, credit="", preview=True, outside=()):
    cols, rows, mesh = chart["nc"], chart["nr"], chart["mesh"]
    pal = chart["palette"]
    flat = [v for row in chart["cells"] for v in row]
    if outside:  # flood from the border through `outside` colors -> -1
        stack = [i for i in range(cols * rows) if (i % cols in (0, cols - 1) or i // cols in (0, rows - 1)) and flat[i] in outside]
        while stack:
            i = stack.pop()
            if flat[i] not in outside: continue
            flat[i] = -1
            r, c = divmod(i, cols)
            for rr, cc in ((r-1,c),(r+1,c),(r,c-1),(r,c+1)):
                if 0 <= rr < rows and 0 <= cc < cols: stack.append(rr * cols + cc)
    assert len(flat) == cols * rows, "cells do not match nc x nr"
    # palette index -> thread
    codes, problems = {}, []
    for i, p in enumerate(pal):
        if i in blanks: continue
        d = p.get("dmc") or {}
        code = dmc_code(d.get("num"))
        if code: codes[i] = (code, d.get("num"), d.get("dmc_name", ""), tuple(d.get("rgb") or p["rgb"]))
        elif any(v == i for v in flat): problems.append(f"palette {i} ({p.get('name')}) has no usable DMC: {d.get('num')}")
    if problems: sys.exit("Fix DMC first:\n  " + "\n  ".join(problems))
    threads, counts = {}, {}
    layer, rgbs = [], []
    for v in flat:
        if v is None or v < 0 or v in blanks:
            layer.append("empty"); rgbs.append(None); continue
        code, num, name, rgb = codes[v]
        threads.setdefault(code, (num, name, rgb)); counts[code] = counts.get(code, 0) + 1
        layer.append(code); rgbs.append(rgb)
    order = list(threads)
    if len(order) > len(SYMBOLS): sys.exit("too many threads for Stitchly symbols")
    sym = {c: SYMBOLS[i] for i, c in enumerate(order)}
    title = title or chart.get("name") or "Needlepoint chart"
    now = datetime.now(timezone.utc)
    painted = sum(counts.values())
    notes = ([credit] if credit else []) + [
        f"{cols} x {rows} stitches on {mesh} mesh. Finished design: {cols/mesh:.2f} x {rows/mesh:.2f} inches.",
        f"{painted:,} painted squares, {cols*rows-painted:,} blank canvas squares."]
    notes += [f"{sym[c]}: DMC {threads[c][0]} {threads[c][1]} - {counts[c]:,} stitches" for c in order]

    img, iw, ih = (None, 0, 0)
    if preview:
        scale = max(1, min(10, int((1.5e6 / (cols * rows)) ** 0.5)))
        img, iw, ih = png(cols, rows, scale, rgbs)

    a = Archive(); root_i = a.alloc("root"); root = {}
    dyn = {
        "patternID": lambda: a.string(str(uuid.uuid4()).upper()),
        "imageData": lambda: a.data(img) if img else UID(0),
        "symbolsForCodes": lambda: a.dictionary([(c, sym[c]) for c in order], "NSMutableDictionary"),
        "patternName": lambda: a.string(title),
        "generatedColourCodes": lambda: a.array(order, "NSMutableArray", "colour-codes"),
        "selectedColourCodes": lambda: a.array(order, "NSMutableArray", "colour-codes"),
        "fabricCount": lambda: mesh if float(mesh).is_integer() else float(mesh),
        "notes": lambda: a.string("\n".join(notes)),
        "imageCropRect": lambda: a.string(f"{{{{0, 0}}, {{{iw}, {ih}}}}}"),
        "createdDate": lambda: a.date(now.timestamp() - APPLE_EPOCH),
        "width": lambda: cols, "height": lambda: rows,
        "numberOfColours": lambda: len(order), "colourLimit": lambda: len(order),
        "layerCodes": lambda: a.array(layer, "NSMutableArray"),
    }
    for f in T:
        name, kind = f[0], f[1]
        if kind == "null": root[name] = UID(0)
        elif kind in ("bool", "int"): root[name] = f[2]
        elif kind == "real": root[name] = float(f[2])
        elif kind == "string": root[name] = a.string(f[2])
        elif kind == "emptyDict": root[name] = a.dictionary([], "NSDictionary", "shared-empty-dictionary")
        elif kind == "emptyArray": root[name] = a.array([], f[2])
        elif kind == "class": root["$class"] = a.cls("SLPattern")
        else: root[name] = dyn[name]()
    a.objects[root_i] = root
    arch = {"$version": 100000, "$archiver": "NSKeyedArchiver", "$top": {"root": UID(root_i)}, "$objects": a.objects}
    inner = plistlib.dumps(arch, fmt=plistlib.FMT_BINARY, sort_keys=False)
    outer = plistlib.dumps({"PatternData": inner}, fmt=plistlib.FMT_XML)
    summary = {"title": title, "cols": cols, "rows": rows, "mesh": mesh, "threads": [(sym[c], threads[c][0], threads[c][1], counts[c]) for c in order],
               "blank": cols * rows - painted}
    return outer, summary


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cells"); ap.add_argument("-o", "--out")
    ap.add_argument("--blank", type=int, action="append", default=[])
    ap.add_argument("--outside", type=int, action="append", default=[])
    ap.add_argument("--title"); ap.add_argument("--credit", default="")
    ap.add_argument("--no-preview", action="store_true")
    a = ap.parse_args()
    chart = json.load(open(a.cells))
    data, s = build(chart, set(a.blank), a.title, a.credit, not a.no_preview, set(a.outside))
    out = Path(a.out) if a.out else Path(a.cells).with_name(re.sub(r"[^\w\- ]", "-", s["title"]) + f"-{s['mesh']}mesh.stitchly")
    out.write_bytes(data)
    print(out); print(json.dumps(s, indent=1))

if __name__ == "__main__":
    main()
