// One form for allergen, reaction and severity
function allergyStyle(severity) {
  const c = { mild: ["#fef9c3", "#854d0e", "#fde047"], severe: ["#fee2e2", "#b91c1c", "#fca5a5"] }[severity] || ["#ffedd5", "#c2410c", "#fdba74"];
  return `background:${c[0]};color:${c[1]};border:1px solid ${c[2]}`;
}
function openAllergyModal(patientId, onSaved) {
  document.getElementById("modal-allergy-add")?.remove();
  const wrap = document.createElement("div");
  wrap.className = "modal-overlay open";
  wrap.id = "modal-allergy-add";
  wrap.innerHTML = `<div class="modal" style="width:94vw;max-width:460px">
    <div class="modal-header"><h2>Add Allergy</h2><button class="modal-close" data-close>×</button></div>
    <label class="form-label">Allergic to</label>
    <input class="form-control" data-name maxlength="100" placeholder="e.g. Penicillin, peanuts" style="margin-bottom:14px">
    <label class="form-label">Reaction (optional)</label>
    <input class="form-control" data-reaction maxlength="200" placeholder="e.g. Rash, swelling" style="margin-bottom:14px">
    <label class="form-label">Severity</label>
    <div style="display:flex;gap:8px">${["mild", "moderate", "severe"].map(s =>
      `<button type="button" class="btn ${s === "moderate" ? "btn-primary" : "btn-outline"}" data-sev="${s}" style="flex:1;text-transform:capitalize">${s}</button>`).join("")}</div>
    <div style="display:flex;justify-content:flex-end;gap:10px;margin-top:20px">
      <button class="btn btn-outline" data-close>Cancel</button><button class="btn btn-primary" data-save>Save</button></div></div>`;
  document.body.appendChild(wrap);
  let severity = "moderate";
  wrap.querySelectorAll("[data-sev]").forEach(b => b.onclick = () => {
    severity = b.dataset.sev;
    wrap.querySelectorAll("[data-sev]").forEach(x => {
      x.className = "btn btn-outline";
      x.style.cssText = "flex:1;text-transform:capitalize;" + (x === b ? allergyStyle(x.dataset.sev) : "");
    });
  });
  wrap.querySelector('[data-sev="moderate"]').click();
  wrap.querySelectorAll("[data-close]").forEach(b => b.onclick = () => wrap.remove());
  wrap.querySelector("[data-save]").onclick = async e => {
    const allergen = wrap.querySelector("[data-name]").value.trim();
    if (!allergen) { toast("Enter what the patient is allergic to.", "error"); return; }
    e.target.disabled = true;
    try {
      await api("POST", `/patients/${patientId}/allergies`, {
        allergen, reaction: wrap.querySelector("[data-reaction]").value.trim() || null, severity });
      wrap.remove();
      onSaved();
    } catch (err) { toast(err.message, "error"); e.target.disabled = false; }
  };
  wrap.querySelector("[data-name]").focus();
}