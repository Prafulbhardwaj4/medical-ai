// Shared by every frontend test: builds a jsdom page the way the real pages run (plain scripts, no bundler).
const fs = require("node:fs");
const path = require("node:path");
const { JSDOM } = require("jsdom");

const FRONTEND = path.join(__dirname, "..", "frontend");
const plans = JSON.parse(fs.readFileSync(path.join(__dirname, "plans.json"), "utf8"));

function read(rel) { return fs.readFileSync(path.join(FRONTEND, rel), "utf8"); }

function runScript(dom, code) {
  const s = dom.window.document.createElement("script");
  s.textContent = code;
  dom.window.document.body.appendChild(s);
}

// A staff page: containers for the three menus, a logged-in user, the hospital's plan already cached, then the given scripts.
function staffPage({ role, planKey, html = "", scripts = [], doctor = {} }) {
  const plan = plans[planKey];
  if (!plan) throw new Error("unknown plan " + planKey);
  const dom = new JSDOM(
    `<!doctype html><html><body>
       <div id="app-sidebar"></div><div id="app-bottom-nav"></div><div id="app-mobile-menu-body"></div>${html}
     </body></html>`,
    { runScripts: "dangerously", pretendToBeVisual: true, url: "https://example.test/pages/x.html" });
  const w = dom.window;
  const user = Object.assign({ id: 7, role, name: "T" }, doctor);
  w.sessionStorage.setItem("ms_plan_cache", JSON.stringify({
    id: user.id, at: Date.now(), data: { features: plan.features, creatable_roles: plan.roles.filter((r) => r !== "admin") },
  }));
  w.toasts = [];
  runScript(dom, `
    function getDoctor() { return ${JSON.stringify(user)}; }
    function getToken() { return "t"; }
    function toast(msg, kind) { window.toasts.push([msg, kind]); }
    function api() { return Promise.reject(new Error("no network in tests")); }
  `);
  scripts.forEach((rel) => runScript(dom, read(rel)));
  return dom;
}

// visible = in the DOM and not hidden by plan-ui.js
function visible(el) {
  for (let n = el; n && n.nodeType === 1; n = n.parentElement) {
    if (n.getAttribute("data-plan-hidden") || n.style.display === "none") return false;
  }
  return true;
}

function menuLabels(dom, selector = "#app-sidebar a") {
  dom.window.PlanUI.sweep();
  return [...dom.window.document.querySelectorAll(selector)].filter(visible).map((a) => a.textContent.trim());
}

module.exports = { plans, read, runScript, staffPage, visible, menuLabels, FRONTEND };