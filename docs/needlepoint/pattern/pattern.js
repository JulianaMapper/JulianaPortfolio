// Pattern maker: picture -> stitch chart -> fixes in Stitch Studio -> .stitchly download.
// Shares worker.js (and so the same saved designs) with the transfer maker.
{
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const M = "/media";
const SCROLL = matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth";
const press = (b, on) => { b.classList.toggle("on", on); b.setAttribute("aria-pressed", on); };
const WORKER = document.body.dataset.worker || "worker.js";
const TRANSFER = document.body.dataset.transfer || "index.html";

// ---------------------------------------------------------------- worker
const ver = document.querySelector("script[src^='pattern.js']")?.src.split("v=")[1] || Date.now();
const worker = new Worker(WORKER + "?v=" + ver);
let seq = 0, logBuf = "";
const waiting = new Map();
worker.onmessage = (e) => {
  const m = e.data;
  if (m.log !== undefined) { logBuf += m.log + "\n"; const p = $("log"); p.textContent += m.log + "\n"; p.scrollTop = p.scrollHeight; return; }
  if (m.progress) { $("status").textContent = m.progress; $("busyText").textContent = m.progress; return; }
  const w = waiting.get(m.id); if (!w) return; waiting.delete(m.id);
  m.ok ? w.res(m.result) : w.rej(new Error(m.error));
};
const call = (op, extra = {}) => new Promise((res, rej) => { const id = ++seq; waiting.set(id, { res, rej }); worker.postMessage({ id, op, ...extra }); });
const np = async (...args) => {
  logBuf = "";
  try { return { rc: await call("np", { args }), out: logBuf }; } catch (e) {      // a crash, not a normal stop: say so instead of going quiet
    $("log").textContent += e.message + "\n";
    return { rc: 1, out: "ABORT: The tool hit a problem. Reload the page and try again. The full report below has the details." };
  }
};
const readJSON = (path) => call("json", { path });
const readBytes = (path) => call("get", { path });
const ls = (path) => call("ls", { path });
const blobURL = (bytes, type = "image/png") => URL.createObjectURL(new Blob([bytes], { type }));

async function busy(text, fn) {
  const t0 = Date.now();
  $("busyText").textContent = text; $("busyTime").textContent = ""; $("busy").classList.add("on");
  const tick = setInterval(() => { $("busyText").textContent = text; $("busyTime").textContent = `${Math.round((Date.now() - t0) / 1000)} s`; }, 1000);
  try { return await fn(); } catch (e) {                     // never fail silently
    $("log").textContent += (e.stack || e.message) + "\n";
    const box = { s1: "chartOut", s2: "fixMsg", s3: "dlOut" }[document.querySelector("section.step.on")?.id];
    if (box) say(box, "The tool hit a problem. Reload the page and try again. The full report below has the details.");
  } finally { clearInterval(tick); $("busy").classList.remove("on"); }
}
function problem(out) {
  let lines = out.split("\n").filter((l) => /ABORT|^np: |Error|error:/.test(l));
  const real = lines.filter((l) => !/Read its message above/.test(l));
  if (real.length) lines = real;
  return lines.join("\n").replace(/^np: /gm, "").replace(/^ABORT: /gm, "") || "Something went wrong. Open “Show the tool's full report” below for details.";
}
function say(where, text, cls = "warn") {
  const box = $(where); box.innerHTML = `<div class="${cls}"></div>`; box.firstChild.textContent = text; box.firstChild.style.whiteSpace = "pre-wrap";
}
async function save(bytes, filename, type) {
  const a = document.createElement("a"); a.href = blobURL(bytes, type); a.download = filename; document.body.append(a); a.click(); a.remove();
}

// ---------------------------------------------------------------- state + nav
let slug = null, design = null, ready = false, fixesDirty = false;
const dpath = (s = slug) => `${M}/designs/${s}`;

async function loadDesign(s) {
  slug = s;
  design = s ? await readJSON(`${dpath()}/design.json`) : null;
  await refreshDesigns(); refreshNav();
}
async function refreshDesigns() {
  const names = (await ls(`${M}/designs`)).sort();
  $("designsBox").hidden = !names.length;
  $("designs").innerHTML = `<option value="">+ New pattern</option>` + names.map((n) => `<option value="${esc(n)}"${n === slug ? " selected" : ""}>${esc(n)}</option>`).join("");
}
function refreshNav() {
  const cells = !!(design && design.cells && design.cells.primary);
  const en = { 1: true, 2: cells, 3: cells };
  document.querySelectorAll("main nav button").forEach((b) => {
    const n = +b.dataset.step; b.disabled = !ready || !en[n]; const ok = n === 1 && cells; b.classList.toggle("done", ok); b.setAttribute("aria-label", b.textContent.trim() + (ok ? ", done" : ""));
  });
}
async function show(n) {
  if (fixesDirty && n !== 2 && !(await askSaveFixes())) return;
  document.querySelectorAll("section.step").forEach((s) => s.classList.toggle("on", s.id === "s" + n));
  document.querySelectorAll("main nav button").forEach((b) => { const on = +b.dataset.step === n; b.classList.toggle("on", on); on ? b.setAttribute("aria-current", "step") : b.removeAttribute("aria-current"); });
  document.body.classList.toggle("wide", n === 2);
  ({ 1: enterPicture, 2: enterFix, 3: enterDownload })[n]?.();
  document.body.classList.toggle("compact", n > 1);
  $("s" + n).querySelector("h2").focus({ preventScroll: true });
  window.scrollTo({ top: 0, behavior: SCROLL });
}
document.querySelectorAll("main nav button").forEach((b) => b.addEventListener("click", () => show(+b.dataset.step)));
$("designs").addEventListener("change", async (e) => { await loadDesign(e.target.value || null); show(e.target.value ? 2 : 1); });

// ---------------------------------------------------------------- step 1: picture -> chart
// Pictures of a real canvas (photo or screenshot) are turned away: that design is somebody's work.
const TURNED_AWAY = {
  canvas: "This looks like a photo or screenshot of a needlepoint canvas, so it can't be used here. Canvas designs belong to the people who drew them. If you love one, please buy it from the designer or a shop. To make your own, start from your own drawing, your own photo of the real thing, or art you have permission to use.",
  screenshot: "This looks like a phone screenshot, so it can't be used here. Please use the original picture file of your own drawing, your own photo, or art you have permission to use.",
  unreadable: "That picture couldn't be opened. Please try a PNG or JPG.",
};
async function turnedAway(path) {       // returns the message to show, or "" when the picture is fine; removes a refused file
  const why = await call("py", { code: `
import os
from tools import canvas_photo_check
_p = ${JSON.stringify(path)}
try:
    _why = canvas_photo_check.check(_p)
except Exception as e:
    print("picture check:", e)
    _why = "unreadable"
if _why:
    os.remove(_p)
_why` });
  return why ? TURNED_AWAY[why] : "";
}

let picFile = null, gridNote = "";
const zone = $("picDrop"), input = $("pic");
zone.addEventListener("dragover", (e) => { e.preventDefault(); zone.classList.add("over"); });
zone.addEventListener("dragleave", () => zone.classList.remove("over"));
zone.addEventListener("drop", (e) => { e.preventDefault(); zone.classList.remove("over"); const f = e.dataTransfer.files[0]; if (f) pick(f); });
input.addEventListener("change", () => { const f = input.files[0]; if (f) pick(f); input.value = ""; });
function pick(f) {
  picFile = f;
  if (!$("name").value.trim()) $("name").value = f.name.replace(/\.[^.]+$/, "").replace(/[_-]+/g, " ");
  $("picName").innerHTML = `<img src="${URL.createObjectURL(f)}" alt="" style="max-height:120px;border-radius:8px;vertical-align:middle;margin-right:10px">${esc(f.name)}`;
  $("chartBtn").disabled = false;
}
function sizeHint() {
  const w = +$("width").value || 0, m = +$("mesh").value;
  $("sizeHint").textContent = w ? `About ${Math.round(w * m)} stitches wide on ${m} mesh.` : "";
}
$("width").addEventListener("input", sizeHint); $("mesh").addEventListener("change", sizeHint); sizeHint();

function enterPicture() {
  if (design && design.cells && design.cells.primary) renderChart(); else $("chartOut").innerHTML = "";
}

$("chartBtn").addEventListener("click", () => busy("Turning the picture into stitches…", async () => {
  if (!ready) return;
  const name = $("name").value.trim() || "My pattern";
  const newPicture = !!picFile;
  if (newPicture) {
    const s = await call("py", { code: `from tools import paths; paths.slugify(${JSON.stringify(name)})` });
    const existing = await ls(`${M}/designs`);
    if (existing.includes(s) && s !== slug) { say("chartOut", `There's already a design called “${name}”. Pick another name, or choose it under “Your designs”.`); return; }
    if (s !== slug || !existing.includes(s)) {
      const safe = picFile.name.replace(/[^\w.-]+/g, "_");
      await call("put", { path: `${M}/ideas/${safe}`, bytes: await picFile.arrayBuffer() });
      const no = await turnedAway(`${M}/ideas/${safe}`);
      if (no) { picFile = null; $("picName").innerHTML = ""; $("name").value = ""; $("chartBtn").disabled = !slug; say("chartOut", no); return; }
      const r = await np("promote", `${M}/ideas/${safe}`, name);
      if (r.rc) { say("chartOut", problem(r.out)); return; }
      await loadDesign(s);
    }
    picFile = null;
  }
  if (!slug) { say("chartOut", "Choose a picture first."); return; }
  if (design && design.stitchly && !design.source_photo) { say("chartOut", "This design came from a Stitchly file, so it's already a chart. Go to “Fix it” or “Download”."); return; }
  const r = await np("chart", slug, "--size-in", $("width").value, "--mesh", $("mesh").value);
  if (r.rc) { say("chartOut", problem(r.out)); return; }
  await loadDesign(slug);
  editorFor = null;
  gridNote = ((m) => m ? `${m[1]} × ${m[2]} squares` : "")(r.out.match(/^\[grid\] counted (\d+) x (\d+) squares/m));
  await renderChart();
}));

async function palette(background = false) {
  // always from the chart as it is now, so colors added or removed in Fix it are counted
  return JSON.parse(await call("py", { code: `from tools import web_views; web_views.threads(${JSON.stringify(slug)}, ${background ? "True" : "False"})` }));
}

function threadList(pal) {
  const note = { white: " · white inside the design", background: " · background", both: " · design and background" };
  return `<ul class="threads">` + pal.map((p) => `<li><span class="sw" style="background:rgb(${p.rgb.map(Number).join(",")})"></span><span><strong>DMC ${esc(p.num)}</strong> ${esc(p.name)} <span style="color:var(--soft)">· ${p.n} stitches${note[p.where] || ""}</span></span></li>`).join("") + `</ul>`;
}

async function chartFigures() {          // the picture beside its chart, both as big as the page allows
  const have = await call("py", { code: `from tools import web_views; web_views.pictures(${JSON.stringify(slug)})` });
  const fig = async (f, cap, alt) => `<figure><figcaption>${cap}</figcaption><img src="${blobURL(await readBytes(`/tmp/_web_${f}.png`))}" alt="${alt}"></figure>`;
  const size = (design && design.size && design.size.stitches_wh || []).join(" by ");
  return `<div class="two-up">${have === "both" ? await fig("picture", "Your picture", "The picture you added") : ""}${await fig("chart", "Your chart: one square is one stitch", `Stitch chart, ${size} stitches`)}</div>`;
}
function sizeText() {
  const s = design && design.size; if (!s || !s.stitches_wh) return "";
  const m = (design.mesh || [])[0], [w, h] = s.stitches_wh;
  return `${w} × ${h} stitches = ${(w / m).toFixed(1)} × ${(h / m).toFixed(1)} in on ${m} mesh`;
}
async function renderChart() {
  const figs = await chartFigures();
  $("chartOut").innerHTML = `
    <div class="card">
      <h3 style="margin-top:0">Your chart: ${esc(sizeText())}</h3>
      ${gridNote ? `<div class="good">This picture was already a stitch chart (like ChatGPT or Gemini make), so it was read square by square: ${esc(gridNote)}. The width box doesn't apply to it.</div>` : ""}
      ${figs}
      <h3>Threads</h3>${threadList(await palette())}
      <p style="color:var(--soft)">Too much detail or too many colors? Try a different width, or a simpler picture.</p>
      <button class="go" id="toFix">Looks close: next, fix it</button>
    </div>`;
  $("toFix").onclick = () => show(2);
}

// ---------------------------------------------------------------- step 2: Stitch Studio
let editorFor = null;
const frame = () => $("studio");

async function enterFix() {
  if (!slug) return;
  if (editorFor === slug && frame().src) return;
  await busy("Opening Stitch Studio and checking the chart…", async () => {
    const r = await np("review", slug, "--no-open");
    if (r.rc) { say("fixMsg", problem(r.out)); return; }
    const qa = await ls(`${dpath()}/qa`);
    const ed = qa.find((f) => f.endsWith("_editor.html"));
    if (!ed) { say("fixMsg", "Stitch Studio couldn't be built. Open “Show the tool's full report” below."); return; }
    let html = new TextDecoder().decode(await readBytes(`${dpath()}/qa/${ed}`));
    // inside this page: our Save button replaces the editor's download + Mac command box
    html = html.replace("</head>", `<style>#cmdBox,#copyCmdBtn,#downloadBtn,#saveHelp,.dev{display:none!important}
      /* phones: chart on top, tools underneath */
      @media(max-width:720px){#app{flex-direction:column}#app>:first-child{flex:0 0 50%!important;width:100%!important;min-height:0}#sidebar{width:100%!important;max-width:none!important;min-width:0!important;flex:1 1 0!important;min-height:0}}</style></head>`);
    if (frame().src) URL.revokeObjectURL(frame().src);
    frame().src = blobURL(new TextEncoder().encode(html), "text/html");
    editorFor = slug; fixesDirty = false;
    $("fixMsg").innerHTML = "";
    frame().onload = () => {
      try {
        frame().contentWindow.document.addEventListener("pointerup", () => { fixesDirty = true; }, true);
        frame().contentWindow.document.addEventListener("keyup", () => { fixesDirty = true; }, true);
      } catch (e) { /* the editor still works; Save just won't be nagged for */ }
    };
  });
}

async function saveFixes() {
  let data;
  try { data = frame().contentWindow.buildExport(); }
  catch (e) { say("fixMsg", "Couldn't read the changes from Stitch Studio: " + e.message); return false; }
  return busy("Saving your fixes…", async () => {
    const path = `${M}/ideas/_pattern_edits.json`;
    await call("put", { path, bytes: new TextEncoder().encode(JSON.stringify(data)) });
    const r = await np("apply-edits", slug, "--file", path, "--no-open");
    if (r.rc && !/no change|nothing changed|identical/i.test(r.out)) { say("fixMsg", problem(r.out)); return false; }
    await loadDesign(slug);
    fixesDirty = false;
    say("fixMsg", "Saved. Your fixes are in the chart.", "good");
    return true;
  });
}
async function askSaveFixes() {
  if (confirmBox()) return saveFixes();
  fixesDirty = false; return true;
}
function confirmBox() { return true; }   // leaving Fix it always keeps the changes (no surprise lost work)

$("saveFixes").addEventListener("click", saveFixes);
$("saveAndNext").addEventListener("click", async () => { if (await saveFixes()) show(3); });

// ---------------------------------------------------------------- step 3: .stitchly download
async function enterDownload() {
  if (!slug) return;
  await busy("Making your Stitchly file…", async () => {
    const out = `${dpath()}/_pattern.stitchly`;
    const r = await np("export-stitchly", slug, "-o", out);
    if (r.rc) { say("dlOut", problem(r.out)); return; }
    const png = await call("py", { code: `
import numpy as np
from PIL import Image
from tools import paths
d = paths.load_design(${JSON.stringify(slug)})
a = np.load(paths.primary_cells(${JSON.stringify(slug)}, d))
h, w = a.shape[:2]; s = max(1, min(20, 640 // max(w, h)))
Image.fromarray(a[:, :, :3].astype("uint8")).resize((w * s, h * s), Image.NEAREST).save("/tmp/_pattern_preview.png")
"ok"` });
    const prev = await readBytes("/tmp/_pattern_preview.png");
    const bytes = await readBytes(out);
    const line = (r.out.match(/\d+ x \d+ stitches on .*$/m) || [""])[0];
    const base = (design.name || slug).replace(/[\/\\:*?"<>|]+/g, "-");
    const mesh = (design.mesh || [13])[0];
    $("dlOut").innerHTML = `
      <div class="good"><strong>Your Stitchly file is ready.</strong> ${esc(line)}</div>
      <div class="pics">
        <figure><img src="${blobURL(prev)}" alt="The finished chart" style="image-rendering:pixelated;max-width:420px"><figcaption>White touching the edge stays bare canvas. White inside the design is stitched in DMC B5200.</figcaption></figure>
        <div>
          <p><button class="go" id="getStitchly">Download ${esc(base)}.stitchly</button></p>
          <p style="color:var(--soft)">Open it in the Stitchly app (AirDrop or save it to Files on your iPhone or iPad).</p>
          <h3>Threads</h3>${threadList(await palette())}
        </div>
      </div>
      <a class="huge" id="toTransfer" href="${TRANSFER}?design=${encodeURIComponent(slug)}">Make a sublimation transfer with it →<small>Pick a background, scan your blank canvas, and print it to press on</small></a>`;
    $("getStitchly").onclick = () => save(bytes, `${base}-${mesh}mesh.stitchly`, "application/octet-stream");
  });
}


// rights checkboxes: the drop zone stays locked until it's ticked
for (const [box, zone] of [["rightsUp", "picDrop"], ["rightsTr", "scanDrop"]]) {
  if (!$(box) || !$(zone)) continue;
  const sync = () => { $(zone).classList.toggle("locked", !$(box).checked); $(zone).querySelector("input[type=file]").disabled = !$(box).checked; localStorage.setItem("np_" + box, $(box).checked ? "1" : ""); };
  $(box).checked = !!localStorage.getItem("np_" + box); $(box).onchange = sync; sync();
}

// ---------------------------------------------------------------- boot
(async () => {
  $("busy").classList.add("on");
  try {
    await call("boot");
    ready = true;
    $("status").textContent = "Ready. Your patterns stay in this browser.";
    await refreshDesigns(); refreshNav();
  } catch (e) {
    $("status").textContent = "Couldn't start: " + e.message;
    say("chartOut", "The tools couldn't load: " + e.message + "\nThey work best in a current Chrome, Edge or Safari on a computer.");
  } finally { $("busy").classList.remove("on"); }
})();
}
