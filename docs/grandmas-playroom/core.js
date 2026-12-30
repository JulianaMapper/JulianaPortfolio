// Rules shared by the page (demo mode) and the Worker (live mode). Times are minutes after midnight.
globalThis.Core = (() => {
  const VISIT = ["request", "coming", "here", "leaving", "gone", "declined", "released"], PARTY = ["coming", "released"];
  const sum = (a) => a.reduce((n, b) => n + b.kids, 0);
  const text = (v, n) => (typeof v === "string" ? v.trim().slice(0, n) : "");
  const okDay = (d) => typeof d === "string" && /^20\d\d-\d\d-\d\d$/.test(d) && !isNaN(Date.parse(d)) && new Date(d + "T00:00:00Z").toISOString().slice(0, 10) === d;
  const okMin = (m) => Number.isInteger(m) && m >= 0 && m < 1440;
  const parties = (list) => list.filter((b) => b.kind === "party" && b.status === "coming");
  const visits = (list, ...s) => list.filter((b) => b.kind === "visit" && s.includes(b.status));

  function clean(b) {   // returns { error } or { value }
    if (!b || typeof b !== "object") return { error: "Something was missing." };
    const v = { kind: b.kind === "party" ? "party" : "visit", day: b.day, parent: text(b.parent, 60), contact: text(b.contact, 80), kids: b.kids, ages: text(b.ages, 40),
      eta: b.eta, end: null, closes: false, notes: text(b.notes, 500) };
    if (!v.parent) return { error: "Add a name." };
    if (!okDay(v.day)) return { error: "Check the date." };
    if (!okMin(v.eta)) return { error: "Check the time." };
    if (!Number.isInteger(v.kids) || v.kids < 1 || v.kids > 60) return { error: "Check the number of kids." };
    if (v.kind === "party") {
      if (!okMin(b.end) || b.end <= v.eta) return { error: "The party has to end after it starts." };
      v.end = b.end; v.closes = b.closes === true;
    }
    return { value: v };
  }
  function move(b, status, now) {   // the only way a status changes; keeps arrival and leaving times right
    if (!(b.kind === "party" ? PARTY : VISIT).includes(status)) return null;
    const inRoom = status === "here" || status === "leaving";
    return { status, inAt: inRoom ? b.inAt ?? now : status === "gone" ? b.inAt : null, outAt: status === "gone" ? now : null };
  }
  function stats(list, { cap, full, now }) {   // today only
    const p = parties(list), on = p.filter((b) => b.eta <= now && now < b.end), next = p.filter((b) => b.eta > now && b.eta <= now + 60);
    const leaving = sum(visits(list, "leaving")), partyKids = sum(on);
    const here = sum(visits(list, "here", "leaving")) + partyKids;
    const coming = sum(visits(list, "coming").filter((b) => b.eta <= now + 60)) + sum(next);
    const open = cap - here - coming, closed = on.some((b) => b.closes);
    return { here, leaving, coming, partyKids, open, closed, state: closed ? "party" : full || open <= 0 ? "full" : open <= 5 ? "filling" : "open" };
  }
  // Rough guess of how many kids are in the room at time t. A hint for staff, never a rule.
  function expectedAt(list, t, { now, stay, isToday }) {
    if (isToday) t = Math.max(t, now);
    const inRoom = !isToday ? [] : visits(list, "here", "leaving").filter((b) => t === now || (b.status === "here" && Math.max(b.inAt + stay, now + 30) > t));
    const due = visits(list, "coming").filter((b) => { const s = isToday ? Math.max(b.eta, now) : b.eta; return b.eta <= t && s + stay > t; });
    return sum(inRoom) + sum(due) + sum(parties(list).filter((b) => b.eta <= t && t < b.end));
  }
  const closedAt = (list, t) => parties(list).some((b) => b.closes && b.eta <= t && t < b.end);
  const overlaps = (list, b) => parties(list).some((o) => o.id !== b.id && o.day === b.day && o.eta < b.end && b.eta < o.end);
  return { clean, move, stats, expectedAt, closedAt, overlaps, parties, visits, sum, okDay, text };
})();
