{
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const M = "/media";
const SCROLL = matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth";
const press = (b, on) => { b.classList.toggle("on", on); b.setAttribute("aria-pressed", on); };
const PRACTICE = "practice-needle";

// ---------------------------------------------------------------- worker
const worker = new Worker("worker.js?v=" + (document.querySelector("script[src^='app.js']")?.src.split("v=")[1] || Date.now()));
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
    return { rc: 1, out: /MemoryError|out of memory/i.test(e.message)
      ? "ABORT: That picture is too big for this browser's memory. Reload the page and try a smaller scan."
      : "ABORT: The tool hit a problem. Reload the page and try again. The full report below has the details." };
  }
};
const readJSON = (path) => call("json", { path });
const readBytes = (path) => call("get", { path });
const ls = (path) => call("ls", { path });

const CRASHED = "The tool hit a problem. Reload the page and try again. The full report below has the details.";
async function busy(text, fn) {
  const t0 = Date.now();
  $("busyText").textContent = text; $("busyTime").textContent = ""; $("busy").classList.add("on");
  const tick = setInterval(() => { $("busyText").textContent = text; $("busyTime").textContent = `${Math.round((Date.now() - t0) / 1000)} s`; }, 1000);
  try { return await fn(); } catch (e) {                     // never fail silently
    $("log").textContent += (e.stack || e.message) + "\n";
    const sec = document.querySelector("section.step.on");
    if (sec) { alertBox(sec.id, /MemoryError|out of memory/i.test(e.message) ? "That file is too big for this browser's memory. Reload the page and try again." : CRASHED); sec.scrollIntoView(); }
  } finally { clearInterval(tick); $("busy").classList.remove("on"); }
}
const blobURL = (bytes, type = "image/png") => URL.createObjectURL(new Blob([bytes], { type }));

// ---------------------------------------------------------------- state
let slug = null, design = null, ready = false, lastDots = {}, gridNote = "";
const dpath = (s = slug) => `${M}/designs/${s}`;

async function loadDesign(s) {
  slug = s;
  design = s ? await readJSON(`${dpath()}/design.json`) : null;
  await refreshDesigns();
  refreshNav();
}

async function refreshDesigns() {
  const names = (await ls(`${M}/designs`)).sort();
  $("designsBox").hidden = !names.length;
  $("designs").innerHTML = `<option value="">+ New design</option>` + names.map((n) => `<option value="${esc(n)}"${n === slug ? " selected" : ""}>${esc(n)}</option>`).join("");
}

function refreshNav() {
  const has = !!design, cells = has && design.cells && design.cells.primary, built = has && madeFile();
  const en = { 1: true, 2: has, 3: !!cells, 4: !!cells, 5: !!built };
  const done = { 1: has, 2: !!cells, 3: has && design.background_pick !== undefined, 4: !!built, 5: false };
  document.querySelectorAll("main nav button").forEach((b) => {
    const n = +b.dataset.step; b.disabled = !ready || !en[n]; b.classList.toggle("done", !!done[n]); b.setAttribute("aria-label", b.textContent.trim() + (done[n] ? ", done" : ""));
  });
}

function show(n) {
  document.querySelectorAll("section.step").forEach((s) => s.classList.toggle("on", s.id === "s" + n));
  document.querySelectorAll("main nav button").forEach((b) => { const on = +b.dataset.step === n; b.classList.toggle("on", on); on ? b.setAttribute("aria-current", "step") : b.removeAttribute("aria-current"); });
  ({ 2: enterSize, 3: enterBackground, 4: enterScan, 5: enterPrint })[n]?.();
  document.body.classList.toggle("compact", n > 1);
  $("s" + n).querySelector("h2").focus({ preventScroll: true });
  window.scrollTo({ top: 0, behavior: SCROLL });
}
document.querySelectorAll("main nav button").forEach((b) => b.addEventListener("click", () => show(+b.dataset.step)));
$("designs").addEventListener("change", async (e) => { await loadDesign(e.target.value || null); show(e.target.value ? 2 : 1); });

// plain-English failure: the tool's own ABORT / np: lines
function problem(out) {
  let lines = out.split("\n").filter((l) => /ABORT|^np: |Error|error:/.test(l));
  const real = lines.filter((l) => !/Read its message above/.test(l));
  if (real.length) lines = real;
  const txt = lines.join("\n").replace(/^np: /gm, "").replace(/^ABORT: /gm, "")
    .replace(/ ?Check _qa_dots_zoom\.png and set DOT_OVERRIDE for the bad corner\./g, "")
    .replace(/\(np transfer \.\.\. --tight\)/g, "")
    .replace(/,? or rerun with --tight\s+to press it anyway\./g, ", or use the button below to press it anyway.");
  return txt || "Something went wrong. Open “Show the tool's full report” below for details.";
}

// ---------------------------------------------------------------- step 1: picture
function dropZone(zone, input, onFile) {
  zone.addEventListener("dragover", (e) => { e.preventDefault(); zone.classList.add("over"); });
  zone.addEventListener("dragleave", () => zone.classList.remove("over"));
  zone.addEventListener("drop", (e) => { e.preventDefault(); zone.classList.remove("over"); const f = e.dataTransfer.files[0]; if (f) onFile(f); });
  input.addEventListener("change", () => { const f = input.files[0]; if (f) onFile(f); input.value = ""; });
}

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

dropZone($("picDrop"), $("pic"), async (file) => {
  if (!ready) return;
  const typed = $("name").value;
  $("s1").querySelector(".msg")?.remove();
  let name = $("name").value.trim() || file.name.replace(/\.[^.]+$/, "").replace(/[_-]+/g, " ").replace(/\s*\d+\s*mesh$/i, "").trim();
  $("name").value = name;
  const safe = file.name.replace(/[^\w.-]+/g, "_");
  const stitchly = /\.stitchly$/i.test(file.name);
  await busy(stitchly ? "Reading your Stitchly chart…" : "Adding your picture…", async () => {
    await call("put", { path: `${M}/ideas/${safe}`, bytes: await file.arrayBuffer() });
    if (!stitchly) {
      const no = await turnedAway(`${M}/ideas/${safe}`);
      if (no) { $("name").value = typed; alertBox("s1", no); return; }
    }
    const s = await call("py", { code: `from tools import paths; paths.slugify(${JSON.stringify(name)})` });
    const r = stitchly ? await np("import-stitchly", `${M}/ideas/${safe}`, "--name", name)
                       : await np("promote", `${M}/ideas/${safe}`, name);
    if (r.rc) { alertBox("s1", problem(r.out)); return; }
    await loadDesign(s);
    show(2);
  });
});

$("practice").addEventListener("click", () => busy("Setting up the practice needle…", async () => {
  if (!(await ls(`${M}/designs`)).includes(PRACTICE)) {
    const r = await np("practice"); if (r.rc) { alertBox("s1", problem(r.out)); return; }
  }
  $("width").value = "1.5"; $("mesh").value = "18";
  await loadDesign(PRACTICE); show(2);
}));

function alertBox(sectionId, text, cls = "warn") {
  const sec = $(sectionId); sec.querySelector(".msg")?.remove();
  const d = document.createElement("div"); d.className = cls + " msg"; d.textContent = text; d.style.whiteSpace = "pre-wrap";
  sec.querySelector("h2").after(d);
}

// ---------------------------------------------------------------- step 2: size
function sizeHint() {
  const w = +$("width").value || 0, m = +$("mesh").value;
  $("sizeHint").textContent = w ? `About ${Math.round(w * m)} stitches wide on ${m} mesh. Small designs (about 3 in on 13 mesh) are quicker and more forgiving.` : "";
}
$("width").addEventListener("input", sizeHint); $("mesh").addEventListener("change", sizeHint);

function sizeText() {
  const s = design && design.size;
  if (!s || !s.stitches_wh) return "";
  const m = (design.mesh || [])[0], [w, h] = s.stitches_wh;
  return `Right now it's ${w} × ${h} stitches = ${(w / m).toFixed(1)} × ${(h / m).toFixed(1)} in on ${m} mesh.`;
}

async function enterSize() {
  const fromStitchly = !!(design && design.stitchly);
  $("sizeCard").hidden = fromStitchly;
  $("sizeNow").textContent = fromStitchly ? `From your Stitchly chart: ${sizeText().replace(/^Right now it's /, "")} Used exactly as charted.`
    : sizeText() || "Choose how wide the finished design should be. Height follows the picture's shape.";
  if (design && design.mesh && design.mesh[0]) $("mesh").value = String(design.mesh[0]);
  sizeHint();
  if (design && design.cells && design.cells.primary) await renderChart();
  else $("chartOut").innerHTML = "";
}

$("chartBtn").addEventListener("click", () => busy("Turning the picture into stitches…", async () => {
  const r = await np("chart", slug, "--size-in", $("width").value, "--mesh", $("mesh").value);
  if (r.rc) { $("chartOut").innerHTML = `<div class="warn"></div>`; $("chartOut").firstChild.textContent = problem(r.out); return; }
  await loadDesign(slug);
  gridNote = ((m) => m ? `${m[1]} × ${m[2]} squares` : "")(r.out.match(/^\[grid\] counted (\d+) x (\d+) squares/m));
  $("sizeNow").textContent = sizeText();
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

async function renderChart() {
  const pal = await palette(), figs = await chartFigures();
  $("chartOut").innerHTML = `
    <div class="card">
      <h3 style="margin-top:0">Look it over</h3>
      <p>${design && design.stitchly ? "This is your Stitchly chart, exactly as it will be printed." : "The chart is what will be printed. A wrong square gets stitched, so check it now."}</p>
      ${gridNote ? `<div class="good">This picture was already a stitch chart (like ChatGPT or Gemini make), so it was read square by square: ${esc(gridNote)}. The width box doesn't apply to it.</div>` : ""}
      ${figs}
      <h3>Threads</h3>${threadList(pal)}
      ${design && design.stitchly ? "" : `<p style="color:var(--soft)">Not right? Try a different width, or a simpler picture with fewer colors.</p>`}
      <button class="go" id="toBg">Looks good: next, background</button>
    </div>`;
  $("toBg").onclick = () => show(3);
}

// ---------------------------------------------------------------- step 3: background
function designInches() {
  const st = design && design.size && design.size.stitches_wh, m = design && (design.mesh || [])[0];
  return st && m ? [st[0] / m, st[1] / m] : [3, 3];
}
async function enterBackground() {
  const qa = await ls(`${dpath()}/qa`);
  if (design.background_pick !== undefined && qa.some((f) => f.endsWith("_background_options.html"))) return renderOptions();
  askHelp();
}
function askHelp() {
  $("bgOut").innerHTML = `
    <div class="card">
      <h3 style="margin-top:0">Want help with a background?</h3>
      <p>A background fills the canvas around your design, so it finishes as a neat circle. Or leave the canvas bare and stitch just the design.</p>
      <div class="row"><button class="go" id="bgYes">Yes, help me pick one</button><button class="alt" id="bgNo">No thanks, just my design</button></div>
    </div>`;
  $("bgYes").onclick = askSize;
  $("bgNo").onclick = () => pick(0, true);
}
function askSize() {
  const [w, h] = designInches(), longest = Math.max(w, h);
  const min = Math.ceil((longest + 0.15) * 4) / 4;
  const sizes = [min, min + 0.5, min + 1];
  const m = (design.mesh || [13])[0];
  $("bgOut").innerHTML = `
    <div class="card">
      <h3 style="margin-top:0">What size circle?</h3>
      <p>Your design is ${w.toFixed(1)} × ${h.toFixed(1)} in. The circle goes around it.</p>
      <div class="chips" id="sizeChips">${sizes.map((s, i) => `<button class="chip${i === 1 ? " on" : ""}" aria-pressed="${i === 1}" data-s="${s}">${s} in<br><small>${i === 0 ? "snug" : i === 1 ? "a little room" : "roomy"} · ${Math.round(s * m)} stitches</small></button>`).join("")}
        <label class="chip">Other<input type="number" id="sizeOther" min="${min}" max="14" step="0.25" placeholder="${min + 1.5}" style="width:5em"> in</label></div>
      <h3>What kind?</h3>
      <div class="chips" id="kindChips">
        <button class="chip on" aria-pressed="true" data-k="decorative">Decorative stitches<br><small>textured fills: mosaic, Scotch, Hungarian…</small></button>
        <button class="chip" aria-pressed="false" data-k="generic">Colors and patterns<br><small>gingham, stripes, dots, confetti…</small></button>
      </div>
      <p style="margin-top:16px"><button class="go" id="bgShow">Show me background ideas</button></p>
    </div>`;
  const chipGroup = (id) => $(id).querySelectorAll("button.chip").forEach((c) => c.onclick = () => {
    $(id).querySelectorAll("button.chip").forEach((x) => press(x, x === c)); if (id === "sizeChips") $("sizeOther").value = "";
  });
  chipGroup("sizeChips"); chipGroup("kindChips");
  $("sizeOther").oninput = () => $("sizeChips").querySelectorAll("button.chip").forEach((x) => press(x, false));
  $("bgShow").onclick = () => {
    const other = +$("sizeOther").value;
    const size = other || +($("sizeChips").querySelector("button.chip.on")?.dataset.s || sizes[1]);
    const kind = $("kindChips").querySelector("button.chip.on")?.dataset.k || "decorative";
    makeOptions(size, kind);
  };
}
function makeOptions(size, kind) {
  return busy("Drawing background ideas…", async () => {
    const r = await np("review", slug, "--no-open", "--bg-size", String(size), "--set", kind);
    if (r.rc) { $("bgOut").innerHTML = `<div class="warn"></div>`; $("bgOut").firstChild.textContent = problem(r.out); return; }
    await renderOptions();
  });
}
async function pick(n, next = false) {
  return busy("Saving your pick…", async () => {
    const r = await np("background", slug, n === 0 ? "none" : String(n));
    if (r.rc) { alertBox("s3", problem(r.out)); return; }
    const d = await readJSON(`${dpath()}/design.json`); d.background_pick = n;
    await call("setjson", { path: `${dpath()}/design.json`, value: d });
    await loadDesign(slug);
    if (next) show(4); else await renderOptions();
  });
}

async function renderOptions() {
  const qa = await ls(`${dpath()}/qa`);
  const f = qa.find((x) => x.endsWith("_background_options.html"));
  const html = new TextDecoder().decode(await readBytes(`${dpath()}/qa/${f}`));
  const doc = new DOMParser().parseFromString(html, "text/html");
  const opts = [...doc.querySelectorAll("figure")].map((fig) => {
    const b = fig.querySelector("figcaption b")?.textContent || "";
    const m = b.match(/#(\d+)\s*(.*)/);
    const src = fig.querySelector("img")?.getAttribute("src") || "";
    return { n: m ? +m[1] : null, label: m ? m[2].trim() : b, src: src.startsWith("data:image/") ? src : "",
             dmc: [...fig.querySelectorAll("li")].map((li) => li.childNodes[1]?.textContent?.trim() || "").filter(Boolean) };
  }).filter((o) => o.n !== null);
  const cur = design.background_pick;
  $("bgOut").innerHTML = `<div class="opts">` + opts.map((o) => `
    <button data-n="${o.n}" class="${cur === o.n ? "on" : ""}" aria-pressed="${cur === o.n}">
      ${o.src ? `<img src="${o.src}" alt="">` : ""}<strong>${esc(o.label)}</strong>
      ${o.dmc.length ? `<br><span style="color:var(--soft)">${o.dmc.map(esc).join(" · ")}</span>` : ""}</button>`).join("") + `</div>
    <div class="nextbar"><button class="go" id="toScan" ${cur === undefined ? "disabled" : ""}>${cur === undefined ? "Pick one to continue" : "Next: get it onto your canvas"}</button>
      <button class="alt" id="bgAgain">Change the size or kind</button></div>`;
  $("bgOut").querySelectorAll(".opts button").forEach((b) => b.onclick = () => pick(+b.dataset.n));
  $("bgAgain").onclick = askSize;
  $("toScan").onclick = () => show(4);
}

// ---------------------------------------------------------------- step 4: onto the canvas (trace | transfer | direct)
// design.web = { method, scans: {transfer, direct}, trace: {file, holes4} }: a carrier scan is never used for a transfer, or the reverse
const newestScan = () => { const c = design && design.canvas; return Array.isArray(c) ? c[c.length - 1] : c; };
const web = () => (design && design.web) || {};
const method = () => web().method || (design && design.transfer && design.transfer.built ? "transfer" : null);
const scanFile = () => {
  const s = web().scans || {}, m = method();
  if (s[m]) return s[m];
  return m === "transfer" && !s.direct ? newestScan() : null;     // designs made before there was a choice
};
function madeFile() {
  const t = (design && design.transfer) || {}, m = method();
  return m === "trace" ? web().trace : m === "direct" ? t.direct_built : m === "transfer" ? t.built : null;
}
async function saveWeb(patch) {
  const d = await readJSON(`${dpath()}/design.json`);
  d.web = { ...(d.web || {}), ...patch };
  await call("setjson", { path: `${dpath()}/design.json`, value: d });
  design = d; refreshNav();
}
function showMethod() {
  const m = method();
  document.querySelectorAll("[data-for]").forEach((e) => { e.hidden = e.dataset.for !== m; });
  document.querySelectorAll("#methods button").forEach((b) => { const on = b.dataset.m === m; b.classList.toggle("on", on); b.setAttribute("aria-pressed", on); });
  $("rightsTr").closest("label").hidden = !m;
  $("scanDrop").hidden = !m || m === "trace";
  const has = !!scanFile();
  $("scanFirst").hidden = has; $("howTransfer").open = $("howDirect").open = !has;      // once a scan is in, the how-to folds away
  document.querySelectorAll("a.paper").forEach((a) => { a.href = `img/practice_canvas_${(design && design.mesh || [13])[0] === 18 ? 18 : 13}.pdf`; });
  $("scanBig").textContent = m === "direct" ? "Drop the scan of your taped, marked sheet here" : "Drop your 600 DPI canvas scan here";
}
document.querySelectorAll("#methods button").forEach((b) => b.addEventListener("click", async () => {
  if (!ready || !slug) return;
  await saveWeb({ method: b.dataset.m }); await enterScan();
}));
function needRights() {
  if ($("rightsTr").checked) return false;
  alertBox("s4", "Tick the rights box first: it confirms you have the rights to print this design."); $("rightsTr").focus(); return true;
}
function warnIn(id, text) { $(id).innerHTML = `<div class="warn"></div>`; $(id).firstChild.textContent = text; }

// a letter page at exact size
async function pagePDF(png) {
  const pdf = png.replace(/\.png$/, "_print.pdf");
  await call("py", { code: `
from PIL import Image
im = Image.open(${JSON.stringify(png)}); im.convert("RGB").save(${JSON.stringify(pdf)}, "PDF", resolution=round(im.info["dpi"][0]), quality=95)` });
  return readBytes(pdf);
}
const CAL = `${M}/calibration/carrier`;
for (const [id, args, file, name] of [["cal1", ["--calibrate"], "calibration_pass1", "Printer test page 1"], ["cal2", ["--pass2"], "calibration_pass2", "Printer test page 2"], ["carrierBtn", [], "carrier_letter", "Marked sheet"]]) {
  $(id).onclick = () => busy("Making the page…", async () => {
    const r = await np("carrier", "--dry-run", ...args);
    if (r.rc) { alertBox("s4", problem(r.out)); return; }
    await save(await pagePDF(`${CAL}/${file}.png`), `${name}.pdf`, "application/pdf");
  });
}
// file an uploaded scan as a PNG that knows its DPI; returns [path, dpi, guessed]
async function uploadScan(file, maxDpi = 0) {        // maxDpi: shrink bigger scans (the marked sheet and the printer test only need 300)
  const tmp = `${M}/ideas/_scan_upload_${file.name.replace(/[^\w.-]+/g, "_")}`;
  await call("put", { path: tmp, bytes: await file.arrayBuffer() });
  const info = await call("py", { code: `
from PIL import Image
im = Image.open(${JSON.stringify(tmp)}); dpi = im.info.get("dpi"); d = round(dpi[0]) if dpi and dpi[0] else 600
out = ${JSON.stringify(tmp)}.rsplit(".", 1)[0] + "_scan.png"
im = im.convert("RGB")
if ${maxDpi} and d > ${maxDpi} * 1.2:
    im = im.resize((round(im.width * ${maxDpi} / d), round(im.height * ${maxDpi} / d)), Image.LANCZOS); d = ${maxDpi}
im.save(out, dpi=(d, d)); f"{out}|{d}|{0 if dpi and dpi[0] else 1}"` });
  await call("rm", { path: tmp });
  const [png, dpi, guessed] = String(info).split("|");
  return [png, +dpi, guessed === "1"];
}
dropZone($("calDrop"), $("cal"), (file) => ready && busy("Measuring your test sheet…", async () => {
  const [png] = await uploadScan(file, 300);
  const r = await np("carrier", "--measure", png);
  if (r.rc) { warnIn("calOut", problem(r.out)); return; }
  const o = await readJSON(`${CAL}/calibration_result.json`);
  const mesh = (design.mesh || [13])[0], hole = 25.4 / mesh;
  if (o.pass2_shift_mm === undefined) { warnIn("calOut", "Page 1 looks fine, but I can't find the red dots from page 2. Print page 2 on the same sheet, then scan it again."); return; }
  const slip = o.pass2_shift_mm + o.pass2_spread_mm, worst = Math.max(slip, o.four_dot_p95_mm);
  const pct = Math.round(100 * worst / hole);
  const [cls, msg] = worst <= 0.25 ? ["good", "Your printer looks steady enough to try."] : worst <= 0.35 ? ["note", "Borderline. Colors may look a little soft at the edges of a stitch."] : ["warn", "Too far off. Colors would miss the holes, so trace it or press it on instead."];
  $("calOut").innerHTML = `<div class="${cls}"><strong>${msg}</strong><br>It landed up to ${worst.toFixed(2)} mm off, about ${pct}% of a stitch on ${mesh} mesh.${cls === "warn" ? "" : " Canvas is thicker than paper, so test a scrap too."}</div>`;
}));

// trace sheet
const holesHint = () => {
  const n = +$("holes4").value, m = (design && design.mesh || [13])[0];
  $("holesHint").textContent = n ? `That's ${(n / 4).toFixed(2)} holes per inch.` : `Leave it empty to use exactly ${m} per inch. Fine for something small; a bigger design will drift off the holes.`;
};
$("holes4").addEventListener("input", () => { holesHint(); $("traceOut").innerHTML = ""; });
$("traceBtn").onclick = () => {
  if (needRights()) return;
  const n = +$("holes4").value, m = (design.mesh || [13])[0];
  if (n && Math.abs(n / 4 - m) > m * 0.12) { warnIn("traceOut", `${n} holes in 4 inches is ${(n / 4).toFixed(1)} per inch, but this design is set to ${m} mesh. Count again, or change the mesh in step 2.`); return; }
  return busy("Drawing your trace sheet…", async () => {
    $("traceOut").innerHTML = "";
    const r = await np("noscan", slug, "--trace", ...(n ? ["--hpi", String(n / 4)] : ["--nominal"]));
    if (r.rc) { warnIn("traceOut", problem(r.out)); return; }
    const f = (r.out.match(/saved \S*\/transfer\/(\S+_trace\.png)/) || [])[1];
    if (!f) { warnIn("traceOut", "The trace sheet wasn't saved. Open the full report below for details."); return; }
    await saveWeb({ trace: { file: `transfer/${f}`, holes4: n || null } });
    show(5);
  });
};

async function enterScan() {
  $("scanOut").innerHTML = "";
  $("s4").querySelector(".msg")?.remove();
  showMethod();
  if (method() === "trace") { $("holes4").placeholder = String(4 * (design.mesh || [13])[0]); $("holes4").value = web().trace?.holes4 || ""; $("traceOut").innerHTML = ""; holesHint(); return; }
  if (scanFile()) {
    const built = madeFile();
    $("scanOut").innerHTML = `<div class="card"><p>This design has a canvas scan: <code>${esc(scanFile())}</code>. Drop a new one above to replace it.</p>
      <button class="go" id="buildBtn">${built ? "Rebuild" : "Build"} the ${method() === "direct" ? "print" : "transfer"}</button></div><div id="tOut"></div>`;
    $("buildBtn").onclick = () => build();
    if (built && built.scan === scanFile()) await drawResult();
  }
}

dropZone($("scanDrop"), $("scan"), async (file) => {
  if (!ready || !slug) return;
  await busy("Reading your scan and fitting your design to it (about a minute)…", async () => {
    const [png, dpi, guessed] = await uploadScan(file, method() === "direct" ? 300 : 0);   // a full page at 600 DPI runs the browser out of memory
    const earlier = web().scans || { transfer: newestScan() };     // scans from before there was a choice were for pressing
    const r = await np("canvas", slug, png);
    if (r.rc) { $("scanOut").innerHTML = `<div class="warn"></div>`; $("scanOut").firstChild.textContent = problem(r.out); return; }
    await loadDesign(slug);
    await saveWeb({ scans: { ...earlier, [method()]: newestScan() } });
    await enterScan();
    if (method() === "transfer" && dpi < 590) alertBox("s4", `This scan is ${dpi} DPI. It may work, but scan at 600 DPI if the circles miss.`);
    else if (guessed && method() === "transfer") alertBox("s4", "Your scan didn't say its DPI, so we're treating it as 600 DPI (what this page asks for).", "note");
    await build();
  });
});

let lastExtra = [];                        // "print it anyway" choices, kept when the pin-pricks are fixed
async function build(extra = []) {
  lastExtra = extra;
  if ($("rightsTr") && !$("rightsTr").checked) { show(4); alertBox("s4", "Tick the box above first: it confirms you have the rights to print this design."); $("rightsTr").focus(); return; }
  await busy("Finding every hole in your canvas and painting the design on it…", async () => {
    const direct = method() === "direct";
    const args = [direct ? "direct" : "transfer", slug, "--no-open", "--scan", scanFile(), ...extra];
    if (slug === PRACTICE && !extra.length) args.push("--place", "center", "--tight");   // the practice canvas is tiny
    const r = await np(...args);
    lastDots = {};
    for (const m of r.out.matchAll(/dot (TL|TR|BL|BR): \(([\d.]+), ([\d.]+)\)/g)) lastDots[m[1]] = [+m[2], +m[3]];
    const orient = (r.out.match(/orientation (?:CONFIRMED )?on (TL|TR|BL|BR)/) || [])[1];
    if (orient) lastDots._o = orient;
    await loadDesign(slug);
    if (r.rc) {
      const msg = problem(r.out);
      const tooBig = /less than 1 in of canvas/.test(r.out), crashed = /Reload the page and try/.test(msg);
      const gaps = !extra.includes("--allow-gaps") && r.out.match(/(\d+) tent-stitch gap/);
      if (gaps) {
        const where = /\/transfer\//.test(location.pathname) ? "../pattern/" : "pattern.html";
        $("tOut").innerHTML = `<div class="warn">This design has ${gaps[1]} spot${gaps[1] === "1" ? "" : "s"} where a diagonal line will look broken once it's stitched, because the stitches only touch at a corner. One extra stitch at each spot joins the line.</div>
          <p>To fix it, open the <a href="${where}">Pattern maker</a>, choose this design under “Your designs”, and use the Review tab in Stitch Studio. Then come back here and build it again.</p>
          <p><button class="alt" id="gapsBtn">Build it anyway</button></p>`;
        $("gapsBtn").onclick = () => build([...extra, "--allow-gaps"]);
        return;
      }
      $("tOut").innerHTML = `<div class="warn"></div>
        ${tooBig ? `<p><button class="alt" id="tightBtn">Print it anyway with less than 1 inch around</button> <button class="alt" id="smaller">Make the design smaller</button></p>`
                 : crashed ? "" : direct ? `<p>Check that the whole sheet is in the scan, it's lying flat, and no tape covers the 5 dots. Then scan it again.</p>` : `<p>Usually this means one circle landed on something that isn't a pin-prick. You can show the tool where the pin-pricks are:</p><p><button class="go" id="fixBtn">Fix the pin-pricks</button></p>`}`;
      $("tOut").firstChild.textContent = msg;
      if (tooBig) { $("tightBtn").onclick = () => build([...extra, "--tight"]); $("smaller").onclick = () => show(2); }
      else if (!direct && !crashed) $("fixBtn").onclick = fixer;
      $("tOut").scrollIntoView({ behavior: SCROLL, block: "center" });
      return;
    }
    await showResult();
  });
}

async function showResult() {
  await drawResult();
  $("tOut").scrollIntoView({ behavior: SCROLL });          // the check sits far below the instructions
}
async function drawResult() {
  if (method() === "direct") {
    const over = await readBytes(`${dpath()}/qa/direct/_qa_direct_on_scan.png`), dots = await readBytes(`${dpath()}/qa/direct/_qa_carrier.png`);
    $("tOut").innerHTML = `<div class="card"><h3 style="margin-top:0">Check it before you print</h3>
      <p>The design should sit <strong>on the canvas, clear of the tape</strong>. The dots should have circles on them: green on the 4 big ones, pink on the small one.</p>
      <div class="pics"><figure><img src="${blobURL(over)}" alt="The design laid over your scan"><figcaption>Your design on your canvas</figcaption></figure>
      <figure><img src="${blobURL(dots)}" alt="The dots the tool found on the marked sheet"><figcaption>The dots it found</figcaption></figure></div>
      <p><button class="go" id="yes">Looks right: next, print</button></p></div>`;
    $("yes").onclick = () => show(5);
    return;
  }
  const zoom = await readBytes(`${dpath()}/qa/_qa_dots_zoom.png`);
  $("tOut").innerHTML = `
    <div class="card">
      <h3 style="margin-top:0">Check the circles: the most important look</h3>
      <p>Each corner is shown close up. <strong>Every circle must sit right on a pin-prick</strong>, and the <strong style="color:var(--pink)">pink</strong> one on the pin-prick you marked differently.</p>
      ${zoom ? `<figure><img src="${blobURL(zoom)}" alt="Close-ups of the four corners with circles on the pin-pricks" style="max-width:640px"></figure>` : ""}
      <div class="row" style="margin-top:14px">
        <button class="go" id="yes">Yes, all four are on pin-pricks</button>
        <button class="alt" id="no">No, fix them</button>
      </div>
    </div>`;
  $("yes").onclick = () => show(5);
  $("no").onclick = fixer;
}

async function fixer() {
  const f = scanFile();
  const bytes = await readBytes(`${dpath()}/canvas/${f}`);
  const conf = (design.scan_config && design.scan_config[f]) || {};
  const over = { ...(conf.dot_override || {}) };
  let orient = conf.orient || lastDots._o || "";
  let corner = "TL";
  const url = blobURL(bytes);
  $("tOut").innerHTML = `
    <div class="card">
      <h3 style="margin-top:0">Show the tool your pin-pricks</h3>
      <p>Pick a corner (or click near it on the whole scan), then click exactly on its pin-prick in the zoomed view. Fix only the ones that are wrong, then rebuild.</p>
      <div class="corners" id="cornerBtns">${["TL", "TR", "BL", "BR"].map((c) => `<button class="alt${c === corner ? " on" : ""}" aria-pressed="${c === corner}" data-c="${c}">${{ TL: "Top left", TR: "Top right", BL: "Bottom left", BR: "Bottom right" }[c]}</button>`).join("")}</div>
      <label style="max-width:320px">Which pin-prick did you mark differently?
        <select id="orient"><option value="">Let the tool decide</option>${["TL", "TR", "BL", "BR"].map((c) => `<option value="${c}"${c === orient ? " selected" : ""}>${{ TL: "Top left", TR: "Top right", BL: "Bottom left", BR: "Bottom right" }[c]}</option>`).join("")}</select></label>
      <div class="pics" style="margin-top:12px;align-items:start">
        <div><div class="scanbox" id="scanbox"><img id="scanImg" src="${url}" alt="Your canvas scan"></div>
          <figcaption>The whole scan. Click near a corner to zoom there.</figcaption></div>
        <div><canvas id="zoomCv" style="width:100%;border-radius:8px;cursor:crosshair;background:#000;display:block" tabindex="0" role="application" aria-label="Zoomed corner of the scan. Arrow keys move this pin-prick; hold Shift for bigger steps."></canvas>
          <figcaption id="zoomCap">Zoomed in: click exactly on the pin-prick.</figcaption></div>
      </div>
      <div class="row" style="margin-top:14px"><button class="go" id="rebuild">Rebuild the transfer</button><button class="alt" id="clear">Undo my clicks</button></div>
    </div>`;
  const img = $("scanImg"), box = $("scanbox");
  const draw = () => {
    box.querySelectorAll(".mark").forEach((m) => m.remove());
    if (!img.naturalWidth) return;
    const k = img.clientWidth / img.naturalWidth;
    for (const c of ["TL", "TR", "BL", "BR"]) {
      const p = over[c] || lastDots[c]; if (!p) continue;
      const m = document.createElement("div"); m.className = "mark" + (c === ($("orient").value || lastDots._o) ? " o" : "");
      m.style.left = p[0] * k + "px"; m.style.top = p[1] * k + "px";
      const b = document.createElement("b"); b.textContent = c + (over[c] ? " (yours)" : ""); m.append(b); box.append(m);
    }
  };
  // zoom: a square around the chosen corner's point (or that quarter of the scan), drawn big enough to hit a pin-prick
  const cv = $("zoomCv"), names = { TL: "top left", TR: "top right", BL: "bottom left", BR: "bottom right" };
  let view = null;
  const centerFor = (c) => over[c] || lastDots[c] || [img.naturalWidth * (c[1] === "L" ? 0.2 : 0.8), img.naturalHeight * (c[0] === "T" ? 0.2 : 0.8)];
  const drawZoom = (ctr) => {
    if (!img.naturalWidth || !cv.isConnected) return;      // the fixer was closed
    const side = Math.max(120, Math.round(Math.min(img.naturalWidth, img.naturalHeight) / 5));
    const c = ctr || centerFor(corner);
    const x0 = Math.min(Math.max(0, c[0] - side / 2), img.naturalWidth - side), y0 = Math.min(Math.max(0, c[1] - side / 2), img.naturalHeight - side);
    view = { x0, y0, side };
    const px = Math.round(cv.clientWidth * (window.devicePixelRatio || 1)) || 600;
    cv.width = px; cv.height = px;
    const g = cv.getContext("2d"); g.imageSmoothingEnabled = false;
    g.drawImage(img, x0, y0, side, side, 0, 0, px, px);
    const k = px / side;
    for (const cc of ["TL", "TR", "BL", "BR"]) {
      const p = over[cc] || lastDots[cc]; if (!p) continue;
      const x = (p[0] - x0) * k, y = (p[1] - y0) * k; if (x < 0 || y < 0 || x > px || y > px) continue;
      g.lineWidth = Math.max(2, px / 200); g.strokeStyle = cc === ($("orient").value || lastDots._o) ? "#ff005a" : "#18b34a";
      g.beginPath(); g.arc(x, y, px / 22, 0, 7); g.stroke();
      g.beginPath(); g.moveTo(x - px / 60, y); g.lineTo(x + px / 60, y); g.moveTo(x, y - px / 60); g.lineTo(x, y + px / 60); g.stroke();
    }
    $("zoomCap").textContent = `Zoomed in on the ${names[corner]}: click exactly on that pin-prick, or nudge it with the arrow keys.`;
  };
  const redraw = () => { if (!cv.isConnected) return; draw(); drawZoom(); };   // late events after the fixer closes
  img.onload = redraw; new ResizeObserver(redraw).observe(img);
  $("cornerBtns").querySelectorAll("button").forEach((b) => b.onclick = () => {
    corner = b.dataset.c; $("cornerBtns").querySelectorAll("button").forEach((x) => press(x, x === b)); drawZoom();
  });
  $("orient").onchange = redraw;
  img.addEventListener("click", (e) => {            // overview: pick the nearest corner and zoom there
    const r = img.getBoundingClientRect(), k = img.naturalWidth / r.width;
    const x = (e.clientX - r.left) * k, y = (e.clientY - r.top) * k;
    corner = (y < img.naturalHeight / 2 ? "T" : "B") + (x < img.naturalWidth / 2 ? "L" : "R");
    $("cornerBtns").querySelectorAll("button").forEach((b) => press(b, b.dataset.c === corner));
    drawZoom([x, y]);
  });
  cv.addEventListener("click", (e) => {             // zoom: set the pin-prick
    if (!view) return;
    const r = cv.getBoundingClientRect(), k = view.side / r.width;
    over[corner] = [Math.round((view.x0 + (e.clientX - r.left) * k) * 10) / 10, Math.round((view.y0 + (e.clientY - r.top) * k) * 10) / 10];
    draw(); drawZoom(over[corner]);
  });
  cv.addEventListener("keydown", (e) => {           // keyboard: nudge the pin-prick
    const step = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key]; if (!step) return;
    e.preventDefault();
    const k = e.shiftKey ? 10 : 1, p = centerFor(corner);
    over[corner] = [p[0] + step[0] * k, p[1] + step[1] * k]; draw(); drawZoom(over[corner]);
  });
  $("clear").onclick = () => { for (const c in over) delete over[c]; redraw(); };
  $("rebuild").onclick = async () => {
    const d = await readJSON(`${dpath()}/design.json`);
    d.scan_config = d.scan_config || {};
    const c = { ...(d.scan_config[f] || {}) };
    if (Object.keys(over).length) c.dot_override = over; else delete c.dot_override;
    if ($("orient").value) c.orient = $("orient").value; else delete c.orient;
    d.scan_config[f] = c;
    await call("setjson", { path: `${dpath()}/design.json`, value: d });
    await loadDesign(slug);
    await build(lastExtra);
  };
}

// ---------------------------------------------------------------- step 5: print
async function save(bytes, filename, type) {
  try {
    const dl = window.claude && await Promise.race([window.claude.use("downloads"), new Promise((r) => setTimeout(() => r(null), 1500))]);
    if (dl) { await dl.save({ filename, data: new Blob([bytes], { type }) }); return; }
  } catch (e) { /* fall through to a normal download */ }
  const a = document.createElement("a"); a.href = blobURL(bytes, type); a.download = filename; document.body.append(a); a.click(); a.remove();
}

async function enterPrint() {
  const built = madeFile(), how = method();
  showMethod();
  if (!built) { $("printOut").innerHTML = `<div class="warn">Finish step 4 first.</div>`; return; }
  await busy("Making the print file…", async () => {
    const png = `${dpath()}/${built.file}`;
    if (how === "transfer") { const r = await np("print", slug, "--dry-run"); if (r.rc) { warnIn("printOut", problem(r.out)); return; } }
    const pngBytes = await readBytes(png), pdfBytes = how === "transfer" ? await readBytes(png.replace(/\.png$/, "_print.pdf")) : await pagePDF(png);
    const T = {
      transfer: ["<strong>Your transfer is ready.</strong> It's mirrored on purpose: it goes face down on the canvas.", "Close-up: the design (mirrored), the four targets, the pink bullseye and the color key.", "transfer"],
      trace: ["<strong>Your trace sheet is ready.</strong> It's the right way round: it goes under the canvas, face up.", "Close-up: the design, tick marks every 10 stitches, and the thread numbers.", "trace sheet"],
      direct: ["<strong>Your print is ready.</strong> It's the right way round: it prints straight onto the canvas.", "Close-up: the design and the four rings that show whether the sheet slipped.", "print on canvas"],
    }[how];
    const close = `${dpath()}/qa/_web_closeup.png`;
    await call("py", { code: `
from PIL import Image, ImageOps
im = Image.open(${JSON.stringify(png)}).convert("RGB")
box = ImageOps.invert(im).getbbox()
if box:
    pad = 40; box = (max(0, box[0]-pad), max(0, box[1]-pad), min(im.width, box[2]+pad), min(im.height, box[3]+pad))
    im = im.crop(box)
im.thumbnail((900, 900)); im.save(${JSON.stringify(close)})` });
    const closeBytes = await readBytes(close);
    const pal = await palette(true);
    const base = (design.name || slug).replace(/[^\w -]+/g, "").trim() || "transfer";
    $("printOut").innerHTML = `
      <div class="good">${T[0]}</div>
      <div class="pics">
        <figure><img src="${blobURL(closeBytes)}" alt="Close-up of the printed page"><figcaption>${T[1]}</figcaption>
          <img src="${blobURL(pngBytes)}" alt="The full page" style="max-width:180px;margin-top:10px"><figcaption>The whole letter page, exactly as it prints.</figcaption></figure>
        <div><h3 style="margin-top:0">Download</h3>
          <p><button class="go" id="getPdf">Download the print file (PDF)</button></p>
          <p><button class="alt" id="getPng">Download as a picture (PNG)</button></p>
          <h3>Threads to buy</h3>${threadList(pal)}
          <p style="color:var(--soft)">${pal.some((p) => p.where === "white") ? "White parts inside the design print as bare canvas. Stitch them white, or leave them bare. " : ""}Counts are close: your canvas sets the exact number for the background.</p></div>
      </div>`;
    $("getPdf").onclick = () => save(pdfBytes, `${base} - ${T[2]}.pdf`, "application/pdf");
    $("getPng").onclick = () => save(pngBytes, `${base} - ${T[2]}.png`, "image/png");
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
    $("status").textContent = "Ready. Your designs stay in this browser.";
    await refreshDesigns();
    refreshNav();
    const want = new URLSearchParams(location.search).get("design");
    if (want && (await ls(`${M}/designs`)).includes(want)) { await loadDesign(want); show(design.stitchly ? 2 : 3); }
  } catch (e) {
    $("status").textContent = "Couldn't start: " + e.message;
    alertBox("s1", "The tools couldn't load: " + e.message + "\nThey work best in a current Chrome, Edge or Safari on a computer.");
  } finally { $("busy").classList.remove("on"); }
})();
}
