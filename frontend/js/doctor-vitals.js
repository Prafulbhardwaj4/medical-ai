// Shared wide "Vitals" modal. Usage: openDoctorVitals(checkinId, patientName, existingData, onSaved)
(function () {
  "use strict";
  var FIELDS = [
    ["Blood Pressure", "mmHg"], ["Pulse", "bpm", 30, 220], ["Temperature", "°F", 90, 110], ["SpO2", "%", 50, 100],
    ["Respiratory Rate", "/min", 8, 60], ["Weight", "kg", 1, 300], ["Height", "cm", 30, 250], ["Blood Sugar (GRBS)", "mg/dL", 20, 600],
  ];
  var activeId = null, afterSave = null;

  function warn(input) {
    var i = input.getAttribute("data-dv");
    if (i === null) return;
    var f = FIELDS[Number(i)], v = input.value.trim(), msg = "";
    if (v && f[0] === "Blood Pressure") {
      var bp = v.match(/^(\d{2,3})\/(\d{2,3})$/);
      if (!bp) msg = "Enter like 120/80";
      else if (bp[1] < 60 || bp[1] > 260 || bp[2] < 30 || bp[2] > 160) msg = "Outside the usual range, please double-check";
    } else if (v) {
      if (!/^\d+(\.\d+)?$/.test(v)) msg = "Numbers only";
      else if (+v < f[2] || +v > f[3]) msg = "Outside the usual " + f[2] + "–" + f[3] + " range, please double-check";
    }
    input.closest("[data-cell]").querySelector("[data-warn]").textContent = msg;
  }

  window.addVitalsExtra = function (label, value, unit) {
    var row = document.createElement("div");
    row.style.cssText = "display:flex;gap:8px;margin-top:10px";
    row.innerHTML = '<input class="form-control" placeholder="Field" style="flex:2;min-width:0" />' +
      '<input class="form-control" placeholder="Value" style="flex:1;min-width:0" />' +
      '<input class="form-control" placeholder="Unit (required)" style="flex:1;min-width:0" />';
    row.children[0].value = label || "";
    row.children[1].value = value || "";
    row.children[2].value = unit || "";
    var x = document.createElement("button");
    x.type = "button"; x.className = "btn btn-outline btn-sm"; x.textContent = "✕";
    x.onclick = function () { row.remove(); };
    row.appendChild(x);
    document.getElementById("vitals-extra").appendChild(row);
    return row;
  };

  function addVitalCell(name, unit, value) {
    var cell = document.createElement("div");
    cell.setAttribute("data-extra", name);
    cell.setAttribute("data-unit", unit);
    cell.innerHTML = '<label class="form-label"></label><div style="display:flex;gap:8px;align-items:center">' +
      '<input class="form-control" style="flex:1;min-width:0" /><span style="font-size:12px;color:var(--slate);flex:0 0 44px"></span></div>';
    cell.querySelector("label").textContent = name;
    cell.querySelector("span").textContent = unit;
    cell.querySelector("input").value = value || "";
    var x = document.createElement("a");
    x.textContent = " ✕"; x.style.cursor = "pointer";
    x.onclick = function () { cell.remove(); };
    cell.querySelector("label").appendChild(x);
    document.getElementById("vitals-grid").appendChild(cell);
    return cell;
  }

  var COMMON = [
    ["Body Mass Index (BMI)", "kg/m²"], ["Pain Score", "/10"], ["Fasting Blood Sugar (FBS)", "mg/dL"], ["Post-Prandial Blood Sugar (PPBS)", "mg/dL"],
    ["HbA1c", "%"], ["Haemoglobin", "g/dL"], ["Head Circumference", "cm"], ["Waist Circumference", "cm"], ["Hip Circumference", "cm"],
    ["Birth Weight", "kg"], ["Fetal Heart Rate", "bpm"], ["Fundal Height", "cm"], ["Peak Expiratory Flow Rate (PEFR)", "L/min"]
  ];
  var CATALOG = COMMON;

  function renderVitalSearch() {
    var words = document.getElementById("vital-search-input").value.toLowerCase().split(/\s+/).filter(Boolean);
    var used = Array.prototype.map.call(document.querySelectorAll("#vitals-grid [data-extra]"), function (r) { return r.getAttribute("data-extra"); });
    var list = document.getElementById("vital-search-list");
    list.textContent = "";
    CATALOG.filter(function (c) {
      return used.indexOf(c[0]) < 0 && words.every(function (w) { return c[0].toLowerCase().indexOf(w) >= 0; });
    }).forEach(function (c) {
      var b = document.createElement("button");
      b.type = "button";
      b.className = "btn btn-outline";
      b.style.cssText = "display:block;width:100%;text-align:left;margin-top:6px";
      b.textContent = c[0] + " (" + c[1] + ")";
      b.onclick = function () {
        document.getElementById("modal-vital-search").classList.remove("open");
        addVitalCell(c[0], c[1]).querySelector("input").focus();
      };
      list.appendChild(b);
    });
    if (!list.children.length) list.textContent = "No match. Use + Add Field.";
  }

  window.openVitalSearch = function () {
    var wrap = document.getElementById("modal-vital-search");
    if (!wrap) {
      wrap = document.createElement("div");
      wrap.className = "modal-overlay";
      wrap.id = "modal-vital-search";
      wrap.innerHTML = '<div class="modal" style="width:96vw;max-width:480px;max-height:80vh;overflow:auto">' +
        '<div class="modal-header"><h2>Search Vitals</h2><button class="modal-close">×</button></div>' +
        '<input class="form-control" id="vital-search-input" placeholder="Type a vital name" autocomplete="off" />' +
        '<div id="vital-search-list"></div></div>';
      wrap.querySelector(".modal-close").onclick = function () { wrap.classList.remove("open"); };
      document.body.appendChild(wrap);
      wrap.querySelector("input").addEventListener("input", renderVitalSearch);
    }
    var input = document.getElementById("vital-search-input");
    input.value = "";
    renderVitalSearch();
    wrap.classList.add("open");
    input.focus();
  };

  function ensureModal() {
    if (document.getElementById("modal-doctor-vitals")) return;
    var cells = FIELDS.map(function (f, i) {
      return '<div data-cell><label class="form-label">' + f[0] + '</label><div style="display:flex;gap:8px;align-items:center">' +
        '<input class="form-control" data-dv="' + i + '" style="flex:1;min-width:0" />' +
        '<span style="font-size:12px;color:var(--slate);flex:0 0 44px">' + f[1] + '</span></div>' +
        '<div data-warn style="font-size:12px;color:var(--danger)"></div></div>';
    }).join("");
    var wrap = document.createElement("div");
    wrap.className = "modal-overlay";
    wrap.id = "modal-doctor-vitals";
    wrap.innerHTML =
      '<div class="modal" style="width:96vw;max-width:960px">' +
      '<div class="modal-header"><h2>Vitals</h2><div style="display:flex;gap:10px;align-items:center;margin-left:auto">' +
      '<button type="button" class="btn btn-outline btn-sm" onclick="openVitalSearch()">🔍 Search Vitals</button>' +
      '<button type="button" class="btn btn-outline btn-sm" onclick="addVitalsExtra()">+ Add Field</button>' +
      '<button class="modal-close" onclick="closeDoctorVitals()">×</button></div></div>' +
      '<p style="color:var(--slate);font-size:13px;margin-bottom:16px" id="doctor-vitals-sub"></p>' +
      '<div id="vitals-grid" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:18px">' + cells + '</div>' +
      '<div id="vitals-extra"></div>' +
      '<div style="display:flex;gap:10px;justify-content:flex-end;margin-top:20px">' +
      '<button class="btn btn-outline" onclick="closeDoctorVitals()">Cancel</button>' +
      '<button class="btn btn-primary" id="btn-save-doctor-vitals" onclick="saveDoctorVitals()">Save Vitals</button></div></div>';
    wrap.addEventListener("input", function (e) { warn(e.target); });
    document.body.appendChild(wrap);
  }

  window.openDoctorVitals = function (checkinId, patientName, existing, onSaved) {
    ensureModal();
    activeId = checkinId;
    afterSave = onSaved || null;
    document.getElementById("doctor-vitals-sub").textContent = patientName || "";
    document.querySelectorAll("#modal-doctor-vitals [data-dv]").forEach(function (input) {
      var f = FIELDS[Number(input.getAttribute("data-dv"))];
      input.value = String((existing || {})[f[0]] || "").replace(f[1], "").trim();
      warn(input);
    });
    document.getElementById("vitals-extra").innerHTML = "";
    document.querySelectorAll("#vitals-grid [data-extra]").forEach(function (c) { c.remove(); });
    Object.keys(existing || {}).forEach(function (label) {
      if (FIELDS.some(function (f) { return f[0] === label; })) return;
      var text = String(existing[label]), cut = text.lastIndexOf(" ");
      var known = COMMON.filter(function (c) { return c[0] === label; })[0];
      if (known) addVitalCell(label, known[1], cut > 0 ? text.slice(0, cut) : text);
      else window.addVitalsExtra(label, cut > 0 ? text.slice(0, cut) : text, cut > 0 ? text.slice(cut + 1) : "");
    });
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
      if (v) data[f[0]] = v.indexOf(f[1]) >= 0 ? v : v + " " + f[1];
    });
    var incomplete = false;
    document.querySelectorAll("#vitals-grid [data-extra]").forEach(function (c) {
      var v = c.querySelector("input").value.trim();
      if (v) data[c.getAttribute("data-extra")] = v + " " + c.getAttribute("data-unit");
    });
    document.querySelectorAll("#vitals-extra > div").forEach(function (row) {
      var label = row.children[0].value.trim(), v = row.children[1].value.trim(), unit = row.children[2].value.trim();
      if (!v) return;
      if (!label || !unit) { incomplete = true; return; }
      data[label] = v + " " + unit;
    });
    if (incomplete) { toast("Each added vital needs a name and a unit.", "error"); return; }
    if (!Object.keys(data).length) { toast("Enter at least one vitals value.", "error"); return; }
    var btn = document.getElementById("btn-save-doctor-vitals");
    btn.disabled = true;
    try {
      await api("POST", "/nurses/vitals/" + activeId, { data: data });
      toast("Vitals saved.", "success");
      window.closeDoctorVitals();
      if (afterSave) await afterSave();
      else if (typeof loadQueue === "function") loadQueue(true);
    } catch (e) {
      toast(e.message, "error");
    } finally {
      btn.disabled = false;
    }
  };
})();