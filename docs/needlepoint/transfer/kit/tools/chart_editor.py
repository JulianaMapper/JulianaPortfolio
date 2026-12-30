#!/usr/bin/env python3
# Credit: the in-browser, no-server editing model (undo, zoom, a draft autosaved in the browser) is likely inspired by The Stitch Ladi's Chart Studio (https://chartstudio.thestitchladi.com/), studied 2026-09-15. Ideas only; no code was copied.
# Credit (2026-10-10): the review step (every suggested change shown as ORIGINAL / CURRENT chart / PROPOSED result with
# Apply / Keep / Try another color / Skip and "12 of 31 reviewed"), the ghost overlay of the original artwork, and the
# guides (5/10-stitch lines, row/column numbers, center lines, design edge, selected-cell readout) are inspired by
# The Stitch Ladi's Chart Studio. Ideas only; we never saw or copied her code. The checks themselves live in
# needlepoint_check.py and every proposal there is measured against the source pixels (CLAUDE.md, THE RULE).
"""
chart_editor.py -- "Stitch Studio": interactive HTML cell editor + Needlepoint Check review for
chart_resample.py's <name>_cells.json export. One self-contained local HTML file (JSON, the original
artwork and the check findings embedded inline; no server, no external CDN), opened in the default browser.

Round trip:
    1. chart_resample.py ... --out-dir X        -> X/<name>_cells.json  (+ source geometry)
                                                   X/<name>_check.json  (automatic Needlepoint Check)
    2. chart_editor.py X/<name>_cells.json       -> X/<name>_editor.html (opens it)
         - Review tab: each finding shows ORIGINAL | CURRENT | PROPOSED. Nothing changes until you click Apply
           (a normal undoable edit). Keep as is / Try another color / Skip.
         - View tab: ghost of the original art at adjustable opacity, 5/10-stitch guides, row/col numbers.
    3. select cells, paint, "Download edited cells JSON" in the browser ->
       ~/Downloads/<name>_<nc>x<nr>_<YYYY-MM-DD>_<HHMM>_cells_edited.json (2026-10-10: the grid size and time are in the name,
       so two sizes of one design and repeat downloads never collide; the JSON also carries `edited_at` and `editor_source`)
    4. tell Claude "apply my edits" -> `np apply-edits <design>`: files the version in edits/<tag>/, saves the before copy,
       runs chart_resample --from-cells (the transfer design .npy), counts what changed, opens the post-edit check

2026-10-10 additions: Review shows the "Lettering at risk" check with one-click fixes (thicken to 2 stitches / drop the lettering);
the Threads tab lists every thread (swatch, DMC number + name from dmc_match.py, stitch count) with SWAP (replace a color everywhere
with a chosen DMC thread, your stash.json threads first when that file exists in the media threads/ folder, nearest matches first) and PIN
(keep this color on a re-run). Swaps and pins are undoable with the normal undo, autosave with the edits, and travel in the downloaded
cells JSON (palette[i].pinned + top-level `pins`); image_to_chart.py --pin-from reads them back.

Usage:
    ~/.venvs/needlepoint/bin/python3 -m tools.chart_editor "E_House_cells.json"
    ~/.venvs/needlepoint/bin/python3 -m tools.chart_editor "E_House_cells.json" --no-open
    # ALWAYS regenerate the page from the current chart_editor.py right before she edits (an old page lacks autosave and the new download name)
    # an older JSON without recorded geometry (see needlepoint_check.py):
    ~/.venvs/needlepoint/bin/python3 -m tools.chart_editor X_cells.json --source "X.jpeg" --box L,T,R,B
"""
import sys
import re
import json
import base64
import argparse
import subprocess
from io import BytesIO
from pathlib import Path

from tools import paths

HTML_TEMPLATE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>__PAGE_TITLE__ -- Stitch Studio</title>
<style>
  :root {
    --bg: #f4f3ef;
    --panel: #ffffff;
    --border: #d8d5cc;
    --text: #2a2a26;
    --muted: #6b685f;
    --accent: #2266ee;
    --danger: #b3261e;
    --armed: #fff3c4;
    --ok: #1f8a4c;
    --keep: #2266ee;
    --skip: #c28a00;
    --focus: #e5173f;
  }
  * { box-sizing: border-box; }
  html, body {
    margin: 0; padding: 0;
    background: var(--bg);
    color: var(--text);
    font: 14px/1.4 -apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif;
    height: 100%;
  }
  #app { display: flex; height: 100vh; overflow: hidden; }
  #canvasArea { flex: 1 1 auto; position: relative; min-width: 0; }
  #canvasWrap {
    position: absolute; inset: 0 0 28px 0;
    overflow: auto;
    background: #e9e7e0;
    padding: 12px;
  }
  #chart {
    display: block;
    background: #f4f3ef;
    box-shadow: 0 1px 4px rgba(0,0,0,0.25);
    cursor: crosshair;
  }
  #statusBar {
    position: absolute; left: 0; right: 0; bottom: 0; height: 28px;
    background: #2a2a26; color: #f0eee6;
    font-size: 12.5px; display: flex; align-items: center; gap: 10px;
    padding: 0 12px; white-space: nowrap; overflow: hidden;
  }
  #zoomFloat { position: absolute; right: 22px; bottom: 44px; display: flex; gap: 4px; }
  #zoomFloat button { min-width: 44px; min-height: 44px; font-weight: 700; font-size: 16px; background: #fff; box-shadow: 0 1px 5px rgba(0,0,0,.3); }
  :focus-visible { outline: 3px solid #2266ee; outline-offset: 2px; }
  #statusBar .sw { width: 14px; height: 14px; border: 1px solid #fff8; border-radius: 3px; flex: 0 0 auto; }
  #statusBar .dim { color: #b9b6aa; }
  #sidebar {
    flex: 0 0 352px; max-width: 352px;
    background: var(--panel);
    border-left: 1px solid var(--border);
    display: flex; flex-direction: column;
    min-height: 0;
  }
  #sideHead { padding: 12px 14px 0 14px; }
  #sideBody { overflow-y: auto; padding: 10px 14px 16px 14px; flex: 1 1 auto; min-height: 0;
    display: flex; flex-direction: column; gap: 14px; }
  h1 { font-size: 15px; margin: 0 0 2px 0; }
  .meta { color: var(--muted); font-size: 12px; margin-bottom: 6px; }
  .tabs { display: flex; gap: 4px; border-bottom: 1px solid var(--border); margin: 6px -14px 0 -14px; padding: 0 14px; }
  .tab { border: 1px solid transparent; border-bottom: none; background: transparent; border-radius: 6px 6px 0 0;
    padding: 6px 12px; font-weight: 600; color: var(--muted); cursor: pointer; }
  .tab.active { background: #fff; color: var(--text); border-color: var(--border); margin-bottom: -1px; }
  .tab .badge { background: var(--focus); color: #fff; border-radius: 9px; font-size: 11px; padding: 0 6px; margin-left: 4px; }
  .pane { display: none; flex-direction: column; gap: 14px; }
  .pane.active { display: flex; }
  section { border-top: 1px solid var(--border); padding-top: 10px; }
  .pane > section:first-child { border-top: none; padding-top: 0; }
  section h2 { font-size: 11px; text-transform: uppercase; letter-spacing: 0.04em; color: var(--muted); margin: 0 0 8px 0; }
  button {
    font: inherit; background: #f0efe9; border: 1px solid var(--border); border-radius: 6px;
    padding: 6px 10px; cursor: pointer; color: var(--text);
  }
  button:hover:not(:disabled) { background: #e4e2d9; }
  button:disabled { opacity: 0.4; cursor: default; }
  button.primary { background: var(--accent); color: #fff; border-color: var(--accent); }
  button.primary:hover:not(:disabled) { background: #1c56cc; }
  button.danger { color: var(--danger); }
  .row { display: flex; gap: 6px; flex-wrap: wrap; }
  .zoomrow { display: flex; align-items: center; gap: 8px; }
  #wordsBox label:not(.chk) { display: block; margin: 8px 0 3px; font-size: 13px; font-weight: 600; }
  #wordsBox textarea, #wordsBox select { width: 100%; box-sizing: border-box; min-height: 38px; padding: 7px 9px; border: 1px solid #8a877c; border-radius: 7px; background: #fff; color: inherit; font: 15px/1.35 inherit; font-family: inherit; }
  #wMsg { margin: 8px 0 4px; font-size: 14px; font-weight: 600; } #wMove [data-dr] { min-width: 40px; }
  #zoomLabel { font-variant-numeric: tabular-nums; color: var(--muted); min-width: 5.5em; }
  .swatch-row { display: flex; align-items: center; gap: 8px; padding: 5px 6px; border-radius: 6px; cursor: pointer; border: 1px solid transparent; }
  .swatch-row:hover { background: #f0efe9; }
  #brushBanner { display: none; padding: 8px 10px; border-radius: 6px; background: var(--armed); border: 1px solid #e0c860; font-weight: 600; }
  #brushBanner .bsw { display: inline-block; width: 14px; height: 14px; border: 1px solid #555; vertical-align: -2px; margin-right: 6px; }
  #autosaveNote { display: none; font-size: 12px; color: var(--muted); margin-top: 6px; }
  .swatch-row.armed { background: var(--armed); border-color: #e0c860; }
  .swatch { width: 22px; height: 22px; border-radius: 4px; border: 1px solid rgba(0,0,0,0.25); flex: 0 0 auto; }
  .swatch-label { display: flex; align-items: baseline; gap: 6px; flex: 1 1 auto; min-width: 0; font-size: 12.5px; }
  .swatch-name { flex: 1 1 auto; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .swatch-hotkey { font-size: 10px; color: var(--muted); border: 1px solid var(--border); border-radius: 3px; padding: 0 4px; }
  .swatch-count { font-variant-numeric: tabular-nums; color: var(--muted); font-size: 11.5px; min-width: 3.5em; text-align: right; }
  #selCount, #dirtyCount { font-weight: 600; }
  #dirtyBanner { display: none; background: #fff3c4; border: 1px solid #e0c860; border-radius: 6px; padding: 6px 8px; font-size: 12px; }
  #cmdBox { background: #2a2a26; color: #e8e6de; border-radius: 6px; padding: 8px; font: 11px/1.5 ui-monospace, SFMono-Regular, Menlo, monospace; word-break: break-all; user-select: all; }
  .help { font-size: 11.5px; color: var(--muted); }
  .help kbd { background: #f0efe9; border: 1px solid var(--border); border-radius: 3px; padding: 0 4px; font-family: inherit; }

  /* ---- review ---- */
  #progressText { font-weight: 600; }
  #progressBar { height: 8px; background: #e8e6de; border-radius: 4px; overflow: hidden; margin: 6px 0 4px 0; }
  #progressFill { height: 100%; width: 0; background: var(--ok); transition: width .2s; }
  .geomNote { font-size: 11.5px; color: var(--muted); }
  .geomNote.warn { color: #8a5a00; background: #fff6dc; border: 1px solid #e8d08a; border-radius: 6px; padding: 5px 7px; }
  #reviewCard { border: 1px solid var(--border); border-radius: 8px; padding: 10px; background: #fbfaf7; }
  #reviewCard .ctitle { font-size: 11px; text-transform: uppercase; letter-spacing: .04em; color: var(--muted); }
  #reviewCard .cmsg { font-size: 13px; margin: 4px 0 8px 0; }
  #reviewCard .cstate { font-size: 11.5px; font-weight: 600; margin-top: 4px; }
  .minis { display: flex; gap: 6px; align-items: flex-end; }
  .mini { flex: 1 1 0; min-width: 0; text-align: center; }
  .mini canvas { display: block; margin: 0 auto; background: #fff; border: 1px solid #bdb9ad; max-width: 100%; }
  .mini .lbl { font-size: 10.5px; font-weight: 700; letter-spacing: .04em; color: var(--muted); margin-bottom: 3px; }
  .mini.prop .lbl { color: var(--ok); }
  .evid { font: 11px/1.45 ui-monospace, SFMono-Regular, Menlo, monospace; color: #55524a; margin: 8px 0 0 0; word-break: break-word; }
  .cbtns { display: flex; gap: 6px; flex-wrap: wrap; margin-top: 10px; }
  .cbtns button { padding: 5px 7px; font-size: 12.5px; }
  #altStrip { display: none; flex-wrap: wrap; gap: 5px; margin-top: 8px; }
  #altStrip .asw { width: 26px; height: 26px; border-radius: 5px; border: 2px solid rgba(0,0,0,.25); cursor: pointer; }
  #altStrip .asw:hover { border-color: var(--accent); transform: scale(1.1); }
  .navrow { display: flex; gap: 6px; margin-top: 8px; align-items: center; }
  .navrow .grow { flex: 1; }
  details.grp { border: 1px solid var(--border); border-radius: 6px; background: #fff; }
  details.grp > summary { cursor: pointer; padding: 6px 8px; font-weight: 600; font-size: 12.5px; list-style: none; display: flex; gap: 6px; align-items: center; }
  details.grp > summary::-webkit-details-marker { display: none; }
  details.grp > summary::before { content: "\25B8"; color: var(--muted); }
  details.grp[open] > summary::before { content: "\25BE"; }
  details.grp .gcount { margin-left: auto; font-weight: 400; color: var(--muted); font-size: 11.5px; font-variant-numeric: tabular-nums; }
  .fitem { display: flex; align-items: center; gap: 6px; padding: 4px 8px; border-top: 1px solid #eeece5; cursor: pointer; font-size: 12px; }
  .fitem:hover { background: #f4f3ee; }
  .fitem.cur { background: #fde8ec; }
  .fitem .dot { width: 9px; height: 9px; border-radius: 50%; background: #c9c6bb; flex: 0 0 auto; }
  .fitem.applied .dot { background: var(--ok); }
  .fitem.kept .dot { background: var(--keep); }
  .fitem.skipped .dot { background: var(--skip); }
  .fitem .loc { font-variant-numeric: tabular-nums; flex: 1 1 auto; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .fitem .chg { display: flex; align-items: center; gap: 2px; flex: 0 0 auto; }
  .fitem .chg i { width: 11px; height: 11px; border: 1px solid rgba(0,0,0,.3); border-radius: 2px; display: inline-block; }
  .fitem .chg b { font-size: 10px; color: var(--muted); font-weight: 400; }
  .fitem.fine .loc { color: var(--muted); }

  .tierhead { font-weight: 700; font-size: 13px; display: flex; gap: 8px; align-items: center; }
  .tierhead.rec { color: var(--focus); }
  .tcount { background: #ece9df; color: var(--text); border-radius: 9px; padding: 0 7px; font-size: 11.5px; font-weight: 600; }
  details.tier2 { border: 1px dashed #c9c5b8; border-radius: 8px; background: #fbfaf7; }
  details.tier2 > summary { cursor: pointer; padding: 7px 9px; list-style: none; display: flex; flex-direction: column; font-weight: 700; font-size: 12.5px; }
  details.tier2 > summary::-webkit-details-marker { display: none; }
  details.tier2 > summary .tsub { font-weight: 400; font-size: 11.5px; color: var(--muted); }
  details.tier2 .tier2body { padding: 0 8px 8px 8px; display: flex; flex-direction: column; gap: 6px; }
  .chips, #chips { display: flex; gap: 6px; flex-wrap: wrap; margin: 0 0 8px 0; }
  .chip { display: flex; gap: 7px; align-items: center; border: 1px solid var(--border); background: #fff; border-radius: 7px; padding: 4px 8px; font-size: 12px; line-height: 1.25; }
  .chip i { width: 22px; height: 22px; border-radius: 4px; border: 1px solid rgba(0,0,0,.3); flex: 0 0 auto; }
  .chip small { color: var(--muted); font-size: 11px; }
  .verdict { border: 1px solid var(--border); border-radius: 7px; padding: 6px 9px; margin: 0 0 8px 0; background: #fff; }
  .verdict.keep { border-left: 4px solid var(--keep); }
  .verdict.change { border-left: 4px solid var(--focus); }
  .verdict .vk { font-size: 10.5px; letter-spacing: .05em; color: var(--muted); font-weight: 700; }
  .verdict .vt { font-weight: 700; font-size: 13px; }
  .verdict .vr { font-size: 11.5px; color: var(--muted); }
  .mergebox { margin-top: 10px; border-top: 1px solid var(--border); padding-top: 8px; }
  .mergebox h3 { margin: 0 0 2px 0; font-size: 13px; }
  .mergebox .mrow { display: flex; flex-direction: column; gap: 5px; margin-top: 5px; }
  .mergebox .mrow button { text-align: left; font-size: 12px; padding: 5px 8px; }
  #previewBar { margin-top: 8px; background: #fff4e0; border: 1px solid #e8c27a; border-radius: 7px; padding: 7px 9px; font-size: 12px; }
  label.chk { display: flex; align-items: center; gap: 7px; font-size: 12.5px; padding: 2px 0; cursor: pointer; }
  label.chk input { width: 24px; height: 24px; margin: 0; flex: 0 0 auto; }
  input[type=range] { width: 100%; min-height: 24px; }
  /* ---- threads (swap / pin) ---- */
  .colorline { font-size: 12.5px; background: #eef6ee; border: 1px solid #b9d8b9; border-radius: 6px; padding: 6px 8px; margin-bottom: 8px; }
  .th-row { display: flex; align-items: center; gap: 8px; padding: 6px 4px; border-top: 1px solid #eeece5; }
  .th-row:first-child { border-top: none; }
  .th-row .swatch { width: 26px; height: 26px; }
  .th-row.pinned .swatch { outline: 2px solid var(--focus); outline-offset: 1px; }
  .th-info { flex: 1 1 auto; min-width: 0; font-size: 12.5px; line-height: 1.25; }
  .th-info b { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .th-info small { color: var(--muted); font-size: 11px; }
  .th-count { font-variant-numeric: tabular-nums; color: var(--muted); font-size: 11.5px; min-width: 3.6em; text-align: right; white-space: nowrap; }
  .th-btns { display: flex; gap: 4px; flex: 0 0 auto; }
  .th-btns button { padding: 3px 7px; font-size: 12px; }
  .th-btns button.on { background: var(--focus); color: #fff; border-color: var(--focus); }
  .th-swap { border: 1px solid var(--border); border-radius: 8px; background: #fbfaf7; padding: 8px; margin: 2px 0 8px 0; }
  .th-swap input[type=search] { width: 100%; font: inherit; padding: 6px 8px; border: 1px solid var(--border); border-radius: 6px; }
  .th-list { max-height: 260px; overflow-y: auto; margin-top: 6px; border: 1px solid var(--border); border-radius: 6px; background: #fff; }
  .th-list .grph { position: sticky; top: 0; background: #f0efe9; font-size: 11px; font-weight: 700; letter-spacing: .04em; color: var(--muted); padding: 3px 8px; }
  .th-opt { display: flex; align-items: center; gap: 8px; padding: 4px 8px; cursor: pointer; font-size: 12.5px; border-top: 1px solid #f0eee7; }
  .th-opt:hover { background: #e9f0ff; }
  .th-opt i { width: 18px; height: 18px; border-radius: 3px; border: 1px solid rgba(0,0,0,.3); flex: 0 0 auto; }
  .th-opt .n { flex: 1 1 auto; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .th-opt .de { color: var(--muted); font-size: 11px; font-variant-numeric: tabular-nums; }
  .th-opt.out { color: var(--muted); }
  .fixbtn { text-align: left; }
  .fixbtn small { display: block; font-weight: 400; color: var(--muted); font-size: 11px; }
</style>
</head>
<body>
<div id="app">
  <div id="canvasArea" role="main" aria-label="Chart">
    <div id="canvasWrap"><canvas id="chart" tabindex="0" role="application" aria-label="Stitch chart. Arrow keys move from square to square; Enter paints with the loaded color, or selects the square."></canvas></div>
    <div id="zoomFloat"><button id="zfOut" aria-label="Zoom out">&minus;</button><button id="zfFit">Fit</button><button id="zfIn" aria-label="Zoom in">+</button></div>
    <div id="statusBar" role="status"><span class="dim">Point at a square, or tap it, to see its row, column and color.</span></div>
  </div>
  <div id="sidebar" role="complementary" aria-label="Chart tools">
    <div id="sideHead">
      <h1 id="titleText">__PAGE_TITLE__</h1>
      <div class="meta" id="metaText"></div>
      <div class="tabs">
        <button class="tab" data-tab="review" id="tabReview">Review<span class="badge" id="tabBadge" style="display:none"></span></button>
        <button class="tab" data-tab="edit">Edit</button>
        <button class="tab" data-tab="threads">Threads</button>
        <button class="tab" data-tab="view">View</button>
      </div>
    </div>
    <div id="sideBody">

      <!-- ================= REVIEW ================= -->
      <div class="pane" id="pane-review">
        <section id="reviewEmpty" style="display:none">
          <h2>Needlepoint Check</h2>
          <div class="help" id="emptyMsg"></div>
        </section>
        <section id="reviewMain">
          <h2>Needlepoint Check <span style="text-transform:none;letter-spacing:0">(compares the chart to your picture; nothing changes until you click Apply)</span></h2>
          <div id="progressText"></div>
          <div id="progressBar"><div id="progressFill"></div></div>
          <div class="help" id="tierNote" style="margin-top:2px"></div>
          <div class="geomNote" id="geomNote" style="margin-top:6px"></div>
          <div id="reviewCard" style="margin-top:10px">
            <div class="ctitle" id="cardTitle"></div>
            <div class="cmsg" id="cardMsg"></div>
            <div id="chips"></div>
            <div id="verdictBox" class="verdict"></div>
            <div class="minis">
              <div class="mini"><div class="lbl">ORIGINAL</div><canvas id="miniOrig"></canvas></div>
              <div class="mini"><div class="lbl">CURRENT</div><canvas id="miniCur"></canvas></div>
              <div class="mini prop"><div class="lbl">PROPOSED</div><canvas id="miniProp"></canvas></div>
            </div>
            <div class="evid" id="cardEvid"></div>
            <div class="cstate" id="cardState"></div>
            <div class="cbtns" id="cardBtns">
              <button class="primary" id="applyBtn">Apply</button>
              <button id="keepBtn">Keep as is</button>
              <button id="altBtn">Try another color</button>
              <button id="skipBtn">Skip</button>
            </div>
            <div id="altStrip"></div>
            <div id="mergeBox" class="mergebox" style="display:none"></div>
            <div id="fixBox" class="mergebox" style="display:none"></div>
            <div id="previewBar" style="display:none"><span id="previewText"></span>
              <div class="row" style="margin-top:6px"><button class="primary" id="previewApply">Apply this merge</button><button id="previewCancel">Cancel preview</button></div></div>
            <div class="navrow">
              <button id="prevBtn" title="previous ( [ )">&larr; Prev</button>
              <button id="nextBtn" title="next ( ] )">Next &rarr;</button>
              <span class="grow"></span>
              <button id="nextPendingBtn">Next unreviewed</button>
            </div>
          </div>
        </section>
        <section id="listSection">
          <h2>Everything it checked</h2>
          <div id="findList" style="display:flex;flex-direction:column;gap:6px"></div>
        </section>
      </div>

      <!-- ================= EDIT ================= -->
      <div class="pane" id="pane-edit">
        <div id="brushBanner"></div>
        <section>
          <h2>Selection (<span id="selCount">0</span> squares)</h2>
          <div class="row"><button id="selSameBoxBtn">Select same color in box</button></div>
          <div class="row" style="margin-top:6px;"><button id="selSameAllBtn">Select all of this color (whole chart)</button></div>
          <div class="help" style="margin-top:6px;">
            Click = select one square &middot; drag = rectangle select &middot;
            <kbd>Shift</kbd>+click/drag = add to selection &middot; <kbd>Esc</kbd> clears
          </div>
          <div class="help" style="margin-top:6px;">
            <b>Eyedropper:</b> right-click (two-finger click) any square to pick up its
            color (paints the selection too, if one is active). The color STAYS loaded as a
            <b>brush</b>: every click / drag then paints with it. <kbd>Esc</kbd> puts the
            brush down and goes back to selecting.
          </div>
        </section>
        <section>
          <h2>DMC colors</h2>
          <div class="help" style="margin-bottom:6px">Click a color, then click or drag on the chart to paint with it.</div>
          <div id="palette"></div>
          <button id="addDmcBtn" style="margin-top:8px;width:100%;padding:9px" aria-expanded="false">+ Add a DMC color</button>
          <div id="addDmc" class="th-swap" style="display:none;margin-top:8px">
            <input type="search" id="addSearch" placeholder="DMC number or name (e.g. 321, pink)" aria-label="Search DMC colors">
            <div class="th-list" id="addList"></div>
          </div>
        </section>
        <section id="wordsBox">
          <h2>Add words</h2>
          <label for="wText">Your words</label>
          <textarea id="wText" rows="2" placeholder="Type here. Press Enter for a new line."></textarea>
          <label for="wFont">Font (the number is how many stitches tall)</label>
          <select id="wFont"></select>
          <label for="wColor">Thread color</label>
          <select id="wColor"></select>
          <div class="help">For another color, use <b>+ Add a DMC color</b> above first.</div>
          <label class="chk" id="wClearRow"><input type="checkbox" id="wClear" checked> Clear one stitch around the letters</label>
          <div id="wMsg" role="status"></div>
          <div id="wMove" style="display:none">
            <div class="help">Click or drag on the chart to move the words, or use the arrows.</div>
            <div class="row" style="margin-top:6px"><button data-dr="0" data-dc="-1" aria-label="Move words left">&larr;</button><button data-dr="-1" data-dc="0" aria-label="Move words up">&uarr;</button><button data-dr="1" data-dc="0" aria-label="Move words down">&darr;</button><button data-dr="0" data-dc="1" aria-label="Move words right">&rarr;</button><button id="wCenter">Center</button></div>
            <div class="row" style="margin-top:6px"><button class="primary" id="wPlace">Add to the chart</button><button id="wCancel">Cancel</button></div>
          </div>
          <details class="help" style="margin-top:8px"><summary>Font credits</summary>Redrawn in stitches from Google Fonts, under the SIL Open Font License: <span id="wCredit"></span>. Mini 5 is original.</details>
        </section>
        <section>
          <h2>Edit history</h2>
          <div class="row">
            <button id="undoBtn" disabled>Undo (Ctrl+Z)</button>
            <button id="redoBtn" disabled>Redo (Shift+Ctrl+Z)</button>
          </div>
          <div class="row" style="margin-top:6px;"><button class="danger" id="resetBtn">Reset all</button></div>
        </section>
        <section>
          <h2>Save</h2>
          <div id="dirtyBanner"><span id="dirtyCount">0</span> square(s) changed from original<span id="dirtyThreads"></span></div>
          <div id="autosaveNote">Autosaved in this browser (edits and review progress) -- a reload keeps them.</div>
          <div class="row" style="margin-top:8px;"><button class="primary" id="downloadBtn">Download edited cells JSON</button></div>
          <div class="help" id="saveHelp" style="margin-top:8px;">Then tell Claude: <b>apply my edits</b>. (It runs this; it files a numbered version, keeps a before copy, exports, counts what changed and opens the check.)</div>
          <div id="cmdBox"></div>
          <div class="row" style="margin-top:6px;"><button id="copyCmdBtn">Copy command</button></div>
        </section>
        <section>
          <h2>Hotkeys</h2>
          <div class="help">
            <kbd>1</kbd>-<kbd>9</kbd>, <kbd>a</kbd>-<kbd>f</kbd> paint the current selection with palette colors 1-15 (in sidebar order).
            <kbd>[</kbd> / <kbd>]</kbd> previous / next finding.
          </div>
        </section>
      </div>

      <!-- ================= THREADS ================= -->
      <div class="pane" id="pane-threads">
        <section>
          <h2>Threads</h2>
          <div class="colorline" id="colorLine" style="display:none"></div>
          <div class="help" style="margin-bottom:6px">Every thread in this chart: DMC match and stitch count.
            <b>Swap</b> replaces a color everywhere with a thread you choose (nearest matches first<span id="stashHint"></span>).
            <b>Pin</b> keeps a color fixed if the picture is charted again. Ctrl+Z undoes either one.</div>
          <div id="threadList"></div>
        </section>
      </div>

      <!-- ================= VIEW ================= -->
      <div class="pane" id="pane-view">
        <section>
          <h2>Zoom</h2>
          <div class="zoomrow">
            <button id="zoomOutBtn">&minus;</button>
            <span id="zoomLabel"></span>
            <button id="zoomInBtn">+</button>
            <button id="fitBtn">Fit</button>
          </div>
          <div class="help">Ctrl/Cmd + scroll wheel also zooms.</div>
        </section>
        <section>
          <h2>Original artwork (ghost)</h2>
          <label class="chk"><input type="checkbox" id="vGhost"> Show the original under / over the chart</label>
          <div id="ghostCtl">
            <div class="row" style="margin:4px 0">
              <label class="chk"><input type="radio" name="gmode" value="over" checked> Over the chart</label>
              <label class="chk"><input type="radio" name="gmode" value="under"> Under (bare canvas see-through)</label>
            </div>
            <div class="help">Opacity of the original: <b id="ghostOpLbl">50%</b></div>
            <input type="range" id="vGhostOp" aria-label="How strongly the original shows" min="0" max="100" value="50">
          </div>
          <div class="help" id="ghostNone" style="display:none">No source image is attached to this chart. Re-run chart_resample.py, or open with <code>--source IMG --box L,T,R,B</code>.</div>
        </section>
        <section>
          <h2>Guides</h2>
          <label class="chk"><input type="checkbox" id="vGrid" checked> Every stitch (light grid)</label>
          <label class="chk"><input type="checkbox" id="vG5" checked> Every 5 stitches</label>
          <label class="chk"><input type="checkbox" id="vG10" checked> Every 10 stitches (darker)</label>
          <label class="chk"><input type="checkbox" id="vNums" checked> Row / column numbers on the edges</label>
          <label class="chk"><input type="checkbox" id="vCenter"> Center lines</label>
          <label class="chk"><input type="checkbox" id="vEdge"> Design edge outline (painted stitches)</label>
          <div class="help" style="margin-top:6px">Rows and columns count from 1 at the top-left. The status bar under the chart reads the hovered stitch: row, column, color, DMC.</div>
        </section>
      </div>

    </div>
  </div>
</div>

<script>
const DATA = __CHART_DATA__;
const SAFE_NAME = __SAFE_NAME__;
const EDITOR_SOURCE = __EDITOR_SOURCE__;   // the cells JSON this page was built from (embedded in the download as editor_source)
const MESH = __MESH__;
const GHOST_SRC = __GHOST__;          // data URL of the original artwork, one tile per stitch (or null)
const GHOST_S = __GHOST_S__;          // px per stitch inside that image
const CHECK = __FINDINGS__;           // needlepoint_check.py report (or null)
const GEOM_NOTE = __GEOM_NOTE__;
const DMC_TABLE = __DMC__;            // [[num, name, r, g, b], ...] from dmc_match.py (the curated table; shopping shortlist, confirm on a card)
const LETTER_FONTS = __LETTER_FONTS__;  // tools/letter_fonts.json (stitch fonts that are free to share)
const STASH = __STASH__;              // stash.json next to this script ({name, threads:[{num, name, rgb, in_stock}]}) or null
const NC = DATA.nc, NR = DATA.nr;
const M = 28;                          // margin around the chart for row / column numbers

let cells = DATA.cells.map(row => row.slice());
const original = (DATA.original || DATA.cells).map(row => row.slice());
let cellPx = Math.max(6, Math.min(20, Math.floor(900 / Math.max(NC, NR))));
let selection = new Set();
let referenceColorIndex = null;
let armedIndex = null;
let history = [];
let redoStack = [];
let dragStart = null, dragCurrent = null, isDragging = false, dragAdditive = false;
let antsPhase = 0, antsTimer = null;
let hoverCell = null;
let focusFinding = null;            // finding currently shown in the review card
let previewColor = null;            // palette index hovered in the "Try another color" strip
let previewMap = null, previewLabel = "", previewTo = null;   // color-merge preview: Map(cellKey -> palette idx)

let wordMap = null;                 // "Add words" preview: Map(cellKey -> palette idx), nothing applied yet
const canvas = document.getElementById("chart");
const ctx = canvas.getContext("2d");
const wrap = document.getElementById("canvasWrap");

let BARE = DATA.palette.map(p => p.rgb.every(v => v >= 245));
function updateBare() { BARE = DATA.palette.map(p => p.rgb.every(v => v >= 245)); }

function escapeHtml(s) {
  return String(s).replace(/[&<>"']/g, ch => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[ch]);
}
function rgbStr(i) { const p = DATA.palette[i].rgb; return `rgb(${p[0]},${p[1]},${p[2]})`; }

// ---------------------------------------------------------------- color math (sRGB -> Lab D65, CIEDE2000; same as dmc_match.py)
function srgb2lab(r, g, b) {
  const lin = v => { v /= 255; return v <= 0.04045 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
  const R = lin(r), G = lin(g), B = lin(b);
  const X = (0.4124564 * R + 0.3575761 * G + 0.1804375 * B) / 0.95047, Y = 0.2126729 * R + 0.7151522 * G + 0.0721750 * B,
        Z = (0.0193339 * R + 0.1191920 * G + 0.9503041 * B) / 1.08883;
  const eps = 216 / 24389, kap = 24389 / 27, f = t => (t > eps ? Math.cbrt(t) : (kap * t + 16) / 116);
  return [116 * f(Y) - 16, 500 * (f(X) - f(Y)), 200 * (f(Y) - f(Z))];
}
function de2000(a, b) {
  const rad = Math.PI / 180, [L1, a1, b1] = a, [L2, a2, b2] = b;
  const C1 = Math.hypot(a1, b1), C2 = Math.hypot(a2, b2), Cb = (C1 + C2) / 2, Cb7 = Math.pow(Cb, 7);
  const G = Cb > 0 ? 0.5 * (1 - Math.sqrt(Cb7 / (Cb7 + Math.pow(25, 7)))) : 0;
  const a1p = (1 + G) * a1, a2p = (1 + G) * a2, C1p = Math.hypot(a1p, b1), C2p = Math.hypot(a2p, b2);
  const h1p = ((Math.atan2(b1, a1p) / rad) + 360) % 360, h2p = ((Math.atan2(b2, a2p) / rad) + 360) % 360;
  const dLp = L2 - L1, dCp = C2p - C1p;
  let dhp = 0;
  if (C1p * C2p !== 0) { const dh = h2p - h1p; dhp = dh > 180 ? dh - 360 : (dh < -180 ? dh + 360 : dh); }
  const dHp = 2 * Math.sqrt(C1p * C2p) * Math.sin(dhp * rad / 2);
  const Lbp = (L1 + L2) / 2, Cbp = (C1p + C2p) / 2;
  let hbp;
  if (C1p * C2p === 0) hbp = h1p + h2p;
  else { const sum = h1p + h2p; hbp = Math.abs(h1p - h2p) > 180 ? (sum < 360 ? (sum + 360) / 2 : (sum - 360) / 2) : sum / 2; }
  const T = 1 - 0.17 * Math.cos((hbp - 30) * rad) + 0.24 * Math.cos(2 * hbp * rad) + 0.32 * Math.cos((3 * hbp + 6) * rad) - 0.20 * Math.cos((4 * hbp - 63) * rad);
  const dTh = 30 * Math.exp(-Math.pow((hbp - 275) / 25, 2)), Cbp7 = Math.pow(Cbp, 7);
  const Rc = Cbp > 0 ? 2 * Math.sqrt(Cbp7 / (Cbp7 + Math.pow(25, 7))) : 0;
  const Sl = 1 + (0.015 * Math.pow(Lbp - 50, 2)) / Math.sqrt(20 + Math.pow(Lbp - 50, 2)), Sc = 1 + 0.045 * Cbp, Sh = 1 + 0.015 * Cbp * T;
  const Rt = -Math.sin(2 * dTh * rad) * Rc;
  return Math.sqrt(Math.pow(dLp / Sl, 2) + Math.pow(dCp / Sc, 2) + Math.pow(dHp / Sh, 2) + Rt * (dCp / Sc) * (dHp / Sh));
}
const DMC_LAB = DMC_TABLE.map(t => srgb2lab(t[2], t[3], t[4]));
function nearestDmcFor(rgb) {
  const lab = srgb2lab(rgb[0], rgb[1], rgb[2]);
  let best = null;
  DMC_TABLE.forEach((t, i) => { const d = de2000(lab, DMC_LAB[i]); if (!best || d < best.de) best = { num: t[0], dmc_name: t[1], rgb: [t[2], t[3], t[4]], de: d }; });
  return best;
}

// ---------------------------------------------------------------- threads: swap + pin state (palette edits ride the normal undo)
const ORIG_PAL = DATA.palette.map(p => ({ rgb: p.rgb.slice(), name: p.name, dmc: p.dmc ? Object.assign({}, p.dmc) : undefined }));
const pinned = new Set();
(function initPins() {
  const want = (DATA.pins || []).map(q => (q.rgb || []).join(","));
  DATA.palette.forEach((p, i) => { if (p.pinned || want.includes(p.rgb.join(","))) pinned.add(i); });
})();
const ORIG_PINS = new Set(pinned);
function snapPal(i) { const p = DATA.palette[i]; return { rgb: p.rgb.slice(), name: p.name, dmc: p.dmc ? Object.assign({}, p.dmc) : undefined }; }
function setPal(i, v) {
  const p = DATA.palette[i];
  p.rgb = v.rgb.slice(); p.name = v.name;
  if (v.dmc) p.dmc = Object.assign({}, v.dmc); else delete p.dmc;
}
function setPin(i, on) { if (on) pinned.add(i); else pinned.delete(i); }

// ---------------------------------------------------------------- view prefs
const VIEW_KEY = `stitch_studio_view:${SAFE_NAME}`;
const view = { grid: true, g5: true, g10: true, nums: true, center: false, edge: false,
               ghost: false, ghostOp: 0.5, ghostMode: "over" };
try { Object.assign(view, JSON.parse(localStorage.getItem(VIEW_KEY) || "{}")); } catch (e) { /* ignore */ }
function saveView() { try { localStorage.setItem(VIEW_KEY, JSON.stringify(view)); } catch (e) { /* ignore */ } }

// ---------------------------------------------------------------- ghost image
let ghostImg = null, ghostReady = false;
if (GHOST_SRC) {
  ghostImg = new Image();
  ghostImg.onload = () => { ghostReady = true; render(); drawMinis(); };
  ghostImg.src = GHOST_SRC;
}

// ---------------------------------------------------------------- main render
function designBBox() {
  let r0 = 1e9, r1 = -1, c0 = 1e9, c1 = -1;
  for (let r = 0; r < NR; r++) for (let c = 0; c < NC; c++) {
    if (!BARE[cells[r][c]]) { r0 = Math.min(r0, r); r1 = Math.max(r1, r); c0 = Math.min(c0, c); c1 = Math.max(c1, c); }
  }
  return r1 < 0 ? null : { r0, r1, c0, c1 };
}

function render() {
  const w = NC * cellPx, h = NR * cellPx;
  canvas.width = w + 2 * M; canvas.height = h + 2 * M;
  ctx.fillStyle = "#f4f3ef";
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.save();
  ctx.translate(M, M);
  ctx.fillStyle = "#fff";
  ctx.fillRect(0, 0, w, h);

  const haveGhost = view.ghost && ghostReady;
  const under = haveGhost && view.ghostMode === "under";
  if (under) ctx.drawImage(ghostImg, 0, 0, NC * GHOST_S, NR * GHOST_S, 0, 0, w, h);

  for (let r = 0; r < NR; r++) {
    for (let c = 0; c < NC; c++) {
      const idx = (wordMap && wordMap.has(r * NC + c)) ? wordMap.get(r * NC + c) : (previewMap && previewMap.has(r * NC + c)) ? previewMap.get(r * NC + c) : cells[r][c];
      if (under) {
        if (BARE[idx]) continue;                 // bare canvas: let the original show through
        ctx.globalAlpha = 1 - view.ghostOp;
      }
      ctx.fillStyle = rgbStr(idx);
      ctx.fillRect(c * cellPx, r * cellPx, cellPx, cellPx);
    }
  }
  ctx.globalAlpha = 1;
  if (haveGhost && !under) {
    ctx.globalAlpha = view.ghostOp;
    ctx.drawImage(ghostImg, 0, 0, NC * GHOST_S, NR * GHOST_S, 0, 0, w, h);
    ctx.globalAlpha = 1;
  }

  ctx.setLineDash([]);
  // every stitch
  if (view.grid && cellPx >= 5) {
    ctx.strokeStyle = haveGhost ? "rgba(0,0,0,0.22)" : "rgba(0,0,0,0.15)";
    ctx.lineWidth = 1;
    for (let c = 0; c <= NC; c++) { ctx.beginPath(); ctx.moveTo(c * cellPx + 0.5, 0); ctx.lineTo(c * cellPx + 0.5, h); ctx.stroke(); }
    for (let r = 0; r <= NR; r++) { ctx.beginPath(); ctx.moveTo(0, r * cellPx + 0.5); ctx.lineTo(w, r * cellPx + 0.5); ctx.stroke(); }
  }
  // every 5 (not 10)
  if (view.g5) {
    ctx.strokeStyle = "rgba(20,60,160,0.55)"; ctx.lineWidth = 1.1;
    for (let c = 5; c < NC; c += 5) if (c % 10) { ctx.beginPath(); ctx.moveTo(c * cellPx + 0.5, 0); ctx.lineTo(c * cellPx + 0.5, h); ctx.stroke(); }
    for (let r = 5; r < NR; r += 5) if (r % 10) { ctx.beginPath(); ctx.moveTo(0, r * cellPx + 0.5); ctx.lineTo(w, r * cellPx + 0.5); ctx.stroke(); }
  }
  // every 10, darker
  if (view.g10) {
    ctx.strokeStyle = "rgba(0,0,0,0.8)"; ctx.lineWidth = 1.8;
    for (let c = 0; c <= NC; c += 10) { ctx.beginPath(); ctx.moveTo(c * cellPx, 0); ctx.lineTo(c * cellPx, h); ctx.stroke(); }
    for (let r = 0; r <= NR; r += 10) { ctx.beginPath(); ctx.moveTo(0, r * cellPx); ctx.lineTo(w, r * cellPx); ctx.stroke(); }
  }
  // chart frame
  ctx.strokeStyle = "rgba(0,0,0,0.6)"; ctx.lineWidth = 1;
  ctx.strokeRect(0.5, 0.5, w - 1, h - 1);

  // design edge
  if (view.edge) {
    const bb = designBBox();
    if (bb) {
      ctx.save();
      ctx.strokeStyle = "#0a8f7a"; ctx.lineWidth = 2.5; ctx.setLineDash([8, 5]);
      ctx.strokeRect(bb.c0 * cellPx - 1.5, bb.r0 * cellPx - 1.5, (bb.c1 - bb.c0 + 1) * cellPx + 3, (bb.r1 - bb.r0 + 1) * cellPx + 3);
      ctx.restore();
    }
  }
  // center lines
  if (view.center) {
    ctx.save();
    ctx.strokeStyle = "#d6249f"; ctx.lineWidth = 1.6; ctx.setLineDash([10, 6]);
    ctx.beginPath(); ctx.moveTo(w / 2, 0); ctx.lineTo(w / 2, h); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(0, h / 2); ctx.lineTo(w, h / 2); ctx.stroke();
    ctx.restore();
  }

  // merge preview outline
  if (previewMap) {
    ctx.save(); ctx.strokeStyle = "#e07b00"; ctx.lineWidth = 2; ctx.setLineDash([3, 2]);
    previewMap.forEach((to, key) => { const r = (key / NC) | 0, c = key % NC; ctx.strokeRect(c * cellPx + 1.5, r * cellPx + 1.5, cellPx - 3, cellPx - 3); });
    ctx.restore();
  }
  // finding focus
  if (focusFinding && focusFinding.cells.length) {
    ctx.save();
    ctx.strokeStyle = "#e5173f"; ctx.lineWidth = 2.2; ctx.setLineDash([]);
    for (const [r, c] of focusFinding.cells) ctx.strokeRect(c * cellPx + 1.5, r * cellPx + 1.5, cellPx - 3, cellPx - 3);
    const b = findBox(focusFinding);
    ctx.lineWidth = 2.5; ctx.setLineDash([6, 4]);
    const pad = 3;
    ctx.strokeRect(b.c0 * cellPx - pad, b.r0 * cellPx - pad, (b.c1 - b.c0 + 1) * cellPx + 2 * pad, (b.r1 - b.r0 + 1) * cellPx + 2 * pad);
    ctx.restore();
  }

  // selection
  if (selection.size) {
    ctx.save();
    ctx.fillStyle = "rgba(255,230,0,0.30)";
    for (const key of selection) { const [r, c] = key.split(",").map(Number); ctx.fillRect(c * cellPx, r * cellPx, cellPx, cellPx); }
    ctx.strokeStyle = "#000"; ctx.lineWidth = 1.4; ctx.setLineDash([4, 3]); ctx.lineDashOffset = -antsPhase;
    for (const key of selection) { const [r, c] = key.split(",").map(Number); ctx.strokeRect(c * cellPx + 0.7, r * cellPx + 0.7, cellPx - 1.4, cellPx - 1.4); }
    ctx.restore();
  }
  // hover
  if (hoverCell) {
    ctx.save(); ctx.strokeStyle = "#2266ee"; ctx.lineWidth = 2; ctx.setLineDash([]);
    ctx.strokeRect(hoverCell.c * cellPx + 1, hoverCell.r * cellPx + 1, cellPx - 2, cellPx - 2);
    ctx.restore();
  }
  // drag rectangle
  if (isDragging && dragStart && dragCurrent) {
    const r0 = Math.min(dragStart.r, dragCurrent.r), r1 = Math.max(dragStart.r, dragCurrent.r);
    const c0 = Math.min(dragStart.c, dragCurrent.c), c1 = Math.max(dragStart.c, dragCurrent.c);
    ctx.setLineDash([]); ctx.strokeStyle = "#2266ee"; ctx.lineWidth = 2;
    ctx.strokeRect(c0 * cellPx, r0 * cellPx, (c1 - c0 + 1) * cellPx, (r1 - r0 + 1) * cellPx);
  }
  ctx.restore();

  // row / column numbers on all four edges
  if (view.nums) {
    ctx.save();
    const fs = Math.max(9, Math.min(13, Math.round(cellPx * 0.6)));
    ctx.font = `${fs}px -apple-system, Helvetica, Arial, sans-serif`;
    ctx.textAlign = "center"; ctx.textBaseline = "middle";
    const every = cellPx >= 26 ? 1 : (cellPx >= 14 ? 5 : 10);
    const colN = [], rowN = [];
    for (let c = 0; c < NC; c++) if (c === 0 || (c + 1) % every === 0) colN.push(c);
    for (let r = 0; r < NR; r++) if (r === 0 || (r + 1) % every === 0) rowN.push(r);
    for (const c of colN) {
      const x = M + c * cellPx + cellPx / 2, strong = (c + 1) % 10 === 0;
      ctx.fillStyle = strong ? "#111" : "#6b685f"; ctx.font = `${strong ? "bold " : ""}${fs}px -apple-system, Helvetica, Arial, sans-serif`;
      ctx.fillText(String(c + 1), x, M / 2); ctx.fillText(String(c + 1), x, M + NR * cellPx + M / 2);
    }
    for (const r of rowN) {
      const y = M + r * cellPx + cellPx / 2, strong = (r + 1) % 10 === 0;
      ctx.fillStyle = strong ? "#111" : "#6b685f"; ctx.font = `${strong ? "bold " : ""}${fs}px -apple-system, Helvetica, Arial, sans-serif`;
      ctx.fillText(String(r + 1), M / 2, y); ctx.fillText(String(r + 1), M + NC * cellPx + M / 2, y);
    }
    ctx.restore();
  }
}

function cellFromEvent(e) {
  const rect = canvas.getBoundingClientRect();
  const x = e.clientX - rect.left - M, y = e.clientY - rect.top - M;
  const c = Math.floor(x / cellPx), r = Math.floor(y / cellPx);
  if (x < 0 || y < 0 || r < 0 || r >= NR || c < 0 || c >= NC) return null;
  return { r, c };
}

// ---------------------------------------------------------------- status bar readout
function dmcText(i) {
  const p = DATA.palette[i];
  if (p.dmc && p.dmc.num) { const nm = p.dmc.dmc_name || p.dmc.name; return `DMC ${p.dmc.num}${nm ? " " + nm : ""}`; }
  if (/^DMC\s/i.test(p.name)) return p.name;
  return "no DMC match";
}
function updateStatus() {
  const bar = document.getElementById("statusBar");
  let cell = hoverCell;
  if (!cell && selection.size === 1) { const [r, c] = [...selection][0].split(",").map(Number); cell = { r, c }; }
  if (!cell) { bar.innerHTML = `<span class="dim">Point at a square, or tap it, to see its row, column and color.</span>`; return; }
  const i = cells[cell.r][cell.c];
  const chg = cells[cell.r][cell.c] !== original[cell.r][cell.c] ? ` <span class="dim">(was ${escapeHtml(colorName(original[cell.r][cell.c]))})</span>` : "";
  bar.innerHTML = `<b>Row ${cell.r + 1}, col ${cell.c + 1}</b><span class="sw" style="background:${rgbStr(i)}"></span>` +
    `<span>${escapeHtml(colorName(i))}</span>${chg}`;
}

// ---------------------------------------------------------------- mouse
let stroke = null;
function brushCell(cell) {
  const from = cells[cell.r][cell.c];
  if (from === armedIndex) return;
  stroke.push({ r: cell.r, c: cell.c, from, to: armedIndex });
  cells[cell.r][cell.c] = armedIndex;
  render();
}
canvas.addEventListener("mousedown", e => {
  if (e.button !== 0 || e.ctrlKey) return;
  const cell = cellFromEvent(e);
  if (!cell) return;
  if (armedIndex !== null && !e.shiftKey) { stroke = []; brushCell(cell); return; }
  isDragging = true; dragStart = cell; dragCurrent = cell; dragAdditive = e.shiftKey;
  render();
});
canvas.addEventListener("mousemove", e => {
  const cell = cellFromEvent(e);
  const changed = (!!cell !== !!hoverCell) || (cell && hoverCell && (cell.r !== hoverCell.r || cell.c !== hoverCell.c));
  if (changed) { hoverCell = cell; updateStatus(); if (!stroke && !isDragging) render(); }
  if (stroke) { if (cell) brushCell(cell); return; }
  if (!isDragging) return;
  if (cell) { dragCurrent = cell; render(); }
});
canvas.addEventListener("mouseleave", () => { hoverCell = null; updateStatus(); render(); });
window.addEventListener("mouseup", e => {
  if (stroke) {
    if (stroke.length) { history.push(stroke); redoStack = []; }
    stroke = null;
    afterEdit(); return;
  }
  if (!isDragging) return;
  isDragging = false;
  const cell = cellFromEvent(e) || dragCurrent;
  finalizeDrag(dragStart, cell || dragStart, dragAdditive);
  dragStart = null; dragCurrent = null;
});
canvas.addEventListener("contextmenu", e => {
  e.preventDefault();
  const cell = cellFromEvent(e);
  if (!cell) return;
  armOrPaint(cells[cell.r][cell.c]);
});

function finalizeDrag(start, end, additive) {
  const r0 = Math.min(start.r, end.r), r1 = Math.max(start.r, end.r);
  const c0 = Math.min(start.c, end.c), c1 = Math.max(start.c, end.c);
  if (!additive) selection.clear();
  for (let r = r0; r <= r1; r++) for (let c = c0; c <= c1; c++) selection.add(`${r},${c}`);
  referenceColorIndex = cells[start.r][start.c];
  updateSelectionUI();
}

wrap.addEventListener("wheel", e => {
  if (!(e.ctrlKey || e.metaKey)) return;
  e.preventDefault();
  if (e.deltaY < 0) zoomIn(); else zoomOut();
}, { passive: false });

function setZoom(px) {
  // keep the middle of the visible area where it is
  const cx = (wrap.scrollLeft + wrap.clientWidth / 2 - M - 12) / cellPx;
  const cy = (wrap.scrollTop + wrap.clientHeight / 2 - M - 12) / cellPx;
  cellPx = px; updateZoomLabel(); render();
  wrap.scrollLeft = cx * cellPx + M + 12 - wrap.clientWidth / 2;
  wrap.scrollTop = cy * cellPx + M + 12 - wrap.clientHeight / 2;
}
function zoomIn() { setZoom(Math.min(48, Math.max(cellPx + 1, Math.round(cellPx * 1.25)))); }
function zoomOut() { setZoom(Math.max(4, Math.min(cellPx - 1, Math.round(cellPx / 1.25)))); }
function updateZoomLabel() { document.getElementById("zoomLabel").textContent = Math.round(100 * cellPx / 20) + "%"; }
document.getElementById("zoomInBtn").addEventListener("click", zoomIn);
document.getElementById("zoomOutBtn").addEventListener("click", zoomOut);
function fitAll() {
  const px = Math.floor(Math.min((wrap.clientWidth - 24 - 2 * M) / NC, (wrap.clientHeight - 24 - 2 * M) / NR));
  cellPx = Math.max(4, Math.min(48, px)); updateZoomLabel(); render(); wrap.scrollLeft = 0; wrap.scrollTop = 0;
}
for (const id of ["fitBtn", "zfFit"]) document.getElementById(id).addEventListener("click", fitAll);
document.getElementById("zfIn").addEventListener("click", zoomIn);
document.getElementById("zfOut").addEventListener("click", zoomOut);
// keyboard: arrows walk the chart, Enter or Space paints (or selects)
canvas.addEventListener("keydown", e => {
  const step = { ArrowLeft: [0, -1], ArrowRight: [0, 1], ArrowUp: [-1, 0], ArrowDown: [1, 0] }[e.key];
  if (step) {
    e.preventDefault();
    const at = hoverCell || { r: 0, c: -1 + (step[1] ? 0 : 1) };
    hoverCell = { r: Math.max(0, Math.min(NR - 1, at.r + step[0])), c: Math.max(0, Math.min(NC - 1, at.c + step[1])) };
    const x = hoverCell.c * cellPx + M + 12, y = hoverCell.r * cellPx + M + 12;
    if (x < wrap.scrollLeft + 40) wrap.scrollLeft = x - 40; else if (x > wrap.scrollLeft + wrap.clientWidth - 60) wrap.scrollLeft = x - wrap.clientWidth + 60;
    if (y < wrap.scrollTop + 40) wrap.scrollTop = y - 40; else if (y > wrap.scrollTop + wrap.clientHeight - 60) wrap.scrollTop = y - wrap.clientHeight + 60;
    updateStatus(); render(); return;
  }
  if ((e.key === "Enter" || e.key === " ") && hoverCell) {
    e.preventDefault();
    if (armedIndex === null) { finalizeDrag(hoverCell, hoverCell, e.shiftKey); return; }
    stroke = []; brushCell(hoverCell);
    if (stroke.length) { history.push(stroke); redoStack = []; }
    stroke = null; afterEdit();
  }
});

// ---------------------------------------------------------------- selection helpers
function selectSameColorInBox() {
  if (selection.size === 0 || referenceColorIndex === null) return;
  let r0 = Infinity, r1 = -Infinity, c0 = Infinity, c1 = -Infinity;
  for (const key of selection) { const [r, c] = key.split(",").map(Number); r0 = Math.min(r0, r); r1 = Math.max(r1, r); c0 = Math.min(c0, c); c1 = Math.max(c1, c); }
  for (let r = r0; r <= r1; r++) for (let c = c0; c <= c1; c++) if (cells[r][c] === referenceColorIndex) selection.add(`${r},${c}`);
  updateSelectionUI();
}
function selectAllOfColorWholeChart() {
  if (referenceColorIndex === null) return;
  selection.clear();
  for (let r = 0; r < NR; r++) for (let c = 0; c < NC; c++) if (cells[r][c] === referenceColorIndex) selection.add(`${r},${c}`);
  updateSelectionUI();
}
document.getElementById("selSameBoxBtn").addEventListener("click", selectSameColorInBox);
document.getElementById("selSameAllBtn").addEventListener("click", selectAllOfColorWholeChart);

function updateBrushBanner() {
  const b = document.getElementById("brushBanner");
  if (armedIndex === null) { b.style.display = "none"; canvas.style.cursor = ""; return; }
  const p = DATA.palette[armedIndex], pn = colorName(armedIndex);
  b.innerHTML = `<span class="bsw" style="background:rgb(${p.rgb.join(",")})"></span>Brush: ` +
    escapeHtml(pn) + `<div class="help" style="font-weight:400">click / drag paints &middot; ` +
    `right-click picks a new color &middot; Shift+drag selects &middot; <kbd>Esc</kbd> stops</div>`;
  b.style.display = "block";
  canvas.style.cursor = "crosshair";
}
function armOrPaint(idx) {
  armedIndex = idx; referenceColorIndex = idx;
  renderPaletteUI(); updateBrushBanner();
  if (selection.size > 0) paintSelection(idx); else render();
}
function afterEdit() { updateCounts(); updateDirty(); updateHistoryButtons(); updateStatus(); refreshReview(); renderThreads(); render(); }
// a palette entry changed (a swap, or its undo/redo): names, whiteness, the brush, the review chips and every list follow
function paletteChanged() {
  updateBare(); renderPaletteUI(); updateBrushBanner(); drawMinis(); afterEdit();
}

function paintSelection(idx) {
  const patch = [];
  for (const key of selection) {
    const [r, c] = key.split(",").map(Number);
    if (cells[r][c] !== idx) { patch.push({ r, c, from: cells[r][c], to: idx }); cells[r][c] = idx; }
  }
  if (patch.length) { history.push(patch); redoStack = []; }
  afterEdit();
}

function undo() {
  if (!history.length) return;
  const patch = history.pop();
  for (const p of patch) cells[p.r][p.c] = p.from;
  if (patch.pal) setPal(patch.pal.i, patch.pal.from);          // a thread swap
  if (patch.pin) setPin(patch.pin.i, patch.pin.from);          // a pin toggle
  if (patch.fid) { delete reviewState[patch.fid]; saveReview(); }
  redoStack.push(patch);
  if (patch.pal) paletteChanged(); else afterEdit();
}
function redo() {
  if (!redoStack.length) return;
  const patch = redoStack.pop();
  for (const p of patch) cells[p.r][p.c] = p.to;
  if (patch.pal) setPal(patch.pal.i, patch.pal.to);
  if (patch.pin) setPin(patch.pin.i, patch.pin.to);
  if (patch.fid) { reviewState[patch.fid] = "applied"; saveReview(); }
  history.push(patch);
  if (patch.pal) paletteChanged(); else afterEdit();
}
document.getElementById("undoBtn").addEventListener("click", undo);
document.getElementById("redoBtn").addEventListener("click", redo);

function resetAll() {
  if (!confirm("Reset ALL edits (cells, swapped threads, pins and review decisions) back to the original chart? This cannot be undone.")) return;
  cells = original.map(row => row.slice());
  DATA.palette.length = ORIG_PAL.length;                       // added colors go too
  ORIG_PAL.forEach((v, i) => setPal(i, v));
  pinned.clear(); ORIG_PINS.forEach(i => pinned.add(i));
  history = []; redoStack = [];
  selection.clear();
  referenceColorIndex = null; armedIndex = null;
  reviewState = {};
  try { localStorage.removeItem(SAVE_KEY); localStorage.removeItem(REVIEW_KEY); localStorage.removeItem(PAL_KEY); } catch (e) { /* ignore */ }
  updateBare(); updateBrushBanner(); updateSelectionUI(); renderPaletteUI(); afterEdit();
}
document.getElementById("resetBtn").addEventListener("click", resetAll);

function computeCounts() {
  const counts = new Array(DATA.palette.length).fill(0);
  for (let r = 0; r < NR; r++) for (let c = 0; c < NC; c++) counts[cells[r][c]]++;
  return counts;
}
function updateCounts() {
  const counts = computeCounts();
  document.querySelectorAll(".swatch-count").forEach((el, i) => { el.textContent = counts[i] + " st"; });
  document.querySelectorAll(".th-count").forEach(el => { el.textContent = counts[+el.dataset.i] + " st"; });
}
// Autosave: edits live only in this page until downloaded, so mirror them into localStorage, keyed
// to this chart + its starting cells. Review decisions are saved under a second key.
let cellsHash = 0;
for (const ch of JSON.stringify(DATA.cells)) cellsHash = (cellsHash * 31 + ch.charCodeAt(0)) | 0;
const SAVE_KEY = `chart_editor:${SAFE_NAME}:${NC}x${NR}:${cellsHash}`;
const REVIEW_KEY = SAVE_KEY + ":review:" + (CHECK ? CHECK.generated : "none");
const PAL_KEY = SAVE_KEY + ":threads";
function autosave() {
  try {
    localStorage.setItem(SAVE_KEY, JSON.stringify(cells));
    localStorage.setItem(PAL_KEY, JSON.stringify({ pal: DATA.palette.map(p => ({ rgb: p.rgb, name: p.name, dmc: p.dmc })), pins: [...pinned] }));
  } catch (e) { /* ignore */ }
}
function threadEdits() {
  let swaps = 0, pinsChanged = 0;
  DATA.palette.forEach((p, i) => { if (ORIG_PAL[i] && p.rgb.join() !== ORIG_PAL[i].rgb.join()) swaps++; if (pinned.has(i) !== ORIG_PINS.has(i)) pinsChanged++; });
  return { swaps, pinsChanged };
}
function updateDirty() {
  autosave();
  let diff = 0;
  for (let r = 0; r < NR; r++) for (let c = 0; c < NC; c++) if (cells[r][c] !== original[r][c]) diff++;
  const te = threadEdits();
  document.getElementById("dirtyCount").textContent = diff;
  document.getElementById("dirtyBanner").style.display = (diff > 0 || te.swaps || te.pinsChanged) ? "block" : "none";
  document.getElementById("dirtyThreads").textContent = (te.swaps || te.pinsChanged)
    ? ` · ${te.swaps} thread${te.swaps === 1 ? "" : "s"} swapped, ${pinned.size} pinned` : "";
}
function updateHistoryButtons() {
  document.getElementById("undoBtn").disabled = history.length === 0;
  document.getElementById("redoBtn").disabled = redoStack.length === 0;
}
function updateSelectionUI() {
  document.getElementById("selCount").textContent = selection.size;
  if (selection.size > 0 && !antsTimer) antsTimer = setInterval(() => { antsPhase = (antsPhase + 1) % 8; render(); }, 120);
  if (selection.size === 0 && antsTimer) { clearInterval(antsTimer); antsTimer = null; }
  updateStatus();
  render();
}

// what a color is called everywhere in the Edit tab: its DMC thread, or "Bare canvas" for the white background
function colorName(i) { return BARE[i] ? (/background|bare canvas/i.test(DATA.palette[i].name) ? "Bare canvas" : DATA.palette[i].name) : threadLabel(i).main; }

// Add a DMC color that isn't in the chart yet: it joins the palette and becomes the brush. Unused ones vanish on save.
function addDmcColor(t) {
  const have = DATA.palette.findIndex((p, i) => !BARE[i] && p.rgb.join() === [t[2], t[3], t[4]].join());
  let i = have;
  if (i < 0) {
    const rgb = [t[2], t[3], t[4]];
    DATA.palette.push({ name: `${t[0]} ${t[1]}`, rgb, dmc: { num: t[0], dmc_name: t[1], rgb: rgb.slice(), de: 0 } });
    i = DATA.palette.length - 1;
    updateBare();
  }
  toggleAdd(false);
  armOrPaint(i); renderThreads(); updateDirty();
}
function renderAddList() {
  const q = document.getElementById("addSearch").value.trim().toLowerCase(), list = document.getElementById("addList");
  // no search: grays first, then around the color wheel, light to dark, like a color card
  const hue = k => { const [L, a, b] = DMC_LAB[k]; return Math.hypot(a, b) < 8 ? -1 : Math.floor(((Math.atan2(b, a) * 180 / Math.PI + 360) % 360) / 20); };
  const hits = DMC_TABLE.map((t, k) => k).filter(k => !DMC_TABLE[k].slice(2).every(v => v >= 245))
    .filter(k => !q || `dmc ${DMC_TABLE[k][0]} ${DMC_TABLE[k][1]}`.toLowerCase().includes(q))
    .sort((a, b) => q ? (DMC_TABLE[b][0].toLowerCase() === q) - (DMC_TABLE[a][0].toLowerCase() === q) || hue(a) - hue(b) || DMC_LAB[b][0] - DMC_LAB[a][0] : hue(a) - hue(b) || DMC_LAB[b][0] - DMC_LAB[a][0]);
  list.innerHTML = hits.map(k => { const t = DMC_TABLE[k]; return `<div class="th-opt" role="button" tabindex="0" data-k="${k}"><i style="background:rgb(${t[2]},${t[3]},${t[4]})"></i><span class="n"><b>${escapeHtml(t[0])}</b> ${escapeHtml(t[1])}</span></div>`; }).join("")
    || `<div class="help" style="padding:6px 8px">No DMC color matches that.</div>`;
  list.scrollTop = 0;
}
function toggleAdd(on) {
  document.getElementById("addDmc").style.display = on ? "block" : "none";
  document.getElementById("addDmcBtn").setAttribute("aria-expanded", on);
  if (on) { document.getElementById("addSearch").value = ""; renderAddList(); document.getElementById("addSearch").focus(); }
}
document.getElementById("addDmcBtn").addEventListener("click", () => toggleAdd(document.getElementById("addDmc").style.display === "none"));
document.getElementById("addSearch").addEventListener("input", renderAddList);
for (const ev of ["click", "keydown"]) document.getElementById("addList").addEventListener(ev, e => {
  const o = e.target.closest(".th-opt");
  if (o && (ev === "click" || e.key === "Enter")) addDmcColor(DMC_TABLE[+o.dataset.k]);
});

const HOTKEYS = "123456789abcdef";
function renderPaletteUI() {
  const container = document.getElementById("palette");
  container.innerHTML = "";
  DATA.palette.forEach((p, i) => {
    const row = document.createElement("div");
    row.className = "swatch-row" + (armedIndex === i ? " armed" : "");
    const sw = document.createElement("div");
    sw.className = "swatch";
    sw.style.background = `rgb(${p.rgb[0]},${p.rgb[1]},${p.rgb[2]})`;
    const label = document.createElement("div");
    label.className = "swatch-label";
    const hk = i < HOTKEYS.length ? HOTKEYS[i] : "";
    label.innerHTML = `<span class="swatch-name" title="${escapeHtml(p.name)}">${escapeHtml(colorName(i))}</span>` +
      (hk ? `<span class="swatch-hotkey">${hk}</span>` : "") + `<span class="swatch-count">0 st</span>`;
    row.appendChild(sw); row.appendChild(label);
    row.tabIndex = 0; row.setAttribute("role", "button"); row.setAttribute("aria-pressed", armedIndex === i);
    row.addEventListener("click", () => armOrPaint(i));
    row.addEventListener("keydown", e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); armOrPaint(i); } });
    container.appendChild(row);
  });
  updateCounts(); wordColors();
}

window.addEventListener("keydown", e => {
  const tag = (e.target && e.target.tagName) || "";
  if (tag === "INPUT" || tag === "TEXTAREA") return;
  if (e.key === "Escape") {
    armedIndex = null; renderPaletteUI(); updateBrushBanner();
    selection.clear(); updateSelectionUI();
    return;
  }
  const k = e.key.toLowerCase();
  if ((e.ctrlKey || e.metaKey) && k === "z") { e.preventDefault(); if (e.shiftKey) redo(); else undo(); return; }
  if ((e.ctrlKey || e.metaKey) && k === "y") { e.preventDefault(); redo(); return; }
  if (e.ctrlKey || e.metaKey || e.altKey) return;
  if (e.key === "]") { stepFinding(1); return; }
  if (e.key === "[") { stepFinding(-1); return; }
  const pos = HOTKEYS.indexOf(k);
  if (pos >= 0 && pos < DATA.palette.length) armOrPaint(pos);
});

function buildExport() {
  const pal = DATA.palette.map((p, i) => { const q = Object.assign({}, p); if (pinned.has(i)) q.pinned = true; else delete q.pinned; return q; });
  const out = { name: DATA.name, mesh: DATA.mesh, nc: NC, nr: NR, palette: pal, cells: cells };
  if (DATA.source) out.source = DATA.source;      // keep the source geometry so the check/editor still map to the art
  if (DATA.converter) out.converter = DATA.converter;   // the converter's color-count line and settings travel with the edits
  out.edited_at = new Date().toISOString();             // additive (2026-10-10): apply_edits.py logs it; old readers ignore it
  out.editor_source = EDITOR_SOURCE;
  // pinned threads (2026-10-10): image_to_chart.py --pin-from reads these back and keeps them as fixed palette entries
  out.pins = [...pinned].sort((a, b) => a - b).map(i => {
    const p = DATA.palette[i], q = { index: i, rgb: p.rgb.slice(), name: p.name };
    if (p.dmc && p.dmc.num) q.dmc = { num: p.dmc.num, name: p.dmc.dmc_name || p.dmc.name };
    return q;
  });
  return out;
}
// <SAFE_NAME>_<nc>x<nr>_<YYYY-MM-DD>_<HHMM>_cells_edited.json, local time (2026-10-10)
function editedFileName() {
  const d = new Date(), z = n => String(n).padStart(2, "0");
  const stamp = d.getFullYear() + "-" + z(d.getMonth() + 1) + "-" + z(d.getDate()) + "_" + z(d.getHours()) + z(d.getMinutes());
  return SAFE_NAME + "_" + NC + "x" + NR + "_" + stamp + "_cells_edited.json";
}
function downloadEdited() {
  const out = buildExport();
  const blob = new Blob([JSON.stringify(out)], { type: "application/json" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url; a.download = editedFileName();
  document.body.appendChild(a); a.click(); a.remove(); URL.revokeObjectURL(url);
}
document.getElementById("downloadBtn").addEventListener("click", downloadEdited);

function fallbackCopy(text) {
  const ta = document.createElement("textarea");
  ta.value = text; document.body.appendChild(ta); ta.select();
  try { document.execCommand("copy"); } catch (e) { /* ignore */ }
  ta.remove();
}
const cmdText = `~/Developer/background-needlepoint/np apply-edits ${SAFE_NAME}`;
document.getElementById("cmdBox").textContent = cmdText;
document.getElementById("copyCmdBtn").addEventListener("click", () => {
  if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(cmdText).catch(() => fallbackCopy(cmdText));
  else fallbackCopy(cmdText);
});

// ---------------------------------------------------------------- view controls
function bindCheck(id, key) {
  const el = document.getElementById(id);
  el.checked = !!view[key];
  el.addEventListener("change", () => { view[key] = el.checked; saveView(); render(); drawMinis(); });
}
bindCheck("vGrid", "grid"); bindCheck("vG5", "g5"); bindCheck("vG10", "g10"); bindCheck("vNums", "nums");
bindCheck("vCenter", "center"); bindCheck("vEdge", "edge");
(function ghostControls() {
  const cb = document.getElementById("vGhost"), op = document.getElementById("vGhostOp");
  if (!GHOST_SRC) {
    cb.disabled = true; op.disabled = true;
    document.getElementById("ghostNone").style.display = "block";
    document.getElementById("ghostCtl").style.opacity = 0.4;
    view.ghost = false;
    return;
  }
  cb.checked = !!view.ghost;
  op.value = Math.round(view.ghostOp * 100);
  document.getElementById("ghostOpLbl").textContent = op.value + "%";
  document.querySelectorAll("input[name=gmode]").forEach(r => { r.checked = r.value === view.ghostMode; r.addEventListener("change", () => { view.ghostMode = r.value; saveView(); render(); }); });
  cb.addEventListener("change", () => { view.ghost = cb.checked; saveView(); render(); });
  op.addEventListener("input", () => { view.ghostOp = op.value / 100; document.getElementById("ghostOpLbl").textContent = op.value + "%"; saveView(); render(); });
})();

// ---------------------------------------------------------------- tabs
function showTab(name) {
  document.querySelectorAll(".tab").forEach(t => t.classList.toggle("active", t.dataset.tab === name));
  document.querySelectorAll(".pane").forEach(p => p.classList.toggle("active", p.id === "pane-" + name));
}
document.querySelectorAll(".tab").forEach(t => t.addEventListener("click", () => showTab(t.dataset.tab)));

// ================================================================ THREADS (swap + pin)
// Each palette color = one thread. Swap replaces the color EVERYWHERE (the cells keep their palette index; the palette entry
// takes the new thread's color and name), pushed on the normal undo stack as a palette patch. Pin marks the color to be kept as
// a fixed palette entry when image_to_chart.py runs again (--pin-from reads the downloaded JSON). Both autosave and download.
let swapOpen = null, swapQuery = "";
function hasThread(i) { return !BARE[i]; }
function threadLabel(i) {
  const p = DATA.palette[i];
  if (p.dmc && p.dmc.num) return { main: dmcText(i), de: (typeof p.dmc.de === "number" ? p.dmc.de : null) };
  if (/^DMC\s/i.test(p.name)) return { main: p.name, de: null };
  const n = nearestDmcFor(p.rgb);
  return { main: n ? `DMC ${n.num} ${n.dmc_name}` : "no DMC match", de: n ? n.de : null };
}
function togglePin(i) {
  const was = pinned.has(i), patch = [];
  patch.pin = { i, from: was, to: !was };
  setPin(i, !was);
  history.push(patch); redoStack = [];
  afterEdit();
}
function swapCandidates(i) {
  const lab = srgb2lab(...DATA.palette[i].rgb);
  const mk = (num, name, rgb, stash, inStock) => ({ num: String(num), name, rgb, stash, inStock, de: de2000(lab, srgb2lab(rgb[0], rgb[1], rgb[2])) });
  const stash = (STASH && STASH.threads ? STASH.threads : []).map(t => mk(t.num, t.name, t.rgb, true, t.in_stock !== false));
  const stashNums = new Set(stash.map(t => t.num));
  const dmc = DMC_TABLE.filter(t => !stashNums.has(String(t[0]))).map(t => mk(t[0], t[1], [t[2], t[3], t[4]], false, true));
  const q = swapQuery.trim().toLowerCase();
  const keep = t => !q || (`dmc ${t.num} ${t.name}`).toLowerCase().includes(q);
  const byDe = (a, b) => a.de - b.de;
  return { stash: stash.filter(keep).sort(byDe), dmc: dmc.filter(keep).sort(byDe) };
}
function swapColor(i, t) {
  const from = snapPal(i);
  let name = `${t.num} ${t.name}`;
  const taken = new Set(DATA.palette.map((p, j) => (j === i ? null : p.name)));
  for (let k = 2; taken.has(name); k++) name = `${t.num} ${t.name} (${k})`;
  const to = { rgb: t.rgb.slice(), name, dmc: { num: t.num, dmc_name: t.name, rgb: t.rgb.slice(), de: 0, from_stash: !!t.stash } };
  const patch = [];
  patch.pal = { i, from, to };
  setPal(i, to);
  history.push(patch); redoStack = [];
  swapOpen = null; swapQuery = "";
  paletteChanged();
}
function renderSwapPicker(i, host) {
  const cand = swapCandidates(i);
  const row = t => `<div class="th-opt${t.inStock ? "" : " out"}" data-num="${escapeHtml(t.num)}" data-stash="${t.stash ? 1 : 0}">` +
    `<i style="background:rgb(${t.rgb.join(",")})"></i><span class="n"><b>${escapeHtml(t.num)}</b> ${escapeHtml(t.name)}${t.inStock ? "" : " (not in stock)"}</span>` +
    `<span class="de">dE ${t.de.toFixed(1)}</span></div>`;
  let html = "";
  if (STASH && cand.stash.length) html += `<div class="grph">YOUR STASH${STASH.name ? " (" + escapeHtml(STASH.name) + ")" : ""}</div>` + cand.stash.slice(0, 30).map(row).join("");
  html += `<div class="grph">DMC, NEAREST FIRST</div>` + (cand.dmc.length ? cand.dmc.slice(0, 40).map(row).join("") : `<div class="help" style="padding:6px 8px">No thread matches "${escapeHtml(swapQuery)}".</div>`);
  host.innerHTML = html;
  const byNum = {};
  cand.stash.forEach(t => { byNum["s" + t.num] = t; }); cand.dmc.forEach(t => { byNum["d" + t.num] = t; });
  host.querySelectorAll(".th-opt").forEach(el => el.addEventListener("click", () => swapColor(i, byNum[(el.dataset.stash === "1" ? "s" : "d") + el.dataset.num])));
}
function renderThreads() {
  const box = document.getElementById("threadList");
  if (!box) return;
  const counts = computeCounts();
  const keepFocus = document.activeElement && document.activeElement.id === "swapSearch";
  box.innerHTML = "";
  DATA.palette.forEach((p, i) => {
    const wrapRow = document.createElement("div");
    const row = document.createElement("div");
    row.className = "th-row" + (pinned.has(i) ? " pinned" : "");
    const sw = document.createElement("div"); sw.className = "swatch"; sw.style.background = rgbStr(i);
    const info = document.createElement("div"); info.className = "th-info";
    let main, sub = "";
    if (!hasThread(i)) { main = BARE[i] && /bare canvas/i.test(p.name) ? "Bare canvas" : p.name; sub = "white: no thread, prints as bare canvas"; }
    else { const lb = threadLabel(i); main = lb.main; sub = escapeHtml(p.name) + (lb.de !== null ? ` · dE ${lb.de.toFixed(1)}` : "") + (pinned.has(i) ? " · pinned" : ""); }
    info.innerHTML = `<b title="${escapeHtml(main)}">${escapeHtml(main)}</b><small>${hasThread(i) ? sub : escapeHtml(sub)}</small>`;
    const cnt = document.createElement("div"); cnt.className = "th-count"; cnt.dataset.i = i; cnt.textContent = counts[i] + " st";
    row.appendChild(sw); row.appendChild(info); row.appendChild(cnt);
    if (hasThread(i)) {
      const b = document.createElement("div"); b.className = "th-btns";
      const pin = document.createElement("button"); pin.textContent = pinned.has(i) ? "Pinned" : "Pin"; pin.className = pinned.has(i) ? "on" : "";
      pin.title = "Keep this color fixed when the chart is converted again"; pin.dataset.act = "pin";
      pin.addEventListener("click", () => togglePin(i));
      const swp = document.createElement("button"); swp.textContent = "Swap"; swp.dataset.act = "swap";
      swp.title = "Replace this color everywhere with another thread";
      swp.addEventListener("click", () => { swapOpen = swapOpen === i ? null : i; swapQuery = ""; renderThreads(); });
      b.appendChild(pin); b.appendChild(swp); row.appendChild(b);
    }
    wrapRow.appendChild(row);
    if (swapOpen === i && hasThread(i)) {
      const pk = document.createElement("div"); pk.className = "th-swap";
      pk.innerHTML = `<div class="help" style="margin-bottom:4px">Replace ${escapeHtml(main)} everywhere with:</div>` +
        `<input type="search" id="swapSearch" placeholder="Search DMC number or name (e.g. 321, red)" value="${escapeHtml(swapQuery)}"><div class="th-list" id="swapList"></div>`;
      wrapRow.appendChild(pk);
    }
    box.appendChild(wrapRow);
    if (swapOpen === i && hasThread(i)) {
      const inp = wrapRow.querySelector("#swapSearch"), list = wrapRow.querySelector("#swapList");
      renderSwapPicker(i, list);
      inp.addEventListener("input", () => { swapQuery = inp.value; renderSwapPicker(i, list); });
      if (keepFocus) { inp.focus(); inp.setSelectionRange(inp.value.length, inp.value.length); }
    }
  });
  const hint = document.getElementById("stashHint");
  if (hint) hint.textContent = STASH ? `, your stash first` : "";
  const cl = document.getElementById("colorLine"), cc = DATA.converter && DATA.converter.colors;
  if (cl) { if (cc && cc.line) { cl.textContent = cc.line; cl.style.display = "block"; } else cl.style.display = "none"; }
}

// ================================================================ REVIEW (Needlepoint Check)
// Two tiers (like Chart Studio's Needlepoint Check): RECOMMENDED corrections (the source clearly supports a change;
// you decide each one and progress is counted) and OPTIONAL inspections (no source-backed change; collapsed,
// browse if curious). Findings the check already confirmed are listed as "checked and left as they are".
const ALLF = CHECK ? CHECK.findings.slice() : [];
const FINDINGS = ALLF.filter(f => f.tier === "recommended");
const INSPECT = ALLF.filter(f => f.tier !== "recommended");
const FINE = CHECK ? CHECK.confirmed.slice() : [];
const ALL = FINDINGS.concat(INSPECT, FINE);
const BYID = {}; ALL.forEach(f => { BYID[f.id] = f; });
let reviewState = {};             // id -> "applied" | "kept" | "skipped"
try { reviewState = JSON.parse(localStorage.getItem(REVIEW_KEY) || "{}") || {}; } catch (e) { reviewState = {}; }
function saveReview() { try { localStorage.setItem(REVIEW_KEY, JSON.stringify(reviewState)); } catch (e) { /* ignore */ } }
function tierOf(f) { return f.tier === "recommended" ? "rec" : (f.tier === "inspect" ? "ins" : "fine"); }
function tierList(f) { return f.tier === "recommended" ? FINDINGS : (f.tier === "inspect" ? INSPECT : FINE); }

function findBox(f) {
  let r0 = 1e9, r1 = -1, c0 = 1e9, c1 = -1;
  for (const [r, c] of f.cells) { r0 = Math.min(r0, r); r1 = Math.max(r1, r); c0 = Math.min(c0, c); c1 = Math.max(c1, c); }
  return { r0, r1, c0, c1 };
}
function locText(f) {
  if (!f.cells.length) return "whole chart";
  const b = findBox(f);
  if (f.cells.length === 1) return `r${b.r0 + 1} c${b.c0 + 1}`;
  return `r${b.r0 + 1}-${b.r1 + 1} c${b.c0 + 1}-${b.c1 + 1} (${f.cells.length})`;
}
function isFine(f) { return f.tier === "fine"; }
function hasProposal(f) { return !!(f.proposed && f.proposed.some(p => p !== null && p !== undefined)); }
function proposalChanges(f) {
  if (!hasProposal(f)) return false;
  return f.cells.some(([r, c], i) => f.proposed[i] !== null && f.proposed[i] !== undefined && cells[r][c] !== f.proposed[i]);
}

function updateProgress() {
  const total = FINDINGS.length;
  const done = FINDINGS.filter(f => reviewState[f.id] && reviewState[f.id] !== "skipped").length;
  const skipped = FINDINGS.filter(f => reviewState[f.id] === "skipped").length;
  document.getElementById("progressText").textContent =
    total ? `${done} of ${total} suggested fixes reviewed` + (skipped ? ` · ${skipped} skipped` : "")
          : "Nothing needs fixing";
  document.getElementById("progressFill").style.width = total ? (100 * done / total) + "%" : "100%";
  document.getElementById("tierNote").textContent = total
    ? `Also below: ${INSPECT.length} optional ${INSPECT.length === 1 ? "look" : "looks"}, and ${FINE.length} ${FINE.length === 1 ? "spot" : "spots"} that ${FINE.length === 1 ? "is" : "are"} fine as is.`
    : `The chart matches your picture. Also below: ${INSPECT.length} optional ${INSPECT.length === 1 ? "look" : "looks"}, and ${FINE.length} ${FINE.length === 1 ? "spot" : "spots"} that ${FINE.length === 1 ? "is" : "are"} fine as is.`;
  const badge = document.getElementById("tabBadge");
  const pending = total - done - skipped;
  badge.textContent = pending; badge.style.display = (total && pending > 0) ? "inline" : "none";
}

function groupBy(list) {
  const groups = [], seen = {};
  for (const f of list) { if (!seen[f.check]) { seen[f.check] = { check: f.check, title: f.check_title, items: [] }; groups.push(seen[f.check]); } seen[f.check].items.push(f); }
  return groups;
}
function makeGroup(tier, title, items) {
  const d = document.createElement("details"); d.className = "grp"; d.dataset.tier = tier; d.dataset.title = title;
  const sm = document.createElement("summary");
  sm.innerHTML = `${escapeHtml(title)}<span class="gcount"></span>`;
  d.appendChild(sm);
  for (const f of items) d.appendChild(makeItem(f));
  return d;
}
function buildList() {
  const box = document.getElementById("findList");
  box.innerHTML = "";
  // tier 1
  const h1 = document.createElement("div"); h1.className = "tierhead rec";
  h1.innerHTML = `Suggested fixes <span class="tcount">${FINDINGS.length}</span>`;
  box.appendChild(h1);
  if (!FINDINGS.length) {
    const p = document.createElement("div"); p.className = "help"; p.textContent = "None. The chart matches your picture.";
    box.appendChild(p);
  }
  for (const g of groupBy(FINDINGS)) box.appendChild(makeGroup("rec", g.title, g.items));
  // tier 2
  const o = document.createElement("details"); o.className = "tier2"; o.id = "insWrap";
  o.innerHTML = `<summary><span>Optional looks <span class="tcount">${INSPECT.length}</span></span><span class="tsub">probably fine; look if you're curious</span></summary>`;
  const inner = document.createElement("div"); inner.className = "tier2body";
  for (const g of groupBy(INSPECT)) inner.appendChild(makeGroup("ins", g.title, g.items));
  if (!INSPECT.length) { const p = document.createElement("div"); p.className = "help"; p.textContent = "Nothing here."; inner.appendChild(p); }
  o.appendChild(inner);
  box.appendChild(o);
  // fine
  const fw = document.createElement("details"); fw.className = "tier2"; fw.id = "fineWrap";
  fw.innerHTML = `<summary><span>Checked and left as they are <span class="tcount">${FINE.length}</span></span><span class="tsub">they match your picture</span></summary>`;
  const fi = document.createElement("div"); fi.className = "tier2body";
  for (const g of groupBy(FINE)) fi.appendChild(makeGroup("fine", g.title, g.items));
  if (!FINE.length) { const p = document.createElement("div"); p.className = "help"; p.textContent = "Nothing listed."; fi.appendChild(p); }
  fw.appendChild(fi);
  box.appendChild(fw);
}
function makeItem(f) {
  const it = document.createElement("div");
  it.className = "fitem" + (isFine(f) ? " fine" : "");
  it.dataset.id = f.id;
  let chg = "";
  if (f.cells.length) {
    const cur = f.current[0], pr = f.proposed ? f.proposed.find(p => p !== null && p !== undefined) : null;
    chg = `<span class="chg"><i style="background:${rgbStr(cur)}" title="${escapeHtml(DATA.palette[cur].name)}"></i>` +
      (pr !== null && pr !== undefined ? `<b>&rarr;</b><i style="background:${rgbStr(pr)}" title="${escapeHtml(DATA.palette[pr].name)}"></i>` : "") + `</span>`;
  }
  it.innerHTML = `<span class="dot"></span><span class="loc">${escapeHtml(locText(f))}</span>${chg}`;
  it.title = f.message;
  it.addEventListener("click", () => selectFinding(f, true));
  return it;
}
function refreshList() {
  document.querySelectorAll(".fitem").forEach(el => {
    const f = BYID[el.dataset.id]; const st = reviewState[f.id] || "";
    el.classList.remove("applied", "kept", "skipped", "cur");
    if (st) el.classList.add(st);
    if (focusFinding && focusFinding.id === f.id) el.classList.add("cur");
  });
  document.querySelectorAll("details.grp").forEach(d => {
    const items = d.querySelectorAll(".fitem");
    if (d.dataset.tier === "fine") { d.querySelector(".gcount").textContent = items.length; return; }
    let done = 0; items.forEach(el => { const st = reviewState[el.dataset.id]; if (st && st !== "skipped") done++; });
    d.querySelector(".gcount").textContent = `${done}/${items.length}`;
  });
}

// --- mini views
function regionFor(f) {
  const b = findBox(f);
  let r0 = b.r0 - 2, r1 = b.r1 + 2, c0 = b.c0 - 2, c1 = b.c1 + 2;
  while (r1 - r0 + 1 < 7) { r0--; r1++; }
  while (c1 - c0 + 1 < 7) { c0--; c1++; }
  // wide or tall findings (lines): give the short side some context so the tile isn't a sliver
  while (r1 - r0 + 1 < 0.6 * (c1 - c0 + 1)) { r0--; r1++; }
  while (c1 - c0 + 1 < 0.6 * (r1 - r0 + 1)) { c0--; c1++; }
  r0 = Math.max(0, r0); c0 = Math.max(0, c0); r1 = Math.min(NR - 1, r1); c1 = Math.min(NC - 1, c1);
  return { r0, r1, c0, c1 };
}
function miniSize(reg) {
  const rw = reg.c1 - reg.c0 + 1, rh = reg.r1 - reg.r0 + 1;
  const S = Math.max(3, Math.floor(98 / Math.max(rw, rh)));
  return { S, w: rw * S, h: rh * S, rw, rh };
}
function drawMiniCells(cv, reg, getIdx, f) {
  const { S, w, h } = miniSize(reg);
  cv.width = w; cv.height = h;
  const g = cv.getContext("2d");
  for (let r = reg.r0; r <= reg.r1; r++) for (let c = reg.c0; c <= reg.c1; c++) {
    g.fillStyle = rgbStr(getIdx(r, c));
    g.fillRect((c - reg.c0) * S, (r - reg.r0) * S, S, S);
  }
  gridMini(g, reg, S, w, h);
  outlineMini(g, reg, S, f);
}
function gridMini(g, reg, S, w, h) {
  if (S < 5) return;
  g.strokeStyle = "rgba(0,0,0,0.18)"; g.lineWidth = 1;
  for (let c = 0; c <= reg.c1 - reg.c0 + 1; c++) { g.beginPath(); g.moveTo(c * S + 0.5, 0); g.lineTo(c * S + 0.5, h); g.stroke(); }
  for (let r = 0; r <= reg.r1 - reg.r0 + 1; r++) { g.beginPath(); g.moveTo(0, r * S + 0.5); g.lineTo(w, r * S + 0.5); g.stroke(); }
}
function outlineMini(g, reg, S, f) {
  g.strokeStyle = "#e5173f"; g.lineWidth = 2;
  for (const [r, c] of f.cells) {
    if (r < reg.r0 || r > reg.r1 || c < reg.c0 || c > reg.c1) continue;
    g.strokeRect((c - reg.c0) * S + 1, (r - reg.r0) * S + 1, S - 2, S - 2);
  }
}
function drawMinis() {
  const f = focusFinding;
  const co = document.getElementById("miniOrig"), cc = document.getElementById("miniCur"), cp = document.getElementById("miniProp");
  if (!f || !f.cells.length) {
    for (const cv of [co, cc, cp]) { cv.width = 98; cv.height = 40; const g = cv.getContext("2d"); g.fillStyle = "#f4f3ef"; g.fillRect(0, 0, 98, 40); g.fillStyle = "#8a877c"; g.font = "11px sans-serif"; g.textAlign = "center"; g.fillText("whole chart", 49, 24); }
    return;
  }
  const reg = regionFor(f), { S, w, h } = miniSize(reg);
  co.width = w; co.height = h;
  const g = co.getContext("2d");
  if (ghostReady) {
    g.imageSmoothingEnabled = true;
    g.drawImage(ghostImg, reg.c0 * GHOST_S, reg.r0 * GHOST_S, (reg.c1 - reg.c0 + 1) * GHOST_S, (reg.r1 - reg.r0 + 1) * GHOST_S, 0, 0, w, h);
    gridMini(g, reg, S, w, h); outlineMini(g, reg, S, f);
  } else {
    g.fillStyle = "#f4f3ef"; g.fillRect(0, 0, w, h); g.fillStyle = "#8a877c"; g.font = "11px sans-serif"; g.textAlign = "center";
    g.fillText(GHOST_SRC ? "loading..." : "no source image", w / 2, h / 2);
  }
  drawMiniCells(cc, reg, (r, c) => cells[r][c], f);
  // PROPOSED: a merge preview wins, then a hovered "other color", then the check's own proposal
  const prop = {};
  if (previewMap) previewMap.forEach((to, key) => { prop[(key / NC | 0) + "," + (key % NC)] = to; });
  else f.cells.forEach(([r, c], i) => {
    const to = (previewColor !== null) ? previewColor : (f.proposed ? f.proposed[i] : null);
    if (to !== null && to !== undefined) prop[r + "," + c] = to;
  });
  drawMiniCells(cp, reg, (r, c) => (prop[r + "," + c] !== undefined ? prop[r + "," + c] : cells[r][c]), f);
  if (!Object.keys(prop).length) {
    const g2 = cp.getContext("2d"); g2.fillStyle = "rgba(255,255,255,0.72)"; g2.fillRect(0, h / 2 - 12, w, 24);
    g2.fillStyle = "#6b685f"; g2.font = "11px sans-serif"; g2.textAlign = "center"; g2.fillText(f.fixes && f.fixes.length ? "hover a fix" : "no proposal", w / 2, h / 2 + 4);
  }
}

function fmtEvidence(ev) {
  if (!ev) return "";
  const parts = [];
  for (const [k, v] of Object.entries(ev)) {
    if (k === "pair_idx" || v === null || v === undefined) continue;
    let val = v;
    if (Array.isArray(v)) val = v.slice(0, 4).join(", ") + (v.length > 4 ? ", ..." : "");
    else if (v && typeof v === "object") val = JSON.stringify(v);
    parts.push(k.replace(/_/g, " ") + ": " + val);
  }
  return parts.join("  ·  ");
}

// --- color merge previews (close colors): whole design, or only the connected area at this location
function cellsOfColor(idx) {
  const out = [];
  for (let r = 0; r < NR; r++) for (let c = 0; c < NC; c++) if (cells[r][c] === idx) out.push([r, c]);
  return out;
}
function connectedArea(idx, seeds) {
  // 8-connected area of color idx that contains / touches the seed cells
  const seen = new Set(), stack = [];
  const push = (r, c) => { if (r < 0 || c < 0 || r >= NR || c >= NC || cells[r][c] !== idx) return; const k = r * NC + c; if (!seen.has(k)) { seen.add(k); stack.push([r, c]); } };
  for (const [r, c] of seeds) for (let dr = -1; dr <= 1; dr++) for (let dc = -1; dc <= 1; dc++) if (Math.abs(dr) + Math.abs(dc) === 1 || (dr === 0 && dc === 0)) push(r + dr, c + dc);
  while (stack.length) { const [r, c] = stack.pop(); for (let dr = -1; dr <= 1; dr++) for (let dc = -1; dc <= 1; dc++) if (dr || dc) push(r + dr, c + dc); }
  return [...seen].map(k => [(k / NC) | 0, k % NC]);
}
function setPreview(list, to, label) {
  previewMap = new Map();
  for (const [r, c] of list) if (cells[r][c] !== to) previewMap.set(r * NC + c, to);
  previewLabel = label; previewTo = to;
  updatePreviewBar(); drawMinis(); render();
}
function clearPreview() { previewMap = null; previewLabel = ""; updatePreviewBar(); drawMinis(); render(); }
function updatePreviewBar() {
  const bar = document.getElementById("previewBar");
  if (!previewMap) { bar.style.display = "none"; return; }
  bar.style.display = "block";
  document.getElementById("previewText").textContent = `Previewing on the chart: ${previewLabel} (${previewMap.size} stitches change). Nothing is applied yet.`;
}
function buildMergeBox(f) {
  const box = document.getElementById("mergeBox");
  box.innerHTML = "";
  const ev = f.evidence || {};
  if (f.check !== "close_colors" || !ev.pair_idx) { box.style.display = "none"; return; }
  const [a, b] = ev.pair_idx;            // a = minority color, b = majority color (design-wide)
  const na = DATA.palette[a].name, nb = DATA.palette[b].name;
  const perLocation = ev.touching_areas === undefined;
  const ca = computeCounts();
  let html = `<h3>Preview a color merge</h3><div class="help">Nothing changes until you apply it. The preview shows on the chart.</div>`;
  html += `<div class="mrow"><button data-m="all-ab">Whole design: replace all ${escapeHtml(na)} (${ca[a]}) with ${escapeHtml(nb)}</button>` +
          `<button data-m="all-ba">Whole design: replace all ${escapeHtml(nb)} (${ca[b]}) with ${escapeHtml(na)}</button></div>`;
  if (perLocation) {
    const areaB = connectedArea(b, f.cells);
    html += `<div class="help" style="margin-top:6px">Only this connected area</div><div class="mrow">` +
            `<button data-m="area-ab">Preview ${f.cells.length} ${escapeHtml(na)} stitches as ${escapeHtml(nb)}</button>` +
            `<button data-m="area-ba">Preview ${areaB.length} ${escapeHtml(nb)} stitches as ${escapeHtml(na)}</button></div>`;
  }
  html += `<div class="help" style="margin-top:6px">The same colors elsewhere stay separate.</div>`;
  box.innerHTML = html; box.style.display = "block";
  box.querySelectorAll("button").forEach(btn => btn.addEventListener("click", () => {
    const m = btn.dataset.m;
    if (m === "all-ab") setPreview(cellsOfColor(a), b, `all ${na} → ${nb}`);
    else if (m === "all-ba") setPreview(cellsOfColor(b), a, `all ${nb} → ${na}`);
    else if (m === "area-ab") setPreview(f.cells.filter(([r, c]) => cells[r][c] === a), b, `this area ${na} → ${nb}`);
    else if (m === "area-ba") setPreview(connectedArea(b, f.cells), a, `this area ${nb} → ${na}`);
  }));
}

// --- lettering fixes (Lettering at risk): two alternative one-click fixes, each with its own cells, none applied by itself
function fixMap(fx) { const m = new Map(); fx.cells.forEach(([r, c], i) => { if (cells[r][c] !== fx.proposed[i]) m.set(r * NC + c, fx.proposed[i]); }); return m; }
function applyFix(f, fx) {
  const patch = [];
  fx.cells.forEach(([r, c], i) => { const to = fx.proposed[i]; if (cells[r][c] !== to) { patch.push({ r, c, from: cells[r][c], to }); cells[r][c] = to; } });
  previewMap = null; previewLabel = "";
  if (patch.length) { patch.fid = f.id; history.push(patch); redoStack = []; }
  reviewState[f.id] = "applied"; saveReview();
  afterEdit();                       // stays on this item so the CURRENT view shows the result (Ctrl+Z undoes it)
}
function buildFixBox(f) {
  const box = document.getElementById("fixBox");
  box.innerHTML = "";
  if (!f.fixes || !f.fixes.length) { box.style.display = "none"; return; }
  const done = reviewState[f.id] === "applied";
  box.innerHTML = `<h3>Optional fixes</h3><div class="help">${done ? "Applied. Ctrl+Z undoes it." : "One click applies it (undoable). Hover to preview in PROPOSED. Neither is automatic."}</div><div class="mrow"></div>`;
  const row = box.querySelector(".mrow");
  f.fixes.forEach(fx => {
    const b = document.createElement("button"); b.className = "fixbtn"; b.dataset.fix = fx.id; b.disabled = done;
    b.innerHTML = `${escapeHtml(fx.label)}<small>${escapeHtml(fx.note || "")}</small>`;
    b.addEventListener("mouseenter", () => { if (done) return; previewMap = fixMap(fx); previewLabel = ""; drawMinis(); render(); });
    b.addEventListener("mouseleave", () => { previewMap = null; previewLabel = ""; drawMinis(); render(); });
    b.addEventListener("click", () => applyFix(f, fx));
    row.appendChild(b);
  });
  box.style.display = "block";
}

function renderChips(f) {
  const el = document.getElementById("chips");
  el.innerHTML = "";
  if (!f.cells.length) return;
  const ids = [];
  const ev = f.evidence || {};
  if (ev.pair_idx) ids.push(...ev.pair_idx);
  else { ids.push(f.current[0]); const p = f.proposed ? f.proposed.find(x => x !== null && x !== undefined) : null; if (p !== null && p !== undefined) ids.push(p); }
  const counts = computeCounts();
  [...new Set(ids)].forEach(i => {
    const d = document.createElement("div"); d.className = "chip";
    d.innerHTML = `<i style="background:${rgbStr(i)}"></i><span><b>${escapeHtml(DATA.palette[i].name)}</b><br><small>${counts[i]} stitches · ${escapeHtml(dmcText(i))}</small></span>`;
    el.appendChild(d);
  });
}

function renderCard() {
  const f = focusFinding;
  const card = document.getElementById("reviewCard");
  if (!f) { card.style.display = "none"; return; }
  card.style.display = "block";
  const list = tierList(f);
  const idx = list.indexOf(f);
  const tierName = f.tier === "recommended" ? "Recommended" : (f.tier === "inspect" ? "Optional inspection" : "Checked, left as is");
  document.getElementById("cardTitle").textContent = `${tierName}  ·  ${f.check_title}  ·  ${idx + 1} of ${list.length}  ·  ${f.cells.length ? "Row " + (findBox(f).r0 + 1) + ", column " + (findBox(f).c0 + 1) : "whole chart"}`;
  document.getElementById("cardMsg").textContent = f.message;
  document.getElementById("cardEvid").textContent = fmtEvidence(f.evidence);
  renderChips(f);
  // default verdict
  const v = f.verdict || {};
  const vb = document.getElementById("verdictBox");
  vb.className = "verdict " + (v.choice === "change" ? "change" : "keep");
  vb.innerHTML = `<div class="vk">${v.choice === "change" ? "RECOMMENDED" : "KEEP CURRENT"}</div><div class="vt">${escapeHtml(v.text || "")}</div><div class="vr">${escapeHtml(v.reason || "")}</div>`;
  const st = reviewState[f.id];
  const stEl = document.getElementById("cardState");
  const changed = f.cells.some(([r, c], i) => cells[r][c] !== f.current[i]);
  stEl.textContent = st === "applied" ? "Applied (undo with Ctrl+Z)" : st === "kept" ? "Kept as is" : st === "skipped" ? "Skipped" :
    (isFine(f) ? "" : (changed ? "Note: these stitches already changed since the check ran." : ""));
  stEl.style.color = st === "applied" ? "var(--ok)" : st === "kept" ? "var(--keep)" : st === "skipped" ? "var(--skip)" : "var(--muted)";
  const fine = isFine(f), rec = f.tier === "recommended";
  const apply = document.getElementById("applyBtn"), keep = document.getElementById("keepBtn");
  apply.style.display = (fine || (!rec && !hasProposal(f))) ? "none" : "";
  apply.textContent = rec ? "Apply" : "Apply anyway";
  apply.className = rec ? "primary" : "";
  keep.style.display = fine ? "none" : "";
  keep.className = rec ? "" : "primary";
  keep.textContent = !f.cells.length ? "Got it · Next" : (rec ? "Keep as is" : "Keep current · Next");
  document.getElementById("altBtn").style.display = (fine || !f.cells.length) ? "none" : "";
  document.getElementById("skipBtn").style.display = fine ? "none" : "";
  apply.disabled = !proposalChanges(f);
  document.getElementById("altStrip").style.display = "none";
  previewColor = null;
  buildMergeBox(f);
  buildFixBox(f);
  updatePreviewBar();
  drawMinis();
}

function refreshReview() { updateProgress(); refreshList(); if (focusFinding) { renderCard(); } }

function focusRegionOnCanvas(f) {
  if (!f.cells.length) return;
  const b = findBox(f);
  const span = Math.max(b.r1 - b.r0 + 1, b.c1 - b.c0 + 1) + 12;
  const px = Math.max(10, Math.min(40, Math.floor(Math.min(wrap.clientWidth, wrap.clientHeight) / span)));
  cellPx = px; updateZoomLabel(); render();
  const cx = (b.c0 + b.c1 + 1) / 2 * cellPx + M + 12, cy = (b.r0 + b.r1 + 1) / 2 * cellPx + M + 12;
  wrap.scrollLeft = cx - wrap.clientWidth / 2;
  wrap.scrollTop = cy - wrap.clientHeight / 2;
}

function selectFinding(f, zoom) {
  previewMap = null; previewLabel = "";
  focusFinding = f;
  renderCard(); refreshList();
  if (zoom) focusRegionOnCanvas(f); else render();
  let d = document.querySelector(`#findList details.grp[data-tier="${tierOf(f)}"][data-title="${f.check_title}"]`);
  if (d) { d.open = true; const w = d.closest("details.tier2"); if (w) w.open = true; }
  document.getElementById("sideBody").scrollTop = 0;       // keep the review card in view
}
function stepFinding(dir) {
  const list = focusFinding ? tierList(focusFinding) : FINDINGS;
  if (!list.length) return;
  let i = list.indexOf(focusFinding);
  i = i < 0 ? (dir > 0 ? 0 : list.length - 1) : (i + dir + list.length) % list.length;
  selectFinding(list[i], true);
}
function nextPending() {
  // the next RECOMMENDED correction without a decision; optional inspections just go to the next one
  if (focusFinding && focusFinding.tier !== "recommended") { stepFinding(1); return; }
  if (!FINDINGS.length) return;
  const start = focusFinding ? FINDINGS.indexOf(focusFinding) : -1;
  for (let k = 1; k <= FINDINGS.length; k++) {
    const f = FINDINGS[(start + k + FINDINGS.length) % FINDINGS.length];
    if (!reviewState[f.id]) { selectFinding(f, true); return; }
  }
  const st = document.getElementById("cardState");
  st.textContent = "Every recommended correction has a decision. Skipped ones stay open in the list."; st.style.color = "var(--ok)";
}

function applyFinding(f, colorOverride) {
  const patch = [];
  if (previewMap && colorOverride === undefined) {
    previewMap.forEach((to, key) => { const r = (key / NC) | 0, c = key % NC; if (cells[r][c] !== to) { patch.push({ r, c, from: cells[r][c], to }); cells[r][c] = to; } });
    previewMap = null; previewLabel = "";
  } else {
    f.cells.forEach(([r, c], i) => {
      const to = (colorOverride !== undefined) ? colorOverride : (f.proposed ? f.proposed[i] : null);
      if (to === null || to === undefined) return;
      if (cells[r][c] !== to) { patch.push({ r, c, from: cells[r][c], to }); cells[r][c] = to; }
    });
  }
  if (patch.length) { patch.fid = f.id; history.push(patch); redoStack = []; }
  reviewState[f.id] = "applied"; saveReview();
  afterEdit();
  nextPending();
}
document.getElementById("applyBtn").addEventListener("click", () => { if (focusFinding) applyFinding(focusFinding); });
document.getElementById("keepBtn").addEventListener("click", () => {
  if (!focusFinding) return;
  previewMap = null;
  reviewState[focusFinding.id] = "kept"; saveReview(); refreshReview(); nextPending();
});
document.getElementById("skipBtn").addEventListener("click", () => {
  if (!focusFinding) return;
  previewMap = null;
  reviewState[focusFinding.id] = "skipped"; saveReview(); refreshReview(); nextPending();
});
document.getElementById("prevBtn").addEventListener("click", () => stepFinding(-1));
document.getElementById("nextBtn").addEventListener("click", () => stepFinding(1));
document.getElementById("nextPendingBtn").addEventListener("click", () => {
  const keep = focusFinding; if (keep && keep.tier !== "recommended") focusFinding = null; nextPending();
});
document.getElementById("previewApply").addEventListener("click", () => { if (focusFinding && previewMap) applyFinding(focusFinding); });
document.getElementById("previewCancel").addEventListener("click", clearPreview);
document.getElementById("altBtn").addEventListener("click", () => {
  const strip = document.getElementById("altStrip");
  if (strip.style.display === "flex") { strip.style.display = "none"; previewColor = null; drawMinis(); return; }
  strip.innerHTML = "";
  DATA.palette.forEach((p, i) => {
    const s = document.createElement("div"); s.className = "asw"; s.style.background = rgbStr(i); s.title = `${p.name} (${dmcText(i)})`;
    s.addEventListener("mouseenter", () => { previewColor = i; drawMinis(); });
    s.addEventListener("mouseleave", () => { previewColor = null; drawMinis(); });
    s.addEventListener("click", () => { if (focusFinding) { const f = focusFinding; previewColor = null; previewMap = null; applyFinding(f, i); } });
    strip.appendChild(s);
  });
  strip.style.display = "flex";
});

// ---------------------------------------------------------------- add words (2026-12-29)
const W = { at: null, grid: null, drag: false };
const wEl = id => document.getElementById(id);
function wordGrid(text, f) {          // same rules as lettering.py render_text (centered lines, empty rows trimmed)
  const missing = new Set(), gap = Math.floor(f.height / 2) + 1;
  const lines = text.replace(/[\u2018\u2019]/g, "'").replace(/[\u201c\u201d]/g, '"').split("\n").map(line => {
    const cols = []; let prev = false;
    for (let ch of line) {
      if (ch === " ") { for (let i = 0; i < f.word_gap; i++) cols.push(null); prev = false; continue; }
      const g = f.glyphs[ch] || f.glyphs[ch.toUpperCase()];
      if (!g) { missing.add(ch); continue; }
      if (prev) for (let i = 0; i < f.letter_gap; i++) cols.push(null);
      for (let x = 0; x < g[0].length; x++) cols.push(g.map(row => row[x] === "X"));
      prev = true;
    }
    return cols;
  });
  const w = Math.max(0, ...lines.map(l => l.length)), pts = [];
  lines.forEach((cols, i) => { const x0 = Math.floor((w - cols.length) / 2); cols.forEach((col, x) => { if (col) col.forEach((on, y) => { if (on) pts.push([i * (f.height + gap) + y, x0 + x]); }); }); });
  if (!pts.length) return { pts, w: 0, h: 0, missing };
  const r0 = Math.min(...pts.map(p => p[0])), c0 = Math.min(...pts.map(p => p[1]));
  pts.forEach(p => { p[0] -= r0; p[1] -= c0; });
  return { pts, h: Math.max(...pts.map(p => p[0])) + 1, w: Math.max(...pts.map(p => p[1])) + 1, missing };
}
function wordColors() {
  const s = wEl("wColor"), was = s.value, lum = i => DATA.palette[i].rgb.reduce((a, b) => a + b, 0);
  const ids = DATA.palette.map((_, i) => i).filter(i => !BARE[i]);
  s.innerHTML = ids.map(i => `<option value="${i}">${escapeHtml(colorName(i))}</option>`).join("");
  s.value = ids.includes(+was) && was !== "" ? was : String(ids.slice().sort((a, b) => lum(a) - lum(b))[0] ?? "");
}
function centerWords() { W.at = [Math.round((NR - W.grid.h) / 2), Math.round((NC - W.grid.w) / 2)]; }
function showWords(recenter) {
  const text = wEl("wText").value, msg = wEl("wMsg"), g = W.grid = wordGrid(text, LETTER_FONTS.fonts[wEl("wFont").value]);
  wordMap = null; wEl("wMove").style.display = "none";
  const lost = g.missing.size ? ` This font doesn’t have ${[...g.missing].join(" ")}, so I left it out.` : "";
  if (!g.pts.length) { W.at = null; msg.textContent = text.trim() ? lost.trim() : ""; render(); return; }
  if (!wEl("wColor").value) { msg.textContent = "Add a DMC color first."; render(); return; }
  if (g.w > NC || g.h > NR) {
    W.at = null; msg.textContent = `Too big: these words are ${g.w} × ${g.h} stitches and your chart is ${NC} × ${NR}. Try a smaller font, fewer letters, or a second line.` + lost; render(); return;
  }
  if (!W.at || recenter) centerWords();
  W.at = [Math.max(0, Math.min(NR - g.h, W.at[0])), Math.max(0, Math.min(NC - g.w, W.at[1]))];
  const to = +wEl("wColor").value, bare = BARE.indexOf(true); wordMap = new Map();
  if (wEl("wClear").checked && bare >= 0) g.pts.forEach(([r, c]) => { for (let y = -1; y <= 1; y++) for (let x = -1; x <= 1; x++) { const R = r + W.at[0] + y, C = c + W.at[1] + x; if (R >= 0 && C >= 0 && R < NR && C < NC && !BARE[cells[R][C]]) wordMap.set(R * NC + C, bare); } });
  g.pts.forEach(([r, c]) => wordMap.set((r + W.at[0]) * NC + c + W.at[1], to));
  msg.textContent = `${g.w} × ${g.h} stitches. Not added yet.` + lost;
  wEl("wMove").style.display = ""; render();
}
function endWords() { wEl("wText").value = ""; W.at = null; W.drag = false; wordMap = null; wEl("wMove").style.display = "none"; wEl("wMsg").textContent = ""; render(); }
wEl("wFont").innerHTML = Object.entries(LETTER_FONTS.fonts).map(([k, f]) => `<option value="${k}">${escapeHtml(f.label)}</option>`).join("");
wEl("wCredit").textContent = Object.values(LETTER_FONTS.fonts).map(f => f.from).filter(n => n !== "original").join(", ");
wEl("wText").addEventListener("input", () => showWords(true));
wEl("wFont").addEventListener("change", () => showWords(true));
wEl("wColor").addEventListener("focus", wordColors); wEl("wColor").addEventListener("change", () => showWords());
wEl("wClear").addEventListener("change", () => showWords());
wEl("wCenter").addEventListener("click", () => showWords(true));
wEl("wCancel").addEventListener("click", endWords);
document.querySelectorAll("#wMove [data-dr]").forEach(b => b.addEventListener("click", () => { W.at[0] += +b.dataset.dr; W.at[1] += +b.dataset.dc; showWords(); }));
wEl("wPlace").addEventListener("click", () => {
  if (!wordMap) return;
  const patch = [];
  wordMap.forEach((to, key) => { const r = (key / NC) | 0, c = key % NC; if (cells[r][c] !== to) { patch.push({ r, c, from: cells[r][c], to }); cells[r][c] = to; } });
  if (patch.length) { history.push(patch); redoStack = []; }
  endWords(); afterEdit(); wEl("wMsg").textContent = "Added. Undo takes it back off.";
});
function wordsTo(e) { const cell = cellFromEvent(e); if (!cell) return; W.at = [cell.r - (W.grid.h >> 1), cell.c - (W.grid.w >> 1)]; showWords(); }
wrap.addEventListener("mousedown", e => { if (!wordMap || e.button !== 0) return; e.stopPropagation(); W.drag = true; wordsTo(e); }, true);
wrap.addEventListener("mousemove", e => { if (!W.drag) return; e.stopPropagation(); wordsTo(e); }, true);
window.addEventListener("mouseup", () => { W.drag = false; }, true);

// ---------------------------------------------------------------- init
document.getElementById("metaText").textContent =
  `${NC} x ${NR} stitches = ${NC * NR} total  |  ${DATA.palette.length} colors  |  mesh ${MESH}`;
try {
  const saved = JSON.parse(localStorage.getItem(SAVE_KEY) || "null");
  if (saved && saved.length === NR && saved[0].length === NC) cells = saved;
} catch (e) { /* ignore: start from the file */ }
try {
  const sp = JSON.parse(localStorage.getItem(PAL_KEY) || "null");
  if (sp && sp.pal && sp.pal.length >= DATA.palette.length) {
    sp.pal.forEach((v, i) => { if (!DATA.palette[i]) DATA.palette.push({}); setPal(i, v); });
    pinned.clear(); (sp.pins || []).forEach(i => pinned.add(i));
    updateBare();
  }
} catch (e) { /* ignore: threads start from the file */ }
if (cells.some(row => row.some(v => !DATA.palette[v]))) cells = original.map(row => row.slice());   // colors didn't come back: start over
document.getElementById("autosaveNote").style.display = "block";

(function initReview() {
  const noteEl = document.getElementById("geomNote");
  if (!CHECK) {
    document.getElementById("reviewMain").style.display = "none";
    document.getElementById("listSection").style.display = "none";
    document.getElementById("reviewEmpty").style.display = "block";
    document.getElementById("emptyMsg").innerHTML = "No Needlepoint Check results for this chart. " +
      (GHOST_SRC ? "" : "There is also no source image attached. ") +
      "Re-run <code>chart_resample.py</code> (the check runs automatically), or run " +
      "<code>needlepoint_check.py CELLS.json --source IMG --box L,T,R,B</code>, then reopen the editor." +
      (GEOM_NOTE ? `<br><br>${escapeHtml(GEOM_NOTE)}` : "");
    return;
  }
  const src = CHECK.source || {};
  const warn = /FALLBACK|no source/i.test(GEOM_NOTE || src.how || "");
  noteEl.className = "geomNote" + (warn ? " warn" : "");
  noteEl.textContent = warn ? (GEOM_NOTE || src.how || "") : "";       // only worth reading when something is off
  const s = CHECK.summary || {};
  if (s.source_agreement !== null && s.source_agreement !== undefined) {
    noteEl.textContent += `${warn ? "  ·  " : ""}${(100 * s.source_agreement).toFixed(1)}% of stitches match your picture.`;
  }
  buildList();
  updateProgress(); refreshList();
  document.getElementById("reviewCard").style.display = "none";
})();

updateZoomLabel();
renderPaletteUI();
renderThreads();
updateBrushBanner();
updateDirty();
updateHistoryButtons();
updateStatus();
render();
showTab(CHECK ? "review" : "edit");
if (window.self !== window.top) requestAnimationFrame(fitAll);      // inside the web page: start with the whole design in view

// Demo / screenshot hooks (headless Chrome): #finding=<id>  #ghost=<0-1>  #under  #center  #edge  #fit  #tab=view|edit|review
// #hover=ROW,COL (1-based) shows the status-bar readout
// #do=apply,undo,redo,keep,skip,alt,next,pv1..pv4 (merge preview buttons),thicken,drop (lettering fixes),pin,swap (first thread row),pick1.. (swap list) (actions run in order, after #finding)
(function hashHooks() {
  const h = (location.hash || "").replace(/^#/, "");
  if (!h) return;
  const o = {}; h.split("&").forEach(kv => { const [k, v] = kv.split("="); o[k] = v === undefined ? "1" : decodeURIComponent(v); });
  if (o.ghost !== undefined) { view.ghost = true; view.ghostOp = Math.max(0, Math.min(1, parseFloat(o.ghost) || 0.5)); document.getElementById("vGhost").checked = true; document.getElementById("vGhostOp").value = Math.round(view.ghostOp * 100); document.getElementById("ghostOpLbl").textContent = Math.round(view.ghostOp * 100) + "%"; }
  if (o.under !== undefined) { view.ghostMode = "under"; document.querySelectorAll("input[name=gmode]").forEach(r => { r.checked = r.value === "under"; }); }
  if (o.center !== undefined) { view.center = true; document.getElementById("vCenter").checked = true; }
  if (o.edge !== undefined) { view.edge = true; document.getElementById("vEdge").checked = true; }
  if (o.fit !== undefined) fitAll();
  if (o.hover) { const [hr, hc] = o.hover.split(",").map(Number); hoverCell = { r: hr - 1, c: hc - 1 }; updateStatus(); }
  if (o.finding && BYID[o.finding]) selectFinding(BYID[o.finding], true);
  if (o.do) o.do.split(",").forEach(a => {
    const click = id => document.getElementById(id).click();
    if (a === "apply") click("applyBtn"); else if (a === "keep") click("keepBtn"); else if (a === "skip") click("skipBtn");
    else if (a === "undo") undo(); else if (a === "redo") redo(); else if (a === "alt") click("altBtn"); else if (a === "next") click("nextBtn");
    else if (a === "thicken" || a === "drop") { const b = document.querySelector(`#fixBox button[data-fix="${a}"]`); if (b) b.click(); }
    else if (a === "pin" || a === "swap") { const b = document.querySelector(`#threadList button[data-act="${a}"]`); if (b) b.click(); }
    else if (a.startsWith("q:")) { swapQuery = decodeURIComponent(a.slice(2)); renderThreads(); }
    else if (a.startsWith("pick")) { const o = document.querySelectorAll("#swapList .th-opt")[parseInt(a.slice(4), 10) - 1]; if (o) o.click(); }
    else if (a.startsWith("pv")) { const b = document.querySelectorAll("#mergeBox button")[parseInt(a.slice(2), 10) - 1]; if (b) b.click(); }
  });
  if (o.tab) showTab(o.tab);
  render();
})();
</script>
</body>
</html>
"""


def make_ghost(img, geom, max_dim=2600):
    """Rectified original artwork (one tile per stitch) as a JPEG data URL + the px-per-stitch scale used."""
    from tools.needlepoint_check import rectified_source
    nc, nr = geom["nc"], geom["nr"]
    pitch = max(geom["px"], geom["py"])
    s = int(round(min(24, max(8, pitch))))
    while s > 4 and max(nc, nr) * s > max_dim:
        s -= 1
    tile = rectified_source(img, geom, s)
    buf = BytesIO()
    tile.save(buf, "JPEG", quality=88)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii"), s


def load_dmc_table():
    """[[num, name, r, g, b], ...] from dmc_match.py (its curated DMC table), embedded so the Threads tab can search and rank by dE2000."""
    try:
        from tools.dmc_match import DMC_ALL as DMC
        return [[str(n), nm, int(rgb[0]), int(rgb[1]), int(rgb[2])] for n, nm, rgb in DMC]
    except Exception as e:
        print(f"[editor] DMC table not loaded ({type(e).__name__}: {e}); the Swap list will be empty")
        return []


def load_stash(path=None):
    """stash.json in the media threads/ folder: {"name":..., "threads":[{"num","name","rgb","in_stock"}]}. It does not exist yet and the editor
    never creates it: a missing or unreadable file just means no stash section in the Swap list."""
    path = Path(path) if path else paths.threads_dir() / "stash.json"
    if not path.exists():
        return None
    try:
        st = json.load(open(path))
        th = [{"num": str(t["num"]), "name": t.get("name", ""), "rgb": [int(v) for v in t["rgb"]], "in_stock": t.get("in_stock", True) is not False}
              for t in st.get("threads", []) if t.get("rgb") and len(t["rgb"]) == 3 and "num" in t]
        print(f"[editor] stash: {len(th)} threads from {path.name}")
        return {"name": st.get("name"), "threads": th}
    except Exception as e:
        print(f"[editor] could not read {path.name} ({type(e).__name__}: {e}); no stash section")
        return None


def build_html(data, safe_name, ghost=None, ghost_scale=16, findings=None, geom_note="", dmc=None, stash=None, editor_source=None):
    def js(obj):
        return json.dumps(obj).replace("</", "<\\/")
    mesh = data.get("mesh")
    title = data.get("name") or safe_name
    html = HTML_TEMPLATE
    html = html.replace("__CHART_DATA__", js(data))
    html = html.replace("__SAFE_NAME__", js(safe_name))
    html = html.replace("__EDITOR_SOURCE__", js(editor_source))
    html = html.replace("__MESH__", js(mesh))
    html = html.replace("__GHOST__", js(ghost))
    html = html.replace("__GHOST_S__", js(ghost_scale))
    html = html.replace("__FINDINGS__", js(findings))
    html = html.replace("__GEOM_NOTE__", js(geom_note))
    html = html.replace("__DMC__", js(load_dmc_table() if dmc is None else dmc))
    html = html.replace("__STASH__", js(stash))
    html = html.replace("__LETTER_FONTS__", (Path(__file__).with_name("letter_fonts.json")).read_text(encoding="utf-8").replace("</", "<\\/"))
    html = html.replace("__PAGE_TITLE__", str(title).replace("<", "&lt;"))
    return html


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                  formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cells_json", help="a <name>_cells.json produced by chart_resample.py")
    ap.add_argument("--out", default=None,
                     help="output HTML path (default: <name>_editor.html next to the JSON)")
    ap.add_argument("--no-open", action="store_true", help="don't open the HTML in a browser")
    ap.add_argument("--original", default=None,
                     help="cells JSON to count 'changed' against (resume editing a "
                          "downloaded *_cells_edited.json without losing the count)")
    ap.add_argument("--source", default=None, help="source image (older JSONs that don't record it)")
    ap.add_argument("--box", default=None, help="L,T,R,B of the chart in the source image (older JSONs)")
    ap.add_argument("--bow-x", type=float, default=0.0)
    ap.add_argument("--bow-y", type=float, default=0.0)
    ap.add_argument("--findings", default=None,
                     help="needlepoint_check.py report (default: <name>_check.json next to the JSON; "
                          "run automatically when missing and a source image is available)")
    ap.add_argument("--no-check", action="store_true", help="don't look for / run the Needlepoint Check")
    ap.add_argument("--no-ghost", action="store_true", help="don't embed the original artwork")
    args = ap.parse_args()

    src = Path(args.cells_json)
    if not src.exists():
        print(f"ERROR: {src} not found")
        sys.exit(1)

    # source image + geometry (additive: an older JSON without them still opens as a plain editor)
    data = json.load(open(src))
    ghost, ghost_s, geom_note, geom = None, 16, "", None
    try:
        from tools.needlepoint_check import load_chart_with_source
        _, img, geom, how = load_chart_with_source(src, source=args.source, box=args.box,
                                                   bow=(args.bow_x, args.bow_y))
        geom_note = how
        if img is not None and geom is not None and not args.no_ghost:
            ghost, ghost_s = make_ghost(img, geom)
            print(f"[editor] original artwork embedded ({len(ghost) // 1024} KB, {ghost_s}px/stitch): {how}")
        else:
            print(f"[editor] no original artwork embedded ({how})")
    except Exception as e:
        geom_note = f"source not loaded ({type(e).__name__}: {e})"
        print(f"[editor] {geom_note}")

    if args.original:
        with open(args.original) as f:
            data["original"] = json.load(f)["cells"]

    name = data.get("name") or src.stem
    safe_name = str(name).replace(" ", "_")

    base = src.stem
    for suf in ("_cells_edited", "_cells"):
        if base.endswith(suf):
            base = base[: -len(suf)]
            break
    base = re.sub(r"_\d+x\d+_\d{4}-\d{2}-\d{2}_\d{4}$", "", base)   # new download names: <name>_<nc>x<nr>_<date>_<HHMM>
    if args.out:
        out_path = Path(args.out)
    else:
        out_path = src.parent / f"{base}_editor.html"

    findings = None
    if not args.no_check:
        if args.findings:
            fpath = Path(args.findings)
        else:                      # next to the cells JSON, else in the design's qa/ (where np chart writes it)
            fpath = src.parent / f"{base}_check.json"
            if not fpath.exists() and (src.parent.parent / "qa" / f"{base}_check.json").exists():
                fpath = src.parent.parent / "qa" / f"{base}_check.json"
        has_source = geom is not None and ghost is not None
        stale, old_mesh, old_size = False, None, None
        if fpath.exists():            # a report from before the Symmetry & spacing check, or (no source) older than these cells
            try:
                rep = json.load(open(fpath))
                was_src = bool((rep.get("source") or {}).get("usable"))
                stale = ("sym_max_diff" not in (rep.get("thresholds") or {}) or
                         (not was_src and fpath.stat().st_mtime < src.stat().st_mtime))
                if was_src and not has_source:
                    stale = False         # never replace a source-backed report with a weaker one
                old_mesh, old_size = rep.get("mesh"), rep.get("size_in")
            except Exception:
                stale = False
        if not fpath.exists() and not has_source and not args.findings and (src.parent.parent / "qa").is_dir():
            fpath = src.parent.parent / "qa" / f"{base}_check.json"
        if (not fpath.exists() and not args.findings) or stale:
            # no source image needed: the structure checks and Symmetry & spacing run on the cells alone (code-drawn charts)
            try:
                from tools.needlepoint_check import check_file
                print("[editor] " + ("check report out of date" if stale else "no check report yet") + "; running the Needlepoint Check")
                _, written = check_file(src, source=args.source, box=args.box, mesh=old_mesh, size_in=old_size,
                                        bow=(args.bow_x, args.bow_y), out=fpath)
            except Exception as e:
                print(f"[editor] Needlepoint Check could not run ({type(e).__name__}: {e})")
        if fpath.exists():
            try:
                findings = json.load(open(fpath))
                print(f"[editor] loaded {len(findings.get('findings', []))} findings from {fpath.name}")
            except Exception as e:
                print(f"[editor] could not read {fpath}: {e}")

    html = build_html(data, safe_name, ghost, ghost_s, findings, geom_note, stash=load_stash(),
                      editor_source=str(src.resolve()))
    out_path.write_text(html)
    print(f"[editor] wrote {out_path}  ({data.get('nc')}x{data.get('nr')} cells, "
          f"{len(data.get('palette', []))} colors)")

    if not args.no_open:
        try:
            subprocess.run(["open", str(out_path)], check=False)
            print(f"[editor] opened {out_path}")
        except Exception as e:
            print(f"*** WARNING: could not open {out_path}: {e} ***")


if __name__ == "__main__":
    main()
