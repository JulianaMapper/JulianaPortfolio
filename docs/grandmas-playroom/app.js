// ?live = the shared database (staff passcode needed). Without it: a demo with made-up families, saved only in this browser.
const C = Core, LIVE = new URLSearchParams(location.search).has("live");
const API = location.hostname === "localhost" ? "http://localhost:8787" : "https://grandmas-playroom-api.tabulaespatial.workers.dev";
const $ = (s, el = document) => el.querySelector(s);
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => "&#" + c.charCodeAt(0) + ";");
const fmt = (t) => ((Math.floor(t / 60) % 12) || 12) + ":" + String(t % 60).padStart(2, "0") + (t < 720 ? " AM" : " PM");
const hhmm = (t) => String(Math.floor(t / 60)).padStart(2, "0") + ":" + String(t % 60).padStart(2, "0");
const mins = (s) => (/^\d\d:\d\d/.test(s) ? +s.slice(0, 2) * 60 + +s.slice(3, 5) : NaN);
const kidsTxt = (n) => n + (n === 1 ? " kid" : " kids");
const addDays = (d, n) => new Date(Date.parse(d + "T00:00:00Z") + n * 864e5).toISOString().slice(0, 10);
const dayTxt = (d) => new Date(d + "T00:00:00Z").toLocaleDateString("en-US", { timeZone: "UTC", weekday: "short", month: "short", day: "numeric" });
const mem = { get(k) { try { return localStorage.getItem(k); } catch { return null; } }, set(k, v) { try { v == null ? localStorage.removeItem(k) : localStorage.setItem(k, v); } catch {} } };

/* ---------- where the data lives ---------- */
const DEMO = "playroom-demo-v2";
const localToday = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };
function seed() {
  let id = 1; const today = localToday(), T = (h, m = 0) => h * 60 + m, sat = addDays(today, (6 - new Date(today + "T00:00:00Z").getUTCDay() + 7) % 7 || 7);
  const f = (parent, kids, ages, eta, status, inAt = null, outAt = null, x = {}) => ({ id: id++, kind: "visit", day: today, parent, kids, ages, eta, end: null, closes: false, notes: "", contact: "Facebook", status, inAt, outAt, ...x });
  return { today, now: T(10, 10), days: {}, list: [
    f("Dana R.", 2, "2, 4", T(8, 30), "gone", T(8, 30), T(10)), f("Priya S.", 1, "3", T(9), "leaving", T(9, 5)), f("Marcus T.", 2, "3, 5", T(9), "here", T(9)),
    f("Jo and Lee P.", 3, "1, 3, 6", T(9, 15), "here", T(9, 20)), f("Alana W.", 2, "2, 2", T(9, 30), "here", T(9, 30), null, { contact: "Walk-in" }), f("Chris B.", 1, "4", T(9, 45), "here", T(9, 50)),
    f("Tess M.", 2, "3, 5", T(10), "coming"), f("Renee K.", 2, "1, 4", T(10, 30), "coming"), f("Omar H.", 3, "2, 4, 7", T(12, 30), "coming"),
    f("Beth L.", 2, "3, 3", T(10, 45), "request"), f("Sam G.", 1, "5", T(13), "request"), f("Ines V.", 2, "2, 5", T(9, 30), "request", null, null, { day: sat }),
    f("Kayla D.", 12, "turning 4", T(13), "coming", null, null, { kind: "party", day: sat, end: T(15), closes: true, notes: "Dinosaur theme. Bringing their own cake." }),
    f("Noor A.", 8, "turning 2", T(10), "coming", null, null, { kind: "party", day: addDays(sat, 7), end: T(11, 30), notes: "Needs one high chair." })] };
}
const demo = (() => {
  const load = () => { let s = null; try { s = JSON.parse(mem.get(DEMO)); } catch {} if (!s || s.today !== localToday()) { s = seed(); save(s); } return s; };
  const save = (s) => mem.set(DEMO, JSON.stringify(s));
  const dayOf = (s, day) => ({ cap: 22, full: false, ...s.days[day], list: s.list.filter((b) => b.day === day).sort((a, b) => a.eta - b.eta) });
  const add = (b, status) => { const { error, value } = C.clean(b); if (error) throw Error(error); const s = load(), id = Math.max(0, ...s.list.map((x) => x.id)) + 1;
    if (status === "here") Object.assign(value, { day: s.today, eta: s.now }); s.list.push({ ...value, id, status, inAt: status === "here" ? s.now : null, outAt: null }); save(s); return { id, token: String(id) }; };
  return {
    async book(day) { const s = load(), wait = {}; s.list.forEach((b) => { if (b.status === "request" && b.day >= s.today && b.day !== (day || s.today)) wait[b.day] = (wait[b.day] || 0) + 1; });
      return { today: s.today, now: s.now, day: day || s.today, ...dayOf(s, day || s.today), stay: 120, parties: C.parties(s.list).filter((b) => b.day >= s.today).sort((a, b) => (a.day + hhmm(a.eta)).localeCompare(b.day + hhmm(b.eta))), waiting: Object.keys(wait).sort().map((d) => ({ day: d, n: wait[d] })) }; },
    async add(b) { return add(b, b.walkIn ? "here" : "coming"); },
    async patch(id, x) { const s = load(), b = s.list.find((y) => y.id === id); if (!b) throw Error("That booking is gone."); if (x.status) Object.assign(b, C.move(b, x.status, s.now)); else { const { error, value } = C.clean({ ...b, ...x, kind: b.kind }); if (error) throw Error(error); Object.assign(b, value); } save(s); },
    async setDay(day, cap, full) { const s = load(); s.days[day] = { cap, full }; save(s); },
    async status() { const s = load(), d = dayOf(s, s.today); return { today: s.today, now: s.now, asking: true, state: C.stats(d.list, { ...d, now: s.now }).state }; },
    async ask(b) { return add(b, "request"); },
    async asked(t) { const b = load().list.find((x) => String(x.id) === t); if (!b) throw Error("We can’t find that request."); return b; },
    tick() { const s = load(); s.now = Math.min(s.now + 15, 1200); save(s); }, reset() { save(seed()); mem.set(ASK, null); },
  };
})();
const PASS = "playroom-passcode", ASK = LIVE ? "playroom-ask" : "playroom-demo-ask";
async function call(method, path, body) {
  const headers = {}, pass = mem.get(PASS); if (pass) headers.Authorization = "Bearer " + pass; if (body) headers["Content-Type"] = "application/json";
  let r; try { r = await fetch(API + path, { method, headers, body: body && JSON.stringify(body) }); } catch { throw Error("No connection. Check the internet, and use the paper book until it’s back."); }
  const j = await r.json().catch(() => ({})); if (!r.ok) throw Object.assign(Error(j.error || "That didn’t work. Please try again."), { code: r.status }); return j;
}
const live = { book: (d) => call("GET", "/book" + (d ? "?day=" + d : "")), add: (b) => call("POST", "/book", b), patch: (id, x) => call("PATCH", "/book/" + id, x), setDay: (day, cap, full) => call("POST", "/day", { day, cap, full }),
  status: () => call("GET", "/status"), ask: (b) => call("POST", "/ask", b), asked: (t) => call("GET", "/ask?t=" + encodeURIComponent(t)) };
const store = LIVE ? live : demo;

/* ---------- pieces ---------- */
const row = (b, lines, acts) => `<div class="fam"><div class="who"><b>${esc(b.parent)}</b><span>${kidsTxt(b.kids)}${b.ages ? (/^[\d, ]+$/.test(b.ages) ? (b.kids === 1 ? ", age " : ", ages ") : ", ") + esc(b.ages) : ""}</span>${lines}</div><div class="acts">${acts.map(([a, l, c]) => `<button class="${c || ""}" data-act="${a}" data-id="${b.id}">${l}</button>`).join("")}</div></div>`;
const list = (a, fn, none) => (a.length ? a.map(fn).join("") : `<p class="empty">${none}</p>`);
const field = (label, input) => `<label>${label}${input}</label>`;
const num = (max, v = 1) => `<input name="kids" type="number" inputmode="numeric" min="1" max="${max}" value="${v}" required>`;
const isToday = () => D.day === D.today;
const quarter = () => Math.min(Math.ceil((D.now + 1) / 15) * 15, 1425);
const eta = (b) => (isToday() && D.now - b.eta >= 15 ? `<span class="late">Expected ${fmt(b.eta)}, ${D.now - b.eta} min late</span>` : `<span>Expected ${fmt(b.eta)}</span>`);
const contact = (b) => (b.contact ? `<span>${esc(b.contact)}</span>` : "");
const partyRow = (b) => row(b, `<span>${dayTxt(b.day)}, ${fmt(b.eta)} to ${fmt(b.end)}</span>${contact(b)}<span>${b.closes ? "Closed to open play" : "Open play stays open"}</span>${b.notes ? `<span>${esc(b.notes)}</span>` : ""}${C.overlaps(D.parties, b) ? '<span class="late">Overlaps another party</span>' : ""}`, [["edit", "Edit"], ["cancel", "Cancel party"]]);

function meter() {
  if (!isToday()) { const n = C.sum(C.visits(D.list, "coming")); return `<p class="count">${kidsTxt(n)} on the book<small>${kidsTxt(C.sum(C.visits(D.list, "request")))} waiting for your yes</small></p>`; }
  const s = C.stats(D.list, D), p = [], add = (c, n) => { for (let i = 0; i < n; i++) p.push(c); };
  add("here", s.here - s.leaving); add("leaving", s.leaving); add("coming", s.coming); while (p.length < D.cap) p.push("");
  const line = s.closed ? "Closed to open play for a party." : D.full ? "You marked the room at capacity." : s.open > 0 ? `Room for about ${s.open} more in the next hour.` : s.open === 0 ? "No open spots in the next hour." : `${-s.open} over today’s limit if everyone comes.`;
  return `<p class="count">${s.here} here, ${s.coming} coming, ${s.leaving} leaving soon<small>${line}${s.partyKids ? ` Includes ${kidsTxt(s.partyKids)} at the party.` : ""}</small></p>
<div class="pegs" aria-hidden="true">${p.map((c, i) => `<span class="peg ${c}${i >= D.cap ? " over" : ""}"></span>`).join("")}</div>
<div class="key"><span><i class="here"></i>Here</span><span><i class="leaving"></i>Leaving soon</span><span><i class="coming"></i>Coming within the hour</span><span><i></i>Open</span></div>
<div class="dial"><span>Today’s limit</span><button data-act="less" aria-label="Lower the limit">−</button><output>${D.cap}</output><button data-act="more" aria-label="Raise the limit">+</button><button class="push ${D.full ? "go" : "stop"}" data-act="full">${D.full ? "Reopen the room" : "Put up At Capacity"}</button></div>`;
}
const banner = () => C.parties(D.list).map((b) => `<div class="note">Party ${fmt(b.eta)} to ${fmt(b.end)}: ${esc(b.parent)}, ${kidsTxt(b.kids)}. ${b.closes ? "Closed to open play." : "Open play stays open."}</div>`).join("");
function requestRow(b) {
  const n = C.expectedAt(D.list, b.eta, { now: D.now, stay: D.stay, isToday: isToday() }) + b.kids, shut = C.closedAt(D.list, b.eta);
  return row(b, `<span>${fmt(b.eta)}</span>${contact(b)}<span class="${shut || n > D.cap ? "late" : ""}">${shut ? "Closed for a party then" : `Would make about ${n} in the room then`}</span>`, [["confirm", "Save the spot", "go"], ["decline", "Can’t fit"]]);
}
// Each view: a fixed frame (so half-typed forms survive a refresh) plus regions that redraw when the data changes.
const V = {
  book: { frame: () => `<div class="daybar"><strong id="r-day"></strong><button data-act="prev" aria-label="Day before">‹</button><button data-act="today">Today</button><button data-act="next" aria-label="Next day">›</button><input type="date" id="pick" aria-label="Pick a day"></div>
<div id="r-banner"></div><section class="panel" id="r-meter"></section><section class="panel"><h2>Waiting for your yes</h2><div id="r-req"></div></section>
<section class="panel"><h2 id="formtitle">Add a family</h2><form data-form="visit">${field("Parent", '<input name="parent" required maxlength="60" autocomplete="off">')}${field("Phone or Facebook name", '<input name="contact" maxlength="80" autocomplete="off">')}${field("Kids", num(20))}${field("Ages", '<input name="ages" maxlength="40" placeholder="2, 4" autocomplete="off">')}${field("Day", `<input name="day" type="date" required value="${D.day}">`)}${field("Arriving", `<input name="eta" type="time" required value="${hhmm(isToday() ? quarter() : 600)}">`)}<button class="go">Add to the book</button><button type="button" data-act="stopedit" hidden>Cancel</button><p class="err" role="alert"></p></form></section>
<section class="panel"><h2>On the book</h2><div id="r-coming"></div></section>`,
    regions: () => ({ day: isToday() ? "Today, " + dayTxt(D.day) : dayTxt(D.day), banner: banner(), meter: meter(),
      req: list(C.visits(D.list, "request"), requestRow, "No new requests for this day.") + (D.waiting.length ? `<p class="empty">Also waiting: ${D.waiting.map((w) => `<button class="linkish" data-act="goto" data-day="${w.day}">${dayTxt(w.day)} (${w.n})</button>`).join(" ")}</p>` : ""),
      coming: list(C.visits(D.list, "coming"), (b) => row(b, eta(b) + contact(b), [["edit", "Edit"], ["release", "Release spot"]]), "Nobody else is expected.") + (isToday() ? `<p class="empty">Typical stay used for estimates: ${D.stay} min.</p>` : "") }) },
  room: { today: true, frame: () => `<div id="r-banner"></div><section class="panel" id="r-meter"></section><div class="cols"><section class="panel"><h2>Expected</h2><div id="r-exp"></div></section><section class="panel"><h2>In the room</h2><div id="r-in"></div></section></div>
<section class="panel"><h2>Walk-in</h2><form data-form="walk">${field("Parent", '<input name="parent" required maxlength="60" autocomplete="off">')}${field("Kids", num(20))}${field("Ages", '<input name="ages" maxlength="40" autocomplete="off">')}<button class="go">Check them in</button><p class="err" role="alert"></p></form></section>`,
    regions: () => ({ banner: banner(), meter: meter(), exp: list(C.visits(D.list, "coming"), (b) => row(b, eta(b), [["arrive", "They’re here", "go"]]), "Nobody else is expected."),
      in: list(C.visits(D.list, "here", "leaving").sort((a, b) => a.inAt - b.inAt), (b) => row(b, `<span>Here since ${fmt(b.inAt)}${b.status === "leaving" ? ", leaving soon" : ""}</span>`, [b.status === "here" ? ["soon", "Leaving soon"] : ["stay", "Staying"], ["left", "Left"]]), "The room is empty.") }) },
  parties: { today: true, frame: () => `<section class="panel"><h2>Coming up</h2><div id="r-parties"></div></section>
<section class="panel"><h2 id="formtitle">Book a birthday party</h2><form data-form="party">${field("Parent", '<input name="parent" required maxlength="60" autocomplete="off">')}${field("Phone or Facebook name", '<input name="contact" maxlength="80" autocomplete="off">')}${field("How many kids", num(60, 10))}${field("Turning", '<input name="ages" maxlength="40" placeholder="turning 4" autocomplete="off">')}${field("Day", '<input name="day" type="date" required>')}${field("Starts", '<input name="eta" type="time" required value="13:00">')}${field("Ends", '<input name="end" type="time" required value="15:00">')}<label class="wide">Notes<input name="notes" maxlength="500" placeholder="Theme, cake, deposit" autocomplete="off"></label><label class="wide"><input type="checkbox" name="closes" checked>Close the room to open play during the party</label><button class="go">Book the party</button><button type="button" data-act="stopedit" hidden>Cancel</button><p class="err" role="alert"></p></form></section>`,
    regions: () => ({ parties: list(D.parties, partyRow, "No parties booked yet.") }) },
  parent: { frame: () => '<div class="parent"><div id="r-sign"></div><div id="r-ask"></div></div>', regions: () => {
      const m = { open: ["Come on in", "There’s room to play right now."], filling: ["Filling up", "A few spots left. Save yours before you drive over."], full: ["At capacity", "The room is full right now. You can still ask for a spot later."], party: ["Private party", "We’re closed for a party right now. You can still ask for a spot later."] }[P.state], r = P.sent;
      const msg = r && ({ request: ["Request sent", "Check back here to see if your spot is saved."], coming: ["Your spot is saved", "Pay when you get here."], declined: ["We can’t fit you then", "Please try another time."], released: ["Your spot was released", "Message us if you’re still coming."] }[r.status] || ["You’re checked in", "Have fun!"]);
      return { sign: `<div class="sign s-${P.state}"><strong>${m[0]}</strong>${m[1]}</div>`, ask: r ? `<section class="panel"><h2>${msg[0]}</h2><p>${msg[1]}</p><p class="empty">${dayTxt(r.day)}, ${fmt(r.eta)}, ${kidsTxt(r.kids)}</p><button data-act="again">Make another request</button></section>`
        : !P.asking ? '<section class="panel"><h2>Save my spot</h2><p>Online requests aren’t open yet.</p></section>'
        : `<section class="panel"><h2>Save my spot</h2><form data-form="ask">${field("Your name", '<input name="parent" required maxlength="60">')}${field("Phone or Facebook name", '<input name="contact" required maxlength="80">')}${field("How many kids?", num(12))}${field("Their ages", '<input name="ages" maxlength="40" placeholder="2, 4">')}${field("What day?", `<input name="day" type="date" required min="${P.today}" value="${P.today}">`)}${field("About when?", '<input name="eta" type="time" required>')}<button class="go">Ask for a spot</button><p class="err" role="alert"></p></form><p class="empty">No payment now. Pay when you arrive, and stay as long as you like.</p></section>` }; } },
};

/* ---------- drawing ---------- */
let D = null, P = null, day = null, editing = null, undo = null, timer, frameKey = "", busy = 0;
const view = () => (V[location.hash.slice(1)] ? location.hash.slice(1) : "book");
function bar() {
  const now = (D || P) && (D || P).now;
  $("#bar").innerHTML = LIVE ? `<span>Live test version. Not the playroom’s real booking page yet.</span>${mem.get(PASS) ? '<button data-act="signout">Sign out</button>' : ""}` : `<span>Concept demo with made-up families. Not the playroom’s real booking page. ${now == null ? "" : `It is <b>${fmt(now)}</b>.`}</span><button data-act="tick">Skip ahead 15 min</button><button data-act="reset">Start over</button>`;
  $("#nav").hidden = LIVE && !mem.get(PASS);
  document.querySelectorAll("nav a").forEach((a) => (a.hash === "#" + view() ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current")));
  $("#foot").innerHTML = 'Idea by <a href="https://julianamapper.com">Juliana McMillan-Wilhoit</a>. Not affiliated with Grandma’s Playroom.' + (LIVE && !mem.get(PASS) && view() === "parent" ? ' <a href="#book">Staff sign in</a>' : "");
}
function signIn(msg = "") {
  frameKey = "signin"; $("#app").innerHTML = `<div class="parent"><section class="panel"><h2>Staff sign in</h2><form data-form="signin">${field("Passcode", '<input name="pass" type="password" required autocomplete="current-password">')}<button class="go">Open the book</button><p class="err" role="alert">${esc(msg)}</p></form><p class="empty"><a href="#parent">I’m a parent</a></p></section></div>`; bar();
}
function draw() {
  const v = view(), key = v + "|" + (v === "book" ? D.day : "");
  if (frameKey !== key) { frameKey = key; editing = null; $("#app").innerHTML = V[v].frame(); if ($("#pick")) $("#pick").value = D.day; }
  for (const [id, html] of Object.entries(V[v].regions())) {
    const el = $("#r-" + id); if (el._html === html) continue;
    const a = el.contains(document.activeElement) ? document.activeElement : null, sel = a && a.dataset.act && `[data-act="${a.dataset.act}"]` + (a.dataset.id ? `[data-id="${a.dataset.id}"]` : "");
    el.innerHTML = el._html = html; if (sel) $(sel, el)?.focus();
  }
  bar();
}
let turn = 0;
async function refresh() {
  const mine = ++turn, v = view();
  if (LIVE && v !== "parent" && !mem.get(PASS)) return signIn();
  try {
    if (v === "parent") {
      const s = await store.status(), t = mem.get(ASK); s.sent = t ? await store.asked(t).catch(() => null) : null; if (mine !== turn) return; P = s;
    } else { const d = await store.book(V[v].today ? null : day); if (mine !== turn) return; D = d; }
    draw(); if (offline) { offline = false; $("#toast").classList.remove("on"); }
  } catch (e) {
    if (mine !== turn) return;
    if (e.code === 401) { mem.set(PASS, null); return signIn(e.message); }
    offline = true; toast(e.message, false, true); if (!frameKey) $("#app").innerHTML = `<section class="panel"><p>${esc(e.message)}</p></section>`; bar();
  }
}
let offline = false;
function toast(msg, canUndo, stay) { $("#toast span").textContent = msg; $("#toast button").hidden = !canUndo; $("#toast").classList.add("on"); clearTimeout(timer); if (!stay) timer = setTimeout(() => $("#toast").classList.remove("on"), 7000); }
async function run(msg, fn, back) { if (busy) return; busy = 1; try { await fn(); undo = back || null; if (msg) toast(msg, !!back); } catch (e) { toast(e.message, false); } finally { busy = 0; } await refresh(); }

const MOVES = { confirm: ["coming", "spot saved"], decline: ["declined", "marked can’t fit"], release: ["released", "spot released"], arrive: ["here", "checked in"], soon: ["leaving", "leaving soon"], stay: ["here", "staying"], left: ["gone", "left"], cancel: ["released", "party canceled"] };
const goDay = (d) => { day = d; refresh(); };
function stopEdit() { editing = null; frameKey = ""; draw(); }
const ACT = {
  prev: () => goDay(addDays(D.day, -1)), next: () => goDay(addDays(D.day, 1)), today: () => goDay(null), goto: (b, el) => goDay(el.dataset.day),
  less: () => cap(-1), more: () => cap(1), full: () => run(D.full ? "Room reopened" : "At Capacity is up on the parent page", () => store.setDay(D.day, D.cap, !D.full), ((d, c, f) => () => store.setDay(d, c, f))(D.day, D.cap, D.full)),
  edit(b) { const f = $("form"); editing = b.id; for (const k of ["parent", "contact", "kids", "ages", "day", "notes"]) if (f[k]) f[k].value = b[k]; f.eta.value = hhmm(b.eta); if (f.end) { f.end.value = hhmm(b.end); f.closes.checked = b.closes; } $("#formtitle").textContent = "Change " + b.parent; $("button.go", f).textContent = "Save changes"; $('[data-act="stopedit"]', f).hidden = false; $("#formtitle").scrollIntoView({ block: "start" }); f.parent.focus({ preventScroll: true }); },
  stopedit: stopEdit, again: () => { mem.set(ASK, null); refresh(); }, tick: () => { demo.tick(); refresh(); }, reset: () => { demo.reset(); day = null; frameKey = ""; refresh(); toast("Demo started over", false); },
  signout: () => { mem.set(PASS, null); D = null; refresh(); }, undo: () => { const u = undo; undo = null; $("#toast").classList.remove("on"); if (u) run("", u); },
};
const cap = (n) => { const c = Math.max(1, Math.min(60, D.cap + n)); run("", () => store.setDay(D.day, c, D.full)); };
document.addEventListener("click", (e) => {
  const el = e.target.closest("[data-act]"); if (!el) return; const a = el.dataset.act, b = el.dataset.id && [...D.list, ...D.parties].find((x) => x.id === +el.dataset.id);
  if (MOVES[a]) { if (b) run(`${b.parent}: ${MOVES[a][1]}`, () => store.patch(b.id, { status: MOVES[a][0] }), ((id, s) => () => store.patch(id, { status: s }))(b.id, b.status)); } else ACT[a](b, el);
});
document.addEventListener("change", (e) => { if (e.target.id === "pick" && C.okDay(e.target.value)) goDay(e.target.value); });
document.addEventListener("submit", async (e) => {
  e.preventDefault(); const f = e.target, k = f.dataset.form, d = Object.fromEntries(new FormData(f)), err = $(".err", f), btn = $("button.go", f); if (btn.disabled) return; err.textContent = ""; btn.disabled = true;
  try {
    if (k === "signin") { mem.set(PASS, d.pass.trim()); await store.book(); frameKey = ""; return refresh(); }
    const b = { kind: k === "party" ? "party" : "visit", parent: d.parent, contact: d.contact || (k === "walk" ? "Walk-in" : ""), kids: +d.kids, ages: d.ages, day: d.day || D.today, eta: k === "walk" ? D.now : mins(d.eta), notes: d.notes || "" };
    if (k === "party") { b.end = mins(d.end); b.closes = !!d.closes; }
    if (k === "ask") mem.set(ASK, (await store.ask(b)).token);
    else if (editing) { await store.patch(editing, b); undo = null; toast(`${b.parent}: changes saved`, false); }
    else { const { id } = await store.add({ ...b, walkIn: k === "walk" }); undo = () => store.patch(id, { status: "released" }); toast(`${b.parent}: ${k === "walk" ? "checked in" : "booked for " + dayTxt(b.day)}`, true); }
    frameKey = ""; await refresh();
  } catch (x) { if (k === "signin") mem.set(PASS, null); err.textContent = x.message; } finally { btn.disabled = false; }
});
addEventListener("hashchange", () => { undo = null; refresh(); scrollTo(0, 0); });
addEventListener("storage", (e) => { if (!LIVE) refresh(); });
document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh(); });
if (LIVE) setInterval(() => { if (!document.hidden && !busy && frameKey !== "signin") refresh(); }, 10000);
refresh();
