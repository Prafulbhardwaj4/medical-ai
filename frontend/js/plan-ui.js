// plan-ui.js
// Plan-based hiding for every staff page. api.js loads this file by itself, so no page needs a new <script> tag.
// The server is the real gate (403). This only keeps menus and buttons honest: anything the hospital's plan
// does not include is hidden, and the "Coming soon" items are shown only where the plan lists them.
//
//   PlanUI.has("ipd")          true/false (true while the plan is still loading, so nothing flickers away)
//   PlanUI.known()             true once /plan/me has answered
//   PlanUI.creatableRoles()    roles the admin may add (null while loading)
// Fires window event "planui:ready" when the plan arrives.
(function () {
  "use strict";
  var KEY = "ms_plan_cache";
  var MAX_AGE_MS = 5 * 60 * 1000;
  var plan = null;

  // feature key -> things that must disappear when the plan does not include it
  var HIDE = {
    ipd: ['a[href*="admissions.html"]', 'a[href*="admission-detail.html"]',
      '[onclick*="admissions.html"]', '[data-feature="ipd"]',
      '#btn-send-admit', '[onclick*="openSendToAdmissionModal"]', '#pharm-admission-card-desktop', '#pharmacy-admission-view',
      '#tab-btn-admission', '[onclick="showPharmSection(\'admission\')"]',
      '#section-admitted', '#tab-btn-admitted', '[onclick="showLabSection(\'admitted\')"]'],
    lab: ['a[href="lab.html"]', 'a[href$="/lab.html"]', 'a[href$="tests-catalog.html"]', '[data-feature="lab"]',
      '[onclick*="openReportsModal"]', '.doc-filter-chip[data-type="test_report"]'],
    pharmacy: ['a[href$="pharmacy.html"]', 'a[href$="medicines.html"]', '[data-feature="pharmacy"]'],
    assistant_portal: ['a[href$="assistant.html"]', '[data-feature="assistant_portal"]'],
    staff_chat: ['.chat-header-btn', '.chat-panel', '.chat-backdrop', '[data-feature="staff_chat"]'],
    scribe_dictation_or_consultation: ['[data-feature="scribe"]'],
  };
  // never shown in any plan (not built; code stays dormant)
  var ALWAYS_HIDE = ['a[href*="hiv-lab.html"]'];

  function features() { return plan && plan.features ? plan.features : null; }
  function known() { return !!plan; }
  function has(key) {
    var f = features();
    if (!f) return true;
    if (key === "scribe_dictation_or_consultation") return f.indexOf("scribe_dictation") >= 0 || f.indexOf("scribe_consultation") >= 0;
    return f.indexOf(key) >= 0;
  }
  function creatableRoles() { return plan && plan.creatable_roles ? plan.creatable_roles : null; }

  function hide(el) {
    if (el.getAttribute("data-plan-hidden")) return;
    el.setAttribute("data-plan-hidden", "1");
    el.style.display = "none";
  }

  function sweep() {
    ALWAYS_HIDE.forEach(function (sel) { document.querySelectorAll(sel).forEach(hide); });
    if (!plan) return;
    Object.keys(HIDE).forEach(function (key) {
      if (has(key)) return;
      HIDE[key].forEach(function (sel) { document.querySelectorAll(sel).forEach(hide); });
    });
  }

  var queued = false;
  function queueSweep() {
    if (queued) return;
    queued = true;
    (window.requestAnimationFrame || setTimeout)(function () { queued = false; sweep(); });
  }

  function setPlan(p) {
    plan = p;
    sweep();
    try { window.dispatchEvent(new Event("planui:ready")); } catch (e) { }
  }

  function load() {
    if (typeof getDoctor !== "function" || typeof getToken !== "function" || !getToken()) return;
    var d = getDoctor();
    if (!d || d.role === "super_admin" || d.role === "patient") return;
    try {
      var c = JSON.parse(sessionStorage.getItem(KEY) || "null");
      if (c && c.id === d.id && Date.now() - c.at < MAX_AGE_MS) { setPlan(c.data); return; }
    } catch (e) { }
    api("GET", "/plan/me", null, false, true).then(function (data) {
      if (!data) return;
      try { sessionStorage.setItem(KEY, JSON.stringify({ id: d.id, at: Date.now(), data: data })); } catch (e) { }
      setPlan(data);
    }).catch(function () { /* keep everything visible; the server still enforces the plan */ });
  }

  window.PlanUI = { has: has, known: known, features: features, creatableRoles: creatableRoles, plan: function () { return plan; }, sweep: sweep };

  new MutationObserver(queueSweep).observe(document.documentElement, { childList: true, subtree: true });
  load();
})();