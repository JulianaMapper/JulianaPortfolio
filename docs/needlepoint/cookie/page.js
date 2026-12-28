const $ = (i) => document.getElementById(i), PPI = 150, IN = 72;
let scan = null, found = [], cur = null, shape = "oval", edge = null, drag = null, traced = [];
const say = (id, cls, t) => { $(id).className = cls; $(id).textContent = t; };
const mesh = () => +$("mesh").value, inset = () => Math.max(0, +$("stitches").value || 0) / mesh();
async function open(file) {
  $("work").hidden = true; say("msg", "say", "Reading your scan…");
  try {
    const { dpi, camera } = Trace.readResolution(await file.arrayBuffer());
    if (camera) throw new Error("This looks like a photo from a camera or phone. A photo doesn’t know how big your piece is, so please use a scan.");
    if (!dpi) throw new Error("This file doesn’t say what size it was scanned at. Use the PNG or JPG straight from your scanner, not a screenshot or a copy from a message.");
    if (Math.min(...dpi) < 150) throw new Error(`This file says ${Math.round(dpi[0])} DPI, which is too low to be a clear scan. Scan at 300 or 600 DPI and use the file straight from your scanner.`);
    const full = await createImageBitmap(file), wi = full.width / dpi[0], hi = full.height / dpi[1], w = Math.round(wi * PPI), h = Math.round(hi * PPI);
    if (wi > 18 || hi > 26 || wi < 1 || hi < 1) throw new Error(`This file says it’s ${wi.toFixed(1)} × ${hi.toFixed(1)} in, which doesn’t look like a scan. Use the file straight from your scanner.`);
    const c = document.createElement("canvas"); c.width = w; c.height = h; const g = c.getContext("2d", { willReadFrequently: true });
    g.fillStyle = "#fff"; g.fillRect(0, 0, w, h); g.imageSmoothingQuality = "high"; g.drawImage(full, 0, 0, w, h); full.close();
    scan = { c, w, h, wi, hi, dpi, px: g.getImageData(0, 0, w, h).data, name: file.name.replace(/\.[^.]+$/, "") }; look();
  } catch (e) { say("msg", "bad", e.message && !/decod|source image/i.test(e.message) ? e.message : "I couldn’t open that file. Use a PNG or JPG."); }
}
function look() {
  say("msg", "say", "Looking for your stitching…");
  setTimeout(() => {
    found = Trace.findStitching(scan.px, scan.w, scan.h, PPI, mesh()).slice(0, 8).map((p) => ({ ...p, fit: Trace.fitShape(p.mask, scan.w, scan.h) }));
    $("pieces").replaceChildren(...found.map((p, i) => { const b = document.createElement("button"); b.type = "button"; b.className = "chip"; b.textContent = `Piece ${i + 1}`; b.onclick = () => choose(i); return b; }));
    $("pieceRow").hidden = found.length < 2; $("work").hidden = false;
    const size = `Your scan is ${scan.wi.toFixed(1)} × ${scan.hi.toFixed(1)} in at ${Math.round(scan.dpi[0])} DPI.`;
    if (found.length) { say("msg", "good", `${size} ${found.length > 1 ? `I found ${found.length} pieces. Pick one.` : "I found your stitching."}`); choose(0); }
    else { say("msg", "warn", `${size} I couldn’t find the stitching, so drag the pink shape over it.`); cur = null; $("follow").hidden = true; edge = { cx: scan.w / 2, cy: scan.h / 2, w: Math.min(scan.w, 450) * .7, h: Math.min(scan.h, 450) * .7, deg: 0, r: 40 }; view(); setShape("oval", true); }
    $("work").scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "start" });
  }, 30);
}
function choose(i) {
  cur = found[i]; [...$("pieces").children].forEach((b, k) => b.setAttribute("aria-pressed", k === i)); $("follow").hidden = false;
  let touch = false; for (let x = 0; x < scan.w; x++) touch ||= cur.mask[x + 2 * scan.w] || cur.mask[(scan.h - 3) * scan.w + x]; for (let y = 0; y < scan.h; y++) touch ||= cur.mask[y * scan.w + 2] || cur.mask[y * scan.w + scan.w - 3];
  $("cut").hidden = !touch; setShape(cur.fit.pick === "oval" && cur.fit.circle ? "circle" : cur.fit.pick); view();
}
function setShape(s, keep) {
  shape = s; for (const b of document.querySelectorAll("[data-shape]")) b.setAttribute("aria-pressed", b.dataset.shape === s);
  if (cur && !keep) { const f = cur.fit.all[s === "circle" ? "oval" : s === "trace" ? cur.fit.pick : s]; edge = { cx: cur.fit.cx, cy: cur.fit.cy, w: f.w, h: f.h, deg: f.deg || 0, r: f.r || .14 * Math.min(f.w, f.h) }; }
  if (s === "circle") { const d = cur && !keep ? Math.min(edge.w, edge.h) * .5 + Math.max(edge.w, edge.h) * .5 : Math.min(edge.w, edge.h); edge.w = edge.h = d; edge.deg = 0; }
  $("sizes").hidden = s === "trace"; $("hrow").hidden = s === "circle"; $("turnRow").hidden = !["rect", "round"].includes(s); $("wlabel").textContent = s === "circle" ? "Stitching across (in)" : "Stitching width (in)"; fields(); draw();
}
function fields() { $("w").value = (edge.w / PPI).toFixed(2); $("h").value = (edge.h / PPI).toFixed(2); $("deg").value = edge.deg; }
let box = null;
function view() { const m = PPI * .45, W = Math.max(edge.w, edge.h) * 1.08 + 2 * m; box = { x: edge.cx - W / 2, y: edge.cy - W / 2, s: W }; const cv = $("cv"); cv.width = cv.height = Math.min(1100, Math.max(500, Math.round(cv.clientWidth * devicePixelRatio) || 800)); draw(); }
function path(g, e, ins) {
  const w = e.w - 2 * ins, h = e.h - 2 * ins; g.save(); g.translate(e.cx, e.cy); g.rotate(e.deg * Math.PI / 180); g.beginPath();
  if (shape === "rect") g.rect(-w / 2, -h / 2, w, h); else if (shape === "round") g.roundRect(-w / 2, -h / 2, w, h, Math.max(4, e.r - ins)); else g.ellipse(0, 0, Math.max(1, w / 2), Math.max(1, h / 2), 0, 0, 7); g.restore();
}
function handles() { const a = edge.deg * Math.PI / 180, C = Math.cos(a), S = Math.sin(a); return [[1, 0], [-1, 0], [0, 1], [0, -1]].map(([x, y]) => ({ ux: x, uy: y, x: edge.cx + x * edge.w / 2 * C - y * edge.h / 2 * S, y: edge.cy + x * edge.w / 2 * S + y * edge.h / 2 * C })); }
function cookie() {   // inches, centered on 0,0
  const i = inset(); if (shape !== "trace") return { w: edge.w / PPI - 2 * i, h: edge.h / PPI - 2 * i, r: Math.max(.03, edge.r / PPI - i) };
  const xs = traced.map((p) => p[0]), ys = traced.map((p) => p[1]), x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
  return { w: (x1 - x0) / PPI, h: (y1 - y0) / PPI, pts: traced.map(([x, y]) => [(x - (x0 + x1) / 2) / PPI, (y - (y0 + y1) / 2) / PPI]) };
}
function draw() {
  if (!edge || !box) return; const cv = $("cv"), g = cv.getContext("2d"), k = cv.width / box.s; g.setTransform(1, 0, 0, 1, 0, 0); g.fillStyle = "#E6DFCC"; g.fillRect(0, 0, cv.width, cv.height); g.setTransform(k, 0, 0, k, -box.x * k, -box.y * k);
  g.drawImage(scan.c, 0, 0); const stroke = (col, wd, dash) => { g.setLineDash([]); g.lineWidth = (wd + 3) / k; g.strokeStyle = "#fff"; g.stroke(); g.setLineDash(dash.map((d) => d / k)); g.lineWidth = wd / k; g.strokeStyle = col; g.stroke(); };
  if (shape === "trace") { const poly = (p) => { g.beginPath(); p.forEach(([x, y], i) => (i ? g.lineTo(x, y) : g.moveTo(x, y))); g.closePath(); };
    const sm = PPI / mesh(); poly(Trace.outline(cur.mask, scan.w, scan.h, 0.5, sm * .4)); stroke("#E0246F", 4, []); traced = Trace.outline(cur.mask, scan.w, scan.h, Math.max(.5, inset() * PPI), sm); if (traced.length) { poly(traced); stroke("#2459C4", 5, [14, 9]); } }
  else { path(g, edge, 0); stroke("#E0246F", 4, []); path(g, edge, inset() * PPI); stroke("#2459C4", 5, [14, 9]);
    g.setLineDash([]); for (const p of handles()) { g.beginPath(); g.arc(p.x, p.y, 11 / k, 0, 7); g.fillStyle = "#fff"; g.fill(); g.lineWidth = 4 / k; g.strokeStyle = "#E0246F"; g.stroke(); } }
  const c = cookie(), ok = c.w > .4 && c.h > .4 && (shape !== "trace" || traced.length > 5); $("pdf").disabled = $("svg").disabled = !ok;
  $("size").textContent = !ok ? "Too small" : shape === "circle" ? `${c.w.toFixed(2)} in circle` : `${c.w.toFixed(2)} × ${c.h.toFixed(2)} in`;
}
const spot = (e) => { const r = $("cv").getBoundingClientRect(); return [box.x + (e.clientX - r.left) / r.width * box.s, box.y + (e.clientY - r.top) / r.height * box.s, box.s / r.width]; };
$("cv").addEventListener("pointerdown", (e) => { if (shape === "trace") return; const [x, y, u] = spot(e), h = handles().map((p) => [Math.hypot(p.x - x, p.y - y), p]).sort((a, b) => a[0] - b[0])[0];
  if (h[0] < 26 * u) drag = h[1]; else if (Math.abs(x - edge.cx) < edge.w / 2 && Math.abs(y - edge.cy) < edge.h / 2) drag = { move: 1, x, y, cx: edge.cx, cy: edge.cy }; else return; $("cv").setPointerCapture(e.pointerId); e.preventDefault(); });
$("cv").addEventListener("pointermove", (e) => { if (!drag) return; const [x, y] = spot(e); if (drag.move) { edge.cx = drag.cx + x - drag.x; edge.cy = drag.cy + y - drag.y; }
  else { const a = edge.deg * Math.PI / 180, C = Math.cos(a), S = Math.sin(a), dx = x - edge.cx, dy = y - edge.cy, side = drag.ux ? "w" : "h", s = drag.ux || drag.uy, along = (drag.ux ? dx * C + dy * S : -dx * S + dy * C) * s, now = edge[side] / 2, size = Math.max(40, now + along), by = (size - edge[side]) / 2 * s;
    edge[side] = size; if (drag.ux) { edge.cx += by * C; edge.cy += by * S; } else { edge.cx -= by * S; edge.cy += by * C; } if (shape === "circle") edge.w = edge.h = size; }
  fields(); draw(); });
for (const t of ["pointerup", "pointercancel"]) $("cv").addEventListener(t, () => { drag = null; });
$("cv").addEventListener("keydown", (e) => { const d = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key]; if (!d || shape === "trace") return; e.preventDefault(); const k = e.shiftKey ? 8 : 1.5; edge.cx += d[0] * k; edge.cy += d[1] * k; draw(); });
for (const [id, set] of [["w", (v) => { edge.w = v * PPI; if (shape === "circle") edge.h = edge.w; }], ["h", (v) => { edge.h = v * PPI; }], ["deg", (v) => { edge.deg = v; }]]) $(id).addEventListener("input", () => { const v = parseFloat($(id).value); if (isFinite(v) && (id === "deg" || (v > .3 && v < 20))) { set(v); draw(); } });
$("stitches").addEventListener("input", draw); $("mesh").addEventListener("change", () => scan && look());
for (const b of document.querySelectorAll("[data-shape]")) b.onclick = () => setShape(b.dataset.shape, !cur);
$("file").addEventListener("change", (e) => { if (e.target.files[0]) open(e.target.files[0]); e.target.value = ""; });
$("pick").onclick = () => $("file").click();
for (const t of ["dragover", "dragleave", "drop"]) $("drop").addEventListener(t, (e) => { e.preventDefault(); $("drop").classList.toggle("over", t === "dragover"); if (t === "drop" && e.dataTransfer.files[0]) open(e.dataTransfer.files[0]); });
addEventListener("resize", () => box && view());

function save(data, type, name) { const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([data], { type })); a.download = name; document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 30000); }
const label = () => { const c = cookie(); return shape === "circle" ? `${c.w.toFixed(2)}in-circle` : `${c.w.toFixed(2)}x${c.h.toFixed(2)}in`; };
/** drawing commands for one cookie centered at x,y; u = units per inch; flip = y goes up (PDF) */
function cmds(x, y, u, flip) {
  const c = cookie(), W = c.w * u / 2, H = c.h * u / 2, f = (n) => n.toFixed(4), Y = (v) => (flip ? y - v : y + v), P = (a, b) => `${f(x + a)} ${f(Y(b))}`, K = .5522847, o = [];
  if (c.pts) c.pts.forEach(([a, b], i) => o.push([i ? "L" : "M", P(a * u, b * u)])); else if (shape === "rect") o.push(["M", P(-W, -H)], ["L", P(W, -H)], ["L", P(W, H)], ["L", P(-W, H)]);
  else { const rx = shape === "round" ? Math.min(c.r * u, W, H) : W, ry = shape === "round" ? rx : H, a = W - rx, b = H - ry, kx = rx * (1 - K), ky = ry * (1 - K);
    o.push(["M", P(-a, -H)], ["L", P(a, -H)], ["C", `${P(W - kx, -H)} ${P(W, -H + ky)} ${P(W, -b)}`], ["L", P(W, b)], ["C", `${P(W, H - ky)} ${P(W - kx, H)} ${P(a, H)}`], ["L", P(-a, H)], ["C", `${P(-W + kx, H)} ${P(-W, H - ky)} ${P(-W, b)}`], ["L", P(-W, -b)], ["C", `${P(-W, -H + ky)} ${P(-W + kx, -H)} ${P(-a, -H)}`]); }
  return o;
}
$("svg").onclick = () => { const c = cookie(), m = .1, W = c.w + 2 * m, H = c.h + 2 * m;
  save(`<svg xmlns="http://www.w3.org/2000/svg" width="${W.toFixed(4)}in" height="${H.toFixed(4)}in" viewBox="0 0 ${W.toFixed(4)} ${H.toFixed(4)}"><path d="${cmds(W / 2, H / 2, 1).map((q) => q.join("")).join(" ")} Z" fill="none" stroke="#FF0000" stroke-width="0.001"/></svg>\n`, "image/svg+xml", `cookie_${label()}.svg`); };
function pdf() {
  const c = cookie(), PW = 612, PH = 792, top = 96, bot = 30, side = 27, gap = 14; let w = c.w * IN, h = c.h * IN, want = +$("copies").value;
  if (w > PW - 2 * side || h > PH - top - bot) return null;
  const across = Math.floor((PW - 2 * side + gap) / (w + gap)), down = Math.floor((PH - top - bot + gap) / (h + gap)), n = Math.min(want, across * down), s = []; const text = (x, y, z, t) => s.push(`BT /F1 ${z} Tf ${x} ${y} Td (${t.replace(/[\\()]/g, "\\$&")}) Tj ET`);
  text(side, 752, 14, `Cookie: ${shape === "circle" ? c.w.toFixed(2) + " in circle" : c.w.toFixed(2) + " x " + c.h.toFixed(2) + " in"}`); text(side, 736, 10, "Print at 100% (Actual size), not Fit to page. Then measure the square: each side is 1 inch."); text(side, 722, 10, "julianamapper.com/needlepoint");
  s.push(`.8 w ${PW - side - 72} 702 72 72 re S`); text(PW - side - 47, 734, 10, "1 in");
  for (let i = 0; i < n; i++) { const x = side + w / 2 + (i % across) * (w + gap), y = PH - top - h / 2 - Math.floor(i / across) * (h + gap); s.push(cmds(x, y, IN, true).map(([o, p]) => `${p} ${o === "M" ? "m" : o === "L" ? "l" : "c"}`).join("\n") + " s"); }
  const body = s.join("\n"), obj = ["<< /Type /Catalog /Pages 2 0 R /ViewerPreferences << /PrintScaling /None >> >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>", `<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ${PW} ${PH}] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>`, `<< /Length ${body.length} >>\nstream\n${body}\nendstream`, "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"];
  let o = "%PDF-1.4\n"; const at = obj.map((x, i) => { const p = o.length; o += `${i + 1} 0 obj\n${x}\nendobj\n`; return p; }), xr = o.length;
  return { n, data: o + `xref\n0 6\n0000000000 65535 f \n${at.map((p) => String(p).padStart(10, "0") + " 00000 n \n").join("")}trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n${xr}\n%%EOF\n` };
}
$("pdf").onclick = () => { const p = pdf(); if (!p) return say("done", "bad", "This cookie is too big for letter paper. Use the cutting file instead.");
  save(p.data, "application/pdf", `cookie_${label()}.pdf`); say("done", "good", `Saved, with ${p.n} on the page. Print it at 100% (Actual size) and check the 1 in square before you cut.`); };
