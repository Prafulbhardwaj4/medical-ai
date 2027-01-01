const BASE = window.MEDSCRIBE_API_BASE || (["localhost", "127.0.0.1"].includes(window.location.hostname) ? "http://localhost:8000" : "");

// Calendar dates and date/time field values are always IST, whatever zone the device or the clock hour.
// (toISOString() alone gives UTC, which is yesterday's date between 12:00 am and 5:30 am in India.)
const IST_OFFSET_MS = 330 * 60 * 1000;
function istDateTimeStr(d = new Date()) { return new Date(d.getTime() + IST_OFFSET_MS).toISOString().slice(0, 16); }
function istDateStr(d = new Date()) { return istDateTimeStr(d).slice(0, 10); }

// Plan-based hiding (menus, buttons) lives in plan-ui.js. Staff pages only; the file is loaded from here.
(function () {
  if (/\/(login|home|privacy|terms|verify|superadmin|settings|my-health|my-appointments|my-records|my-pharmacy)(\.html)?\/?$/.test(location.pathname)) return;
  var s = document.createElement("script");
  s.src = ((document.currentScript && document.currentScript.src) || "").replace(/api\.js[^/]*$/, "plan-ui.js");
  if (s.src) document.head.appendChild(s);
})();

// Brand logo: tab icon (if the page has none) and the logo before the name in every top bar.
(function () {
  var LOGO = "/img/Logo.png";
  function apply() {
    if (!document.querySelector('link[rel~="icon"]')) {
      var ic = document.createElement("link");
      ic.rel = "icon"; ic.type = "image/png"; ic.href = LOGO;
      document.head.appendChild(ic);
    }
    document.querySelectorAll(".topbar-brand").forEach(function (el) {
      if (el.querySelector(".brand-logo")) return;
      var img = document.createElement("img");
      img.className = "brand-logo"; img.src = LOGO; img.alt = ""; img.setAttribute("aria-hidden", "true");
      el.insertBefore(img, el.firstChild);
    });
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", apply);
  else apply();
})();

// Legal documents: the Settings > Privacy / Terms reader in the profile menu and the first sign-in Terms and Privacy
// dialog. Loaded here so every page that uses api.js gets it without a per-page edit (see js/legal.js).
(function () {
  if (window.__legalLoader) return;
  window.__legalLoader = true;
  const css = document.createElement("link");
  css.rel = "stylesheet";
  css.href = "/css/legal.css";
  document.head.appendChild(css);
  ["/js/legal-content.js", "/js/legal.js"].forEach(function (src) {
    if (document.querySelector('script[src$="' + src.split("/").pop() + '"]')) return;
    const s = document.createElement("script");
    s.src = src;
    s.async = false;   // keeps the order: content first, then the interface
    document.head.appendChild(s);
  });
})();

function setRealVhUnit() {
  document.documentElement.style.setProperty('--real-vh', (window.innerHeight * 0.01) + 'px');
}
setRealVhUnit();
window.addEventListener('resize', setRealVhUnit);
window.addEventListener('orientationchange', setRealVhUnit);

// Today's notifications show just the time; anything older shows the date
// (and year, if it's not this year) — used by every page's notification panel.
function formatNotifTimestamp(iso) {
  if (!iso) return '';
  const d = new Date(iso);
  const now = new Date();
  const isToday = d.getFullYear() === now.getFullYear() && d.getMonth() === now.getMonth() && d.getDate() === now.getDate();
  if (isToday) {
    return d.toLocaleTimeString('en-IN', { timeZone: 'Asia/Kolkata', hour: '2-digit', minute: '2-digit' });
  }
  const opts = { timeZone: 'Asia/Kolkata', day: '2-digit', month: 'short' };
  if (d.getFullYear() !== now.getFullYear()) opts.year = 'numeric';
  return d.toLocaleDateString('en-IN', opts);
}

// Staff and patient-portal sessions live under separate keys so a patient and a
// staff member sharing one browser can't log each other out. Portal pages read
// the portal keys; every other page reads the staff keys.
const _SK_STAFF = { t: "ms_token", d: "ms_doctor" };
const _SK_PORTAL = { t: "ms_portal_token", d: "ms_portal_doctor" };
const _IS_PORTAL_PAGE = /\/(my-(health|appointments|records)|my-pharmacy)(\.html)?\/?$/.test(window.location.pathname);
const _SK = _IS_PORTAL_PAGE ? _SK_PORTAL : _SK_STAFF;

function getToken() {
  try { return localStorage.getItem(_SK.t); }
  catch { return null; }
}

function getDoctor() {
  try { return JSON.parse(localStorage.getItem(_SK.d)); }
  catch { return null; }
}

// "Switch to Doctor": the admin is the hospital's main doctor and may work in the doctor view.
// The view is kept per browser tab; the server gets X-Act-As: doctor and honours it for the admin role only.
function isActingAsDoctor() {
  try { return sessionStorage.getItem("ms_act_as") === "doctor" && (getDoctor() || {}).role === "admin"; }
  catch (e) { return false; }
}

function renderViewSwitch(doc) {
  const old = document.getElementById("view-switch-btn");
  if (old) old.remove();
  renderAccountSwitch(doc);
  if (!doc || doc.role !== "admin") return;
  if (doc.facility_type === "pharmacy") return renderPharmacyViewSwitch();
  const nameEl = document.getElementById("topbar-doctor-name");
  const anchor = nameEl && nameEl.parentElement;
  if (!anchor || !anchor.parentElement) return;
  const acting = isActingAsDoctor();
  const b = document.createElement("button");
  b.id = "view-switch-btn";
  b.className = "btn btn-outline btn-sm";
  b.style.marginRight = "10px";
  b.textContent = acting ? "Switch to Admin" : "Switch to Doctor";
  b.onclick = function () {
    try {
      if (acting) sessionStorage.removeItem("ms_act_as"); else sessionStorage.setItem("ms_act_as", "doctor");
    } catch (e) { }
    window.location.href = acting ? "/pages/analytics.html" : "/pages/dashboard.html";
  };
  anchor.parentElement.insertBefore(b, anchor);   // left of the name
}

// Staff <-> patient. Both sessions are ended, so the other side always asks for its own password.
function renderAccountSwitch(doc) {
  if (!doc || doc.role === "super_admin") return;
  let hi = false, wasStaff = false;
  try { hi = localStorage.getItem("ms_ph_lang") === "hi"; wasStaff = localStorage.getItem("ms_was_staff") === "1"; } catch (e) { }
  const patient = doc.role === "patient";
  if (patient) addPharmacyNav(hi);
  const nameEl = document.getElementById("topbar-doctor-name");
  const anchor = nameEl && nameEl.parentElement;
  if (!anchor || !anchor.parentElement || document.getElementById("account-switch-btn") || (patient && !wasStaff)) return;
  const b = document.createElement("button");
  b.id = "account-switch-btn";
  b.className = "btn btn-outline btn-sm";
  b.style.marginRight = "10px";
  b.textContent = patient ? (hi ? "Staff login पर जाएँ" : "Switch to staff") : (hi ? "Patient login पर जाएँ" : "Switch to patient");
  b.onclick = async function () {
    const ask = hi ? "आप sign out होंगे। दूसरे account का password डालना होगा।" : "You will be signed out and asked for the other account's password.";
    if (!await confirmModal(ask, { title: b.textContent, okLabel: b.textContent })) return;
    try {
      if (!patient) localStorage.setItem("ms_was_staff", "1");
      const other = patient ? _SK_STAFF : _SK_PORTAL;
      localStorage.removeItem(other.t); localStorage.removeItem(other.d);
    } catch (e) { }
    logout({ confirm: false });
  };
  anchor.parentElement.insertBefore(b, anchor);
}

// Patient pages get the Pharmacy tab here, so each page need not be edited
function addPharmacyNav(hi) {
  [[".sidebar nav, nav.sidebar", "a", "nav-item"], [".bottom-nav", "button", "bottom-nav-item"]].forEach(function (x) {
    const box = document.querySelector(x[0]);
    if (!box || box.querySelector("[data-pharmacy-tab]")) return;
    const n = document.createElement(x[1]);
    n.className = x[2];
    n.dataset.pharmacyTab = "1";
    n.textContent = "💊 " + (hi ? "Pharmacy खोजें" : "Pharmacy");
    if (x[1] === "a") n.href = "/pages/my-pharmacy.html";
    else n.onclick = function () { location.href = "/pages/my-pharmacy.html"; };
    box.appendChild(n);
  });
}

// Pharmacy owner: the same login works as pharmacist. A view only: no second account, no new session.
function renderPharmacyViewSwitch() {
  const nameEl = document.getElementById("topbar-doctor-name");
  const anchor = nameEl && nameEl.parentElement;
  if (!anchor || !anchor.parentElement) return;
  let acting = false, hi = false;
  try { acting = sessionStorage.getItem("ms_act_as") === "pharmacist"; hi = localStorage.getItem("ms_ph_lang") === "hi"; } catch (e) { }
  const b = document.createElement("button");
  b.id = "view-switch-btn";
  b.className = "btn btn-outline btn-sm";
  b.style.marginRight = "10px";
  b.textContent = acting ? (hi ? "Admin view पर जाएँ" : "Switch to admin") : (hi ? "Pharmacist view पर जाएँ" : "Switch to pharmacist");
  b.onclick = function () {
    try {
      if (acting) sessionStorage.removeItem("ms_act_as"); else sessionStorage.setItem("ms_act_as", "pharmacist");
    } catch (e) { }
    window.location.href = acting ? "/pages/pharmacy-account.html" : "/pages/pharmacy.html";
  };
  anchor.parentElement.insertBefore(b, anchor);
}

function saveSession(token, doctor) {
  try {
    const k = doctor && doctor.role === "patient" ? _SK_PORTAL : _SK_STAFF;
    localStorage.setItem(k.t, token);
    localStorage.setItem(k.d, JSON.stringify(doctor));
    localStorage.setItem("ms_refreshed_at", String(Date.now()));
  } catch (e) {
    toast("Storage blocked. Please enable cookies in browser settings.", "error");
  }
}

function renderPasswordStrength(pw, prefix = 'pw') {
  const checks = [
    [`${prefix}-check-length`, pw.length >= 8],
    [`${prefix}-check-number`, /\d/.test(pw)],
    [`${prefix}-check-upper`, /[A-Z]/.test(pw)],
  ];
  checks.forEach(([id, ok]) => {
    const el = document.getElementById(id);
    if (!el) return;
    el.style.color = ok ? 'var(--green, #16a34a)' : 'var(--slate-light)';
    el.textContent = (ok ? '✓ ' : '○ ') + el.textContent.slice(2);
  });
}

function togglePwVisibility(inputId, iconId) {
  const input = document.getElementById(inputId);
  const icon = document.getElementById(iconId);
  if (!input || !icon) return;
  if (input.type === "password") { input.type = "text"; icon.textContent = "🙈"; }
  else { input.type = "password"; icon.textContent = "👁"; }
}

function clearSession() {
  try {
    localStorage.removeItem(_SK.t);
    localStorage.removeItem(_SK.d);
  } catch (e) { }
}

function requireAuth() {
  try {
    if (!localStorage.getItem(_SK.t)) {
      window.location.href = "/pages/login.html";
      return false;
    }
    return true;
  } catch (e) {
    window.location.href = "/pages/login.html";
    return false;
  }
}

function _showGlobalLoading() {
  let bar = document.getElementById("global-loading-bar");
  if (!bar) {
    bar = document.createElement("div");
    bar.id = "global-loading-bar";
    document.body.appendChild(bar);
  }
  bar.classList.remove("done");
  void bar.offsetWidth;
  bar.classList.add("active");
}

function _hideGlobalLoading() {
  const bar = document.getElementById("global-loading-bar");
  if (!bar) return;
  bar.classList.add("done");
  setTimeout(() => bar.classList.remove("active", "done"), 250);
}

let _activeRequests = 0;
let _visibleRequests = 0;

async function api(method, path, body = null, isFormData = false, silent = false) {
  const headers = { Authorization: `Bearer ${getToken()}` };
  if (isActingAsDoctor()) headers["X-Act-As"] = "doctor";
  if (!isFormData) headers["Content-Type"] = "application/json";

  const opts = { method, headers };
  if (body) opts.body = isFormData ? body : JSON.stringify(body);

  const triggerBtn = !silent && document.activeElement && document.activeElement.tagName === "BUTTON" ? document.activeElement : null;
  const alreadyDisabled = triggerBtn ? triggerBtn.disabled : true;
  if (triggerBtn && !alreadyDisabled) triggerBtn.disabled = true;

  _activeRequests++;
  if (triggerBtn) {
    _visibleRequests++;
    _showGlobalLoading();
  }

  try {
    let res;
    try {
      res = await fetch(BASE + path, opts);
    } catch (networkErr) {
      console.error("Network-level request failure:", networkErr);
      throw new Error(`Backend request failed (${networkErr.message || 'network error'}). Please try again once; if it repeats, contact admin.`);
    }

    if (res.status === 401) {
      clearSession();
      window.location.href = "/pages/login.html";
      return;
    }

    const text = await res.text();
    let data = null;
    try {
      data = text ? JSON.parse(text) : null;
    } catch {
      data = { detail: text || "Server returned a non-JSON response" };
    }

    if (!res.ok) {
      const detail = data?.detail;
      const err = new Error(
        typeof detail === "string"
          ? detail
          : (detail?.message || `Request failed (${res.status})`)
      );
      err.status = res.status;
      err.data = detail;
      throw err;
    }

    return data;
  } finally {
    _activeRequests = Math.max(0, _activeRequests - 1);
    if (triggerBtn) {
      _visibleRequests = Math.max(0, _visibleRequests - 1);
      if (_visibleRequests === 0) _hideGlobalLoading();
    }
    if (triggerBtn && !alreadyDisabled) triggerBtn.disabled = false;
  }
}

// Session keeper (staff only). Renews the token while someone is working so a
// doctor is never thrown out mid-day, and signs out a shared PC left idle.
// A page doing long hands-off work (recording) sets window.msKeepSessionAlive.
(function () {
  const REFRESH_AFTER_MS = 20 * 60 * 1000;
  const IDLE_LIMIT_MS = 45 * 60 * 1000;
  let lastInput = Date.now();
  ["click", "keydown", "touchstart", "mousemove", "scroll"].forEach((ev) =>
    window.addEventListener(ev, () => { lastInput = Date.now(); }, { passive: true })
  );

  async function tick() {
    const doc = getDoctor();
    if (!getToken() || !doc || doc.role === "patient") return;
    const busy = typeof window.msKeepSessionAlive === "function" && window.msKeepSessionAlive();
    if (!busy && Date.now() - lastInput > IDLE_LIMIT_MS) {
      try { fetch(BASE + "/auth/logout", { method: "POST", headers: { Authorization: `Bearer ${getToken()}` } }); } catch (e) { }
      clearSession();
      window.location.href = "/pages/login.html";
      return;
    }
    const last = Number(localStorage.getItem("ms_refreshed_at")) || 0;
    if (Date.now() - last < REFRESH_AFTER_MS) return;
    try {
      const res = await fetch(BASE + "/auth/refresh", { method: "POST", headers: { Authorization: `Bearer ${getToken()}` } });
      if (res.ok) {
        const data = await res.json();
        if (data && data.access_token) saveSession(data.access_token, doc);
      }
    } catch (e) { /* offline: try again on the next tick */ }
  }

  setInterval(tick, 60 * 1000);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) tick(); });
  window.addEventListener("pageshow", tick);
})();

// Global error boundary — catches uncaught JS errors and unhandled promise
// rejections that would otherwise leave the page silently blank (the root
// cause of the earlier dashboard.html incident). Shows a persistent,
// visible fallback instead of nothing. Included on every page via api.js,
// so this is a single change point rather than 24 separate ones.
let _errorBoundaryShown = false;
function _showErrorBoundary() {
  if (_errorBoundaryShown) return;
  _errorBoundaryShown = true;
  const el = document.createElement("div");
  el.id = "error-boundary";
  el.innerHTML = `<span>Something went wrong loading this page.</span><button onclick="location.reload()">Refresh</button>`;
  document.body.appendChild(el);
}
window.onerror = function () { _showErrorBoundary(); };
window.addEventListener("unhandledrejection", _showErrorBoundary);

// Toast notification
function toast(msg, type = "info") {
  let el = document.getElementById("toast");
  if (!el) {
    el = document.createElement("div");
    el.id = "toast";
    document.body.appendChild(el);
  }
  el.textContent = msg;
  el.className = `show ${type}`;
  clearTimeout(el._t);
  el._t = setTimeout(() => el.classList.remove("show"), 3500);
}

function openModal(id) {
  const el = document.getElementById(id);
  if (el) el.classList.add("open");
}

function closeModal(id) {
  const el = document.getElementById(id);
  if (el) el.classList.remove("open");
}

// Fill topbar doctor info
function fillTopbar() {
  const doc = getDoctor();
  if (!doc) return;
  const displayTitle = doc.role === "super_admin" ? "Mr." : doc.title;
  const fullName = displayTitle ? `${displayTitle} ${doc.name}` : doc.name;
  const el = document.getElementById("topbar-doctor-name");
  if (el) el.textContent = fullName;
  const cl = document.getElementById("topbar-clinic");
  if (cl) cl.textContent = doc.clinic_name || "";
  const sb = document.getElementById("sidebar-doctor-name");
  if (sb) sb.textContent = fullName;
  const pmName = document.getElementById("profile-menu-name");
  if (pmName) pmName.textContent = fullName;
  const pmClinic = document.getElementById("profile-menu-clinic");
  if (pmClinic) pmClinic.textContent = doc.clinic_name || "";
  renderViewSwitch(doc);
  syncOwnProfile();
}

// The saved copy of the person's details is only written at sign-in, so a prefix or name changed later
// (for example by the super admin) kept showing the old one. Once per page load, fetch the current
// details from the server and update the saved copy and the header.
let _profileSynced = false;
async function syncOwnProfile() {
  if (_profileSynced || !getToken()) return;
  _profileSynced = true;
  try {
    const doc = getDoctor();
    if (!doc || doc.role === "patient" || doc.role === "super_admin") return;
    const fresh = await api("GET", "/auth/me");
    if (fresh && (fresh.title !== doc.title || fresh.name !== doc.name)) {
      localStorage.setItem(_SK.d, JSON.stringify({ ...doc, ...fresh }));
      fillTopbar();
    }
  } catch (e) { /* keep the saved copy */ }
}

// Some Android Chrome/WebView builds fail to repaint the area under a
// position:fixed, opacity/transform-transitioning overlay once it closes —
// the content is still there in the DOM, it just doesn't get redrawn until
// something else forces a repaint (e.g. switching tabs). Nudging a reflow
// on the scrollable content area right after closing works around it.
function forceContentRepaint() {
  const el = document.querySelector(".main-content") || document.body;
  if (!el) return;
  const prevDisplay = el.style.display;
  el.style.display = "none";
  void el.offsetHeight; // forces the browser to actually apply the change above before we undo it
  el.style.display = prevDisplay;
}

// Profile dropdown (header) — no full-screen dimming, just a normal
// dropdown that closes itself when you click anywhere outside it.
// Page numbers: all of them up to 4 pages, else "1 2 3...9", "1...4 5 6...9", "1...7 8 9"
function renderPager(el, page, pages, onGo, total) {
  el.innerHTML = "";
  if (pages <= 1) return;
  const step = (text, to) => {
    const b = document.createElement("button");
    b.type = "button"; b.className = "btn btn-outline btn-sm"; b.textContent = text;
    b.disabled = to < 1 || to > pages;
    b.onclick = () => onGo(to);
    return b;
  };
  el.style.cssText = "display:flex;gap:8px;align-items:center;justify-content:space-between;margin-top:20px";
  const info = document.createElement("span");
  info.style.color = "var(--slate)";
  info.textContent = `Page ${page} of ${pages}` + (Number.isFinite(total) ? ` · ${total} total` : "");
  const buttons = document.createElement("div");
  buttons.style.cssText = "display:flex;gap:8px";
  if (page > 1) buttons.append(step("← Previous", page - 1));
  if (page < pages) buttons.append(step("Next →", page + 1));
  el.append(info, buttons);
}

function animateHeight(el, from, to, done) {
  el.style.overflow = "hidden";
  el.animate({ height: [from + "px", to + "px"] }, { duration: 220, easing: "ease" }).onfinish = () => { el.style.overflow = ""; if (done) done(); };
}

function toggleSmooth(body) {
  if (body.classList.contains("open")) animateHeight(body, body.offsetHeight, 0, () => body.classList.remove("open"));
  else { body.classList.add("open"); animateHeight(body, 0, body.offsetHeight); }
}

document.addEventListener("click", e => {
  const summary = e.target.closest("summary");
  if (!summary || e.defaultPrevented) return;
  const box = summary.parentElement, from = box.offsetHeight, opening = !box.open;
  e.preventDefault();
  box.open = opening;
  const to = box.offsetHeight;
  box.open = true;
  animateHeight(box, from, to, () => { box.open = opening; });
});

// Phone bottom bar for patients: Records, Admitted, Appointments, Stats
function setupPatientNav() {
  const page = (location.pathname.match(/my-(health|records|appointments)/) || [])[1];
  const nav = document.querySelector(".bottom-nav");
  if (!page || !nav) return;
  const phone = window.innerWidth < 901;
  const tab = new URLSearchParams(location.search).get("tab");
  if (phone && page === "health" && !location.search) { location.replace("my-records.html"); return; }

  const active = page !== "health" ? page : (tab === "admissions" ? "admissions" : "stats");
  const icon = d => `<svg width="20" height="20" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="2"><path stroke-linecap="round" stroke-linejoin="round" d="${d}"/></svg>`;
  const items = [
    ["records", "Records", "M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h6l6 6v10a2 2 0 01-2 2z", "my-records.html"],
    ["admissions", "Admitted", "M19 21V5a2 2 0 00-2-2H7a2 2 0 00-2 2v16m14 0H3m9-13v4m-2-2h4", "my-health.html?tab=admissions"],
    ["appointments", "Appointments", "M8 7V3m8 4V3m-9 8h10M5 21h14a2 2 0 002-2V7a2 2 0 00-2-2H5a2 2 0 00-2 2v12a2 2 0 002 2z", "my-appointments.html"],
    ["stats", "Stats", "M5 20V10m7 10V4m7 16v-7", "my-health.html?tab=stats"],
  ];
  nav.innerHTML = "";
  items.forEach(([id, label, path, url]) => {
    const b = document.createElement("button");
    b.type = "button";
    b.id = "bn-" + id;
    b.className = "bottom-nav-item" + (id === active ? " active" : "");
    b.innerHTML = icon(path) + label;
    b.onclick = () => {
      if (page === "health" && (id === "stats" || id === "admissions")) showMobileSection(id);
      else location.href = url;
    };
    nav.appendChild(b);
  });

  if (page === "health") document.querySelectorAll("#profile-menu .profile-menu-item").forEach(b => { if (/Tutorial/.test(b.textContent)) b.remove(); });
  const logo = document.querySelector(".topbar img");
  if (phone && logo) {
    const word = document.createElement("span");
    word.style.cssText = "font-weight:800;font-size:18px;color:var(--navy);margin-left:8px;vertical-align:middle;white-space:nowrap";
    word.innerHTML = 'Scribe<span style="color:var(--teal)">Kare</span>';
    logo.after(word);
  }
  const title = document.querySelector("main h1");
  if (page === "records" && phone && title) title.textContent = `Welcome, ${getDoctor()?.name || "Patient"}`;
}
document.addEventListener("DOMContentLoaded", setupPatientNav);

// Five stars, filled to the exact value (4.3 fills 86%)
function ratingStars(value) {
  const n = Math.max(0, Math.min(5, Number(value) || 0));
  return `<span title="${n} out of 5" style="position:relative;display:inline-block;color:#cbd5e1;letter-spacing:2px;white-space:nowrap">★★★★★<span style="position:absolute;left:0;top:0;overflow:hidden;width:${n * 20}%;color:#f59e0b">★★★★★</span></span>`;
}

function toggleProfileMenu() {
  const menu = document.getElementById("profile-menu");
  if (!menu) return;
  menu.classList.toggle("open", !menu.classList.contains("open"));
}

function closeProfileMenu() {
  document.getElementById("profile-menu")?.classList.remove("open");
}

document.addEventListener("click", function (e) {
  const menu = document.getElementById("profile-menu");
  if (!menu || !menu.classList.contains("open")) return;
  if (e.target.closest(".topbar-profile-btn") || e.target.closest("#profile-menu")) return;
  closeProfileMenu();
});

function closeAllOverlays() {
  closeProfileMenu();
  if (typeof closeNotifPanel === "function") closeNotifPanel();
  document.querySelector(".sidebar")?.classList.remove("open");
  document.getElementById("sidebar-backdrop")?.classList.remove("open");
  document.getElementById("mobile-menu-sheet")?.classList.remove("open");
}

// Mobile full-screen "More" menu
function openMobileMenu() {
  document.getElementById("mobile-menu-sheet")?.classList.add("open");
}

function closeMobileMenu() {
  document.getElementById("mobile-menu-sheet")?.classList.remove("open");
}
// Mobile sidebar drawer
function toggleSidebar() {
  document.querySelector(".sidebar")?.classList.toggle("open");
  document.getElementById("sidebar-backdrop")?.classList.toggle("open");
}

// Auto-lock body scroll whenever any overlay (modal, notif panel, sidebar
// drawer, mobile menu sheet, profile dropdown) is visibly open — prevents
// the page underneath from scrolling while an overlay sits on top of it.
function isAnyOverlayOpen() {
  if (document.querySelector(".modal-overlay.open")) return true;
  if (document.querySelector(".notif-panel.open")) return true;
  if (document.querySelector(".sidebar.open")) return true;
  if (document.querySelector(".mobile-menu-sheet.open")) return true;
  if (document.querySelector(".profile-menu.open")) return true;
  const legacyModal = document.getElementById("modal-overlay");
  if (legacyModal && getComputedStyle(legacyModal).display !== "none") return true;
  return false;
}

function syncBodyScrollLock() {
  document.body.style.overflow = isAnyOverlayOpen() ? "hidden" : "";
}

document.addEventListener("DOMContentLoaded", function () {
  const watched = document.querySelectorAll(
    ".modal-overlay, #modal-overlay, .notif-panel, .sidebar, .mobile-menu-sheet, .profile-menu"
  );
  if (!watched.length) return;
  const observer = new MutationObserver(syncBodyScrollLock);
  watched.forEach(el => observer.observe(el, { attributes: true, attributeFilter: ["class", "style"] }));
});
function closeSidebar() {
  document.querySelector(".sidebar")?.classList.remove("open");
  document.getElementById("sidebar-backdrop")?.classList.remove("open");
}
document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll(".sidebar .nav-item").forEach(item => {
    item.addEventListener("click", closeSidebar);
  });
});


async function logout(opts = {}) {
  // Manual Sign out buttons ask first. Automatic logouts (expired token / 401) don't call
  // this function (they clear the session and redirect inline), so they stay silent.
  // Call logout({ confirm: false }) for any future silent use.
  if (opts.confirm !== false) {
    const ok = await confirmModal("Sign out of ScribeKare?", { title: "Sign out", okLabel: "Sign out" });
    if (!ok) return;
  }
  // Read the token BEFORE clearing the session: the server needs it (as an
  // Authorization header) to blacklist it. Patients use the portal endpoint.
  const token = getToken();
  const isPatient = getDoctor()?.role === "patient";
  clearSession();
  if (token) {
    try {
      // Wait for the server (max 3s) so navigating away can't cancel the request.
      await Promise.race([
        fetch(`${BASE}${isPatient ? "/portal/auth/logout" : "/auth/logout"}`, {
          method: "POST",
          headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
          keepalive: true
        }),
        new Promise((resolve) => setTimeout(resolve, 3000))
      ]);
    } catch (e) { }
  }
  window.location.href = "/pages/login.html";
}

// Escapes & < > " ' so the result is safe in element text AND in quoted attributes.
function sanitize(str) {
  return String(str === undefined || str === null ? "" : str)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
}

// Shows an Indian mobile number as "+91 XXXXX XXXXX". Anything else is returned unchanged.
function formatPhone(p) {
  const raw = String(p === undefined || p === null ? "" : p).trim();
  const digits = raw.replace(/\D/g, "");
  const ten = digits.length === 12 && digits.startsWith("91") ? digits.slice(2)
    : digits.length === 10 ? digits : null;
  return ten && /^[6-9]/.test(ten) ? "+91 " + ten.slice(0, 5) + " " + ten.slice(5) : raw;
}

// Safe value for an inline handler: onclick="fn(${jsArg(name)})" or onclick='fn(${jsArg(obj)})'.
// JSON-encodes, then HTML-entity-escapes & < > ' " so the value survives either attribute quote
// style (the HTML parser decodes the entities back before the JS runs).
function jsArg(v) {
  return JSON.stringify(v === undefined ? null : v)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
}

function validatePatient(name, phone, age) {
  if (!name || name.trim().length < 2) return "Name must be at least 2 characters.";
  if (!phone || !/^\+\d{10,15}$/.test(phone.trim())) return "Phone must include country code e.g. +919876543210";
  if (!age || age < 0 || age > 120) return "Age must be between 0 and 120.";
  return null;
}

function validateLogin(email, password) {
  if (!email || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) return "Enter a valid email address.";
  if (!password) return "Please enter your password.";
  return null;
}

function redirectByRole(role) {
  if (role === 'doctor') {
    window.location.href = '/pages/dashboard.html';
  } else if (role === 'admin') {
    const pharmacy = (getDoctor() || {}).facility_type === 'pharmacy';
    window.location.href = pharmacy ? '/pages/pharmacy-account.html' : '/pages/analytics.html';
  } else if (role === 'super_admin') {
    window.location.href = '/pages/superadmin.html';
  } else if (role === 'receptionist') {
    window.location.href = '/pages/receptionist.html';
  } else if (role === 'nurse') {
    window.location.href = '/pages/nurse.html';
  } else if (role === 'assistant') {
    window.location.href = '/pages/assistant.html';
  } else if (role === 'lab') {
    window.location.href = '/pages/lab.html';
  } else if (role === 'pharmacy') {
    window.location.href = '/pages/pharmacy.html';
  } else if (role === 'radiology') {
    window.location.href = '/pages/radiology.html';
  } else if (role === 'patient') {
    window.location.href = '/pages/my-health.html';
  } else {
    window.location.href = '/pages/dashboard.html';
  }
}

// Authenticated binary download (PDFs) — api() only handles JSON, so
// downloads need their own fetch with the Authorization header attached.
async function downloadFile(path, filename) {
  try {
    const res = await fetch(BASE + path, { headers: { Authorization: `Bearer ${getToken()}` } });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail || "Download failed");
    }
    const blob = await res.blob();
    const url = window.URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    window.URL.revokeObjectURL(url);
  } catch (e) {
    toast(e.message, "error");
  }
}

// Shared "Edit My Details" modal — every role, name + contact/credential number only.
function ensureEditDetailsModal() {
  if (document.getElementById('modal-edit-details')) return;
  const wrap = document.createElement('div');
  wrap.innerHTML = `
    <div class="modal-overlay" id="modal-edit-details">
      <div class="modal" style="max-width:420px">
        <div class="modal-header">
          <h2>Edit My Details</h2>
          <button class="modal-close" onclick="closeEditDetailsModal()">&times;</button>
        </div>
        <div style="margin-bottom:12px">
          <label style="display:block;margin-bottom:6px;font-size:13px;color:var(--slate)">Name</label>
          <div style="display:flex;gap:10px">
            <select class="form-control" id="ed-title" style="width:100px;display:none">
              <option>Dr.</option>
              <option>Mr.</option>
              <option>Ms.</option>
            </select>
            <span id="ed-title-fixed" style="display:none;align-items:center;padding:0 12px;border:1.5px solid var(--border);border-radius:var(--radius);color:var(--slate);font-size:0.9rem;background:var(--smoke)">Dr.</span>
            <input class="form-control" id="ed-name" style="flex:1" />
          </div>
        </div>
        <div style="margin-bottom:12px">
          <label style="display:block;margin-bottom:6px;font-size:13px;color:var(--slate)">Contact Number</label>
          <input class="form-control" id="ed-phone" />
        </div>
        <div style="margin-bottom:16px" id="ed-reg-group">
          <label style="display:block;margin-bottom:6px;font-size:13px;color:var(--slate)">Registration / Credential No. <span style="color:var(--slate-light);font-weight:400">(optional)</span></label>
          <input class="form-control" id="ed-reg" />
        </div>
        <div style="margin-bottom:12px">
          <a href="#" onclick="closeEditDetailsModal();openChangePasswordModal();return false" style="font-size:13px;color:var(--teal)">Change password</a>
        </div>
        <div class="err-msg" id="ed-err" style="margin-bottom:10px"></div>
        <div style="display:flex;gap:10px">
          <button class="btn btn-outline" style="flex:1" onclick="closeEditDetailsModal()">Cancel</button>
          <button class="btn btn-primary" style="flex:1" onclick="submitEditDetails()">Save</button>
        </div>
      </div>
    </div>`;
  document.body.appendChild(wrap.firstElementChild);
}

function openEditDetailsModal() {
  closeProfileMenu();
  ensureEditDetailsModal();
  const doc = getDoctor() || {};
  document.getElementById('ed-name').value = doc.name || '';
  document.getElementById('ed-phone').value = doc.phone || '';
  document.getElementById('ed-reg').value = doc.registration_number || '';
  document.getElementById('ed-err').textContent = '';
  const isDoctorRole = doc.role === 'doctor' || (doc.role === 'admin' && doc.is_main_doctor);  // these keep Dr.
  document.getElementById('ed-title').style.display = isDoctorRole ? 'none' : '';
  document.getElementById('ed-title-fixed').style.display = isDoctorRole ? 'flex' : 'none';
  if (!isDoctorRole) document.getElementById('ed-title').value = ['Dr.', 'Mr.', 'Ms.'].includes(doc.title) ? doc.title : 'Mr.';

  const isSuperAdmin = doc.role === 'super_admin';
  document.getElementById('ed-reg-group').style.display = isSuperAdmin ? 'none' : '';

  document.getElementById('modal-edit-details').classList.add('open');
}

function closeEditDetailsModal() {
  document.getElementById('modal-edit-details')?.classList.remove('open');
}

function ensureDeactivateAccountModal() {
  if (document.getElementById('modal-deactivate-account')) return;
  const wrap = document.createElement('div');
  wrap.innerHTML = `
    <div class="modal-overlay" id="modal-deactivate-account">
      <div class="modal" style="max-width:400px">
        <div class="modal-header">
          <h2>Deactivate Account</h2>
          <button class="modal-close" onclick="closeDeactivateAccountModal()">&times;</button>
        </div>
        <p style="font-size:13.5px;color:var(--slate);margin-bottom:14px">
          This will deactivate your account and sign you out. Your medical records
          stay safely on file — nothing is deleted. Enter your password to confirm.
        </p>
        <div style="margin-bottom:16px">
          <label style="display:block;margin-bottom:6px;font-size:13px;color:var(--slate)">Password</label>
          <input class="form-control" id="da-password" type="password" />
        </div>
        <div class="err-msg" id="da-err" style="margin-bottom:10px"></div>
        <div style="display:flex;gap:10px">
          <button class="btn btn-outline" style="flex:1" onclick="closeDeactivateAccountModal()">Cancel</button>
          <button class="btn btn-danger" style="flex:1" id="da-submit-btn" onclick="submitDeactivateAccount()">Deactivate</button>
        </div>
      </div>
    </div>`;
  document.body.appendChild(wrap.firstElementChild);
}

function _eyeIcon(shown) {
  const paths = shown
    ? '<path d="M3 3l18 18"/><path d="M10.6 6.1A10.7 10.7 0 0 1 12 5c6 0 10 7 10 7a17 17 0 0 1-3.2 3.9M6.6 6.7C3.8 8.5 2 12 2 12s4 7 10 7c1.5 0 2.9-.4 4.1-1"/><path d="M9.9 9.9a3 3 0 0 0 4.2 4.2"/>'
    : '<path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>';
  return `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${paths}</svg>`;
}

function _eyeButton(inputId) {
  return `<button type="button" data-eye="${inputId}" aria-label="Show password" style="position:absolute;right:8px;top:50%;transform:translateY(-50%);background:none;border:none;padding:4px;cursor:pointer;color:var(--slate);display:flex">${_eyeIcon(false)}</button>`;
}

function openChangePassword() {
  closeProfileMenu();
  const overlay = _createOverlayModal("Change password", 420);
  const body = overlay.querySelector(".generic-modal-body");
  body.innerHTML = `
    <div style="position:relative;margin-bottom:10px">
      <input type="password" class="form-control" id="cp-old" placeholder="Current password" autocomplete="current-password" style="padding-right:42px" />
      ${_eyeButton("cp-old")}
    </div>
    <div style="position:relative;margin-bottom:10px">
      <input type="password" class="form-control" id="cp-new" placeholder="New password (8+ characters, 1 number, 1 capital)" autocomplete="new-password" style="padding-right:42px" />
      ${_eyeButton("cp-new")}
    </div>
    <input type="password" class="form-control" id="cp-new2" placeholder="Repeat new password" autocomplete="new-password" style="margin-bottom:8px" />
    <div id="cp-err" style="color:#c0392b;font-size:13px;min-height:18px;margin-bottom:10px"></div>
    <div style="display:flex;gap:8px;justify-content:flex-end">
      <button class="btn btn-outline btn-sm" id="cp-cancel">Cancel</button>
      <button class="btn btn-primary btn-sm" id="cp-save">Change password</button>
    </div>`;
  const errEl = body.querySelector("#cp-err");
  body.querySelectorAll("[data-eye]").forEach(b => b.addEventListener("click", () => {
    const input = body.querySelector("#" + b.dataset.eye);
    const show = input.type === "password";
    input.type = show ? "text" : "password";
    b.innerHTML = _eyeIcon(show);
    b.setAttribute("aria-label", show ? "Hide password" : "Show password");
  }));
  body.querySelector("#cp-cancel").addEventListener("click", () => overlay.remove());
  body.querySelector("#cp-save").addEventListener("click", async () => {
    const oldP = body.querySelector("#cp-old").value;
    const newP = body.querySelector("#cp-new").value;
    const newP2 = body.querySelector("#cp-new2").value;
    errEl.textContent = "";
    if (!oldP || !newP) { errEl.textContent = "Fill in all the fields."; return; }
    if (newP.length < 8 || !/\d/.test(newP) || !/[A-Z]/.test(newP)) {
      errEl.textContent = "New password needs 8+ characters, 1 number and 1 capital letter."; return;
    }
    if (newP !== newP2) { errEl.textContent = "The two new passwords don't match."; return; }
    const btn = body.querySelector("#cp-save");
    btn.disabled = true;
    try {
      const data = await api("POST", "/portal/auth/change-password", { old_password: oldP, new_password: newP });
      if (data && data.access_token) saveSession(data.access_token, data.doctor);
      overlay.remove();
      if (typeof toast === "function") toast("Password changed.", "success");
    } catch (e) {
      errEl.textContent = e.message;
      btn.disabled = false;
    }
  });
  body.querySelector("#cp-old").focus();
}

function confirmDeactivateAccount() {
  closeProfileMenu();
  ensureDeactivateAccountModal();
  document.getElementById('da-password').value = '';
  document.getElementById('da-err').textContent = '';
  document.getElementById('modal-deactivate-account').classList.add('open');
}

function closeDeactivateAccountModal() {
  document.getElementById('modal-deactivate-account')?.classList.remove('open');
}

async function submitDeactivateAccount() {
  const errEl = document.getElementById('da-err');
  const password = document.getElementById('da-password').value;
  if (!password) { errEl.textContent = 'Enter your password to confirm.'; return; }

  const btn = document.getElementById('da-submit-btn');
  btn.disabled = true;
  try {
    await api("POST", "/portal/auth/deactivate", { password });
    clearSession();
    window.location.href = "/pages/login.html";
  } catch (e) {
    errEl.textContent = e.message;
    btn.disabled = false;
  }
}

async function submitEditDetails() {
  const errEl = document.getElementById('ed-err');
  const name = document.getElementById('ed-name').value.trim();
  const phone = document.getElementById('ed-phone').value.trim();
  const registration_number = document.getElementById('ed-reg').value.trim();
  if (!name) { errEl.textContent = 'Name is required.'; return; }
  if (!phone) { errEl.textContent = 'Contact number is required.'; return; }
  const isDoctorRole = getDoctor()?.role === 'doctor' || (getDoctor()?.role === 'admin' && getDoctor()?.is_main_doctor);
  const title = isDoctorRole ? 'Dr.' : document.getElementById('ed-title').value;
  try {
    let phone_change_id = null;
    if (phoneChanged(getDoctor()?.phone, phone)) {
      phone_change_id = await askPhoneOtp('staff', getDoctor().id, phone);
      if (!phone_change_id) return;
    }
    const updated = await api("PATCH", "/auth/me", { name, phone, registration_number, title, phone_change_id });
    saveSession(getToken(), { ...getDoctor(), ...updated });
    fillTopbar();
    closeEditDetailsModal();
    toast('Details updated.', 'success');
  } catch (e) { errEl.textContent = e.message; }
}

// True when two phone numbers differ (compares the last 10 digits, so +91 and spaces do not matter).
function phoneChanged(oldPhone, newPhone) {
  const d = (p) => String(p || '').replace(/\D/g, '').slice(-10);
  return d(oldPhone) !== d(newPhone);
}

// Phone-number change check: sends a 6-digit code by WhatsApp to the NEW number and asks for it.
// kind is "staff" or "patient". Resolves to the phone_change_id to send with the edit, or null when cancelled.
function askPhoneOtp(kind, subjectId, newPhone) {
  return new Promise((resolve) => {
    const digits = String(newPhone || '').replace(/\D/g, '').slice(-10);
    let requestId = null;
    const wrap = document.createElement('div');
    wrap.innerHTML = `
      <div class="modal-overlay open" id="phone-otp-modal" style="z-index:7000">
        <div class="modal" style="max-width:380px">
          <div class="modal-header"><h2>Verify the new number</h2></div>
          <p id="po-msg" style="font-size:13.5px;color:var(--slate);margin-bottom:14px">Sending a 6-digit code by WhatsApp to +91 ${sanitize(digits)}\u2026</p>
          <input class="form-control" id="po-code" inputmode="numeric" maxlength="6" placeholder="6-digit code" autocomplete="one-time-code" style="margin-bottom:10px;letter-spacing:4px;text-align:center" />
          <div class="err-msg" id="po-err" style="margin-bottom:10px"></div>
          <div style="display:flex;gap:10px;margin-bottom:8px">
            <button class="btn btn-outline" style="flex:1" id="po-cancel">Cancel</button>
            <button class="btn btn-primary" style="flex:1" id="po-ok" disabled>Verify</button>
          </div>
          <button type="button" id="po-resend" style="background:none;border:none;color:var(--teal);font-size:13px;cursor:pointer;padding:0">Send the code again</button>
        </div>
      </div>`;
    const el = wrap.firstElementChild;
    document.body.appendChild(el);
    const $ = (id) => el.querySelector('#' + id);
    const done = (v) => { el.remove(); resolve(v); };
    async function send() {
      $('po-err').textContent = '';
      $('po-ok').disabled = true;
      try {
        const r = await api('POST', '/phone-change/send', { subject_kind: kind, subject_id: subjectId, new_phone: digits });
        requestId = r.request_id;
        $('po-msg').textContent = `We sent a 6-digit code by WhatsApp to +91 ${digits}. Enter it below. It is valid for ${r.valid_minutes} minutes.`;
        $('po-ok').disabled = false;
        $('po-code').focus();
      } catch (e) { $('po-err').textContent = e.message; }
    }
    $('po-cancel').onclick = () => done(null);
    $('po-resend').onclick = send;
    $('po-ok').onclick = async () => {
      const code = $('po-code').value.trim();
      if (!/^\d{6}$/.test(code)) { $('po-err').textContent = 'Enter the 6-digit code.'; return; }
      $('po-ok').disabled = true;
      try {
        const r = await api('POST', '/phone-change/verify', { request_id: requestId, code });
        done(r.phone_change_id);
      } catch (e) { $('po-err').textContent = e.message; $('po-ok').disabled = false; }
    };
    send();
  });
}

// Shared "why is stock being removed?" picker. Resolves to {reason, note} or null (cancelled).
function askWriteOffReason(title = "Why is this stock being removed?") {
  return new Promise((resolve) => {
    const wrap = document.createElement('div');
    wrap.innerHTML = `
      <div class="modal-overlay open" id="writeoff-modal">
        <div class="modal" style="max-width:380px">
          <div class="modal-header"><h2>${sanitize(title)}</h2></div>
          <label style="display:block;margin-bottom:6px;font-size:13px;color:var(--slate)">Reason</label>
          <select class="form-control" id="wo-reason" style="margin-bottom:12px">
            <option value="expired">Expired</option>
            <option value="damaged">Damaged</option>
            <option value="theft_loss">Theft / loss</option>
            <option value="correction">Counting correction</option>
            <option value="returned_to_supplier">Returned to supplier</option>
            <option value="other">Other (add a note)</option>
          </select>
          <label style="display:block;margin-bottom:6px;font-size:13px;color:var(--slate)">Note (optional)</label>
          <input class="form-control" id="wo-note" maxlength="200" style="margin-bottom:14px" />
          <div class="err-msg" id="wo-err" style="margin-bottom:10px"></div>
          <div style="display:flex;gap:10px">
            <button class="btn btn-outline" style="flex:1" id="wo-cancel">Cancel</button>
            <button class="btn btn-primary" style="flex:1" id="wo-ok">Confirm</button>
          </div>
        </div>
      </div>`;
    const el = wrap.firstElementChild;
    document.body.appendChild(el);
    const done = (v) => { el.remove(); resolve(v); };
    el.querySelector('#wo-cancel').onclick = () => done(null);
    el.querySelector('#wo-ok').onclick = () => {
      const reason = el.querySelector('#wo-reason').value;
      const note = el.querySelector('#wo-note').value.trim();
      if (reason === 'other' && !note) { el.querySelector('#wo-err').textContent = 'Please add a short note.'; return; }
      done({ reason, note });
    };
  });
}

// Shared "Change Password" modal — staff (/auth/change-password) and
// patients (/portal/auth/change-password). The server invalidates every older
// token on change and returns a fresh one, which we store so this session
// keeps working.
function ensureChangePasswordModal() {
  if (document.getElementById('modal-change-password')) return;
  const wrap = document.createElement('div');
  wrap.innerHTML = `
    <div class="modal-overlay" id="modal-change-password">
      <div class="modal" style="max-width:400px">
        <div class="modal-header">
          <h2>Change Password</h2>
          <button class="modal-close" onclick="closeChangePasswordModal()">&times;</button>
        </div>
        <div style="margin-bottom:12px">
          <label style="display:block;margin-bottom:6px;font-size:13px;color:var(--slate)">Current password</label>
          <input class="form-control" id="cp-old" type="password" autocomplete="current-password" />
        </div>
        <div style="margin-bottom:12px">
          <label style="display:block;margin-bottom:6px;font-size:13px;color:var(--slate)">New password</label>
          <input class="form-control" id="cp-new" type="password" autocomplete="new-password" placeholder="At least 8 characters, 1 number, 1 capital" />
        </div>
        <div style="margin-bottom:16px">
          <label style="display:block;margin-bottom:6px;font-size:13px;color:var(--slate)">Confirm new password</label>
          <input class="form-control" id="cp-confirm" type="password" autocomplete="new-password" />
        </div>
        <div class="err-msg" id="cp-err" style="margin-bottom:10px"></div>
        <div style="display:flex;gap:10px">
          <button class="btn btn-outline" style="flex:1" onclick="closeChangePasswordModal()">Cancel</button>
          <button class="btn btn-primary" style="flex:1" id="cp-submit-btn" onclick="submitChangePassword()">Change</button>
        </div>
      </div>
    </div>`;
  document.body.appendChild(wrap.firstElementChild);
}

function openChangePasswordModal() {
  closeProfileMenu();
  ensureChangePasswordModal();
  ['cp-old', 'cp-new', 'cp-confirm'].forEach(id => { document.getElementById(id).value = ''; });
  document.getElementById('cp-err').textContent = '';
  document.getElementById('modal-change-password').classList.add('open');
}

function closeChangePasswordModal() {
  document.getElementById('modal-change-password')?.classList.remove('open');
}

async function submitChangePassword() {
  const errEl = document.getElementById('cp-err');
  const oldPw = document.getElementById('cp-old').value;
  const newPw = document.getElementById('cp-new').value;
  const confirmPw = document.getElementById('cp-confirm').value;
  errEl.textContent = '';
  if (!oldPw) { errEl.textContent = 'Enter your current password.'; return; }
  if (newPw.length < 8 || !/\d/.test(newPw) || !/[A-Z]/.test(newPw)) {
    errEl.textContent = 'New password must be at least 8 characters, with 1 number and 1 capital letter.'; return;
  }
  if (newPw !== confirmPw) { errEl.textContent = 'Passwords do not match.'; return; }
  if (newPw === oldPw) { errEl.textContent = 'New password must be different from the current one.'; return; }

  const btn = document.getElementById('cp-submit-btn');
  btn.disabled = true;
  try {
    const isPatient = getDoctor()?.role === 'patient';
    const res = await api('POST', isPatient ? '/portal/auth/change-password' : '/auth/change-password',
      { old_password: oldPw, new_password: newPw });
    saveSession(res.access_token, { ...getDoctor(), ...res.doctor });
    closeChangePasswordModal();
    toast('Password changed.', 'success');
  } catch (e) {
    errEl.textContent = e.message;
  } finally {
    btn.disabled = false;
  }
}

function confirmDialog(message, confirmLabel = "Confirm") {
  return new Promise((resolve) => {
    const overlay = document.createElement("div");
    overlay.className = "modal-overlay open";
    overlay.innerHTML = `
      <div class="modal" style="max-width:380px">
        <div class="modal-header"><h2>Please Confirm</h2></div>
        <p style="font-size:13px;color:var(--navy);margin-bottom:18px">${sanitize(message)}</p>
        <div style="display:flex;gap:10px">
          <button class="btn btn-outline" style="flex:1" id="cf-cancel">Cancel</button>
          <button class="btn btn-primary" style="flex:1" id="cf-confirm">${sanitize(confirmLabel)}</button>
        </div>
      </div>
    `;
    document.body.appendChild(overlay);
    const cleanup = (val) => { overlay.remove(); resolve(val); };
    overlay.querySelector("#cf-cancel").addEventListener("click", () => cleanup(false));
    overlay.querySelector("#cf-confirm").addEventListener("click", () => cleanup(true));
  });
}

function promptOffDutyTime() {
  return new Promise((resolve) => {
    const overlay = document.createElement("div");
    overlay.className = "modal-overlay open";
    overlay.innerHTML = `
      <div class="modal" style="max-width:360px">
        <div class="modal-header"><h2>Expected Off-Duty Time</h2></div>
        <p style="font-size:13px;color:var(--slate);margin-bottom:14px">
          What time do you expect to go off duty today? If you forget to mark yourself off duty, you'll be marked off duty automatically at this time.
        </p>
        <input type="time" class="form-control" id="od-time-input" style="margin-bottom:8px;font-size:16px" />
        <div class="err-msg" id="od-time-err"></div>
        <div style="display:flex;gap:10px;margin-top:10px">
          <button class="btn btn-outline" style="flex:1" id="od-time-skip">Skip</button>
          <button class="btn btn-primary" style="flex:1" id="od-time-confirm">Confirm</button>
        </div>
      </div>
    `;
    document.body.appendChild(overlay);
    const cleanup = (value) => { overlay.remove(); resolve(value); };
    overlay.querySelector("#od-time-skip").addEventListener("click", () => cleanup(null));
    overlay.querySelector("#od-time-confirm").addEventListener("click", () => {
      const val = overlay.querySelector("#od-time-input").value;
      if (!val) {
        overlay.querySelector("#od-time-err").textContent = "Pick a time, or tap Skip.";
        return;
      }
      const [h, m] = val.split(":").map(Number);
      const d = new Date();
      d.setHours(h, m, 0, 0);
      if (d < new Date()) d.setDate(d.getDate() + 1);
      cleanup(d.toISOString());
    });
  });
}

function _parseRangeBounds(rangeStr) {
  if (!rangeStr) return null;
  const cleaned = String(rangeStr).replace(/,/g, "").trim();
  const lowTxt = cleaned.toLowerCase();
  if (cleaned.startsWith("<") || lowTxt.includes("less") || lowTxt.includes("upto") || lowTxt.includes("up to")) {
    const nums = cleaned.match(/\d+\.?\d*/g);
    return nums ? [null, parseFloat(nums[0])] : null;
  }
  if (cleaned.startsWith(">") || lowTxt.includes("greater") || lowTxt.includes("above")) {
    const nums = cleaned.match(/\d+\.?\d*/g);
    return nums ? [parseFloat(nums[0]), null] : null;
  }
  // Split only on a hyphen directly following a digit, so "0.6-1.1" splits
  // into two positive bounds instead of "-1.1" being read as negative.
  const parts = cleaned.split(/(?<=\d)\s*-\s*/);
  if (parts.length === 2) {
    const lowNums = parts[0].match(/\d+\.?\d*/g);
    const highNums = parts[1].match(/\d+\.?\d*/g);
    if (lowNums && highNums) return [parseFloat(lowNums[0]), parseFloat(highNums[0])];
  }
  return null;
}

function _isOutOfRange(valueStr, rangeStr) {
  const bounds = _parseRangeBounds(rangeStr);
  if (!bounds || !valueStr) return false;
  const nums = String(valueStr).replace(/,/g, "").match(/\d+\.?\d*/g);
  if (!nums) return false;
  const val = parseFloat(nums[0]);
  if (isNaN(val)) return false;
  const [low, high] = bounds;
  if (low !== null && val < low) return true;
  if (high !== null && val > high) return true;
  return false;
}

function _renderReportsVisitsHtml(visits, opts) {
  opts = opts || {};
  const allowPdf = opts.allowPdf !== false;  // snapshot data (cross-hospital referral records) has no live order_ids to combine into a PDF
  if (!visits.length) {
    return `<p style="color:var(--slate)">No reports available yet.</p>`;
  }
  return visits.map((v, i) => {
    const orderIdsKey = v.tests.map(t => t.order_id).join(',');
    return `
    <div style="border:1.5px solid var(--border);border-radius:var(--radius);margin-bottom:10px">
      <button type="button" onclick="this.nextElementSibling.style.display = this.nextElementSibling.style.display === 'none' ? '' : 'none'"
        style="width:100%;text-align:left;background:none;border:none;padding:12px 14px;cursor:pointer;display:flex;justify-content:space-between;align-items:center">
        <span><strong>${v.date ? new Date(v.date).toLocaleDateString('en-IN', {day:'numeric',month:'short',year:'numeric'}) : 'Date not recorded'}</strong>
          ${v.token_number ? `<span style="color:var(--slate);font-size:13px"> · Token ${sanitize(v.token_number)}</span>` : ''}</span>
        <span style="color:var(--slate)">${v.tests.length} test${v.tests.length > 1 ? 's' : ''} ▾</span>
      </button>
      <div style="display:none;padding:0 14px 14px">
        ${allowPdf ? `<div style="text-align:right;padding-top:8px"><button type="button" class="btn btn-outline btn-sm" onclick="exportVisitReports('${orderIdsKey}')">Export</button></div>` : ''}
        ${v.tests.map(t => `
          <div style="padding:10px 0;border-top:1px solid var(--border)">
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px">
              <strong>${sanitize(t.test_name)}</strong>
              ${t.is_critical ? '<span class="badge badge-red">Critical</span>' : ''}
            </div>
            ${t.results && t.results.length ? `
              <table style="width:100%;border-collapse:collapse;font-size:13px">
                <thead>
                  <tr style="color:var(--slate);text-align:left">
                    <th style="padding:4px 8px 4px 0;font-weight:500">Parameter</th>
                    <th style="padding:4px 8px;font-weight:500">Value</th>
                    <th style="padding:4px 8px;font-weight:500">Unit</th>
                    <th style="padding:4px 0 4px 8px;font-weight:500">Range</th>
                  </tr>
                </thead>
                <tbody>
                  ${t.results.map(row => {
                    // Server-computed flag (structured numeric range) wins; old free-text parsing is the fallback.
                    const fl = row.flag || (_isOutOfRange(row.value, row.range) ? "X" : "");
                    const out = ["H", "L", "CH", "CL", "X"].includes(fl);
                    const valueColor = out ? "#ef4444" : (row.value ? "#065f46" : "inherit");
                    const valueWeight = out ? "700" : "400";
                    return `
                    <tr style="border-top:1px solid var(--border)">
                      <td style="padding:5px 8px 5px 0">${sanitize(row.name)}</td>
                      <td style="padding:5px 8px;font-weight:${valueWeight};color:${valueColor}">${sanitize(row.value)}</td>
                      <td style="padding:5px 8px;color:var(--slate)">${sanitize(row.unit || '—')}</td>
                      <td style="padding:5px 0 5px 8px;color:var(--slate)">${sanitize(row.range || '—')}</td>
                    </tr>
                  `;
                  }).join('')}
                </tbody>
              </table>
            ` : `<p style="font-size:13px;color:var(--slate-light)">No values recorded.</p>`}
            ${t.notes ? `<div style="margin-top:8px"><strong>Lab note</strong><div style="color:var(--slate)">${sanitize(t.notes)}</div></div>` : ''}
          </div>
        `).join('')}
      </div>
    </div>
  `;
  }).join('');
}

function _createOverlayModal(title, maxWidth) {
  const overlay = document.createElement("div");
  overlay.className = "modal-overlay open";
  overlay.innerHTML = `
    <div class="modal" style="max-width:${maxWidth || 760}px;width:92vw;max-height:88vh;overflow-y:auto">
      <div class="modal-header">
        <h2>${sanitize(title)}</h2>
        <button class="modal-close" id="generic-modal-close-${Date.now()}">&times;</button>
      </div>
      <div class="generic-modal-body"><p style="color:var(--slate)">Loading…</p></div>
    </div>
  `;
  document.body.appendChild(overlay);
  overlay.querySelector(".modal-close").addEventListener("click", () => overlay.remove());
  overlay.addEventListener("click", (e) => { if (e.target === overlay) overlay.remove(); });
  return overlay;
}

// Shared replacements for window.confirm/alert/prompt — every browser-native
// popup in the app should route through one of these three instead, so it
// looks and behaves like the rest of the UI. All three are Promise-based;
// every call site is inside an already-async function, so `await` drops in
// cleanly wherever `confirm(...)`/`alert(...)`/`prompt(...)` used to sit.
function confirmModal(message, opts = {}) {
  return new Promise((resolve) => {
    const overlay = _createOverlayModal(opts.title || "Confirm", 420);
    const body = overlay.querySelector(".generic-modal-body");
    let settled = false;
    const finish = (val) => { if (settled) return; settled = true; overlay.remove(); resolve(val); };
    overlay.querySelector(".modal-close").addEventListener("click", () => finish(false));
    overlay.addEventListener("click", (e) => { if (e.target === overlay) finish(false); });
    body.innerHTML = `
      <p style="font-size:14px;color:var(--navy);line-height:1.55;margin-bottom:20px;white-space:pre-line">${sanitize(message)}</p>
      <div style="display:flex;gap:8px;justify-content:flex-end">
        <button class="btn btn-outline btn-sm" id="confirm-modal-cancel">${sanitize(opts.cancelLabel || "Cancel")}</button>
        <button class="btn btn-sm" id="confirm-modal-ok" style="${opts.danger ? 'background:var(--danger);color:#fff;border:none' : 'background:var(--teal,#0d9488);color:#fff;border:none'}">${sanitize(opts.okLabel || "Confirm")}</button>
      </div>
    `;
    body.querySelector("#confirm-modal-cancel").addEventListener("click", () => finish(false));
    body.querySelector("#confirm-modal-ok").addEventListener("click", () => finish(true));
  });
}

function alertModal(message, opts = {}) {
  return new Promise((resolve) => {
    const overlay = _createOverlayModal(opts.title || "Notice", 420);
    const body = overlay.querySelector(".generic-modal-body");
    const finish = () => { overlay.remove(); resolve(); };
    overlay.querySelector(".modal-close").addEventListener("click", finish);
    overlay.addEventListener("click", (e) => { if (e.target === overlay) finish(); });
    body.innerHTML = `
      <p style="font-size:14px;color:var(--navy);line-height:1.55;margin-bottom:20px;white-space:pre-line">${sanitize(message)}</p>
      <div style="display:flex;justify-content:flex-end">
        <button class="btn btn-primary btn-sm" id="alert-modal-ok">OK</button>
      </div>
    `;
    body.querySelector("#alert-modal-ok").addEventListener("click", finish);
  });
}

function promptModal(message, defaultValue) {
  return new Promise((resolve) => {
    const overlay = _createOverlayModal("", 420);
    const body = overlay.querySelector(".generic-modal-body");
    let settled = false;
    const finish = (val) => { if (settled) return; settled = true; overlay.remove(); resolve(val); };
    overlay.querySelector(".modal-close").addEventListener("click", () => finish(null));
    overlay.addEventListener("click", (e) => { if (e.target === overlay) finish(null); });
    body.innerHTML = `
      <p style="font-size:14px;color:var(--navy);line-height:1.55;margin-bottom:12px;white-space:pre-line">${sanitize(message)}</p>
      <input class="form-control" id="prompt-modal-input" style="margin-bottom:16px" />
      <div style="display:flex;gap:8px;justify-content:flex-end">
        <button class="btn btn-outline btn-sm" id="prompt-modal-cancel">Cancel</button>
        <button class="btn btn-primary btn-sm" id="prompt-modal-ok">OK</button>
      </div>
    `;
    const input = body.querySelector("#prompt-modal-input");
    input.value = defaultValue || "";
    input.focus();
    input.addEventListener("keydown", (e) => { if (e.key === "Enter") finish(input.value); });
    body.querySelector("#prompt-modal-cancel").addEventListener("click", () => finish(null));
    body.querySelector("#prompt-modal-ok").addEventListener("click", () => finish(input.value));
  });
}

async function exportVisitReports(idsCsv) {
  // Builds the PDF on the spot from the stored text; nothing is kept anywhere.
  const w = window.open('', '_blank');
  try {
    const r = await fetch(`${BASE}/lab/reports/combined?order_ids=${encodeURIComponent(idsCsv)}`, { headers: { Authorization: `Bearer ${getToken()}` } });
    if (!r.ok) { const b = await r.json().catch(() => null); throw new Error(b?.detail || "Could not export the report"); }
    const url = URL.createObjectURL(await r.blob());
    if (w) w.location = url; else window.open(url, "_blank");
  } catch (e) { if (w) w.close(); toast(e.message, "error"); }
}

async function openReportsModal(patientId) {
  if (!patientId) {
    toast("Still loading this patient — try again in a moment.", "info");
    return;
  }
  if (window.PlanUI && PlanUI.known() && !PlanUI.has("lab")) {
    toast("Test reports are not part of your plan.", "info");
    return;
  }
  const overlay = _createOverlayModal("Reports");
  const body = overlay.querySelector(".generic-modal-body");
  try {
    const visits = await api("GET", `/lab/patient-reports/${patientId}`);
    body.innerHTML = _renderReportsVisitsHtml(visits, { allowPdf: true });
  } catch (e) {
    body.innerHTML = `<p style="color:var(--red)">Couldn't load reports right now.</p>`;
  }
}

async function handleAdminNotifClick(linkType, linkId) {
  // Item 3 — single shared handler for admin's notification click-through,
  // called from both dashboard.html and analytics.html instead of each
  // maintaining its own drifting branch list. Returns true if it handled
  // the click, false if the caller should fall through to its own logic
  // (kept minimal — 'suggestion' is handled per-page like every other
  // role, not routed through here, since it isn't admin-specific).
  if ((linkType === 'admission' || linkType === 'ward_change_request' || linkType === 'referral_rejected' || linkType === 'referral_admitted' || linkType === 'admission_topup') && linkId) {
    const { token } = await api("GET", `/admissions/token-for/${linkId}`);
    location.href = `admission-detail.html?id=${token}`;
    return true;
  }
  if (linkType === 'admission_referral' && linkId) {
    location.href = `admissions.html?admit_patient_id=${linkId}`;
    return true;
  }
  if (linkType === 'admission_medicine_order' && linkId) {
    location.href = `pharmacy.html?admission_id=${linkId}`;
    return true;
  }
  if (linkType === 'medicine') {
    location.href = 'medicines.html';
    return true;
  }
  if (linkType === 'checkin' && linkId) {
    const { patient_id, token } = await api("GET", `/checkins/${linkId}/token-for`);
    location.href = `dashboard.html?goto_patient=${patient_id}&goto_token=${token}`;
    return true;
  }
  if (linkType === 'test_order' && linkId) {
    // Item 2 — critical_result / critical_result_escalation land here.
    const ctx = await api("GET", `/lab/test-orders/${linkId}/context`);
    if (ctx.context === 'admission') {
      location.href = `admission-detail.html?id=${ctx.token}`;
    } else {
      // analytics.html has no goToPatient() of its own — hand off to
      // dashboard.html via query params, same pattern already used for
      // 'checkin' above; dashboard.html reads these on load.
      location.href = `dashboard.html?goto_patient=${ctx.patient_id}&goto_token=${ctx.token}`;
    }
    return true;
  }
  if (linkType === 'staff') {
    location.href = 'attendance.html';
    return true;
  }
  if (linkType === 'room') {
    location.href = 'rooms.html';
    return true;
  }
  if (linkType === 'upgrade') {
    if (typeof openUpgradeModal === 'function') openUpgradeModal();
    return true;
  }
  return false;
}

function openReportsModalWithData(title, visits) {
  // Same visual component as openReportsModal, fed pre-fetched/snapshot data
  // instead of a live per-hospital API call — used by the cross-hospital
  // Records modal, where the data already travelled with the referral and
  // there's no live order_id to build a combined PDF from.
  const overlay = _createOverlayModal(title || "Reports");
  const body = overlay.querySelector(".generic-modal-body");
  body.innerHTML = _renderReportsVisitsHtml(visits || [], { allowPdf: false });
}

function openVitalsModalWithData(title, vitals) {
  // Item 2 — vitals were captured into every referral snapshot but never
  // had anywhere to be seen. Same pre-fetched-data modal pattern as
  // openReportsModalWithData/openMedicinesModalWithData above.
  const overlay = _createOverlayModal(title || "Vitals", 560);
  const body = overlay.querySelector(".generic-modal-body");
  if (!vitals || !vitals.length) {
    body.innerHTML = `<p style="color:var(--slate)">No vitals recorded.</p>`;
    return;
  }
  body.innerHTML = vitals.map(v => {
    const d = v.data || {};
    const fields = Object.keys(d).map(k => `
      <div style="display:flex;justify-content:space-between;font-size:13px;padding:2px 0">
        <span style="color:var(--slate)">${sanitize(k)}</span><span>${sanitize(String(d[k]))}</span>
      </div>
    `).join('');
    return `
      <div style="padding:8px 0;border-top:1px solid var(--border)">
        <div style="font-size:12px;color:var(--slate-light);margin-bottom:4px">${new Date(v.recorded_at).toLocaleString('en-IN', { timeZone: 'Asia/Kolkata', day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' })}</div>
        ${fields || '<span style="color:var(--slate-light);font-size:12.5px">No values recorded</span>'}
      </div>
    `;
  }).join('');
}

function openProgressNotesModalWithData(title, notes) {
  // Item 3 — same pattern; the old UI only ever showed a bare count.
  const overlay = _createOverlayModal(title || "Progress Notes", 560);
  const body = overlay.querySelector(".generic-modal-body");
  if (!notes || !notes.length) {
    body.innerHTML = `<p style="color:var(--slate)">No progress notes recorded.</p>`;
    return;
  }
  body.innerHTML = notes.map(n => `
    <div style="padding:8px 0;border-top:1px solid var(--border)">
      <div style="font-size:12px;color:var(--slate-light);margin-bottom:4px">${new Date(n.created_at).toLocaleString('en-IN', { timeZone: 'Asia/Kolkata', day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' })}</div>
      <div style="font-size:13px;white-space:pre-wrap">${sanitize(n.note)}</div>
    </div>
  `).join('');
}

function openRadiologyModalWithData(title, radiology) {
  // Item 1 (frontend half) — the snapshot now captures radiology; this is
  // where it actually becomes visible to a clinician deciding on treatment.
  const overlay = _createOverlayModal(title || "Radiology", 640);
  const body = overlay.querySelector(".generic-modal-body");
  if (!radiology || !radiology.length) {
    body.innerHTML = `<p style="color:var(--slate)">No radiology reports recorded.</p>`;
    return;
  }
  const studyTypeLabel = { xray: "X-Ray", ct: "CT", mri: "MRI", ultrasound: "Ultrasound" };
  body.innerHTML = radiology.map(o => {
    const sections = o.sections || {};
    const sectionRows = Object.keys(sections).map(k => `
      <div style="font-size:12.5px;padding:2px 0"><strong>${sanitize(k)}:</strong> ${sanitize(String(sections[k]))}</div>
    `).join('');
    return `
      <div style="border:1.5px solid var(--border);border-radius:var(--radius);padding:12px;margin-bottom:10px">
        <div style="font-weight:600;margin-bottom:4px">${sanitize(o.study_name)} <span style="color:var(--slate-light);font-weight:400">(${studyTypeLabel[o.study_type] || sanitize(o.study_type)})</span></div>
        <div style="font-size:12px;color:var(--slate-light);margin-bottom:6px">${o.verified_at ? new Date(o.verified_at).toLocaleString('en-IN', { timeZone: 'Asia/Kolkata', day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' }) : ''}</div>
        ${sectionRows}
        ${o.impression ? `<div style="font-size:13px;margin-top:6px"><strong>Impression:</strong> ${sanitize(o.impression)}</div>` : ''}
        ${o.advised ? `<div style="font-size:13px;margin-top:4px"><strong>Advised:</strong> ${sanitize(o.advised)}</div>` : ''}
      </div>
    `;
  }).join('');
}

function openOffDutyTimeModal(confirmLabel) {
  confirmLabel = confirmLabel || "Mark Present";
  return new Promise((resolve) => {
    const roundToNearest5 = (date) => { const ms = 5 * 60 * 1000; return new Date(Math.round(date.getTime() / ms) * ms); };
    const def = roundToNearest5(new Date(Date.now() + 9 * 60 * 60 * 1000)); // default: 9-hour shift from now
    let hour24 = def.getHours();
    let minute = def.getMinutes();
    let period = hour24 >= 12 ? 'PM' : 'AM';
    let hour = hour24 % 12; if (hour === 0) hour = 12;

    const overlay = document.createElement("div");
    overlay.className = "modal-overlay open";
    overlay.innerHTML = `
      <style>
        .off-duty-step-btn { width:44px;height:36px;border-radius:var(--radius);border:1px solid var(--border);background:var(--smoke);color:var(--navy);font-size:14px;cursor:pointer;display:flex;align-items:center;justify-content:center;transition:background .15s; }
        .off-duty-step-btn:hover { background:var(--smoke-mid); }
        .off-duty-step-btn:active { background:var(--teal);color:#fff; }
        .off-duty-ampm-btn { width:52px;height:38px;border-radius:var(--radius);border:1.5px solid var(--border);background:var(--white);color:var(--slate);font-size:13px;font-weight:700;cursor:pointer; }
        .off-duty-ampm-btn.active { background:var(--teal);border-color:var(--teal);color:#fff; }
      </style>
      <div class="modal" style="max-width:380px;text-align:center">
        <div class="modal-header" style="border-bottom:none;margin-bottom:4px;justify-content:center">
          <h2 style="margin:0;font-size:18px">When will you go off duty today?</h2>
        </div>
        <p style="color:var(--slate);font-size:13.5px;margin:0 0 20px">If you forget to mark yourself off duty, we'll do it for you at this time.</p>
        <div style="display:flex;align-items:center;justify-content:center;gap:8px;margin-bottom:22px">
          <div style="display:flex;flex-direction:column;align-items:center;gap:6px">
            <button type="button" class="off-duty-step-btn" id="odh-up">▲</button>
            <div id="odh-val" style="font-size:34px;font-weight:700;color:var(--navy);width:56px;text-align:center;font-variant-numeric:tabular-nums"></div>
            <button type="button" class="off-duty-step-btn" id="odh-down">▼</button>
          </div>
          <div style="font-size:34px;font-weight:700;color:var(--navy);margin-bottom:2px">:</div>
          <div style="display:flex;flex-direction:column;align-items:center;gap:6px">
            <button type="button" class="off-duty-step-btn" id="odm-up">▲</button>
            <div id="odm-val" style="font-size:34px;font-weight:700;color:var(--navy);width:56px;text-align:center;font-variant-numeric:tabular-nums"></div>
            <button type="button" class="off-duty-step-btn" id="odm-down">▼</button>
          </div>
          <div style="display:flex;flex-direction:column;gap:6px;margin-left:8px">
            <button type="button" class="off-duty-ampm-btn" id="odp-am">AM</button>
            <button type="button" class="off-duty-ampm-btn" id="odp-pm">PM</button>
          </div>
        </div>
        <div style="display:flex;gap:10px">
          <button type="button" class="btn btn-outline" style="flex:1" id="off-duty-cancel-btn">Cancel</button>
          <button type="button" class="btn btn-primary" style="flex:1" id="off-duty-confirm-btn">${sanitize(confirmLabel)}</button>
        </div>
      </div>
    `;
    document.body.appendChild(overlay);

    const hourVal = overlay.querySelector("#odh-val");
    const minVal = overlay.querySelector("#odm-val");
    const amBtn = overlay.querySelector("#odp-am");
    const pmBtn = overlay.querySelector("#odp-pm");

    function render() {
      hourVal.textContent = String(hour).padStart(2, '0');
      minVal.textContent = String(minute).padStart(2, '0');
      amBtn.classList.toggle('active', period === 'AM');
      pmBtn.classList.toggle('active', period === 'PM');
    }
    render();

    overlay.querySelector("#odh-up").addEventListener("click", () => { hour = hour === 12 ? 1 : hour + 1; render(); });
    overlay.querySelector("#odh-down").addEventListener("click", () => { hour = hour === 1 ? 12 : hour - 1; render(); });
    overlay.querySelector("#odm-up").addEventListener("click", () => { minute = (minute + 5) % 60; render(); });
    overlay.querySelector("#odm-down").addEventListener("click", () => { minute = (minute - 5 + 60) % 60; render(); });
    amBtn.addEventListener("click", () => { period = 'AM'; render(); });
    pmBtn.addEventListener("click", () => { period = 'PM'; render(); });

    function cleanup(result) {
      document.removeEventListener("keydown", onKeydown);
      overlay.remove();
      resolve(result);
    }
    function doConfirm() {
      let hour24b = hour % 12;
      if (period === 'PM') hour24b += 12;
      const dt = new Date();
      dt.setHours(hour24b, minute, 0, 0);
      if (dt.getTime() <= Date.now()) dt.setDate(dt.getDate() + 1); // overnight shift — roll to tomorrow
      cleanup(dt.toISOString());
    }
    function onKeydown(e) {
      if (e.key === "Enter") { e.preventDefault(); doConfirm(); }
    }
    document.addEventListener("keydown", onKeydown);

    overlay.querySelector("#off-duty-cancel-btn").addEventListener("click", () => cleanup(null));
    overlay.addEventListener("click", (e) => { if (e.target === overlay) cleanup(null); });
    overlay.querySelector("#off-duty-confirm-btn").addEventListener("click", doConfirm);
  });
}

function toIST(iso) {
  return /[+-]\d\d:\d\d$|Z$/.test(iso) ? iso : iso + "+05:30";
}

function syncStatusHeading(badgeId, headingSpanId) {
  const badge = document.getElementById(badgeId);
  const span = document.getElementById(headingSpanId);
  if (!badge || !span) return;
  const update = () => { span.textContent = badge.textContent ? `(${badge.textContent})` : ''; };
  update();
  new MutationObserver(update).observe(badge, { childList: true, characterData: true, subtree: true });
}

function renderOffDutyTimeLine(containerId, isoTime) {
  const el = document.getElementById(containerId);
  if (!el) return;
  if (!isoTime) { el.innerHTML = ''; return; }
  const t = new Date(isoTime);
  const timeStr = t.toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit', hour12: true });
  el.innerHTML = `
    <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;border:1px solid var(--border);border-radius:var(--radius,8px);padding:6px 10px">
      <span>Off duty by <strong>${timeStr}</strong></span>
      <a href="javascript:void(0)" onclick="editOffDutyTime('${containerId}')">Edit</a>
    </div>`;
}

async function editOffDutyTime(containerId) {
  const newTime = await openOffDutyTimeModal("Save");
  if (!newTime) return;
  try {
    await api("PATCH", "/doctors/attendance/off-duty-time", { expected_off_duty_at: newTime });
    renderOffDutyTimeLine(containerId, newTime);
    toast("Off-duty time updated.", "success");
  } catch (e) { toast(e.message, "error"); }
}

async function markAttendanceCommon(status, room_id, extra, alreadyActive) {
  return api("POST", "/doctors/attendance", { status, room_id, ...(extra || {}) });
}

// "New version available" banner. Injected here so every page that loads
// api.js gets it without a per-page edit (see js/update-check.js).
(function () {
  if (window.__msUpdateCheck) return;
  const s = document.createElement("script");
  s.src = "/js/update-check.js";
  s.async = true;
  document.head.appendChild(s);
})();