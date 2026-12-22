// upgrade-gate.js
// Shared by every staff page: the Upgrade modal and its inquiry flow, plus small plan helpers.
// Plans are data (see /plan/me and /upgrade/catalog). Plan-based hiding of menus lives in plan-ui.js; the server enforces the plan.
//
// Upgrade modal: Clinic, Nursing Home and Hospital plans, FEATURES ONLY (no prices), a "Send inquiry" button on each,
// and an Enterprise contact form. The hospital admin's inquiry goes to the super admin; any other staff member's inquiry
// goes to the hospital admin first, who sends it on (or dismisses it) from the same modal.

// True when the hospital's plan does NOT include the feature (false while the plan is still loading).
//   planLacks("ipd"), planLacks("referral"), planLacks("staff_chat"), planLacks("scribe_dictation_or_consultation")
function planLacks(key) { return !!(window.PlanUI && PlanUI.known() && !PlanUI.has(key)); }

// Full-page lock for a page whose feature is not in the plan (typing the URL, an old bookmark). The server returns 403 as well.
//   if (blockPageIfNoIpd("IPD / Admissions")) throw new Error("plan-locked");
function blockPageIfNoIpd(featureLabel) {
  const show = () => {
    document.body.innerHTML = `
      <div style="max-width:440px;margin:14vh auto;text-align:center;padding:0 20px">
        <h2 style="margin-bottom:10px">${sanitize(featureLabel)} is not part of your plan</h2>
        <p style="color:var(--slate);margin-bottom:22px">You can ask about a plan that includes it.</p>
        <button class="btn btn-primary" onclick="openUpgradeModal()">View plans</button>
        <button class="btn btn-outline" onclick="history.length > 1 ? history.back() : (window.location.href = 'login.html')">Go back</button>
      </div>`;
  };
  const missing = () => window.PlanUI && PlanUI.known() && !PlanUI.has("ipd");
  if (missing()) { show(); return true; }
  window.addEventListener("planui:ready", () => { if (missing()) show(); }, { once: true });
  return false;
}

function _ensureUpgradeModalStyles() {
  if (document.getElementById("upgrade-modal-styles")) return;
  const style = document.createElement("style");
  style.id = "upgrade-modal-styles";
  style.textContent = `
    .upgrade-modal { max-width: 1060px; width: 96vw; max-height: 92vh; overflow-y: auto; }
    .upgrade-modal-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 14px; }
    @media (max-width: 860px) { .upgrade-modal-grid { grid-template-columns: 1fr; } }
    .upgrade-tier-card { position: relative; border: 1.5px solid var(--border); border-radius: var(--radius-lg); padding: 18px 16px;
      background: var(--white); display: flex; flex-direction: column; min-width: 0; overflow-wrap: anywhere; }
    .upgrade-tier-card.current { border-color: var(--teal); background: var(--teal-subtle); }
    .upgrade-tier-card.included { background: #f8fafc; border: 1.5px dashed #cbd5e1; }
    .upgrade-current-badge { position: absolute; top: -11px; left: 14px; font-size: 11px; font-weight: 700; }
    .upgrade-tier-label { font-size: 16px; font-weight: 700; color: var(--navy); margin-top: 6px; }
    .upgrade-tier-scope { font-size: 12px; color: var(--slate); margin: 2px 0 12px; }
    .upgrade-tier-features { flex: 1; margin-bottom: 12px; }
    .upgrade-tier-feature { display: flex; align-items: flex-start; gap: 6px; font-size: 12.5px; color: var(--navy); margin-bottom: 7px; line-height: 1.4; }
    .upgrade-tier-check { color: var(--teal); font-weight: 700; flex-shrink: 0; }
    .upgrade-adds-label { font-size: 12px; font-weight: 700; color: var(--slate); margin: 4px 0 6px; }
    .upgrade-tier-cta { width: 100%; text-align: center; margin-top: 12px; }
    .upgrade-included-cta { display: block; text-align: center; margin-top: 12px; padding: 8px 10px; border-radius: 8px;
      background: #e2e8f0; color: #475569; font-size: 13px; font-weight: 600; }
    .upgrade-box { border: 1.5px solid var(--border); border-radius: var(--radius-lg); padding: 14px 16px; margin-top: 16px; background: var(--white); }
    .upgrade-pending-row { display: flex; justify-content: space-between; align-items: center; gap: 10px; padding: 8px 0; border-top: 1px solid var(--border); font-size: 13px; }
    .upgrade-pending-row:first-of-type { border-top: none; }
  `;
  document.head.appendChild(style);
}

function ensureUpgradeModal() {
  _ensureUpgradeModalStyles();
  if (document.getElementById("modal-upgrade")) return;
  const wrap = document.createElement("div");
  wrap.innerHTML = `
    <div class="modal-overlay" id="modal-upgrade">
      <div class="modal upgrade-modal">
        <div class="modal-header">
          <h2>Upgrade Your Plan</h2>
          <button class="modal-close" onclick="closeUpgradeModal()">&times;</button>
        </div>
        <p style="margin:0 0 14px;color:var(--slate);font-size:13px">See what each plan includes and send us an inquiry. Our team will contact you with details.</p>
        <div id="upgrade-pending"></div>
        <div class="upgrade-modal-grid" id="upgrade-modal-grid"><p>Loading…</p></div>
        <div class="upgrade-box" id="upgrade-enterprise">
          <strong style="color:var(--navy)">Enterprise</strong>
          <p style="margin:4px 0 10px;color:var(--slate);font-size:12.5px">Several branches, a larger team or special needs? Tell us what you need.</p>
          <textarea class="form-control" id="upgrade-enterprise-msg" rows="2" placeholder="What do you need? (optional)"></textarea>
          <button class="btn btn-outline btn-sm" style="margin-top:10px" onclick="sendUpgradeInquiry('enterprise', null, 'upgrade-enterprise-msg', this)">Contact us about Enterprise</button>
        </div>
      </div>
    </div>`;
  document.body.appendChild(wrap.firstElementChild);
}

const _UP_TYPE_ORDER = ["clinic", "nursing_home", "hospital"];
let _upCatalog = null;

function _upFeatureRows(list) {
  return list.map((f) => `<div class="upgrade-tier-feature"><span class="upgrade-tier-check">\u2713</span><span>${sanitize(f)}</span></div>`).join("");
}

function _upTypeCard(t, current) {
  const isCurrentType = t.facility_type === current.facility_type;
  const lower = _UP_TYPE_ORDER.indexOf(t.facility_type) < _UP_TYPE_ORDER.indexOf(current.facility_type);
  const base = t.plans.find((p) => p.is_base) || t.plans[0];
  const choices = t.plans.filter((p) => !(isCurrentType && p.code === current.plan_code));
  let cta;
  if (lower || !choices.length) {
    cta = `<span class="upgrade-included-cta">\u2713 Already covered by your plan</span>`;
  } else {
    cta = `
      <label class="form-label" style="margin-top:4px">Plan</label>
      <select class="form-control" id="up-plan-${t.facility_type}" onchange="_upShowAdds('${t.facility_type}')">
        ${choices.map((p) => `<option value="${sanitize(p.code)}">${sanitize(p.name)}</option>`).join("")}
      </select>
      <div id="up-adds-${t.facility_type}"></div>
      <textarea class="form-control" id="up-msg-${t.facility_type}" rows="2" style="margin-top:10px" placeholder="Anything we should know? (optional)"></textarea>
      <button class="btn btn-primary btn-sm upgrade-tier-cta" onclick="sendUpgradeInquiry('${t.facility_type}', document.getElementById('up-plan-${t.facility_type}').value, 'up-msg-${t.facility_type}', this)">Send inquiry</button>`;
  }
  return `
    <div class="upgrade-tier-card${isCurrentType ? " current" : ""}${lower ? " included" : ""}">
      ${isCurrentType ? '<span class="badge badge-teal upgrade-current-badge">Your hospital type</span>' : ""}
      <div class="upgrade-tier-label">${sanitize(t.label)}</div>
      <div class="upgrade-tier-scope">${sanitize(t.scope)}</div>
      <div class="upgrade-tier-features">${_upFeatureRows(base.features)}</div>
      ${cta}
    </div>`;
}

function _upShowAdds(type) {
  const t = _upCatalog && _upCatalog.types.find((x) => x.facility_type === type);
  const sel = document.getElementById(`up-plan-${type}`);
  const box = document.getElementById(`up-adds-${type}`);
  if (!t || !sel || !box) return;
  const p = t.plans.find((x) => x.code === sel.value);
  box.innerHTML = p && !p.is_base && p.features.length
    ? `<div class="upgrade-adds-label">${sanitize(p.name)} adds</div>${_upFeatureRows(p.features)}` : "";
}

async function _upLoadPending() {
  const box = document.getElementById("upgrade-pending");
  box.innerHTML = "";
  const doc = (typeof getDoctor === "function") ? getDoctor() : null;
  if (!doc || doc.role !== "admin") return;
  try {
    const rows = await api("GET", "/upgrade/pending");
    if (!rows.length) return;
    box.innerHTML = `
      <div class="upgrade-box" style="margin:0 0 16px;border-color:var(--teal)">
        <strong style="color:var(--navy)">Waiting for you</strong>
        <p style="margin:2px 0 8px;color:var(--slate);font-size:12.5px">Your team asked about these plans. Send them to us, or dismiss.</p>
        ${rows.map((r) => `
          <div class="upgrade-pending-row">
            <span><strong>${sanitize(r.plan)}</strong> · ${sanitize(r.from)}${r.message ? `<br><span style="color:var(--slate)">${sanitize(r.message)}</span>` : ""}</span>
            <span style="display:flex;gap:6px;flex-shrink:0">
              <button class="btn btn-primary btn-sm" onclick="_upAnswer(${r.id}, 'forward')">Send to us</button>
              <button class="btn btn-outline btn-sm" onclick="_upAnswer(${r.id}, 'dismiss')">Dismiss</button>
            </span>
          </div>`).join("")}
      </div>`;
  } catch (e) { /* the list stays empty */ }
}

async function _upAnswer(id, what) {
  try {
    const r = await api("POST", `/upgrade/${id}/${what}`);
    toast(r.message, "success");
    _upLoadPending();
  } catch (e) { toast(e.message, "error"); }
}

async function openUpgradeModal() {
  ensureUpgradeModal();
  document.getElementById("modal-upgrade").classList.add("open");
  const grid = document.getElementById("upgrade-modal-grid");
  try {
    _upCatalog = await api("GET", "/upgrade/catalog");
    grid.innerHTML = _upCatalog.types.map((t) => _upTypeCard(t, _upCatalog.current)).join("");
    _upCatalog.types.forEach((t) => _upShowAdds(t.facility_type));
  } catch (e) {
    grid.innerHTML = `<p style="color:var(--red)">Couldn't load the plans right now.</p>`;
  }
  _upLoadPending();
}

function closeUpgradeModal() {
  document.getElementById("modal-upgrade")?.classList.remove("open");
}

async function sendUpgradeInquiry(facilityType, planCode, messageId, btn) {
  const message = (document.getElementById(messageId)?.value || "").trim();
  const label = btn ? btn.textContent : "";
  if (btn) { btn.disabled = true; btn.textContent = "Sending…"; }
  try {
    const r = await api("POST", "/upgrade/inquiry", { facility_type: facilityType, plan_code: planCode, message });
    toast(r.message, "success");
    if (btn) btn.textContent = "Sent ✓";
  } catch (e) {
    toast(e.message, "error");
    if (btn) { btn.disabled = false; btn.textContent = label; }
  }
}

// Every role's profile menu gets an Upgrade button (super admin and patients have none).
function addUpgradeToProfileMenu() {
  const doc = (typeof getDoctor === "function") ? getDoctor() : null;
  if (!doc || ["super_admin", "patient"].includes(doc.role)) return;
  const menu = document.getElementById("profile-menu");
  if (!menu || menu.querySelector("[data-upgrade-item]")) return;
  const btn = document.createElement("button");
  btn.className = "profile-menu-item";
  btn.setAttribute("data-upgrade-item", "1");
  btn.innerHTML = `<svg fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="2"><path stroke-linecap="round" stroke-linejoin="round" d="M5 10l7-7m0 0l7 7m-7-7v18" /></svg>Upgrade`;
  btn.onclick = () => { if (typeof closeProfileMenu === "function") closeProfileMenu(); openUpgradeModal(); };
  menu.insertBefore(btn, menu.querySelector(".profile-menu-item.danger"));
}
document.addEventListener("DOMContentLoaded", addUpgradeToProfileMenu);
let _upMenuDebounce = null;
new MutationObserver(() => {
  clearTimeout(_upMenuDebounce);
  _upMenuDebounce = setTimeout(addUpgradeToProfileMenu, 150);
}).observe(document.documentElement, { childList: true, subtree: true });

// Radiology stays dormant: hidden in every plan until it is built.
function hideRadiologyBelowEnterprise() {
  const doc = (typeof getDoctor === "function") ? getDoctor() : null;
  if (!doc || doc.role === "super_admin") return;
  if (doc.radiology_enabled === true && window.PlanUI && PlanUI.has("radiology")) return;
  document.querySelectorAll('option[value="radiology"], button[onclick*="\'radiology\'"]').forEach((el) => el.remove());
  const opdBlock = document.getElementById("radiology-catalog-block");  // consultation.html
  if (opdBlock) opdBlock.style.display = "none";
  const ipdBtn = document.getElementById("btn-add-radiology");  // admission-detail.html
  const ipdCard = ipdBtn && ipdBtn.closest(".card");
  if (ipdCard) ipdCard.style.display = "none";
}
document.addEventListener("DOMContentLoaded", hideRadiologyBelowEnterprise);
setInterval(hideRadiologyBelowEnterprise, 2000);