/* SCPPMS single-page UI. No framework, no build step.
   Every piece of server text is put on the page with textContent (via el()),
   never innerHTML, so a visitor name or appeal reason can't inject markup. */
"use strict";

const state = { token: null, user: null, meta: null, lots: [], gateTimers: {}, prefillPlate: "", mapTimer: null };
try { state.token = sessionStorage.getItem("scppms.token"); } catch (_) { /* storage can be blocked */ }

/* ---------------------------------------------------------------- helpers */
function el(tag, props, ...kids) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v === false || v == null) continue;
    if (k === "class") n.className = v;
    else if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
    else if (k in n && k !== "list") n[k] = v;
    else n.setAttribute(k, v);
  }
  const add = (kid) => {
    if (Array.isArray(kid)) kid.forEach(add);
    else if (kid !== false && kid != null) n.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
  };
  kids.forEach(add);
  return n;
}
const $ = (id) => document.getElementById(id);
const money = (v) => "EGP " + Number(v).toLocaleString("en-GB", { maximumFractionDigits: 2 });
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
function dateText(iso) {                       // "2026-04-18" or "2026-04-18T10:30" -> "18 Apr 2026" (no timezone shifts)
  const m = /^(\d{4})-(\d{2})-(\d{2})(?:T(\d{2}:\d{2}))?/.exec(iso || "");
  return m ? `${+m[3]} ${MONTHS[+m[2] - 1]} ${m[1]}${m[4] ? ", " + m[4] : ""}` : (iso || "");
}
const label = (s) => String(s).toLowerCase().replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());
const shortId = (id) => String(id).slice(0, 8);

const TONE = { ACTIVE: "go", PAID: "go", APPROVED: "go", UPHELD: "go", USED: "go", DISMISSED: "off", CANCELLED: "off", EXPIRED: "off",
  PENDING_PAYMENT: "wait", PENDING: "wait", ISSUED: "wait", UNDER_APPEAL: "wait", REQUESTED: "wait",
  OVERDUE: "stop", SUSPENDED: "stop", REJECTED: "stop" };
const pill = (status) => el("span", { class: "pill " + (TONE[status] || "off") }, label(status));

function toast(msg, isError) {
  const t = el("div", { class: "toast" + (isError ? " err" : "") }, msg);
  $("toasts").append(t);
  setTimeout(() => t.remove(), isError ? 7000 : 4000);
}

async function api(method, path, body) {
  const headers = { "Content-Type": "application/json" };
  if (state.token) headers.Authorization = "Bearer " + state.token;
  const res = await fetch(path, { method, headers, body: body ? JSON.stringify(body) : undefined });
  let data = null;
  const ctype = res.headers.get("Content-Type") || "";
  if (ctype.includes("json")) data = await res.json();
  if (!res.ok) {
    if (res.status === 401 && state.token) signOut(true);
    throw new Error((data && data.error) || `Request failed (${res.status})`);
  }
  return data;
}
const get = (p) => api("GET", p);
const post = (p, b) => api("POST", p, b || {});

/* run an action: disable the button, toast the outcome, redraw the page */
async function act(btn, fn, okMsg, redraw = true, refreshOnError = false) {
  if (btn) btn.disabled = true;
  try {
    const out = await fn();
    if (okMsg) toast(typeof okMsg === "function" ? okMsg(out) : okMsg);
    if (redraw) await render();
    refreshLots();
    return out;
  } catch (e) {
    toast(e.message, true);
    if (refreshOnError && !/sign in/i.test(e.message)) await render();   // e.g. a failed payment leaves a pending permit; a refused pass is still recorded
    return null;
  } finally {
    if (btn && btn.isConnected) btn.disabled = false;
  }
}

/* two-step button for destructive actions (no blocking confirm() dialogs) */
function confirmButton(text, confirmText, onConfirm, cls = "btn danger ghost small") {
  const b = el("button", { type: "button", class: cls }, text);
  let armed = false, timer;
  b.addEventListener("click", () => {
    if (!armed) {
      armed = true; b.textContent = confirmText; b.classList.remove("ghost");
      timer = setTimeout(() => { armed = false; b.textContent = text; b.classList.add("ghost"); }, 4000);
    } else { clearTimeout(timer); onConfirm(b); }
  });
  return b;
}

async function download(path, filename) {
  const res = await fetch(path, { headers: { Authorization: "Bearer " + state.token } });
  if (!res.ok) { let m = "Download failed"; try { m = (await res.json()).error; } catch (_) {} throw new Error(m); }
  const url = URL.createObjectURL(await res.blob());
  const a = el("a", { href: url, download: filename });
  document.body.append(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function field(labelText, input, hint) {
  const id = "f" + Math.random().toString(36).slice(2, 8);
  input.id = id;
  return el("div", { class: "field" }, el("label", { for: id }, labelText), input, hint && el("small", null, hint));
}
const select = (opts, value) => el("select", null, opts.map(([v, t]) =>
  el("option", { value: v, selected: v === value }, t)));
const empty = (msg) => el("div", { class: "empty" }, msg);
function head(title, sub) { return el("div", { class: "page-head" }, el("h2", null, title), sub && el("p", null, sub)); }

/* ---------------------------------------------------------------- lots (the bays) */
function bays(lot, big) {
  const total = lot.capacity;
  const shown = Math.min(total, 24);
  const busy = Math.round((lot.occupancy / total) * shown);
  return el("div", { class: "bays" + (big ? " bays-big" : ""), role: "img",
    "aria-label": `${lot.occupancy} of ${total} bays taken` },
    Array.from({ length: shown }, (_, i) => el("span", { class: "bay " + (i < busy ? "busy" : "free") })));
}
function lotView(lot, big) {
  return el("div", { class: "lot" + (lot.full ? " full" : "") },
    bays(lot, big),
    el("div", { class: "lot-name" }, el("b", null, lot.name),
      lot.full ? "No free bays" : `${lot.free_spaces} free of ${lot.capacity}`));
}
async function refreshLots() {
  try {
    state.lots = (await get("/api/occupancy")).lots;
    $("lots").replaceChildren(...state.lots.map((l) => lotView(l, false)));
  } catch (_) { /* header is best-effort */ }
}


/* ---------------------------------------------------------------- icons (static markup, no user text) */
const ICONS = {
  home: "M3 11l9-8 9 8M5 10v10h5v-6h4v6h5V10",
  digital: "M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h2v2h-2zM18 14h2M14 18h2v2M20 18v2",
  map: "M9 4L3 6v14l6-2 6 2 6-2V4l-6 2zM9 4v14M15 6v14",
  fines: "M12 3l9 16H3zM12 10v4M12 17h.01",
  visitors: "M16 11a4 4 0 10-8 0 4 4 0 008 0M4 21c0-4 4-6 8-6s8 2 8 6",
  pass: "M3 7h18v10H3zM3 11h18M7 15h4",
  plate: "M2 8h20v8H2zM6 12h4M14 12h4",
  issue: "M6 3h9l4 4v14H6zM14 3v5h5M9 13h6M9 17h6",
  override: "M12 3v9M6.3 6.3a8 8 0 1011.4 0",
  appeals: "M12 3v18M5 7h14M5 7l-3 7a3 3 0 006 0zM19 7l-3 7a3 3 0 006 0z",
  reports: "M4 20V10M10 20V4M16 20v-8M22 20H2",
  activity: "M3 12h4l3-8 4 16 3-8h4",
  revenue: "M12 3v18M16 7H10a3 3 0 000 6h4a3 3 0 010 6H8",
  gate: "M3 20h18M5 20V9M5 12h14M19 20V9M5 9l14 0",
};
function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 24 24"); svg.setAttribute("aria-hidden", "true");
  const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
  path.setAttribute("d", ICONS[name] || ICONS.home);
  svg.append(path);
  return svg;
}
const navLink = (id, text, on) => el("a", { href: "#/" + id, "aria-current": on ? "page" : false }, el("span", { class: "tile" }, icon(id)), text);

/* ---------------------------------------------------------------- session + chrome */
const NAV = {
  STUDENT: [["home", "My parking"], ["digital", "Digital pass"], ["map", "Parking map"], ["fines", "Fines"], ["visitors", "Visitor passes"]],
  PEO: [["plate", "Plate check"], ["issue", "Issue citation"], ["map", "Parking map"]],
  ADMIN: [["appeals", "Appeals"], ["reports", "Reports"], ["activity", "Gate activity"], ["map", "Parking map"]],
  FINANCE: [["revenue", "Revenue"]],
  VISITOR: [["pass", "My pass"], ["map", "Parking map"]],
};
NAV.STAFF = NAV.STUDENT;
NAV.POLICE = [...NAV.PEO, ["override", "Gate override"]];
const roleName = { STUDENT: "Student", STAFF: "Staff", PEO: "Parking officer", POLICE: "Campus police", ADMIN: "Admin", FINANCE: "Finance", VISITOR: "Visitor" };

function signOut(expired) {
  if (state.token && !expired) api("POST", "/api/logout").catch(() => {});
  state.token = null; state.user = null;
  try { sessionStorage.removeItem("scppms.token"); } catch (_) {}
  location.hash = "#/";
  if (expired) toast("Your session ended. Sign in again.", true);
  chrome(); render();
}

function chrome() {
  const who = $("who"), nav = $("nav"), u = state.user;
  who.replaceChildren();
  nav.replaceChildren();
  nav.hidden = !u;
  $("shell").classList.toggle("no-nav", !u);
  const route = currentRoute();
  if (u) {
    who.append(el("span", null, roleName[u.role]), el("b", null, u.name),
      el("button", { class: "link-btn", type: "button", onclick: () => signOut(false) }, "Sign out"));
    for (const [id, text] of NAV[u.role]) nav.append(navLink(id, text, route === id));
    nav.append(el("hr"));
  } else {
    who.append(el("a", { class: "link-btn", href: "#/map" }, "Parking map"), el("a", { class: "link-btn", href: "#/gate" }, "Gate simulator"));
  }
  if (u) nav.append(navLink("gate", "Gate simulator", route === "gate"));
  demoPanel();
}

function currentRoute() { return (location.hash.replace(/^#\/?/, "") || "").split("?")[0]; }

/* demo tools: only present when the server runs with --demo */
function demoPanel() {
  const box = $("demo");
  if (!state.meta || !state.meta.demo) { box.hidden = true; return; }
  box.hidden = false;
  const wasOpen = box.open;
  const move = (label, body) => el("button", { type: "button", class: "btn", onclick: (e) =>
    act(e.target, () => post("/api/demo/advance", body), "Clock moved forward") }, label);
  box.replaceChildren(
    el("summary", null, "Demo tools · " + dateText(state.meta.now)),
    el("p", { class: "muted" }, "Skip time to see the 48-hour, 14-day and grace-period rules fire."),
    el("div", { class: "row" }, move("+1 hour", { hours: 1 }), move("+48 hours", { hours: 48 }), move("+14 days", { days: 14 }),
      move("+106 days", { days: 106 }),
      el("button", { type: "button", class: "btn", onclick: (e) => act(e.target, () => post("/api/demo/fail-next"),
        "The next payment will be declined", false) }, "Fail next payment")));
  box.open = wasOpen;
}
async function refreshMeta() { state.meta = await get("/api/meta"); }

/* ---------------------------------------------------------------- router */
const VIEWS = {};
let renderToken = 0;
async function render() {
  const mine = ++renderToken;
  clearInterval(state.mapTimer);
  if (state.stopQr) { state.stopQr(); state.stopQr = null; }
  chrome();
  const view = $("view");
  let route = currentRoute();
  try {
    if (route === "gate") { await VIEWS.gate(view); return; }
    if (route === "map") { view.replaceChildren(await VIEWS.map()); return; }
    if (!state.user) { VIEWS.login(view); return; }
    const allowed = NAV[state.user.role].map((n) => n[0]);
    if (!allowed.includes(route)) { location.replace("#/" + allowed[0]); return; }
    if (state.meta) await refreshMeta().catch(() => {});
    const node = await VIEWS[route]();
    if (mine === renderToken) view.replaceChildren(node);
    chrome();
  } catch (e) {
    if (mine === renderToken) view.replaceChildren(el("div", { class: "card bad" }, el("h3", null, "Something went wrong"), el("p", null, e.message)));
  }
}
window.addEventListener("hashchange", () => { if ($("dlg").open) $("dlg").close(); render(); });

/* ---------------------------------------------------------------- login */
const DEMO = [["S001", "Student", "Sara Ahmed · has a car"], ["S003", "Student", "Mariam Hassan · no car yet"], ["T001", "Staff", "Dr. Mona Saeed"],
  ["P001", "Parking officer", "Officer Ali"], ["K001", "Campus police", "Captain Nabil"], ["A001", "Admin", "Admin Hassan"],
  ["F001", "Finance", "Finance Noha"], ["V001", "Visitor", "Guest Visitor"]];
function startSession(out) {
  state.token = out.token; state.user = out.user;
  try { sessionStorage.setItem("scppms.token", out.token); } catch (_) {}
}

VIEWS.login = (view, tab = "in") => {
  const goHome = async (out) => {
    startSession(out);
    location.hash = "#/" + NAV[out.user.role][0][0];
    await render(); refreshLots();
  };

  // ---- sign in
  const uid = el("input", { autocomplete: "username", required: true, maxLength: 40 });
  const pw = el("input", { type: "password", autocomplete: "current-password", required: true, maxLength: 80 });
  const err = el("p", { class: "verdict stop", hidden: true, role: "alert" });
  const signIn = el("form", { class: "card accent", onsubmit: async (e) => {
    e.preventDefault(); err.hidden = true;
    try { await goHome(await post("/api/login", { user_id: uid.value.trim(), password: pw.value })); }
    catch (ex) { err.textContent = ex.message; err.hidden = false; }
  } },
    el("h3", null, "Sign in"), field("University ID", uid), field("Password", pw),
    err, el("button", { class: "btn", type: "submit" }, "Sign in"));

  // ---- create account
  const role = select([["STUDENT", "Student"], ["STAFF", "Staff member"], ["VISITOR", "Visitor"]]);
  const name = el("input", { autocomplete: "name", required: true, maxLength: 80 });
  const rid = el("input", { autocomplete: "username", required: true, minLength: 3, maxLength: 30, pattern: "[A-Za-z0-9._\\-]+" });
  const email = el("input", { type: "email", autocomplete: "email", required: true, maxLength: 120 });
  const group = el("input", { required: true, maxLength: 80 });
  const pw1 = el("input", { type: "password", autocomplete: "new-password", required: true, minLength: 8, maxLength: 80 });
  const pw2 = el("input", { type: "password", autocomplete: "new-password", required: true, minLength: 8, maxLength: 80 });
  const groupField = field("Faculty", group), ridField = field("University ID", rid, "Letters, digits, dot, dash or underscore");
  const err2 = el("p", { class: "verdict stop", hidden: true, role: "alert" });
  const syncRole = () => {
    const v = role.value === "VISITOR";
    groupField.hidden = v; group.required = !v;
    groupField.querySelector("label").textContent = role.value === "STAFF" ? "Department" : "Faculty";
    ridField.querySelector("label").textContent = v ? "Choose a username" : "University ID";
  };
  role.addEventListener("change", syncRole);
  const create = el("form", { class: "card accent", onsubmit: async (e) => {
    e.preventDefault(); err2.hidden = true;
    if (pw1.value !== pw2.value) { err2.textContent = "The two passwords do not match"; err2.hidden = false; pw2.focus(); return; }
    const btn = e.submitter; btn.disabled = true;
    try {
      const out = await post("/api/register", { role: role.value, name: name.value, user_id: rid.value, email: email.value,
        group: role.value === "VISITOR" ? "" : group.value, password: pw1.value });
      toast("Account created. Welcome, " + out.user.name);
      await goHome(out);
    } catch (ex) { err2.textContent = ex.message; err2.hidden = false; }
    finally { btn.disabled = false; }
  } },
    el("h3", null, "Create your account"),
    el("p", { class: "muted" }, "Then register your car, pay for a permit and get your QR code. It takes about two minutes."),
    field("I am a", role), el("div", { class: "form-row" }, field("Full name", name), ridField),
    el("div", { class: "form-row" }, field("Email", email), groupField),
    el("div", { class: "form-row" }, field("Password", pw1, "At least 8 characters"), field("Repeat password", pw2)),
    err2, el("button", { class: "btn", type: "submit" }, "Create account"));
  syncRole();

  // ---- tabs
  const panels = { in: signIn, up: create };
  const tabs = el("div", { class: "tabs", role: "tablist" });
  const holder = el("div");
  const show = (which) => {
    holder.replaceChildren(panels[which]);
    tabs.replaceChildren(...[["in", "Sign in"], ["up", "Create account"]].map(([id, text]) =>
      el("button", { type: "button", role: "tab", id: "tab-" + id, "aria-selected": String(id === which), onclick: () => show(id) }, text)));
  };
  show(tab);

  const feat = (ic, text) => el("div", null, icon(ic), text);
  const authCard = el("section", { class: "authcard" },
    el("img", { class: "logo", src: "/img/logo-chrome.png", alt: "ParkNova" }),
    tabs, holder,
    el("details", { class: "demo-box" },
      el("summary", null, "Demo accounts"),
      el("p", { class: "muted" }, "The password is the same as the ID. Pick one to fill the sign-in form."),
      el("div", { class: "demo-accts" }, DEMO.map(([id, role2, who]) => el("button", { type: "button", onclick: () => {
        show("in"); uid.value = id; pw.value = id; pw.focus(); } }, el("b", null, `${id} · ${role2}`), el("span", null, who))))));
  view.replaceChildren(el("div", { class: "axhero" },
    el("div", { class: "axcopy" },
      el("h1", { class: "axh" }, el("span", { class: "ln" }, "Register for a smarter,"), el("span", { class: "ln thin" }, "smoother campus parking.")),
      el("p", { class: "axsub" }, "Create an account, register your car, buy a permit and get a QR code for the gate. The live map shows your zone and your bay."),
      el("div", { class: "axfeat" },
        feat("activity", "Live availability"), feat("digital", "QR digital permits"),
        feat("gate", "Fast gate entry"), feat("map", "Zone and bay map")),
      el("p", null, el("a", { class: "btn ghost", href: "#/map" }, "See the parking map"))),
    authCard));
};

/* ---------------------------------------------------------------- student / staff */
VIEWS.home = async () => {
  const d = await get("/api/dashboard");
  const role = state.user.role;
  const wrap = el("div", { class: "stack" }, head("My parking", `Signed in as ${state.user.name}.`));
  const hasPermit = d.permits.some((p) => p.status === "ACTIVE");
  wrap.append(journeyCard(d, hasPermit));

  // vehicle
  if (!d.vehicle) {
    const plate = el("input", { required: true, maxLength: 15, placeholder: "e.g. CAI1234" });
    const make = el("input", { maxLength: 40 }), model = el("input", { maxLength: 40 }), color = el("input", { maxLength: 30 });
    wrap.append(el("form", { class: "card accent", onsubmit: (e) => { e.preventDefault();
      act(e.submitter, () => post("/api/vehicle", { plate: plate.value, make: make.value, model: model.value, color: color.value }), "Vehicle registered"); } },
      el("h3", null, "Register your vehicle"), el("p", { class: "muted" }, "You need a vehicle on file before you can apply for a permit. One vehicle per person."),
      field("Plate number", plate), el("div", { class: "form-row" }, field("Make", make), field("Model", model), field("Colour", color)),
      el("button", { class: "btn", type: "submit" }, "Register vehicle")));
    return wrap;
  }
  const v = d.vehicle;
  wrap.append(el("div", { class: "card" }, el("div", { class: "row between" },
    el("div", { class: "row" }, el("span", { class: "plate" }, v.plate),
      el("span", { class: "muted" }, [v.color, v.make, v.model].filter(Boolean).join(" "))),
    v.tow_eligible && el("span", { class: "pill stop" }, "Tow-eligible"))));
  if (v.tow_eligible) wrap.append(el("div", { class: "card bad" }, el("h3", null, "Your vehicle can be towed"),
    el("p", null, `It has ${v.overdue_citations} overdue citations and your permit is suspended. Pay them in Fines to restore it.`)));

  // permit
  const current = d.permits.find((p) => ["ACTIVE", "SUSPENDED", "PENDING_PAYMENT"].includes(p.status));
  if (!current) wrap.append(applyForm(role));
  else wrap.append(permitCard(current));

  const older = d.permits.filter((p) => p !== current);
  if (older.length) wrap.append(el("div", { class: "card" }, el("h3", null, "Permit history"), el("div", { class: "table-wrap" }, el("table", null,
    el("thead", null, el("tr", null, ["Permit", "Type", "Zone", "Valid", "Status"].map((h) => el("th", null, h)))),
    el("tbody", null, older.map((p) => el("tr", null, el("td", null, shortId(p.id)), el("td", null, label(p.type)), el("td", null, p.zone_name),
      el("td", null, `${dateText(p.start_date)} to ${dateText(p.end_date)}`), el("td", null, pill(p.status)))))))));

  wrap.append(el("div", { class: "card" }, el("h3", null, "Notifications"),
    d.notifications.length ? el("ul", { class: "list" }, d.notifications.map((n) => el("li", null, n)))
      : el("p", { class: "muted" }, "Nothing new. Permit and fine updates show up here.")));
  return wrap;
};

/* the four steps from sign-up to a parked car; each step says what is done and what comes next */
function journeyCard(d, hasPermit) {
  const parked = !!(d.vehicle && d.vehicle.slot);
  const steps = [
    ["Register your car", !!d.vehicle, "Add the plate number of the car you will bring.", null],
    ["Choose a permit and pay", hasPermit, "Pick the zone and the period. Payment activates the permit at once.", null],
    ["Get your QR code", false, "Your digital pass changes every 30 seconds, so a screenshot is useless to anyone else.", ["digital", "Open digital pass"]],
    ["Find your bay", parked, parked ? `You are parked in ${d.vehicle.slot.lot_name}, bay ${d.vehicle.slot.number}.` : "The map shows your zone, the gate to use and a free bay.", ["map", "Open parking map"]],
  ];
  const next = steps.findIndex((x, i) => !x[1] && (i < 2 || (i === 2 && hasPermit) || (i === 3 && hasPermit)));
  if (d.vehicle && hasPermit && parked) return el("div", { class: "card journey done" },
    el("div", { class: "row between" }, el("h3", null, "You are parked"), el("a", { class: "btn small ghost", href: "#/map" }, "Show on map")),
    el("p", null, `${d.vehicle.plate} is in ${d.vehicle.slot.lot_name}, bay ${d.vehicle.slot.number}.`));
  return el("div", { class: "card journey" }, el("h3", null, "Get started"),
    el("ol", { class: "steps" }, steps.map(([title, done, text, link], i) => el("li", { class: (done ? "done " : "") + (i === next ? "now" : "") },
      el("span", { class: "tick", "aria-hidden": "true" }, done ? "✓" : String(i + 1)),
      el("div", null, el("b", null, title, done && el("span", { class: "sr" }, " (done)")), el("p", { class: "muted" }, text),
        link && hasPermit && el("a", { class: "btn small" + (i === next ? "" : " ghost"), href: "#/" + link[0] }, link[1]))))));
}

function applyForm(role) {
  const types = state.meta.permit_types.filter((t) => t.type.startsWith(role));
  const zones = state.meta.zones.filter((z) => z.for === role);
  const type = select(types.map((t) => [t.type, `${label(t.type)} · ${money(t.price)} · ${t.days} days`]));
  const zone = select(zones.map((z) => [z.id, z.name]));
  const btn = el("button", { class: "btn", type: "submit" });
  const sync = () => { const t = types.find((x) => x.type === type.value); btn.textContent = `Pay ${money(t.price)} and activate`; };
  type.addEventListener("change", sync); sync();
  return el("form", { class: "card accent", onsubmit: (e) => { e.preventDefault();
    act(btn, () => post("/api/permits", { type: type.value, zone_id: zone.value }), "Payment received. Your permit is active", true, true); } },
    el("h3", null, "Apply for a permit"),
    el("p", { class: "muted" }, "Permits work only in the zone you choose. Unpaid requests are cancelled after 48 hours."),
    el("div", { class: "form-row" }, field("Permit type", type), field("Zone", zone)), btn);
}

function meterFill(pct) { const i = el("i"); i.style.setProperty("--w", pct + "%"); return i; }

function permitCard(p) {
  const total = (new Date(p.end_date) - new Date(p.start_date)) / 864e5 || 1;
  const used = Math.min(100, Math.max(0, ((total - p.days_left) / total) * 100));
  const head3 = el("div", { class: "row between" }, el("h3", null, `${label(p.type)} permit`), pill(p.status));
  if (p.status === "PENDING_PAYMENT") return el("div", { class: "card warn" }, head3,
    el("p", null, "Your payment did not go through. The request is cancelled automatically 48 hours after it was made."),
    el("div", { class: "row" },
      el("button", { class: "btn", type: "button", onclick: (e) => act(e.target, () => post(`/api/permits/${p.id}/retry-payment`), "Payment received. Your permit is active") }, `Retry payment of ${money(p.price)}`),
      confirmButton("Cancel request", "Yes, cancel", (b) => act(b, () => post(`/api/permits/${p.id}/cancel`), "Request cancelled"))));
  return el("div", { class: "card accent" }, head3,
    el("div", { class: "row between" },
      el("div", { class: "big-num" }, String(Math.max(p.days_left, 0)), el("small", null, "days left")),
      el("dl", { class: "kv" }, el("dt", null, "Zone"), el("dd", null, p.zone_name), el("dt", null, "Valid"),
        el("dd", null, `${dateText(p.start_date)} to ${dateText(p.end_date)}`), el("dt", null, "Paid"), el("dd", null, money(p.price)))),
    el("div", { class: "meter", role: "img", "aria-label": `${Math.round(used)}% of the permit period used` }, meterFill(used)),
    p.status === "SUSPENDED" ? el("p", null, "This permit is suspended because of overdue citations. Pay them in Fines to restore it.")
      : el("div", { class: "row" },
        el("button", { class: "btn", type: "button", disabled: !p.renewable, title: p.renewable ? "" : "Renewal opens 14 days before expiry",
          onclick: (e) => act(e.target, () => post(`/api/permits/${p.id}/renew`), "Permit renewed") }, `Renew for ${money(p.price)}`),
        !p.renewable && el("span", { class: "muted" }, "Renewal opens 14 days before expiry."),
        confirmButton("Cancel permit", "Yes, cancel permit", (b) => act(b, () => post(`/api/permits/${p.id}/cancel`), "Permit cancelled"))));
}

VIEWS.fines = async () => {
  const d = await get("/api/dashboard");
  const wrap = el("div", { class: "stack" }, head("Fines", "Pay within 14 days of issue, or appeal in that window. An upheld appeal gives you 7 days to pay."));
  if (!d.citations.length) { wrap.append(empty("You have no citations.")); return wrap; }
  for (const c of d.citations) {
    const reason = el("textarea", { required: true, maxLength: 500, placeholder: "Explain why this citation is wrong" });
    const appealForm = el("form", { hidden: true, onsubmit: (e) => { e.preventDefault();
      act(e.submitter, () => post(`/api/citations/${c.id}/appeal`, { reason: reason.value }), "Appeal sent. An admin will review it"); } },
      field("Appeal reason", reason), el("button", { class: "btn small", type: "submit" }, "Send appeal"));
    wrap.append(el("div", { class: "card" + (c.status === "OVERDUE" ? " bad" : "") },
      el("div", { class: "row between" }, el("div", null, el("span", { class: "code-badge" }, c.code), c.description), pill(c.status)),
      el("div", { class: "row between" }, el("div", { class: "big-num" }, money(c.fine)),
        el("dl", { class: "kv" }, el("dt", null, "Issued"), el("dd", null, dateText(c.issued_at)), el("dt", null, "Pay by"), el("dd", null, dateText(c.due_date)),
          el("dt", null, "Where"), el("dd", null, c.gps), c.photos.length > 0 && el("dt", null, "Evidence"), c.photos.length > 0 && el("dd", null, c.photos.join(", ")))),
      c.appeal && el("p", null, "Appeal: ", pill(c.appeal.decision), c.appeal.decision === "PENDING" ? " Payment is paused until a decision." : ""),
      c.appeal && el("p", { class: "quote" }, c.appeal.reason),
      el("div", { class: "row" },
        c.can_pay && el("button", { class: "btn go", type: "button", onclick: (e) => act(e.target, () => post(`/api/citations/${c.id}/pay`), `Paid ${money(c.fine)}`) }, `Pay ${money(c.fine)}`),
        c.can_appeal && el("button", { class: "btn ghost", type: "button", onclick: () => { appealForm.hidden = !appealForm.hidden; if (!appealForm.hidden) reason.focus(); } }, "Appeal this fine")),
      appealForm));
  }
  return wrap;
};

VIEWS.visitors = async () => {
  const d = await get("/api/dashboard");
  const name = el("input", { required: true, maxLength: 80 }), phone = el("input", { type: "tel", required: true, maxLength: 30 });
  const plate = el("input", { required: true, maxLength: 15 }), day = el("input", { type: "date", required: true, value: d.today, min: d.today });
  const wrap = el("div", { class: "stack" }, head("Visitor passes", `You can invite up to ${d.pass_limit} visitors per day. Each gets a QR code that changes every 30 seconds.`));
  wrap.append(el("form", { class: "card accent", onsubmit: (e) => { e.preventDefault();
    act(e.submitter, () => post("/api/passes", { visitor_name: name.value, visitor_phone: phone.value, plate: plate.value, visit_date: day.value }), "Pass approved. The visitor gets an SMS", true, true); } },
    el("h3", null, "Invite a visitor"),
    el("div", { class: "form-row" }, field("Visitor name", name), field("Visitor phone", phone), field("Visitor plate", plate), field("Visit date", day)),
    el("button", { class: "btn", type: "submit" }, "Request pass")));
  if (!d.passes.length) { wrap.append(empty("No visitor passes yet.")); return wrap; }
  const rows = d.passes.map((p) => el("tr", null,
    el("td", null, p.visitor_name, el("br"), el("span", { class: "muted" }, p.visitor_phone)),
    el("td", null, p.plate), el("td", null, dateText(p.visit_date)), el("td", null, pill(p.status)),
    el("td", null, el("code", null, p.id)),
    el("td", null, p.status === "APPROVED" && el("div", { class: "row" },
      el("button", { class: "btn small", type: "button", onclick: () => qrDialog(p.id) }, "Show QR"),
      confirmButton("Cancel", "Sure?", (b) => act(b, () => post(`/api/passes/${p.id}/cancel`), "Pass cancelled"))))));
  wrap.append(el("div", { class: "card" }, el("h3", null, "Your passes"), el("div", { class: "table-wrap" }, el("table", null,
    el("thead", null, el("tr", null, ["Visitor", "Plate", "Date", "Status", "Pass ID", ""].map((h) => el("th", null, h)))),
    el("tbody", null, rows)))));
  return wrap;
};

/* QR code with a live countdown; fetches a fresh one when the 30 s window ends.
   The code is drawn in the browser (qr.js); the signed text is kept underneath for the gate simulator. */
function qrPanel(path) {
  if (state.stopQr) state.stopQr();
  const box = el("div", { class: "qr-box", "aria-live": "off" }, el("p", { class: "muted" }, "Loading…"));
  const token = el("code", { class: "token" }, "");
  const note = el("p", { class: "muted" });
  const bar = el("i"), meter = el("div", { class: "meter" }, bar);
  let timer, stopped = false;
  async function load() {
    if (stopped) return;
    try {
      const q = await get(path);
      token.textContent = q.token;
      box.replaceChildren(QR.svg(q.token, { scale: 6, margin: 3 }));
      let left = q.expires_in;
      clearInterval(timer);
      const tick = () => { note.textContent = `New code in ${left}s.` + (q.visit_date ? ` Visit date ${dateText(q.visit_date)}.` : ""); bar.style.setProperty("width", (left / 30) * 100 + "%"); };
      tick();
      timer = setInterval(() => { left -= 1; if (left <= 0) { clearInterval(timer); load(); } else tick(); }, 1000);
    } catch (e) { box.replaceChildren(el("p", { class: "muted" }, "No QR code")); token.textContent = ""; note.textContent = e.message; clearInterval(timer); }
  }
  load();
  const node = el("div", { class: "stack qr" }, box, meter, note,
    el("details", { class: "token-wrap" }, el("summary", null, "Show the code as text"), token),
    el("p", { class: "muted" }, "Hold this up to the scanner at the entry gate, or paste the text into the gate simulator."));
  node.stop = () => { stopped = true; clearInterval(timer); };
  state.stopQr = node.stop;
  return node;
}
function qrDialog(passId) {
  const dlg = $("dlg"), panel = qrPanel(`/api/passes/${encodeURIComponent(passId)}/qr`);
  dlg.replaceChildren(el("h3", null, "Visitor QR code"), panel,
    el("div", { class: "row" }, el("button", { class: "btn", type: "button", onclick: () => dlg.close() }, "Close")));
  dlg.addEventListener("close", () => panel.stop(), { once: true });
  dlg.showModal();
}

/* ---------------------------------------------------------------- digital pass (student / staff) */
VIEWS.digital = async () => {
  const [d, h] = await Promise.all([get("/api/dashboard"), get("/api/history")]);
  const wrap = el("div", { class: "stack" }, head("Digital pass", "Your permit as a QR code. It changes every 30 seconds."));
  const permit = d.permits.find((p) => p.status === "ACTIVE");
  if (!permit) {
    wrap.append(el("div", { class: "card warn" }, el("h3", null, "No active permit"),
      el("p", null, !d.vehicle ? "Register your car and pay for a permit first." : "Your digital pass appears here as soon as a permit is active."),
      el("a", { class: "btn", href: "#/home" }, "Go to My parking")));
  } else {
    const panel = qrPanel(`/api/permits/${encodeURIComponent(permit.id)}/qr`);
    wrap.append(el("div", { class: "card accent pass-card" },
      el("div", { class: "row between" }, el("span", { class: "plate" }, permit.plate), pill(permit.status)),
      el("dl", { class: "kv" }, el("dt", null, "Zone"), el("dd", null, permit.zone_name), el("dt", null, "Valid until"), el("dd", null, dateText(permit.end_date))),
      panel),
      el("div", { class: "card" }, el("h3", null, "At the gate"),
        el("ol", { class: "plain" }, el("li", null, "Drive up to an entry gate for your zone."), el("li", null, "Hold the QR code to the scanner. The barrier lifts."),
          el("li", null, "Park in a free bay. The map shows which one is yours."), el("li", null, "Exit gates read your plate, so you do not need the code to leave.")),
        el("a", { class: "btn ghost small", href: "#/map" }, "Open parking map")));
  }
  const rows = h.events.map((e) => el("tr", null, el("td", null, dateText(e.time) + " " + e.time.slice(11, 16)), el("td", null, e.gate_id),
    el("td", null, label(e.type)), el("td", null, e.granted ? pill("APPROVED") : el("span", { class: "pill stop" }, e.reason || "Denied"))));
  wrap.append(el("div", { class: "card" }, el("h3", null, "Your recent gate activity"),
    rows.length ? el("div", { class: "table-wrap" }, el("table", null,
      el("thead", null, el("tr", null, ["Time", "Gate", "", "Result"].map((x) => el("th", null, x)))), el("tbody", null, rows)))
      : el("p", { class: "muted" }, "No gate events for your car yet.")));
  return wrap;
};

/* ---------------------------------------------------------------- visitor */
VIEWS.pass = async () => {
  const id = el("input", { required: true, maxLength: 60, placeholder: "Paste the pass ID from your SMS" });
  const out = el("div");
  const form = el("form", { class: "card accent", onsubmit: (e) => { e.preventDefault(); out.replaceChildren(qrPanel(`/api/passes/${encodeURIComponent(id.value.trim())}/qr`)); } },
    el("h3", null, "Show your QR code"), field("Pass ID", id), el("button", { class: "btn", type: "submit" }, "Show QR"));
  return el("div", { class: "stack" }, head("My pass", "Enter the pass ID your host sent you. The QR code is valid for 30 seconds at a time."), form, out,
    el("div", { class: "card" }, el("h3", null, "Where to park"), el("p", { class: "muted" }, "Visitors use the visitor lot. The bays above show how many are free.")));
};


/* ---------------------------------------------------------------- parking map */
const SVGNS = "http://www.w3.org/2000/svg";
function sv(tag, attrs, ...kids) {
  const n = document.createElementNS(SVGNS, tag);
  for (const [k, v] of Object.entries(attrs || {})) if (v != null && v !== false) n.setAttribute(k, v);
  kids.flat().forEach((kid) => { if (kid != null && kid !== false) n.append(kid instanceof Node ? kid : document.createTextNode(String(kid))); });
  return n;
}
function carShape(x, y, w, h, cls) {          // a small car seen from above, drawn inside a bay
  return sv("g", { class: cls, "aria-hidden": "true" },
    sv("rect", { x: x + w * .18, y: y + h * .12, width: w * .64, height: h * .76, rx: w * .16, class: "car-body" }),
    sv("rect", { x: x + w * .26, y: y + h * .26, width: w * .48, height: h * .16, rx: 2, class: "car-glass" }),
    sv("rect", { x: x + w * .26, y: y + h * .62, width: w * .48, height: h * .12, rx: 2, class: "car-glass" }));
}

function buildMap(data, onPick) {
  const me = data.me, W = 960, PAD = 24, GAP = 20, ROAD_H = 56;
  const zones = data.zones, nz = zones.length;
  const panelW = (W - 2 * PAD - (nz - 1) * GAP) / nz;
  const CW = 42, CH = 60, CG = 10, INSET = 22;
  const cols = Math.max(1, Math.floor((panelW - INSET * 2 + CG) / (CW + CG)));
  // measure
  const lotH = (lot) => 24 + 34 + Math.ceil(lot.slots.length / cols) * (CH + CG) + 10;
  const zoneH = (z) => 44 + z.lots.reduce((t, l) => t + lotH(l), 0) + 6;
  const top = PAD + ROAD_H + 28, maxZ = Math.max(...zones.map(zoneH), 120), H = top + maxZ + PAD;
  const svg = sv("svg", { viewBox: `0 0 ${W} ${H}`, class: "pmap", role: "group", "aria-label": "Map of the parking areas" });

  // main road along the top with the campus entrance on the left
  const roadY = PAD;
  svg.append(sv("rect", { x: 0, y: 0, width: W, height: H, class: "map-ground" }),
    sv("rect", { x: 0, y: roadY, width: W, height: ROAD_H, class: "map-road" }),
    sv("line", { x1: 140, y1: roadY + ROAD_H / 2, x2: W, y2: roadY + ROAD_H / 2, class: "map-centre" }),
    sv("rect", { x: 0, y: roadY, width: 128, height: ROAD_H, class: "map-entrance" }),
    sv("text", { x: 64, y: roadY + ROAD_H / 2 + 5, "text-anchor": "middle", class: "map-entrance-t" }, "Campus entrance"));
  const startX = 128, startY = roadY + ROAD_H / 2;

  const targets = {};                       // lot id -> {entry:{x,y}, slots:{n:{cx,top}}}
  let zx = PAD;
  zones.forEach((z) => {
    const mineZone = me && me.zone_id === z.id;
    const zh = maxZ;
    const g = sv("g", { class: "zone" + (mineZone ? " mine" : ""), role: "group", "aria-label": `${z.name}${mineZone ? ", your zone" : ""}` });
    g.append(sv("rect", { x: zx, y: top, width: panelW, height: zh, rx: 8, class: "zone-box" }));
    g.append(sv("text", { x: zx + 14, y: top + 26, class: "zone-title" }, z.name));
    if (mineZone) g.append(sv("rect", { x: zx + panelW - 86, y: top + 10, width: 72, height: 22, rx: 11, class: "zone-tag" }),
      sv("text", { x: zx + panelW - 50, y: top + 25, class: "zone-tag-t", "text-anchor": "middle" }, "Your zone"));
    // lane from the road down the left edge of the panel
    g.append(sv("line", { x1: zx + 8, y1: roadY + ROAD_H, x2: zx + 8, y2: top + zh - 8, class: "lane" }));
    let ly = top + 44;
    z.lots.forEach((lot) => {
      const gy = ly + 24;
      g.append(sv("text", { x: zx + INSET, y: ly + 14, class: "lot-title" }, lot.name),
        sv("text", { x: zx + panelW - 14, y: ly + 14, class: "lot-count", "text-anchor": "end" }, lot.full ? "Full" : `${lot.free} free of ${lot.capacity}`));
      // gates
      const entries = lot.gates.filter((x) => x.direction === "ENTRY"), exits = lot.gates.filter((x) => x.direction === "EXIT");
      let gx = zx + INSET, entryPt = null;
      const chip = (gate, kind) => {
        const w = 30 + gate.id.length * 7.4;
        const chipG = sv("g", { class: "gate " + kind },
          sv("rect", { x: gx, y: gy, width: w, height: 22, rx: 4, class: "gate-box" }),
          sv("text", { x: gx + 8, y: gy + 15, class: "gate-t" }, (kind === "in" ? "▼ " : "▲ ") + gate.id));
        g.append(chipG);
        if (kind === "in" && !entryPt) entryPt = { x: gx + w / 2, left: gx, y: gy, node: chipG };
        gx += w + 8;
      };
      entries.forEach((x) => chip(x, "in")); exits.forEach((x) => chip(x, "out"));
      const gridTop = gy + 34;
      const t = { entry: entryPt || { x: zx + INSET + 20, y: gy }, gridTop, slots: {}, laneX: zx + 8 };
      lot.slots.forEach((sl, i) => {
        const col = i % cols, row = Math.floor(i / cols);
        const x = zx + INSET + col * (CW + CG), y = gridTop + row * (CH + CG);
        const cls = "bay-s " + (sl.mine ? "mine" : sl.state);
        const nameText = `Bay ${sl.number}, ${lot.name}, ` + (sl.mine ? "your car" : sl.state === "busy" ? "taken" : "free");
        const cell = sv("g", { class: cls, tabindex: 0, role: "button", "aria-label": nameText, "data-lot": lot.id, "data-slot": sl.number },
          sv("title", null, sl.plate ? `${nameText} (${sl.plate})` : nameText),
          sv("rect", { x, y, width: CW, height: CH, rx: 4, class: "bay-rect" }),
          sv("text", { x: x + CW / 2, y: y + 14, "text-anchor": "middle", class: "bay-n" }, sl.number));
        if (sl.state === "busy") cell.append(carShape(x, y + 16, CW, CH - 16, sl.mine ? "car mine" : "car"));
        if (sl.mine) cell.append(sv("text", { x: x + CW / 2, y: y + CH - 6, "text-anchor": "middle", class: "bay-you" }, "You"));
        const pick = () => onPick(lot, sl);
        cell.addEventListener("click", pick);
        cell.addEventListener("keydown", (ev) => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); pick(); } });
        g.append(cell);
        t.slots[sl.number] = { cx: x + CW / 2, top: y };
      });
      targets[lot.id] = t;
      ly += lotH(lot);
    });
    svg.append(g);
    zx += panelW + GAP;
  });

  // route: entrance -> your zone's entry gate -> your bay (or the first free bay in your zone)
  if (me && (me.zone_id || me.lot_id)) {
    let lot = null, slotNo = null;
    if (me.lot_id) { lot = zones.flatMap((z) => z.lots).find((l) => l.id === me.lot_id); slotNo = me.slot; }
    else {
      const zone = zones.find((z) => z.id === me.zone_id);
      lot = zone && (zone.lots.find((l) => !l.full) || zone.lots[0]);
      slotNo = lot && (lot.slots.find((x) => x.state === "free") || {}).number;
    }
    const t = lot && targets[lot.id];
    if (t) {
      const sl = slotNo && t.slots[slotNo];
      const lowY = t.gridTop - 8;                      // runs in the gap between the gate chips and the bays
      const from = t.laneX < startX ? [[t.laneX, roadY + ROAD_H - 6]] : [[startX, startY], [t.laneX, startY]];   // never across the entrance sign
      const pts = sl ? [...from, [t.laneX, lowY], [sl.cx, lowY], [sl.cx, sl.top - 2]]
        : [...from, [t.laneX, t.entry.y + 11], [t.entry.left - 3, t.entry.y + 11]];
      if (t.entry.node) t.entry.node.classList.add("use");
      svg.append(sv("polyline", { points: pts.map((p) => p.join(",")).join(" "), class: "route", "aria-hidden": "true" }),
        sv("circle", { cx: pts[pts.length - 1][0], cy: pts[pts.length - 1][1], r: 5, class: "route-end" }));
    }
  }
  return svg;
}

VIEWS.map = async () => {
  const wrap = el("div", { class: "stack" }, head("Parking map", "Zones, bays and gates, with live availability."));
  const status = el("div"), mapHolder = el("div", { class: "map-wrap" }), info = el("div", { class: "card slot-info", role: "status" },
    "Select a bay to see its details.");
  let lastData = null;
  const pick = (lot, sl) => {
    const where = `${lot.name}, bay ${sl.number}`;
    info.replaceChildren(el("b", null, where), " · ",
      sl.mine ? "This is your car." : sl.state === "busy" ? ("Taken" + (sl.plate ? ` by ${sl.plate}.` : ".")) : "Free.",
      sl.state === "free" && lot.gates.some((x) => x.direction === "ENTRY") ? ` Enter through ${lot.gates.find((x) => x.direction === "ENTRY").id}.` : "");
  };
  const summary = (data) => {
    const me = data.me;
    if (!state.user) return el("div", { class: "card" }, el("p", null, "This is the public view. ", el("a", { href: "#/" }, "Sign in"),
      " to see your own zone, your bay and the way to it."));
    if (!me) return null;
    if (!me.plate) return el("div", { class: "card warn" }, el("p", null, "Register your car and buy a permit to see your zone and your bay here."), el("a", { class: "btn small", href: "#/home" }, "Go to My parking"));
    if (me.lot_id) { const lot = data.zones.flatMap((z) => z.lots).find((l) => l.id === me.lot_id);
      return el("div", { class: "card accent" }, el("div", { class: "row between" }, el("span", { class: "plate" }, me.plate),
        el("b", null, `Parked in ${lot.name}, bay ${me.slot}`)), el("p", { class: "muted" }, "The yellow line shows the way from the campus entrance.")); }
    if (me.zone_id) { const zone = data.zones.find((z) => z.id === me.zone_id);
      const lot = zone.lots.find((l) => !l.full), gate = lot && lot.gates.find((x) => x.direction === "ENTRY");
      return el("div", { class: "card accent" }, el("div", { class: "row between" }, el("span", { class: "plate" }, me.plate), el("b", null, `Your zone: ${zone.name}`)),
        el("p", null, lot ? `${lot.name} has ${lot.free} free bays. Use gate ${gate ? gate.id : "(see map)"}. The yellow line shows the way.` : "Every lot in your zone is full right now."));
    }
    return el("div", { class: "card warn" }, el("p", null, "You have no active permit, so there is no zone to show. Buy a permit first."), el("a", { class: "btn small", href: "#/home" }, "Go to My parking"));
  };
  const draw = async () => {
    const data = await get("/api/map");
    lastData = data;
    status.replaceChildren(...[summary(data)].filter(Boolean));
    mapHolder.replaceChildren(buildMap(data, pick));
  };
  await draw();
  const legend = el("ul", { class: "legend" },
    el("li", null, el("i", { class: "sw free" }), "Free bay"), el("li", null, el("i", { class: "sw busy" }), "Taken"),
    lastData.me && lastData.me.plate && el("li", null, el("i", { class: "sw mine" }), "Your car"),
    el("li", null, el("i", { class: "sw gin" }), "Entry gate"), el("li", null, el("i", { class: "sw gout" }), "Exit gate"),
    lastData.me && lastData.me.zone_id && el("li", null, el("i", { class: "sw route" }), "Your route"));
  wrap.append(status, mapHolder, legend, info,
    el("p", { class: "muted" }, "Updates every 10 seconds. A car takes the lowest free bay when it passes the entry gate."));
  state.mapTimer = setInterval(() => { if (currentRoute() === "map" && !document.hidden) draw().catch(() => {}); }, 10000);
  return wrap;
};

/* ---------------------------------------------------------------- officers */
VIEWS.plate = async () => {
  const plate = el("input", { required: true, maxLength: 15, value: state.prefillPlate });
  const out = el("div");
  const form = el("form", { class: "card accent", onsubmit: async (e) => { e.preventDefault();
    try {
      const r = await get("/api/plates/" + encodeURIComponent(plate.value.trim()));
      state.prefillPlate = plate.value.trim().toUpperCase();
      out.replaceChildren(!r.found ? el("div", { class: "card warn" }, el("h3", null, "Plate not registered"), el("p", null, `${r.plate} is not on file. It has no permit, so a V01 citation applies.`),
        el("a", { class: "btn small", href: "#/issue" }, "Issue citation"))
        : el("div", { class: "card" }, el("div", { class: "row between" }, el("span", { class: "plate" }, r.plate), pill(r.permit_status)),
          el("dl", { class: "kv" }, el("dt", null, "Zone"), el("dd", null, r.zone || "None"), el("dt", null, "Permit ends"), el("dd", null, r.end_date ? dateText(r.end_date) : "None"),
            el("dt", null, "Open citations"), el("dd", null, String(r.open_citations.length)), el("dt", null, "Tow-eligible"), el("dd", null, r.tow_eligible ? "Yes" : "No")),
          el("a", { class: "btn small", href: "#/issue" }, "Issue citation")));
    } catch (ex) { toast(ex.message, true); } } },
    el("h3", null, "Check a plate"), field("Plate number", plate), el("button", { class: "btn", type: "submit" }, "Look up"));
  return el("div", { class: "stack" }, head("Plate check", "See the permit and open citations for any plate."), form, out);
};

VIEWS.issue = async () => {
  const plate = el("input", { required: true, maxLength: 15, value: state.prefillPlate });
  const code = select(state.meta.violations.map((v) => [v.code, `${v.code} · ${v.text} · ${money(v.fine)}`]));
  const gps = el("input", { required: true, maxLength: 100, placeholder: "e.g. Lot B, row 3" });
  const photo = el("input", { required: true, maxLength: 200, placeholder: "e.g. IMG_2041.jpg" });
  return el("div", { class: "stack" }, head("Issue citation", "A citation needs the plate, a violation code, where it happened and at least one photo."),
    el("form", { class: "card accent", onsubmit: (e) => { e.preventDefault();
      act(e.submitter, () => post("/api/citations", { plate: plate.value, code: code.value, gps: gps.value, photo: photo.value }),
        (c) => `Citation ${shortId(c.id)} issued. Fine ${money(c.fine)}`, false).then((c) => { if (c) { gps.value = ""; photo.value = ""; } }); } },
      el("div", { class: "form-row" }, field("Plate number", plate), field("Violation", code)),
      el("div", { class: "form-row" }, field("Location", gps), field("Photo file name", photo, "Evidence photo for this citation")),
      el("button", { class: "btn", type: "submit" }, "Issue citation")));
};

function overrideForm(gates) {
  const gate = select(gates.map((g) => [g.id, `${g.id} · ${g.lot_name} · ${g.direction.toLowerCase()}`]));
  const reason = el("textarea", { required: true, maxLength: 500, placeholder: "Why is the gate being opened?" });
  return el("form", { class: "card accent", onsubmit: (e) => { e.preventDefault();
    act(e.submitter, () => post("/api/override", { gate_id: gate.value, reason: reason.value }), "Gate opened. The override is logged", false).then((r) => { if (r) reason.value = ""; }); } },
    el("h3", null, "Emergency gate override"), el("p", { class: "muted" }, "Every override is logged with your name and the reason."),
    field("Gate", gate), field("Reason", reason), el("button", { class: "btn danger", type: "submit" }, "Open gate"));
}
VIEWS.override = async () => el("div", { class: "stack" }, head("Gate override"), overrideForm((await get("/api/gates")).gates));

/* ---------------------------------------------------------------- admin / finance */
VIEWS.appeals = async () => {
  const { appeals } = await get("/api/appeals");
  const wrap = el("div", { class: "stack" }, head("Appeals", "Upholding keeps the fine and gives the owner 7 days to pay. Dismissing cancels it."));
  if (!appeals.length) { wrap.append(empty("No appeals yet.")); return wrap; }
  for (const a of appeals) {
    const c = a.citation, open = a.decision === "PENDING";
    wrap.append(el("div", { class: "card" + (open ? " accent" : "") },
      el("div", { class: "row between" }, el("div", null, el("span", { class: "code-badge" }, c.code), `${c.description} · ${c.plate} · ${money(c.fine)}`), pill(a.decision)),
      el("p", { class: "muted" }, `Appeal ${shortId(a.id)} sent ${dateText(a.submitted_at)}`), el("p", { class: "quote" }, a.reason),
      open && el("div", { class: "row" },
        confirmButton("Uphold fine", "Confirm: uphold", (b) => act(b, () => post(`/api/appeals/${a.id}/decide`, { decision: "upheld" }), "Appeal upheld. The owner has 7 days to pay"), "btn danger ghost small"),
        confirmButton("Dismiss fine", "Confirm: dismiss", (b) => act(b, () => post(`/api/appeals/${a.id}/decide`, { decision: "dismissed" }), "Appeal dismissed. The fine is cancelled"), "btn ghost small"))));
  }
  return wrap;
};

function reportTable(rows) {
  if (!rows.length) return empty("No rows in this period.");
  const cols = Object.keys(rows[0]);
  return el("div", { class: "table-wrap" }, el("table", null, el("thead", null, el("tr", null, cols.map((c) => el("th", null, label(c))))),
    el("tbody", null, rows.map((r) => el("tr", null, cols.map((c) => el("td", null, typeof r[c] === "boolean" ? (r[c] ? "Yes" : "No") : String(r[c]))))))));
}
function reportRunner(kinds) {
  const kind = select(kinds), today = state.meta.now.slice(0, 10);
  const start = el("input", { type: "date", value: new Date(Date.parse(today) - 30 * 864e5).toISOString().slice(0, 10) });
  const end = el("input", { type: "date", value: today });
  const out = el("div", { class: "stack" });
  const qs = (fmt) => `/api/reports/${kind.value}?start=${start.value}&end=${end.value}&format=${fmt}`;
  const dl = (fmt) => el("button", { class: "btn ghost small", type: "button", onclick: (e) => act(e.target, () => download(qs(fmt), `${kind.value}-report.${fmt}`), `${fmt.toUpperCase()} downloaded`, false) }, `Download ${fmt.toUpperCase()}`);
  const form = el("form", { class: "card accent", onsubmit: async (e) => { e.preventDefault();
    try {
      const r = await get(qs("json"));
      const total = kind.value === "revenue" ? r.rows[0].total_revenue : null;
      out.replaceChildren(el("div", { class: "card" }, el("div", { class: "row between" }, el("h3", null, r.title), el("div", { class: "row" }, dl("csv"), dl("pdf"))),
        total !== null ? el("div", { class: "big-num" }, money(total), el("small", null, "collected")) : reportTable(r.rows)));
    } catch (ex) { toast(ex.message, true); } } },
    el("div", { class: "form-row" }, kinds.length > 1 ? field("Report", kind) : null, field("From", start), field("To", end)),
    el("button", { class: "btn", type: "submit" }, "Run report"));
  return [form, out];
}
VIEWS.reports = async () => el("div", { class: "stack" }, head("Reports", "Occupancy is live. Permits and citations use the date range."),
  ...reportRunner([["occupancy", "Occupancy"], ["permits", "Permits"], ["citations", "Citations"]]));
VIEWS.revenue = async () => el("div", { class: "stack" }, head("Revenue", "Total of successful payments in the period."), ...reportRunner([["revenue", "Revenue"]]));

VIEWS.activity = async () => {
  const [{ events }, { gates }] = await Promise.all([get("/api/events?limit=50"), get("/api/gates")]);
  return el("div", { class: "stack" }, head("Gate activity", "Every grant, denial and override, newest first."), overrideForm(gates),
    el("div", { class: "card" }, el("h3", null, "Recent events"), events.length ? eventTable(events) : empty("No gate activity yet.")));
};
function eventTable(events) {
  return el("div", { class: "table-wrap" }, el("table", null, el("thead", null, el("tr", null, ["Time", "Gate", "Event", "Who", "Result"].map((h) => el("th", null, h)))),
    el("tbody", null, events.map((e) => el("tr", null, el("td", null, dateText(e.time)), el("td", null, e.gate_id), el("td", null, label(e.type)),
      el("td", null, e.credential.length > 14 ? shortId(e.credential) : e.credential),
      el("td", null, e.granted ? el("span", { class: "pill go" }, e.type === "OVERRIDE" ? "Override" : "Granted") : el("span", { class: "pill stop" }, "Denied"), e.reason ? " " + e.reason : ""))))));
}

/* ---------------------------------------------------------------- gate simulator (public: stands in for the camera / scanner) */
VIEWS.gate = async (view) => {
  const { gates, recent } = await get("/api/gates");
  const lots = (await get("/api/occupancy")).lots;
  const cards = new Map();
  const result = el("div", { role: "status" });
  const recentBox = el("div", { class: "card" });
  const drawRecent = (list) => recentBox.replaceChildren(el("h3", null, "Latest gate events"), list.length ? eventTable(list) : el("p", { class: "muted" }, "Nothing yet."));
  drawRecent(recent);
  const setOpen = (id, open) => { const n = cards.get(id); if (n) n.classList.toggle("open", open); };
  for (const g of gates) {
    const card = el("div", { class: "card gate" }, el("div", { class: "row between" }, el("b", null, g.id), el("span", { class: "pill off" }, label(g.direction))),
      el("div", { class: "boom", "aria-hidden": "true" }, el("i")), el("span", { class: "muted" }, g.lot_name));
    cards.set(g.id, card);
  }
  let mode = "plate";
  const gate = select(gates.map((g) => [g.id, `${g.id} · ${g.lot_name} · ${g.direction.toLowerCase()}`]));
  const input = el("input", { required: true, maxLength: 200 });
  const inLabel = el("label", { for: "gin" }, "Plate number");
  input.id = "gin";
  const tabBtn = (m, text) => el("button", { type: "button", "aria-pressed": m === mode ? "true" : "false", onclick: (e) => {
    mode = m; input.value = ""; inLabel.textContent = m === "plate" ? "Plate number" : "QR token";
    input.placeholder = m === "plate" ? "e.g. CAI1234" : "Paste the visitor's QR token";
    e.target.parentElement.querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", String(b === e.target))); } }, text);
  const form = el("form", { class: "card accent", onsubmit: async (e) => { e.preventDefault();
    try {
      const out = await post(mode === "plate" ? "/api/gate/plate" : "/api/gate/qr", mode === "plate" ? { gate_id: gate.value, plate: input.value } : { gate_id: gate.value, token: input.value });
      const ev = out.event;
      result.replaceChildren(el("div", { class: "verdict " + (ev.granted ? "go" : "stop") }, ev.granted ? `Gate open. ${label(ev.type)} granted.` : `Gate stays closed. ${ev.reason}.`));
      setOpen(out.gate.id, out.gate.is_open);
      clearTimeout(state.gateTimers[out.gate.id]);
      if (out.gate.is_open) state.gateTimers[out.gate.id] = setTimeout(() => setOpen(out.gate.id, false), 4000);   // presentation only: the barrier drops after the car passes
      drawRecent((await get("/api/gates")).recent); refreshLots();
    } catch (ex) { toast(ex.message, true); } } },
    el("h3", null, "Simulate the gate hardware"),
    el("div", { class: "tabs" }, tabBtn("plate", "Plate camera"), tabBtn("qr", "QR scanner")),
    el("div", { class: "form-row" }, field("Gate", gate), el("div", { class: "field" }, inLabel, input)),
    el("button", { class: "btn", type: "submit" }, "Send to gate"));
  input.placeholder = "e.g. CAI1234";
  view.replaceChildren(el("div", { class: "stack" }, head("Gate simulator", "Stands in for the plate camera and QR scanner at each gate. No sign-in needed."),
    el("div", { class: "grid2" }, [...cards.values()]), form, result, recentBox,
    el("div", { class: "card" }, el("h3", null, "Lot occupancy"), el("div", { class: "row" }, lots.map((l) => lotView(l, true))))));
};

/* ---------------------------------------------------------------- boot */
(async function boot() {
  try {
    state.meta = await get("/api/meta");
    if (state.token) {
      try { state.user = (await get("/api/me")).user; } catch (_) { state.token = null; }
    }
  } catch (e) { toast("Cannot reach the server: " + e.message, true); }
  await render();
  refreshLots();
  setInterval(() => { if (!document.hidden) refreshLots(); }, 8000);
})();

/* the garage photo blurs and dims as the page scrolls */
addEventListener("scroll", () => {
  document.documentElement.style.setProperty("--sy", String(Math.min(1, scrollY / 420)));
}, { passive: true });
