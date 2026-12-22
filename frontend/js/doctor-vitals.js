// doctor-vitals.js
// "Record Vitals" for the doctor portal: the backup when a clinic has no nurse.
// Same endpoint and same checks as the nurse portal (POST /nurses/vitals/{checkin_id}); the server audits it as a doctor entry.
// Usage: openDoctorVitals(checkinId, patientName)
(function () {
  "use strict";
  var FIELDS = [
    ["Blood Pressure", "mmHg", "120/80"], ["Pulse", "bpm", ""], ["Temperature", "°F", ""], ["SpO2", "%", ""],
    ["Respiratory Rate", "/min", ""], ["Weight", "kg", ""], ["Height", "cm", ""], ["Blood Sugar (GRBS)", "mg/dL", ""],
  ];
  var activeId = null;

  function ensureModal() {
    if (document.getElementById("modal-doctor-vitals")) return;
    var rows = FIELDS.map(function (f, i) {
      return '<div style="display:flex;gap:8px;align-items:center;margin-bottom:8px">' +
        '<label style="flex:1;min-width:0;font-weight:600;color:var(--navy)">' + f[0] + '</label>' +
        '<input class="form-control" data-dv="' + i + '" placeholder="' + (f[2] || "Value") + '" style="flex:1;min-width:0" />' +
        '<span style="font-size:12px;color:var(--slate);width:44px;flex:0 0 44px">' + f[1] + '</span></div>';
    }).join("");
    var wrap = document.createElement("div");
    wrap.className = "modal-overlay";
    wrap.id = "modal-doctor-vitals";
    wrap.innerHTML =
      '<div class="modal" style="max-width:520px">' +
      '<div class="modal-header"><h2>Record Vitals</h2><button class="modal-close" onclick="closeDoctorVitals()">×</button></div>' +
      '<p style="color:var(--slate);font-size:13px;margin-bottom:16px" id="doctor-vitals-sub"></p>' + rows +
      '<div style="display:flex;gap:10px;justify-content:flex-end;margin-top:14px">' +
      '<button class="btn btn-outline" onclick="closeDoctorVitals()">Cancel</button>' +
      '<button class="btn btn-primary" id="btn-save-doctor-vitals" onclick="saveDoctorVitals()">Save Vitals</button></div></div>';
    document.body.appendChild(wrap);
  }

  window.openDoctorVitals = function (checkinId, patientName) {
    ensureModal();
    activeId = checkinId;
    document.getElementById("doctor-vitals-sub").textContent = patientName || "";
    document.querySelectorAll("#modal-doctor-vitals [data-dv]").forEach(function (i) { i.value = ""; });
    document.getElementById("modal-doctor-vitals").classList.add("open");
  };

  window.closeDoctorVitals = function () {
    var m = document.getElementById("modal-doctor-vitals");
    if (m) m.classList.remove("open");
    activeId = null;
  };

  window.saveDoctorVitals = async function () {
    var data = {};
    document.querySelectorAll("#modal-doctor-vitals [data-dv]").forEach(function (input) {
      var f = FIELDS[Number(input.getAttribute("data-dv"))];
      var v = input.value.trim();
      if (!v) return;
      data[f[0]] = v.indexOf(f[1]) >= 0 ? v : v + " " + f[1];
    });
    if (!Object.keys(data).length) { toast("Enter at least one vitals value.", "error"); return; }
    var btn = document.getElementById("btn-save-doctor-vitals");
    btn.disabled = true;
    btn.innerHTML = '<span class="spinner"></span>';
    try {
      await api("POST", "/nurses/vitals/" + activeId, { data: data });
      toast("Vitals recorded.", "success");
      window.closeDoctorVitals();
      if (typeof loadQueue === "function") loadQueue(true);
    } catch (e) {
      toast(e.message, "error");
    } finally {
      btn.disabled = false;
      btn.innerHTML = "Save Vitals";
    }
  };
})();