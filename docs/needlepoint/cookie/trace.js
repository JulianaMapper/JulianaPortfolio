// Cookie maker: find the stitched area in a scan, and size the board. No page code here, so it can be tested on its own.
(function (root) {
"use strict";
/** resolution from the file itself: PNG pHYs, JPEG JFIF/EXIF. Returns {dpi, camera} */
function readResolution(buf) {
  const v = new DataView(buf), n = v.byteLength; let dpi = null, camera = false;
  if (n > 33 && v.getUint32(0) === 0x89504e47) {
    for (let p = 8; p + 12 <= n;) { const len = v.getUint32(p), t = v.getUint32(p + 4);
      if (t === 0x70485973 && v.getUint8(p + 16) === 1) dpi = [v.getUint32(p + 8) * 0.0254, v.getUint32(p + 12) * 0.0254];
      if (t === 0x49444154) break; p += 12 + len; }
  } else if (n > 4 && v.getUint16(0) === 0xffd8) {
    for (let p = 2; p + 4 < n && v.getUint8(p) === 0xff;) { const m = v.getUint8(p + 1), len = v.getUint16(p + 2); if (m === 0xda) break;
      if (m === 0xe0 && v.getUint32(p + 4) === 0x4a464946) { const u = v.getUint8(p + 11), x = v.getUint16(p + 12), y = v.getUint16(p + 14); if (u === 1) dpi = [x, y]; if (u === 2) dpi = [x * 2.54, y * 2.54]; }
      if (m === 0xe1 && v.getUint32(p + 4) === 0x45786966) try {
        const o = p + 10, le = v.getUint16(o) === 0x4949, i0 = o + v.getUint32(o + 4, le), g = {};
        for (let i = 0, c = v.getUint16(i0, le); i < c; i++) { const e = i0 + 2 + i * 12, tag = v.getUint16(e, le), off = v.getUint32(e + 8, le);
          if (tag === 0x11a || tag === 0x11b) g[tag] = v.getUint32(o + off, le) / v.getUint32(o + off + 4, le);
          if (tag === 0x128) g.unit = v.getUint16(e + 8, le); if (tag === 0x8769) g.sub = off; }
        if (g[0x11a] && !dpi) { const k = g.unit === 3 ? 2.54 : 1; dpi = [g[0x11a] * k, g[0x11b] * k]; }
        if (g.sub) for (let i = 0, s = o + g.sub, c = v.getUint16(s, le); i < c; i++) { const tag = v.getUint16(s + 2 + i * 12, le); if (tag === 0x829a || tag === 0x829d || tag === 0x920a) camera = true; } // exposure, f-number, focal length
      } catch (e) { /* odd EXIF: ignore */ }
      p += 2 + len; }
  }
  return { dpi: dpi && dpi[0] > 0 ? dpi.map((d) => Math.round(d * 10) / 10) : null, camera };
}
function boxMean(a, w, h, r) {           // sliding window mean, edges clamped
  const t = new Float32Array(a.length), o = new Float32Array(a.length), k = 2 * r + 1;
  for (let y = 0; y < h; y++) { let s = 0, i = y * w; for (let x = -r; x <= r; x++) s += a[i + Math.min(w - 1, Math.max(0, x))];
    for (let x = 0; x < w; x++) { t[i + x] = s / k; s += a[i + Math.min(w - 1, x + r + 1)] - a[i + Math.max(0, x - r)]; } }
  for (let x = 0; x < w; x++) { let s = 0; for (let y = -r; y <= r; y++) s += t[Math.min(h - 1, Math.max(0, y)) * w + x];
    for (let y = 0; y < h; y++) { o[y * w + x] = s / k; s += t[Math.min(h - 1, y + r + 1) * w + x] - t[Math.max(0, y - r) * w + x]; } }
  return o;
}
function distance(mask, w, h) {          // chamfer distance to the nearest 0 (outside the picture counts as 0)
  const d = new Float32Array(w * h), A = 1, B = Math.SQRT2, g = (x, y) => (x < 0 || y < 0 || x >= w || y >= h ? 0 : d[y * w + x]);
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) { const i = y * w + x; d[i] = mask[i] ? Math.min(g(x - 1, y) + A, g(x, y - 1) + A, g(x - 1, y - 1) + B, g(x + 1, y - 1) + B) : 0; }
  for (let y = h - 1; y >= 0; y--) for (let x = w - 1; x >= 0; x--) { const i = y * w + x; if (mask[i]) d[i] = Math.min(d[i], g(x + 1, y) + A, g(x, y + 1) + A, g(x + 1, y + 1) + B, g(x - 1, y + 1) + B); }
  return d;
}
const not = (m) => m.map((v) => (v ? 0 : 1));
const erode = (m, w, h, r) => { const d = distance(m, w, h); return m.map((v, i) => (d[i] > r ? 1 : 0)); };
function dilate(m, w, h, r) {            // pad so the picture edge does not act like the shape
  const p = Math.ceil(r) + 1, W = w + 2 * p, H = h + 2 * p, q = new Uint8Array(W * H).fill(1);
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) if (m[y * w + x]) q[(y + p) * W + x + p] = 0;
  const far = new Float32Array(W * H).fill(1e6);
  const d = distance2(q, W, H, far), o = new Uint8Array(w * h);
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) o[y * w + x] = d[(y + p) * W + x + p] <= r ? 1 : 0; return o;
}
function distance2(mask, w, h, d) {      // same, but outside the picture counts as far away
  const g = (x, y) => (x < 0 || y < 0 || x >= w || y >= h ? 1e6 : d[y * w + x]), B = Math.SQRT2;
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) { const i = y * w + x; d[i] = mask[i] ? Math.min(d[i], g(x - 1, y) + 1, g(x, y - 1) + 1, g(x - 1, y - 1) + B, g(x + 1, y - 1) + B) : 0; }
  for (let y = h - 1; y >= 0; y--) for (let x = w - 1; x >= 0; x--) { const i = y * w + x; if (mask[i]) d[i] = Math.min(d[i], g(x + 1, y) + 1, g(x, y + 1) + 1, g(x + 1, y + 1) + B, g(x - 1, y + 1) + B); }
  return d;
}
function flood(ok, w, h, seeds) {
  const out = new Uint8Array(w * h), st = []; for (const s of seeds) if (ok[s] && !out[s]) { out[s] = 1; st.push(s); }
  while (st.length) { const i = st.pop(), x = i % w; for (const j of [x ? i - 1 : -1, x < w - 1 ? i + 1 : -1, i - w, i + w]) if (j >= 0 && j < ok.length && ok[j] && !out[j]) { out[j] = 1; st.push(j); } }
  return out;
}
const rim = (w, h) => { const s = []; for (let x = 0; x < w; x++) s.push(x, (h - 1) * w + x); for (let y = 0; y < h; y++) s.push(y * w, y * w + w - 1); return s; };
function pieces(m, w, h, least) {
  const seen = new Uint8Array(w * h), list = [];
  for (let i = 0; i < m.length; i++) if (m[i] && !seen[i]) { const f = flood(m, w, h, [i]); let n = 0; for (let k = 0; k < f.length; k++) if (f[k]) { seen[k] = 1; n++; } if (n >= least) list.push({ mask: f, area: n }); }
  return list.sort((a, b) => b.area - a.area);
}
/** rgba at `dpi`, thread count per inch -> stitched areas, largest first (masks at the same size) */
function findStitching(rgba, w, h, dpi, mesh) {
  const st = dpi / mesh, N = w * h, L = new Float32Array(N), L2 = new Float32Array(N), C = new Float32Array(N);
  for (let i = 0, p = 0; i < N; i++, p += 4) { const r = rgba[p], g = rgba[p + 1], b = rgba[p + 2]; L[i] = .3 * r + .59 * g + .11 * b; L2[i] = L[i] * L[i]; C[i] = Math.max(r, g, b) - Math.min(r, g, b); }
  const R = Math.max(2, Math.round(st * .55)), m = boxMean(L, w, h, R), m2 = boxMean(L2, w, h, R), c = boxMean(C, w, h, R);
  const holes = new Uint8Array(N), quiet = new Uint8Array(N), tape = new Uint8Array(N);
  for (let i = 0; i < N; i++) { const sd = Math.sqrt(Math.max(0, m2[i] - m[i] * m[i])), col = c[i] > 34;
    holes[i] = !col && sd > 30 && m[i] > 118 ? 1 : 0;            // bare canvas: pale threads with holes showing
    quiet[i] = !col && sd < 20 ? 1 : 0;                         // lid or paper: plain and flat
    tape[i] = m[i] > 165 && c[i] < 62 && sd < 19 ? 1 : 0; }     // masking tape around the canvas
  const back = flood(quiet, w, h, rim(w, h)), way = new Uint8Array(N); for (let i = 0; i < N; i++) way[i] = holes[i] || back[i] || tape[i] ? 1 : 0;
  // walk in from the edge of the scan across lid, tape and bare canvas; whatever can't be reached is stitching
  const near = dilate(back, w, h, R * 2 + 3), seeds = rim(w, h); for (let i = 0; i < N; i++) if (near[i] && tape[i]) seeds.push(i); // step over the dark edge line onto the tape
  const reach = flood(way, w, h, seeds);
  let solid = not(reach);
  solid = erode(solid, w, h, st * 1.5);                         // drop loose threads, pen marks, tape edges
  return pieces(solid, w, h, (dpi * .8) ** 2).map((q) => {
    let k = dilate(q.mask, w, h, st * 1.5 + st * 2); k = erode(k, w, h, st * 2);
    const outside = flood(not(k), w, h, rim(w, h)); k = k.map((v, i) => (outside[i] ? 0 : 1));
    let area = 0; for (const v of k) area += v; return { mask: k, area };
  });
}
/** center, size, angle and best simple shape for one stitched area (pixels) */
function fitShape(mask, w, h) {
  let n = 0, sx = 0, sy = 0; for (let i = 0; i < mask.length; i++) if (mask[i]) { n++; sx += i % w; sy += (i / w) | 0; }
  const cx = sx / n, cy = sy / n, at = (deg) => { const a = deg * Math.PI / 180, C = Math.cos(a), S = Math.sin(a); let u2 = 0, v2 = 0;
    for (let i = 0; i < mask.length; i += 3) if (mask[i]) { const x = i % w - cx, y = ((i / w) | 0) - cy, u = x * C + y * S, v = -x * S + y * C; u2 += u * u; v2 += v * v; }
    const k = 3 / n; return [u2 * k, v2 * k]; };
  const score = (deg, W, H, kind, r) => { const a = deg * Math.PI / 180, C = Math.cos(a), S = Math.sin(a); let both = 0, only = 0;
    for (let i = 0; i < mask.length; i += 3) { const x = i % w - cx, y = ((i / w) | 0) - cy, u = Math.abs(x * C + y * S), v = Math.abs(-x * S + y * C); let inn;
      if (kind === "oval") inn = (2 * u / W) ** 2 + (2 * v / H) ** 2 <= 1;
      else { const du = Math.max(0, u - W / 2 + r), dv = Math.max(0, v - H / 2 + r); inn = u <= W / 2 && v <= H / 2 && du * du + dv * dv <= r * r + 1e-6; }
      if (inn && mask[i]) both++; else if (inn || mask[i]) only++; }
    return both / (both + only); };
  let [a, b] = at(0); const ov = { kind: "oval", deg: 0, w: 4 * Math.sqrt(a), h: 4 * Math.sqrt(b) }; 
  const mostly = (k) => { let ok = 0; for (let t = 0; t < 360; t += 3) { const x = Math.round(cx + k * ov.w / 2 * Math.cos(t * Math.PI / 180)), y = Math.round(cy + k * ov.h / 2 * Math.sin(t * Math.PI / 180)); if (x >= 0 && y >= 0 && x < w && y < h && mask[y * w + x]) ok++; } return ok / 120 >= .9; };
  let fit = 1; while (fit > .9 && !mostly(fit)) fit -= .005; ov.w *= fit; ov.h *= fit;   // ragged or eight-sided rounds: stay on the stitching
  ov.score = score(0, ov.w, ov.h, "oval");
  let best = null; for (let d = -15; d <= 15; d += 1) { const [p, q] = at(d), W = Math.sqrt(12 * p), H = Math.sqrt(12 * q), s = score(d, W, H, "rect", 0); if (!best || s > best.score) best = { kind: "rect", deg: d, w: W, h: H, score: s }; }
  let rr = null; for (const f of [.08, .14, .2, .28]) { const r = f * Math.min(best.w, best.h), g = 1 + f * f * .25, s = score(best.deg, best.w * g, best.h * g, "round", r); if (!rr || s > rr.score) rr = { kind: "round", deg: best.deg, w: best.w * g, h: best.h * g, r, score: s }; }
  const all = { oval: ov, rect: best, round: rr }; let pick = [ov, best, rr].sort((x, y) => y.score - x.score)[0];
  if (pick === rr && rr.score - best.score < .006) pick = best;
  return { cx, cy, all, pick: pick.kind, circle: Math.abs(ov.w - ov.h) / Math.max(ov.w, ov.h) < .035 };
}
/** the traced edge moved in by `inset` px and smoothed: a list of [x, y] */
function outline(mask, w, h, inset, smooth) {
  const d = distance(mask, w, h), r = Math.max(1, Math.round(smooth)), f = new Float32Array(w * h); for (let i = 0; i < f.length; i++) f[i] = Math.min(d[i], inset + 3 * r);
  const s = boxMean(boxMean(f, w, h, r), w, h, r), inn = new Uint8Array(w * h); for (let i = 0; i < s.length; i++) inn[i] = s[i] > inset ? 1 : 0;
  const big = pieces(inn, w, h, 50)[0]; if (!big) return []; const m = big.mask, on = (x, y) => x >= 0 && y >= 0 && x < w && y < h && m[y * w + x];
  let start = m.indexOf(1), x = start % w, y = (start / w) | 0, dir = 0; const x0 = x, y0 = y, pts = [], D = [[1, 0], [0, 1], [-1, 0], [0, -1]];
  do { pts.push([x, y]); // walk pixel corners, inside kept on the right
    const R = [[[x, y - 1], [x, y]], [[x, y], [x - 1, y]], [[x - 1, y], [x - 1, y - 1]], [[x - 1, y - 1], [x, y - 1]]][dir];
    if (on(...R[0])) dir = (dir + 3) % 4; else if (!on(...R[1])) { dir = (dir + 1) % 4; continue; }
    x += D[dir][0]; y += D[dir][1];
  } while ((x !== x0 || y !== y0) && pts.length < 4e5);
  const k = Math.max(3, r * 2), o = []; for (let i = 0; i < pts.length; i += Math.max(1, r >> 1)) { let X = 0, Y = 0; for (let j = -k; j <= k; j++) { const q = pts[(i + j + pts.length * 4) % pts.length]; X += q[0]; Y += q[1]; } o.push([X / (2 * k + 1), Y / (2 * k + 1)]); }
  return o;
}
root.Trace = { readResolution, findStitching, fitShape, outline, distance };
})(typeof window === "undefined" ? globalThis : window);
