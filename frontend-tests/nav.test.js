const test = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const path = require("node:path");
const { plans, staffPage, menuLabels, visible, FRONTEND } = require("./helpers");

const has = (planKey, f) => plans[planKey].features.includes(f);

for (const planKey of Object.keys(plans)) {
  test(`admin menu shows only what ${planKey} includes`, () => {
    const dom = staffPage({ role: "admin", planKey, scripts: ["js/plan-ui.js", "js/nav-admin.js"] });
    dom.window.renderAdminNav("overview");
    const side = menuLabels(dom);
    const more = menuLabels(dom, "#app-mobile-menu-body a");
    const both = [...side, ...more];
    assert.ok(side.includes("Overview"));
    assert.equal(both.includes("HIV Results"), false, "HIV is hidden in every plan");
    assert.ok(side.includes("Rooms"), "Rooms (the doctors' consulting rooms) are in every plan");
    assert.equal(side.includes("Test Catalog"), has(planKey, "lab"), "Test Catalog only with Lab");
    assert.equal(side.includes("Medicine Catalog"), has(planKey, "pharmacy"), "Medicine Catalog only with Pharmacy");
    for (const [label, feature] of [["Radiology", "radiology_soon"], ["Maternity", "maternity_soon"], ["OT / Surgery", "ot_soon"], ["Blood Bank", "bloodbank_soon"]]) {
      assert.equal(side.includes(label), has(planKey, feature), `${label} only where the plan lists ${feature}`);
    }
  });

  test(`receptionist menu in ${planKey}: Admissions only with IPD`, () => {
    const dom = staffPage({ role: "receptionist", planKey, scripts: ["js/plan-ui.js", "js/nav-receptionist.js"] });
    dom.window.renderReceptionistNav("home");
    const side = menuLabels(dom);
    assert.ok(side.includes("Home") && side.includes("Patients"));
    assert.equal(side.includes("Admissions"), has(planKey, "ipd"));
    assert.equal(menuLabels(dom, "#app-bottom-nav a").includes("Admissions"), has(planKey, "ipd"));
  });
}

test("Coming-soon buttons only show an info toast and go nowhere", () => {
  const dom = staffPage({ role: "admin", planKey: "hospital:basic", scripts: ["js/plan-ui.js", "js/nav-admin.js"] });
  dom.window.renderAdminNav("overview");
  dom.window.PlanUI.sweep();
  const links = [...dom.window.document.querySelectorAll("#app-sidebar a")].filter(visible);
  for (const label of ["Radiology", "Maternity", "OT / Surgery", "Blood Bank"]) {
    const a = links.find((x) => x.textContent.trim() === label);
    assert.ok(a, `${label} button missing`);
    dom.window.toasts.length = 0;
    a.click();
    assert.equal(dom.window.toasts.length, 1, label);
    assert.match(dom.window.toasts[0][0], /coming soon/i);
    assert.equal(dom.window.toasts[0][1], "info");
    assert.equal(a.getAttribute("href"), "#");
  }
});

test("no dead links: every page link in the menus and pages points at a real file", () => {
  const pages = fs.readdirSync(path.join(FRONTEND, "pages"));
  const sources = [];
  for (const f of fs.readdirSync(path.join(FRONTEND, "js")).filter((n) => n.endsWith(".js"))) sources.push(["js/" + f, fs.readFileSync(path.join(FRONTEND, "js", f), "utf8")]);
  for (const f of pages.filter((n) => n.endsWith(".html"))) sources.push(["pages/" + f, fs.readFileSync(path.join(FRONTEND, "pages", f), "utf8")]);
  const dead = [];
  for (const [file, text] of sources) {
    for (const m of text.matchAll(/(?:href|location\.href\s*=|window\.location\s*=)\s*=?\s*["'`]([A-Za-z0-9_\-]+\.html)(?:[?#][^"'`]*)?["'`]/g)) {
      if (!pages.includes(m[1])) dead.push(`${file} -> ${m[1]}`);
    }
  }
  assert.deepEqual([...new Set(dead)], []);
});