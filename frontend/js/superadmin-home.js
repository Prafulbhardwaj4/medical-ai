/* ScribeKare Super Admin: Overview home ("Needs attention", KPI tiles, renewals, AI usage,
   waiting requests, activity feed, unread notifications) and the Activity page.
   One aggregated call: GET /admin/sa/overview. Activity: GET /admin/sa/activity.
   No patient data exists in these responses. All text goes in through text nodes. */
(function () {
  'use strict';
  var SA = window.SA;
  if (!SA) return;
  var h = SA.h, a = SA.a, hospLink = SA.hospLink, fmtDate = SA.fmtDate, fmtDateTime = SA.fmtDateTime, inr = SA.inr;
  var ATTENTION_PREVIEW = 8;
  var homeSeq = 0, actSeq = 0, homeTimer = null, hospitalsCache = null;

  function tierName(t) { return (typeof tierLabel === 'function') ? tierLabel(t) : t; }
  function actionText(s) { s = String(s || '').replace(/_/g, ' '); return s.charAt(0).toUpperCase() + s.slice(1); }
  function btn(label, cls, fn) { var b = h('button', cls, label); b.type = 'button'; b.addEventListener('click', fn); return b; }
  function card(title, badge, extra) {
    var head = h('div', 'card-header', [h('h2', null, title)]);
    if (badge !== null && badge !== undefined) head.append(h('span', 'badge ' + (badge ? 'badge-red' : 'badge-grey'), String(badge)));
    var c = h('section', 'card sa-card', [head]);
    if (extra) c.append(extra);
    return c;
  }
  function empty(text) { return h('div', 'sa-empty', text); }

  function targetHref(it) {
    var t = it.target_type, id = it.target_id;
    if (t === 'hospital' && id) return '#/hospital/' + Number(id);
    if (t === 'doctor' && it.hospital_id) return '#/hospital/' + Number(it.hospital_id) + '/staff';
    if (t === 'hospital_lead' && id) return '#/hospital-leads?id=' + Number(id);
    if (t === 'upgrade_request' && id) return '#/upgrade-requests?id=' + Number(id);
    if (t === 'plan_inquiry' && id) return '#/plan-inquiries?id=' + Number(id);
    return it.hospital_id ? '#/hospital/' + Number(it.hospital_id) + '/activity' : null;
  }
  function targetNode(it) {
    var label = it.target_label || String(it.target_type || '').replace(/_/g, ' ');
    var href = targetHref(it);
    return href ? a(href, 'sa-link', label) : document.createTextNode(label);
  }

  // ---------------------------------------------------------------- Activity page
  async function getHospitals() {
    if (hospitalsCache) return hospitalsCache;
    var src = (typeof allHospitalsCache !== 'undefined' && allHospitalsCache && allHospitalsCache.length) ? allHospitalsCache : null;
    try { if (!src) src = await api('GET', '/admin/hospitals-list', null, false, true); } catch (e) { src = []; }
    hospitalsCache = (src || []).map(function (x) { return { id: x.id, name: x.name }; })
      .sort(function (p, q) { return String(p.name).localeCompare(String(q.name)); });
    return hospitalsCache;
  }

  async function loadActivity() {
    var root = document.getElementById('section-activity');
    if (!root) return;
    var my = ++actSeq;
    var p = SA.parse();
    var hospitalId = parseInt(p.params.get('hospital'), 10) || 0;
    var page = Math.max(1, parseInt(p.params.get('page'), 10) || 1);
    var auditId = parseInt(p.params.get('audit'), 10) || 0;   // ?audit=<id> shows exactly one entry (linked from a payment)
    function link(hid, pg) {
      var q = [];
      if (hid) q.push('hospital=' + hid);
      if (pg > 1) q.push('page=' + pg);
      return '#/activity' + (q.length ? '?' + q.join('&') : '');
    }

    root.textContent = '';
    root.append(h('div', 'page-header', [h('h1', null, 'Activity'), h('p', null, 'Important actions across hospitals: who did what, and when (IST).')]));
    var filters = h('div', 'sa-filters');
    var sel = h('select', 'form-control');
    sel.setAttribute('aria-label', 'Filter by hospital');
    sel.style.width = 'auto';
    sel.append(new Option('All hospitals', ''));
    filters.append(sel);
    if (auditId) filters.append(h('span', 'sa-row-sub', 'Showing one entry.'), a(link(hospitalId, 1), 'btn btn-outline btn-sm', 'Show all entries'));
    root.append(filters);
    var body = h('div');
    body.append(SA.skeleton(6));
    root.append(body);

    getHospitals().then(function (list) {
      if (my !== actSeq) return;
      list.forEach(function (x) { sel.append(new Option(x.name, String(x.id))); });
      sel.value = hospitalId ? String(hospitalId) : '';
    });
    sel.addEventListener('change', function () { SA.go(link(parseInt(sel.value, 10) || 0, 1)); });

    try {
      var d = await api('GET', '/admin/sa/activity?page=' + page + '&page_size=25' + (hospitalId ? '&hospital_id=' + hospitalId : '') + (auditId ? '&audit_id=' + auditId : ''), null, false, true);
      if (my !== actSeq) return;
      body.textContent = '';
      if (!d.items.length) { body.append(empty('No activity found.')); return; }
      var table = h('table', 'sa-table');
      table.append(h('thead', null, [h('tr', null, ['When (IST)', 'Who', 'Action', 'Target', 'Hospital'].map(function (t) { return h('th', null, t); }))]));
      var tb = h('tbody');
      d.items.forEach(function (it) {
        tb.append(h('tr', null, [
          h('td', null, fmtDateTime(it.created_at)),
          h('td', null, [it.actor_name, h('div', 'sa-row-sub', it.actor_role)]),
          h('td', null, [actionText(it.action), it.details ? h('div', 'sa-row-sub', it.details) : null]),
          h('td', null, [targetNode(it)]),
          h('td', null, [it.hospital_id ? hospLink(it.hospital_id, it.hospital_name) : '-'])
        ]));
      });
      table.append(tb);
      body.append(h('div', 'sa-table-scroll', [h('div', 'table-wrap', [table])]));
      var from = (d.page - 1) * d.page_size + 1, to = from + d.items.length - 1;
      var prev = d.page > 1 ? a(link(hospitalId, d.page - 1), 'btn btn-outline btn-sm', 'Previous') : h('span');
      var next = d.has_more ? a(link(hospitalId, d.page + 1), 'btn btn-outline btn-sm', 'Next') : h('span');
      body.append(h('div', 'sa-pager', [prev, h('span', null, from + '\u2013' + to + ' of ' + d.total), next]));
    } catch (e) {
      if (my !== actSeq) return;
      body.textContent = '';
      body.append(SA.errorBox(e.message || 'Could not load activity.', loadActivity));
    }
  }

  SA.targetNode = targetNode;
  SA.actionText = actionText;
  SA.activity = { load: loadActivity };
})();