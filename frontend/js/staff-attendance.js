// Shared "Today's Status" attendance card for every staff role (doctor, nurse, assistant, receptionist,
// lab, pharmacy, radiology). One file draws the card and runs the status flow, so the size, colours and
// position are the same on every page. Include it after js/api.js.
//
// Page markup:   <div id="staff-attendance"></div>
// Page script:   const att = StaffAttendance.mount("staff-attendance", { prefix: "lab" });
//
// A page keeps its own extras by putting them inside the mount <div> with a data-slot attribute:
//   status-extra  - under the status badge          before-line  - first in the buttons column
//   after-line    - after the off-duty time line    middle       - after the Mark Present button
//   below         - full-width row under the card
// Options:
//   prefix        element ids become <prefix>-attendance-badge, <prefix>-btn-present, <prefix>-btn-break,
//                 <prefix>-btn-offduty, <prefix>-off-duty-time-line, <prefix>-attendance-card
//   ids           optional overrides {card, badge, present, break, offduty, line}
//   prepare(status, alreadyActive) -> {room_id, extra} | null   what to send (null cancels); the default asks for
//                 the expected off-duty time when a person starts their day
//   onRender(status)   after the badge and buttons are drawn
//   onLoad(data)       after load() read /doctors/attendance/my-status
//   afterMark(status, ctx)   after the status was saved; ctx = {alreadyActive, wasSame, sent}
//   toastWhenSame      text to toast when the status did not change (default: no toast); "label" repeats the label
(function () {
  const LABELS = { present: "Marked present.", on_break: "On break.", off_duty: "Marked off duty.", away_emergency: "Back in cabin." };
  const VIEW = {
    present: { cls: "badge-green", text: "Present", present: null, brk: true, off: true },
    on_break: { cls: "badge-amber", text: "On Break", present: "Resume", brk: false, off: true },
    off_duty: { cls: "badge-red", text: "Off Duty", present: "Mark Present", brk: false, off: false },
    away_emergency: { cls: "badge-red", text: "Away \u2014 Emergency", present: "Back In Cabin", brk: false, off: false },
    not_marked: { cls: "badge-grey", text: "Not marked", present: "Mark Present", brk: false, off: false },
  };

  function mount(mountId, opts) {
    opts = opts || {};
    const host = document.getElementById(mountId);
    if (!host) return null;
    const p = opts.prefix || host.dataset.prefix || "staff";
    const ids = Object.assign({
      card: p + "-attendance-card", badge: p + "-attendance-badge", present: p + "-btn-present",
      break: p + "-btn-break", offduty: p + "-btn-offduty", line: p + "-off-duty-time-line",
    }, opts.ids || {});

    const slots = {};
    Array.from(host.children).forEach((el) => { if (el.dataset && el.dataset.slot) slots[el.dataset.slot] = el; });
    host.innerHTML = `
      <div class="card att-card" id="${ids.card}">
        <div class="card-header"><h2>Today's Status</h2></div>
        <div class="staff-att-status"><span class="badge badge-grey" id="${ids.badge}">Not marked</span><span data-into="status-extra" style="display:contents"></span></div>
        <div class="staff-att-actions" id="${p}-attendance-btns">
          <span data-into="before-line" style="display:contents"></span>
          <div id="${ids.line}" style="display:none;font-size:13px;color:var(--slate)"></div>
          <span data-into="after-line" style="display:contents"></span>
          <button type="button" class="btn btn-primary" id="${ids.present}">Mark Present</button>
          <span data-into="middle" style="display:contents"></span>
          <button type="button" class="btn btn-outline" id="${ids.break}" style="display:none">On Break</button>
          <button type="button" class="btn btn-outline" id="${ids.offduty}" style="display:none;color:var(--danger);border-color:var(--danger)">Off Duty</button>
        </div>
        <span data-into="below" style="display:contents"></span>
      </div>`;
    Object.keys(slots).forEach((name) => {
      const target = host.querySelector(`[data-into="${name}"]`);
      if (target) { while (slots[name].firstChild) target.appendChild(slots[name].firstChild); }
    });

    const $ = (id) => document.getElementById(id);
    const state = { status: "not_marked" };

    function render(status) {
      const v = VIEW[status] || VIEW.not_marked;
      state.status = status;
      const badge = $(ids.badge), bp = $(ids.present), bb = $(ids.break), bo = $(ids.offduty);
      badge.className = "badge " + v.cls;
      badge.textContent = v.text;
      bp.style.display = v.present === null ? "none" : "";
      if (v.present) bp.textContent = v.present;
      bb.style.display = v.brk ? "" : "none";
      bo.style.display = v.off ? "" : "none";
      $(ids.line).style.display = (status === "present" || status === "on_break") ? "" : "none";
      if (opts.onRender) opts.onRender(status);
    }

    function showOffDutyLine(iso) { renderOffDutyTimeLine(ids.line, iso); }

    async function load() {
      try {
        const data = await api("GET", "/doctors/attendance/my-status");
        render(data.status);
        showOffDutyLine(data.expected_off_duty_at);
        if (opts.onLoad) await opts.onLoad(data);
        return data;
      } catch (e) { return null; }
    }

    async function defaultPrepare(status, alreadyActive) {
      if (status === "present" && !alreadyActive) {
        const expected_off_duty_at = await openOffDutyTimeModal();
        if (!expected_off_duty_at) return null;
        return { room_id: null, extra: { expected_off_duty_at } };
      }
      return { room_id: null, extra: {} };
    }

    async function mark(status) {
      try {
        const wasSame = state.status === status;
        const alreadyActive = state.status === "present" || state.status === "on_break";
        const sent = await (opts.prepare || defaultPrepare)(status, alreadyActive);
        if (!sent) return;
        await markAttendanceCommon(status, sent.room_id == null ? null : sent.room_id, sent.extra || {}, alreadyActive);
        render(status);
        if (status === "present" || status === "on_break") {
          try {
            const s = await api("GET", "/doctors/attendance/my-status", null, false, true);
            showOffDutyLine(s.expected_off_duty_at);
          } catch (e) { }
        }
        if (!wasSame) toast(LABELS[status] || "Status updated.", "success");
        else if (opts.toastWhenSame) toast(opts.toastWhenSame === "label" ? (LABELS[status] || "Status updated.") : opts.toastWhenSame, "success");
        if (opts.afterMark) await opts.afterMark(status, { alreadyActive, wasSame, sent });
      } catch (e) { toast(e.message, "error"); }
    }

    $(ids.present).addEventListener("click", () => mark("present"));
    $(ids.break).addEventListener("click", () => mark("on_break"));
    $(ids.offduty).addEventListener("click", () => mark("off_duty"));
    render("not_marked");

    return {
      load, mark, render, showOffDutyLine,
      get status() { return state.status; },
      isPresent() { return state.status === "present" || state.status === "on_break"; },
    };
  }

  window.StaffAttendance = { mount };
})();