/* ScribeKare Super Admin: Hospitals home, the hospital page (plan, credits, usage charts, staff, bills),
   Create / Renew / Change plan / Extend / Add Admin / Add Staff / Top-up modals, Company & GST, Platform analytics.
   Loaded after superadmin-shell.js. Every database value is written with textContent or text nodes, never as HTML.
   Endpoints: /admin/sa/hospitals/*  /admin/sa/billing/*  /credits/hospitals/*  /admin/sa/hospital/{id}/staff|notes */
(function () {
  'use strict';
  var SA = window.SA;
  if (!SA) return;
  var h = SA.h, a = SA.a, fmtDate = SA.fmtDate, inr = SA.inr, skeleton = SA.skeleton, errorBox = SA.errorBox;

  var TYPE = { clinic: 'Clinic', nursing_home: 'Nursing Home', hospital: 'Hospital' };
  var STATUS = {
    active: ['Active', 'badge-green'], trial: ['Free trial', 'badge-amber'], deactivated: ['Deactivated', 'badge-red'],
    grace: ['Plan ended, in grace', 'badge-red'], not_started: ['Starts later', 'badge-grey']
  };
  var STATES = ['Andaman and Nicobar Islands', 'Andhra Pradesh', 'Arunachal Pradesh', 'Assam', 'Bihar', 'Chandigarh', 'Chhattisgarh',
    'Dadra and Nagar Haveli and Daman and Diu', 'Delhi', 'Goa', 'Gujarat', 'Haryana', 'Himachal Pradesh', 'Jammu and Kashmir', 'Jharkhand',
    'Karnataka', 'Kerala', 'Ladakh', 'Lakshadweep', 'Madhya Pradesh', 'Maharashtra', 'Manipur', 'Meghalaya', 'Mizoram', 'Nagaland', 'Odisha',
    'Puducherry', 'Punjab', 'Rajasthan', 'Sikkim', 'Tamil Nadu', 'Telangana', 'Tripura', 'Uttar Pradesh', 'Uttarakhand', 'West Bengal'];
  var ROLE_LABEL = { doctor: 'Doctor', receptionist: 'Receptionist', nurse: 'Nurse', lab: 'Lab', pharmacy: 'Pharmacy', assistant: 'Assistant', admin: 'Admin' };
  var FEATURE_LABEL = {
    receptionist_portal: 'Receptionist portal', doctor_portal: 'Doctor portal', nurse_portal: 'Nurse portal', whatsapp: 'WhatsApp messages',
    patient_portal: 'Patient portal', clinic_analytics: 'Clinic analytics', staff_attendance: 'Staff attendance', lab: 'Lab portal',
    pharmacy: 'Pharmacy portal', staff_chat: 'Staff chat (text)', ipd: 'IPD / admissions', assistant_portal: 'Assistant portal',
    referral: 'Referral to another hospital', templates: 'Pre-filled templates', discharge_whatsapp: 'Discharge WhatsApp message',
    radiology_soon: 'Radiology (coming soon)', maternity_soon: 'Maternity (coming soon)', ot_soon: 'OT / surgery (coming soon)',
    bloodbank_soon: 'Blood bank (coming soon)', setup_support: 'Setup support', scribe_dictation: 'AI scribe: Dictation', scribe_consultation: 'AI scribe: Consultation'
  };
  var DOC_KIND = { bill_of_supply: 'Bill of Supply', tax_invoice: 'Tax Invoice', credit_note: 'Credit Note' };
  var charts = [];
  var catalogCache = null;

  // ---------------------------------------------------------------- small helpers
  function btn(label, cls, fn) { var b = h('button', cls, label); b.type = 'button'; b.addEventListener('click', fn); return b; }
  function badge(text, cls) { return h('span', 'badge ' + cls, text); }
  function empty(t) { return h('div', 'sa-empty', t); }
  function note(t) { return h('div', 'sa-row-sub', t); }
  function say(msg, kind) { if (typeof toast === 'function') toast(msg, kind || 'success'); }
  function num(n) { return Number(n || 0).toLocaleString('en-IN'); }
  function credits(n) { return n === null || n === undefined ? '-' : (Math.round(n * 2) / 2).toLocaleString('en-IN'); }
  function today() { return istDateStr(); }
  function dateOnly(iso) { return iso ? String(iso).slice(0, 10) : ''; }
  function killCharts() { charts.forEach(function (c) { try { c.destroy(); } catch (e) { /* already gone */ } }); charts = []; }
  function card(title, right, kids) {
    var head = h('div', 'card-header', [h('h2', null, title)]);
    if (right) head.append(right);
    var c = h('section', 'card sa-card', [head]);
    (Array.isArray(kids) ? kids : [kids]).forEach(function (k) { if (k) c.append(k); });
    return c;
  }
  function kpi(label, value, sub, href) {
    var kids = [h('div', 'sa-kpi-label', label), h('div', 'sa-kpi-value', String(value)), h('div', 'sa-kpi-sub', sub || '')];
    return href ? a(href, 'sa-kpi', kids) : h('div', 'sa-kpi', kids);
  }
  function table(heads, rows) {
    var t = h('table', 'sa-table'), tr = h('tr');
    heads.forEach(function (x) { tr.append(h('th', null, x)); });
    t.append(h('thead', null, [tr]));
    var tb = h('tbody');
    rows.forEach(function (r) { tb.append(r); });
    t.append(tb);
    return h('div', 'sa-table-scroll', [t]);
  }
  function tr(cells) { var r = h('tr'); cells.forEach(function (c) { r.append(h('td', null, c)); }); return r; }

  // form bits
  function field(label, control, hint) { return h('div', 'form-group', [h('label', null, label), control, hint ? note(hint) : null]); }
  function input(type, value, ph) { var i = h('input', 'form-control'); i.type = type; if (value !== undefined && value !== null) i.value = value; if (ph) i.placeholder = ph; return i; }
  function select(opts, value) {
    var s = h('select', 'form-control');
    opts.forEach(function (o) { s.append(new Option(o[1], o[0])); });
    if (value !== undefined && value !== null) s.value = value;
    return s;
  }
  function formRow() { return h('div', 'form-row', Array.prototype.slice.call(arguments)); }

  function modal(title, content, actions) {
    var overlay = h('div', 'modal-overlay open'), box = h('div', 'modal');
    box.style.maxWidth = '560px';
    var x = h('button', 'modal-close', '\u00D7'); x.type = 'button';
    var err = h('div', 'err-msg'), foot = h('div');
    foot.style.cssText = 'display:flex;gap:12px;margin-top:14px';
    box.append(h('div', 'modal-header', [h('h2', null, title), x]), content, err, foot);
    overlay.append(box);
    document.body.append(overlay);
    function close() { overlay.remove(); }
    x.addEventListener('click', close);
    overlay.addEventListener('mousedown', function (e) { if (e.target === overlay) close(); });
    actions.forEach(function (act) {
      var b = btn(act.label, act.cls || 'btn btn-primary', async function () {
        if (act.cancel) { close(); return; }
        err.textContent = ''; b.disabled = true;
        try { await act.run(close); } catch (e) { err.textContent = (e && e.message) || 'Something went wrong.'; } finally { b.disabled = false; }
      });
      b.style.flex = '1';
      foot.append(b);
    });
    return { close: close, err: err, box: box };
  }
  var CANCEL = { label: 'Cancel', cls: 'btn btn-outline', cancel: true };

  function secretModal(title, intro, secret) {
    var box = h('div', null, [note(intro)]);
    var code = h('div', null, secret);
    code.style.cssText = 'font-family:monospace;font-size:18px;font-weight:700;letter-spacing:1px;margin:14px 0;padding:12px;background:var(--smoke-mid);border-radius:var(--radius);text-align:center;user-select:all';
    box.append(code, note('Shown once. Share it with the person; they must change it the first time they sign in.'));
    modal(title, box, [{ label: 'Copy', cls: 'btn btn-outline', run: async function () { try { await navigator.clipboard.writeText(secret); say('Copied.'); } catch (e) { say('Select the text and copy it.', 'error'); } } },
      { label: 'Done', cancel: true }]);
  }

  async function catalog() { if (!catalogCache) catalogCache = await api('GET', '/admin/sa/hospitals/catalog'); return catalogCache; }
  function typeInfo(cat, ft) { return cat.filter(function (t) { return t.facility_type === ft; })[0]; }

  // plan / doctors / price pickers shared by Create, Renew and Change plan
  function planPicker(cat, start, opts) {
    var typeSel = select(cat.map(function (t) { return [t.facility_type, t.label]; }), start.facility_type);
    var planSel = select([], ''), docSel = select([], '');
    var price = opts && opts.price ? input('number', '', '0') : null;
    var priceYear = opts && opts.priceYear ? select([['1', 'Year 1 price'], ['2', 'Year 2 onwards price']], String(opts.priceYear)) : null;
    function fillPlans() {
      var t = typeInfo(cat, typeSel.value), keep = planSel.value || start.plan_code;
      planSel.textContent = '';
      t.plans.forEach(function (p) { planSel.append(new Option(p.name, p.code)); });
      planSel.value = t.plans.some(function (p) { return p.code === keep; }) ? keep : t.plans[0].code;
      fillDoctors();
    }
    function fillDoctors() {
      var t = typeInfo(cat, typeSel.value), p = t.plans.filter(function (x) { return x.code === planSel.value; })[0];
      var keep = docSel.value || String(start.doctors || '');
      docSel.textContent = '';
      p.variants.forEach(function (v) { docSel.append(new Option(v.doctors + (v.doctors === t.included_doctors ? ' (included)' : ' (one extra)'), String(v.doctors))); });
      docSel.value = p.variants.some(function (v) { return String(v.doctors) === keep; }) ? keep : String(p.variants[0].doctors);
      fillPrice();
    }
    function variant() {
      var t = typeInfo(cat, typeSel.value), p = t.plans.filter(function (x) { return x.code === planSel.value; })[0];
      return { plan: p, v: p.variants.filter(function (x) { return String(x.doctors) === docSel.value; })[0], type: t };
    }
    function fillPrice() {
      if (!price) return;
      var cur = variant().v, y = priceYear ? priceYear.value : '1';
      price.value = y === '2' ? cur.price_year2 : cur.price_year1;
    }
    typeSel.addEventListener('change', fillPlans);
    planSel.addEventListener('change', fillDoctors);
    docSel.addEventListener('change', fillPrice);
    if (priceYear) priceYear.addEventListener('change', fillPrice);
    fillPlans();
    return { typeSel: typeSel, planSel: planSel, docSel: docSel, price: price, priceYear: priceYear, variant: variant };
  }
  function paymentFields(box) {
    var mode = select([['bank_transfer', 'Bank transfer'], ['upi', 'UPI'], ['cheque', 'Cheque'], ['cash', 'Cash'], ['other', 'Other']], 'bank_transfer');
    var ref = input('text', '', 'Bank reference / UTR');
    var paid = input('date', today());
    box.append(formRow(field('Payment mode', mode), field('Payment date', paid)), field('Reference', ref));
    return { mode: mode, ref: ref, paid: paid };
  }

  // ---------------------------------------------------------------- Hospitals home
  var homeSeq = 0, allRows = [], hf = { q: '', type: '', status: '', plan: '', page: 1 }, PAGE = 25;

  function readFilters() {
    var p = SA.parse().params;
    hf.q = p.get('q') || ''; hf.type = p.get('type') || ''; hf.status = p.get('status') || ''; hf.plan = p.get('plan') || ''; hf.page = 1;
  }
  function filterHash() {
    var q = new URLSearchParams();
    ['q', 'type', 'status', 'plan'].forEach(function (k) { if (hf[k]) q.set(k, hf[k]); });
    return '#/home' + (q.toString() ? '?' + q.toString() : '');
  }

  function loadHome() {
    var root = document.getElementById('section-home');
    if (!root) return;
    readFilters();
    var seq = ++homeSeq;
    if (!root.firstChild) { root.append(skeleton(6)); }
    Promise.all([api('GET', '/admin/sa/hospitals', null, false, true), api('GET', '/admin/sa/hospitals/warnings', null, false, true)])
      .then(function (res) { if (seq === homeSeq) renderHome(root, res[0], res[1]); })
      .catch(function (e) { if (seq !== homeSeq) return; root.textContent = ''; root.append(errorBox(e.message || 'Could not load hospitals.', loadHome)); });
  }

  function renderHome(root, list, warn) {
    allRows = list.items;
    var c = list.counts || {};
    var total = allRows.length, trials = c.trial || 0, off = c.deactivated || 0;
    root.textContent = '';
    root.append(h('div', 'sa-head', [
      h('div', null, [h('h1', null, 'Hospitals'), h('p', 'sa-row-sub', 'Every clinic, nursing home and hospital on ScribeKare.')]),
      btn('+ Add Hospital', 'btn btn-primary', function () { openCreate(); })
    ]));
    var kp = h('div', 'sa-kpis');
    kp.append(kpi('All hospitals', total, 'across the three types', '#/home'),
      kpi('Active', total - trials - off, 'paid plans running', '#/home?status=active'),
      kpi('Free trials', trials, '7 days, up to 1,000 credits', '#/home?status=trial'),
      kpi('Deactivated', off, 'sign-in blocked', '#/home?status=deactivated'));
    root.append(kp);

    var wl = h('div', 'sa-list');
    if (!warn.items.length) wl.append(empty('Nothing needs attention right now.'));
    warn.items.forEach(function (w) {
      var tags = h('div', 'sa-actions');
      w.issues.forEach(function (i) { tags.append(badge(i.text, i.severity === 'critical' ? 'badge-red' : i.severity === 'warning' ? 'badge-amber' : 'badge-grey')); });
      wl.append(h('div', 'sa-row', [h('div', 'sa-row-main', [h('div', 'sa-row-title', [SA.hospLink(w.id, w.name)]), h('div', 'sa-row-sub', (TYPE[w.facility_type] || '') + ' \u00B7 ' + w.code)]), tags]));
    });
    var wcard = card('Needs attention', warn.items.length ? badge(String(warn.items.length), 'badge-red') : null, wl);
    root.append(wcard);

    var typeSel = select([['', 'All types']].concat(Object.keys(TYPE).map(function (k) { return [k, TYPE[k]]; })), hf.type);
    var statusSel = select([['', 'All statuses'], ['active', 'Active'], ['trial', 'Free trial'], ['deactivated', 'Deactivated'], ['grace', 'In grace days'], ['not_started', 'Starts later']], hf.status);
    var plans = {};
    allRows.forEach(function (r) { if (r.plan_code) plans[r.plan_code] = r.plan_code.charAt(0).toUpperCase() + r.plan_code.slice(1); });
    var planSel = select([['', 'All plans']].concat(Object.keys(plans).sort().map(function (k) { return [k, plans[k]]; })), hf.plan);
    var q = input('search', hf.q, 'Search by name, code or city'); q.className = 'form-control sa-grow'; q.setAttribute('aria-label', 'Search hospitals');
    var body = h('div'), count = h('div', 'sa-row-sub');
    function repaint() { history.replaceState(null, '', filterHash()); paintTable(body, count); }
    q.addEventListener('input', function () { hf.q = q.value.trim(); hf.page = 1; repaint(); });
    [[typeSel, 'type'], [statusSel, 'status'], [planSel, 'plan']].forEach(function (p) { p[0].addEventListener('change', function () { hf[p[1]] = p[0].value; hf.page = 1; repaint(); }); });
    var clear = btn('Clear filters', 'btn btn-outline btn-sm', function () { SA.go('#/home'); });   // reloads the page with no filters, so the styled dropdowns reset too
    root.append(h('div', 'sa-filters', [q, typeSel, statusSel, planSel, clear]), count, body);
    paintTable(body, count);
  }

  function filtered() {
    var needle = hf.q.toLowerCase();
    return allRows.filter(function (r) {
      if (hf.type && r.facility_type !== hf.type) return false;
      if (hf.status && r.status !== hf.status) return false;
      if (hf.plan && r.plan_code !== hf.plan) return false;
      if (needle && [r.name, r.code, r.city, r.state].join(' ').toLowerCase().indexOf(needle) < 0) return false;
      return true;
    });
  }

  function paintTable(body, count) {
    var rows = filtered(), pages = Math.max(1, Math.ceil(rows.length / PAGE));
    hf.page = Math.min(hf.page, pages);
    count.textContent = rows.length + ' of ' + allRows.length + ' hospitals';
    body.textContent = '';
    if (!allRows.length) { body.append(empty('No hospitals yet. Press Add Hospital to create the first one.')); return; }
    if (!rows.length) { body.append(empty('No hospitals match these filters.')); return; }
    var trs = rows.slice((hf.page - 1) * PAGE, hf.page * PAGE).map(function (r) {
      var st = STATUS[r.status] || [r.status, 'badge-grey'];
      var status = h('div', 'sa-actions', [badge(st[0], st[1])]);
      if (r.is_trial && r.status !== 'trial') status.append(badge('Free trial', 'badge-amber'));
      var credit = r.scribe_mode === 'none' ? h('span', 'sa-row-sub', 'No scribe') : h('span', null, [credits(r.credits_left), r.low_credits ? ' ' : '', r.low_credits ? badge('Low', 'badge-red') : null]);
      var renew = r.renewal_date ? [fmtDate(r.renewal_date), h('div', 'sa-row-sub', r.days_left === null ? '' : (r.days_left >= 0 ? r.days_left + ' day(s) left' : 'ended'))] : '-';
      var row = tr([h('div', null, [SA.hospLink(r.id, r.name), h('div', 'sa-row-sub', r.code + ' \u00B7 ' + (r.city || ''))]), TYPE[r.facility_type] || r.facility_type,
        r.plan_name ? r.plan_name.replace(TYPE[r.facility_type] + ' ', '') : '-', status, r.doctors_active + ' / ' + r.doctors_allowed, credit, h('div', null, renew),
        r.rating === null ? '-' : '★'.repeat(Math.round(r.rating)) + '☆'.repeat(5 - Math.round(r.rating)) + ' (' + r.rating_count + ')']);
      row.style.cursor = 'pointer';
      row.addEventListener('click', function (e) { if (!e.target.closest('a')) SA.go('#/hospital/' + r.id); });
      return row;
    });
    body.append(table(['Hospital', 'Type', 'Plan', 'Status', 'Doctors', 'Credits left', 'Renewal', 'Rating'], trs));
    var pager = h('div', 'sa-pager');
    if (pages > 1) {
      pager.append(btn('Previous', 'btn btn-outline btn-sm', function () { hf.page = Math.max(1, hf.page - 1); paintTable(body, count); }), h('span', 'sa-row-sub', 'Page ' + hf.page + ' of ' + pages),
        btn('Next', 'btn btn-outline btn-sm', function () { hf.page = Math.min(pages, hf.page + 1); paintTable(body, count); }));
    }
    body.append(pager);
  }

  // ---------------------------------------------------------------- Create hospital
  async function openCreate(prefill) {
    var cat;
    try { cat = await catalog(); } catch (e) { say(e.message, 'error'); return; }
    prefill = prefill || {};
    var box = h('div');
    var trialBox = h('input'); trialBox.type = 'checkbox'; trialBox.checked = !!prefill.is_trial;
    var trialLabel = h('label', null, [trialBox, ' Free trial']); trialLabel.style.cssText = 'display:flex;gap:8px;align-items:center;font-weight:700;margin-bottom:10px;cursor:pointer';
    var name = input('text', prefill.name || '', 'Hospital name');
    var state = select([['', 'Select state']].concat(STATES.map(function (s) { return [s, s]; })), prefill.state || '');
    var city = input('text', prefill.city || '', 'City');
    var address = input('text', prefill.address || '', 'Address (optional)');
    var pick = planPicker(cat, { facility_type: prefill.facility_type || 'clinic' }, { price: true, priceYear: 1 });
    var start = input('date', today());
    var trialCredits = input('number', 1000); trialCredits.min = 1; trialCredits.max = 1000;
    var trialNote = h('div', null, [note('Free trial: the Dictation plan of this type for 7 days or until the credits run out. Then the hospital is deactivated.'), field('Trial credits (1 to 1,000)', trialCredits)]);
    var paidBox = h('div');
    paidBox.append(formRow(field('Plan', pick.planSel), field('Doctors', pick.docSel)), formRow(field('Plan start date', start, 'The plan year starts on this date.'), field('Amount (Rs, excluding GST)', pick.price)));
    var pay = paymentFields(paidBox);
    box.append(trialLabel, field('Hospital name', name), formRow(field('Type', pick.typeSel), field('State', state)), field('City', city), field('Address', address), trialNote, paidBox);
    function sync() { trialNote.style.display = trialBox.checked ? '' : 'none'; paidBox.style.display = trialBox.checked ? 'none' : ''; }
    trialBox.addEventListener('change', sync); sync();
    modal('Add Hospital', box, [{
      label: 'Create hospital', run: async function (close) {
        var body = { is_trial: trialBox.checked, trial_credits: trialBox.checked ? Number(trialCredits.value) : null, name: name.value.trim(), facility_type: pick.typeSel.value, state: state.value, city: city.value.trim(), address: address.value.trim() || null, lead_id: prefill.lead_id || null };
        if (!trialBox.checked) {
          Object.assign(body, { plan_code: pick.planSel.value, doctors: Number(pick.docSel.value), plan_start_date: start.value, amount: Number(pick.price.value), payment_mode: pay.mode.value, payment_reference: pay.ref.value.trim() || null, paid_on: pay.paid.value });
        }
        var r = await api('POST', '/admin/sa/hospitals', body);
        close();
        say('Hospital created: ' + r.code + (r.document ? ' \u00B7 ' + r.document.number : ''));
        SA.go('#/hospital/' + r.id);
      }
    }, CANCEL]);
  }
  window.openCreateHospital = openCreate;

  // ---------------------------------------------------------------- Hospital page
  var pageSeq = 0, current = null;

  function openPage(id, tab, quiet) {
    var root = document.getElementById('section-hospital');
    if (!root) return Promise.resolve();
    var seq = ++pageSeq;
    killCharts();
    if (!quiet) { root.textContent = ''; root.append(skeleton(8)); }
    return Promise.all([api('GET', '/admin/sa/hospitals/' + id, null, false, true), api('GET', '/admin/sa/hospital/' + id + '/staff', null, false, true)])
      .then(function (res) {
        if (seq !== pageSeq) return;
        current = { id: id, data: res[0], staff: res[1].items };
        killCharts();
        renderPage(root);
        if (SA.setCrumbs) SA.setCrumbs([{ label: 'Hospitals', href: '#/home' }, { label: current.data.info.name }]);
        if (tab) SA.openTab(tab);
      })
      .catch(function (e) { if (seq !== pageSeq) return; root.textContent = ''; root.append(errorBox(e.message || 'Could not load this hospital.', function () { openPage(id, tab); })); });
  }
  function reload() { return current ? openPage(current.id, null, true) : Promise.resolve(); }

  var SECTION_FOR_TAB = { info: 'sa-sec-info', overview: 'sa-sec-info', plan: 'sa-sec-plan', credits: 'sa-sec-credits', billing: 'sa-sec-credits', ai: 'sa-sec-credits',
    usage: 'sa-sec-usage', staff: 'sa-sec-staff', invoices: 'sa-sec-invoices', payments: 'sa-sec-invoices', notes: 'sa-sec-info' };
  SA.openTab = function (tab) {
    if (tab === 'activity' && current) { SA.go('#/activity?hospital=' + current.id); return; }
    var el = document.getElementById(SECTION_FOR_TAB[tab] || '');
    if (el) { el.scrollIntoView({ behavior: 'smooth', block: 'start' }); el.classList.add('sa-flash'); }
  };
  SA.hospitalsHash = function () { return '#/home'; };
  window.openDetail = function (id) {
    id = Number(id);
    var p = SA.parse();
    if (p.route === 'hospital' && Number(p.id) === id) return openPage(id, null, true);
    SA.go('#/hospital/' + id);
    return Promise.resolve();
  };
  window.closeDetail = function () { SA.go('#/home'); };
  window.setDetailPane = function () {};

  function actionBar(d) {
    var info = d.info, bar = h('div', 'sa-actions');
    if (info.is_trial) bar.append(btn('Start paid plan', 'btn btn-primary btn-sm', function () { openRenew(); }));
    else bar.append(btn('Renew', 'btn btn-primary btn-sm', function () { openRenew(); }));
    if (!info.is_trial) bar.append(btn('Change plan', 'btn btn-outline btn-sm', function () { openChangePlan(); }));
    if (!info.is_trial) bar.append(btn('Extend', 'btn btn-outline btn-sm', function () { openExtend(); }));
    bar.append(btn('Add Admin', 'btn btn-outline btn-sm', function () { openAddAdmin(); }),
      btn('Add Staff', 'btn btn-outline btn-sm', function () { openAddStaff(); }));
    bar.append(btn(info.is_active ? 'Deactivate' : 'Activate', 'btn btn-outline btn-sm', toggleActive));
    return bar;
  }

  function renderPage(root) {
    var d = current.data, info = d.info, s = d.summary;
    root.textContent = '';
    var st = STATUS[s.status] || [s.status, 'badge-grey'];
    var tags = h('div', 'sa-actions', [badge(TYPE[info.facility_type] || info.facility_type, 'badge-navy'), badge(s.plan_name || 'No plan', 'badge-teal'), badge(st[0], st[1])]);
    if (info.is_trial && s.status !== 'trial') tags.append(badge('Free trial', 'badge-amber'));
    root.append(a('#/home', 'sa-link', '\u2190 All hospitals'));
    root.append(h('div', 'sa-head', [h('div', null, [h('h1', null, info.name), h('p', 'sa-row-sub', info.code + ' \u00B7 ' + [info.city, info.state].filter(Boolean).join(', ')), tags]), actionBar(d)]));
    if (!info.is_active && info.deactivation_reason) {
      root.append(h('div', 'sa-error', [h('span', null, 'Deactivated (' + info.deactivation_reason.replace('_', ' ') + '). Staff cannot sign in; patients can still see their old records. Renew or Extend to bring it back.')]));
    }
    if (d.topup_request) root.append(topupBanner(d.topup_request));

    var g1 = h('div', 'sa-grid-2');
    g1.append(infoCard(d), planCard(d));
    root.append(g1);
    root.append(creditsCard(d));
    root.append(usageCard(d));
    root.append(staffCard());
    root.append(invoicesCard(d));
  }

  function topupBanner(t) {
    var box = h('div', 'sa-error');
    box.style.cssText = 'background:var(--teal-subtle);border-color:var(--teal);color:var(--navy)';
    box.append(h('span', null, 'Top-up requested: ' + num(t.credits) + ' credits (Rs ' + num(t.price) + '), asked on ' + fmtDate(t.requested_at) + '.'));
    var acts = h('span', 'sa-actions', [
      btn('Add this top-up', 'btn btn-primary btn-sm', async function () {
        if (!(await confirmDialog('Add ' + num(t.credits) + ' credits to this hospital?', 'Add top-up'))) return;
        try { await api('POST', '/credits/hospitals/' + current.id + '/topups', { request_id: t.id }); say('Top-up added.'); reload(); } catch (e) { say(e.message, 'error'); }
      }),
      btn('Reject', 'btn btn-outline btn-sm', async function () {
        if (!(await confirmDialog('Reject this top-up request?', 'Reject'))) return;
        try { await api('POST', '/credits/hospitals/' + current.id + '/topup-requests/' + t.id + '/reject'); say('Request rejected.'); reload(); } catch (e) { say(e.message, 'error'); }
      })]);
    box.append(acts);
    return box;
  }

  function kv(pairs) {
    var box = h('div');
    pairs.forEach(function (p) {
      var row = h('div', 'sa-row', [h('div', 'sa-row-main', [h('div', 'sa-row-sub', p[0]), h('div', 'sa-row-title', p[1] === null || p[1] === undefined || p[1] === '' ? '-' : p[1])])]);
      box.append(row);
    });
    return box;
  }

  function infoCard(d) {
    var i = d.info, s = d.summary, end = i.is_trial ? i.trial_ends_at : i.plan_end_date;
    var pairs = [['Name', i.name], ['Place', [i.address, i.city, i.state].filter(Boolean).join(', ')], ['GSTIN', i.gstin],
      ['Doctors allowed', i.doctors_allowed + ' (admin counts as doctor 1)'],
      [i.is_trial ? 'Trial started' : 'Plan start', fmtDate(i.is_trial ? i.trial_started_at : i.plan_start_date)],
      [i.is_trial ? 'Trial ends' : 'Plan ends (renewal)', end ? fmtDate(end) + (s.days_left !== null ? ' (' + (s.days_left >= 0 ? s.days_left + ' days left' : 'ended') + ')' : '') : '-'],
      ['Price year', i.is_trial ? 'Trial' : (i.plan_year_number === 1 ? 'Year 1 price' : 'Year 2 onwards price')], ['Created', fmtDate(i.created_at)]];
    var edit = btn('Edit', 'btn btn-outline btn-sm', openEditInfo);
    var notes = h('textarea', 'form-control'); notes.rows = 3; notes.value = i.internal_notes || ''; notes.maxLength = 4000; notes.placeholder = 'Private notes (never shown to the hospital)';
    var save = btn('Save notes', 'btn btn-outline btn-sm', async function () { try { await api('PUT', '/admin/sa/hospital/' + i.id + '/notes', { notes: notes.value }); say('Notes saved.'); } catch (e) { say(e.message, 'error'); } });
    var c = card('Hospital info', edit, [kv(pairs), h('div', null, [notes]), h('div', 'sa-card-foot', [save])]);
    c.id = 'sa-sec-info';
    return c;
  }

  function gauge(label, used, max, unit) {
    var unlimited = max === null || max === undefined, pct = unlimited || !max ? 0 : Math.min(100, Math.round(used * 100 / max));
    var bar = h('div'); bar.style.cssText = 'height:8px;border-radius:99px;background:var(--smoke-mid);overflow:hidden;margin-top:4px';
    var fill = h('div'); fill.style.cssText = 'height:100%;width:' + pct + '%;background:' + (pct >= 90 ? 'var(--danger)' : 'var(--teal)');
    bar.append(fill);
    return h('div', 'sa-row', [h('div', 'sa-row-main', [h('div', 'sa-row-title', label + ': ' + used + (unlimited ? '' : ' of ' + max) + (unit || '') + (unlimited ? ' (unlimited)' : '')), unlimited ? null : bar])]);
  }

  function planCard(d) {
    var p = d.plan, lim = p.limits, use = p.usage, gb = (use.storage_bytes / (1024 * 1024 * 1024));
    var box = h('div');
    box.append(gauge('Doctors', use.doctors, lim.doctors), gauge('Staff users', use.staff_users, lim.staff_users),
      lim.beds === 0 ? null : gauge('Beds', use.beds, lim.beds), gauge('Storage', Math.round(gb * 100) / 100, lim.storage_gb, ' GB'));
    var chips = h('div', 'sa-chips');
    p.features.forEach(function (f) { chips.append(h('span', 'sa-chip', FEATURE_LABEL[f] || f)); });
    var c = card('Plan and limits', null, [box, h('div', 'sa-row-sub', 'Included in this plan'), chips, note('Staff roles allowed: ' + p.creatable_roles.map(function (r) { return ROLE_LABEL[r] || r; }).join(', '))]);
    c.id = 'sa-sec-plan';
    return c;
  }

  function creditsCard(d) {
    var cr = d.credits, c;
    if (!cr.included) {
      c = card('Credits and top-ups', null, empty('This plan has no AI scribe, so there are no credits.'));
      c.id = 'sa-sec-credits';
      return c;
    }
    var k = h('div', 'sa-kpis');
    k.append(kpi('Credits left', credits(cr.credits_left), cr.low_balance ? 'Low: 10% or less left' : (cr.scribe_mode === 'dictation' ? 'Dictation pool' : 'Consultation pool')),
      kpi('Used this month', credits(cr.used_this_month), 'this calendar month'), kpi('Credits expire', cr.plan_year_end ? fmtDate(cr.plan_year_end) : '-', 'at plan-year end'));
    var addBtn = btn('Add top-up', 'btn btn-primary btn-sm', openTopup);
    var hist = h('details'); hist.append(h('summary', null, 'Credit history (latest ' + d.ledger.length + ')'));
    hist.append(d.ledger.length ? table(['When', 'What', 'Credits', 'Note'], d.ledger.map(function (r) {
      return tr([fmtDate(r.at), r.kind.replace(/_/g, ' '), (r.credits > 0 ? '+' : '') + credits(r.credits), r.reason || (r.seconds ? r.seconds + ' sec' : '')]);
    })) : empty('No credit movements yet.'));
    c = card('Credits and top-ups', addBtn, [cr.low_balance ? badge('Low credits', 'badge-red') : null, k, cr.active ? null : note('The scribe is off because the plan or trial period is not running.'), hist]);
    c.id = 'sa-sec-credits';
    return c;
  }

  function chartBox(parent, title, cfg) {
    var box = h('div', 'sa-chart-box', [h('div', 'sa-row-sub', title)]), wrap = h('div', 'sa-chart'), cv = document.createElement('canvas');
    wrap.append(cv); box.append(wrap); parent.append(box);
    if (typeof Chart === 'undefined') { wrap.textContent = 'Charts could not load.'; return; }
    cfg.options = Object.assign({ responsive: true, maintainAspectRatio: false, plugins: { legend: { display: cfg.type === 'doughnut' } } }, cfg.options || {});
    charts.push(new Chart(cv, cfg));
  }
  var PALETTE = ['#0d9488', '#0f1f3d', '#f59e0b', '#64748b', '#ef4444', '#8b5cf6', '#14b8a6', '#3b82f6'];
  function shortDay(s) { return String(s).slice(8, 10) + '/' + String(s).slice(5, 7); }

  function usageCard(d) {
    var u = d.usage, grid = h('div', 'sa-charts'), scribe = d.credits && d.credits.included;
    if (scribe) {
      chartBox(grid, 'Credits used each day (this month)', { type: 'bar', data: { labels: u.credits_by_day.map(function (x) { return x.day; }), datasets: [{ data: u.credits_by_day.map(function (x) { return x.credits; }), backgroundColor: PALETTE[0] }] } });
      chartBox(grid, 'Credits by doctor (this month)', { type: 'bar', options: { indexAxis: 'y', plugins: { legend: { display: false } } }, data: { labels: u.credits_by_doctor.map(function (x) { return x.name; }), datasets: [{ data: u.credits_by_doctor.map(function (x) { return x.credits; }), backgroundColor: PALETTE[1] }] } });
    }
    chartBox(grid, 'Visits and consultations (last 30 days)', { type: 'line', options: { plugins: { legend: { display: true } } }, data: { labels: u.visits_by_day.map(function (x) { return shortDay(x.day); }), datasets: [
      { label: 'Visits', data: u.visits_by_day.map(function (x) { return x.count; }), borderColor: PALETTE[0], backgroundColor: PALETTE[0], tension: 0.3, pointRadius: 0 },
      { label: 'Consultations', data: u.consultations_by_day.map(function (x) { return x.count; }), borderColor: PALETTE[2], backgroundColor: PALETTE[2], tension: 0.3, pointRadius: 0 }] } });
    var roles = Object.keys(u.staff_by_role);
    if (roles.length) chartBox(grid, 'Active accounts by role', { type: 'doughnut', data: { labels: roles.map(function (r) { return ROLE_LABEL[r] || r; }), datasets: [{ data: roles.map(function (r) { return u.staff_by_role[r]; }), backgroundColor: PALETTE }] } });
    var c = card('Usage this month', scribe ? badge(credits(u.credits_used_this_month) + ' credits used', 'badge-teal') : null, grid);
    c.id = 'sa-sec-usage';
    return c;
  }

  function staffCard() {
    var rows = current.staff.map(function (s) {
      var acts = h('div', 'sa-actions');
      acts.append(btn('Edit', 'btn btn-outline btn-sm', function () {
        if (typeof openEditAccount === 'function') openEditAccount({ id: s.id, name: ((s.title || '') + ' ' + s.name).trim(), email: s.email, phone: s.phone, role: s.role });
      }));
      acts.append(btn(s.is_active ? 'Deactivate' : 'Activate', 'btn btn-outline btn-sm', async function () {
        try {
          await api('PATCH', (s.role === 'admin' ? '/admin/accounts/' : '/admin/doctors/') + s.id + '/toggle-active');
          say('Account ' + (s.is_active ? 'deactivated.' : 'activated.')); reload();
        } catch (e) { say(e.message, 'error'); }
      }));
      acts.append(btn('Reset password', 'btn btn-outline btn-sm', async function () {
        if (!(await confirmDialog('Create a new temporary password for ' + s.name + '?', 'Reset'))) return;
        try { var r = await api('POST', '/admin/accounts/' + s.id + '/reset-password'); secretModal('New temporary password', 'For ' + s.name + ':', r.temporary_password || r.new_password || r.password); } catch (e) { say(e.message, 'error'); }
      }));
      return tr([h('div', null, [((s.title || '') + ' ' + s.name).trim(), s.locked ? badge('Locked', 'badge-amber') : null]), ROLE_LABEL[s.role] || s.role, h('div', null, [s.email, h('div', 'sa-row-sub', formatPhone(s.phone))]),
        badge(s.is_active ? 'Active' : 'Inactive', s.is_active ? 'badge-green' : 'badge-grey'), acts]);
    });
    var c = card('Staff and admin accounts', h('span', 'sa-actions', [btn('Add Admin', 'btn btn-outline btn-sm', openAddAdmin), btn('Add Staff', 'btn btn-outline btn-sm', openAddStaff)]),
      rows.length ? table(['Name', 'Role', 'Contact', 'Status', 'Actions'], rows) : empty('No accounts yet. Add the admin first.'));
    c.id = 'sa-sec-staff';
    return c;
  }

  async function exportDoc(id, number) {
    var res = await fetch(BASE + '/admin/sa/billing/documents/' + id + '/export', { headers: { Authorization: 'Bearer ' + getToken() } });
    if (!res.ok) throw new Error('Could not export this document.');
    var url = URL.createObjectURL(await res.blob()), link = document.createElement('a');
    link.href = url; link.download = String(number).replace(/\//g, '-') + '.pdf';
    document.body.append(link); link.click(); link.remove();
    setTimeout(function () { URL.revokeObjectURL(url); }, 60000);
  }

  function invoicesCard(d) {
    var rows = d.documents.map(function (x) {
      var acts = h('div', 'sa-actions', [btn('Export PDF', 'btn btn-outline btn-sm', async function () { try { await exportDoc(x.id, x.number); } catch (e) { say(e.message, 'error'); } })]);
      if (x.kind !== 'credit_note' && x.status === 'issued') acts.append(btn('Void', 'btn btn-outline btn-sm', function () { openVoid(x); }));
      return tr([x.number, DOC_KIND[x.kind] || x.kind, fmtDate(x.issued_on), inr(x.total) + (x.tax_total ? ' (incl. GST ' + inr(x.tax_total) + ')' : ''),
        badge(x.status === 'void' ? 'Void' : 'Issued', x.status === 'void' ? 'badge-grey' : 'badge-green'), acts]);
    });
    var c = card('Invoices and bills', null, [rows.length ? table(['Number', 'Type', 'Date', 'Total', 'Status', ''], rows) : empty('No bills yet.'), note('Bills are kept as frozen text and can never be deleted; to cancel one, void it with a credit note.')]);
    c.id = 'sa-sec-invoices';
    return c;
  }

  // ---------------------------------------------------------------- actions on one hospital
  async function toggleActive() {
    var info = current.data.info;
    if (!(await confirmDialog(info.is_active ? 'Deactivate ' + info.name + '? Staff cannot sign in; patients keep their records.' : 'Activate ' + info.name + '?', info.is_active ? 'Deactivate' : 'Activate'))) return;
    try { await api('PATCH', '/admin/hospitals/' + info.id + '/toggle-active'); say(info.is_active ? 'Hospital deactivated.' : 'Hospital activated.'); reload(); } catch (e) { say(e.message, 'error'); }
  }

  function openEditInfo() {
    var i = current.data.info, box = h('div');
    var name = input('text', i.name), city = input('text', i.city || ''), address = input('text', i.address || ''), gstin = input('text', i.gstin || '', '15 characters (optional)');
    var state = select([['', 'Select state']].concat(STATES.map(function (s) { return [s, s]; })), i.state || '');
    box.append(field('Hospital name', name), formRow(field('State', state), field('City', city)), field('Address', address), field('GSTIN', gstin));
    modal('Edit hospital details', box, [{ label: 'Save', run: async function (close) {
      await api('PATCH', '/admin/sa/hospitals/' + i.id, { name: name.value.trim(), state: state.value, city: city.value.trim(), address: address.value.trim(), gstin: gstin.value.trim() });
      close(); say('Details saved.'); reload();
    } }, CANCEL]);
  }

  async function openRenew() {
    var cat = await catalog(), d = current.data, i = d.info, box = h('div');
    var startDefault = !i.is_trial && i.plan_end_date ? dateOnly(i.plan_end_date) : today();
    var priceYear = i.is_trial ? 1 : 2;
    var pick = planPicker(cat, { facility_type: i.facility_type, plan_code: d.summary.plan_code, doctors: i.doctors_allowed }, { price: true, priceYear: priceYear });
    var start = input('date', startDefault);
    box.append(note(i.is_trial ? 'Starts the first paid plan year. The trial credits end.' : 'Starts a new plan year. The old year\'s remaining credits expire and a fresh pool is added.'),
      formRow(field('Type', pick.typeSel), field('Plan', pick.planSel)), formRow(field('Doctors', pick.docSel), field('Start date', start, 'Default: the old end date')),
      formRow(field('Price used', pick.priceYear), field('Amount (Rs, excluding GST)', pick.price)));
    var pay = paymentFields(box);
    modal(i.is_trial ? 'Start paid plan' : 'Renew plan', box, [{ label: i.is_trial ? 'Start plan' : 'Renew', run: async function (close) {
      var r = await api('POST', '/admin/sa/hospitals/' + i.id + '/renew', { facility_type: pick.typeSel.value, plan_code: pick.planSel.value, doctors: Number(pick.docSel.value),
        start_date: start.value, year_number: Number(pick.priceYear.value), amount: Number(pick.price.value), payment_mode: pay.mode.value, payment_reference: pay.ref.value.trim() || null, paid_on: pay.paid.value });
      close(); say('Renewed. ' + r.document.number + ' issued.' + (r.reactivated ? ' Hospital reactivated.' : '')); reload();
    } }, CANCEL]);
  }

  async function openChangePlan() {
    var cat = await catalog(), d = current.data, i = d.info, box = h('div');
    var pick = planPicker(cat, { facility_type: i.facility_type, plan_code: d.summary.plan_code, doctors: i.doctors_allowed });
    box.append(note('Changing the plan starts a fresh credit pool (the old one expires). More doctors on the same plan adds that doctor\'s credits. The change is refused if accounts, beds or storage do not fit the new plan.'),
      formRow(field('Type', pick.typeSel), field('Plan', pick.planSel)), field('Doctors', pick.docSel));
    modal('Change plan', box, [{ label: 'Change plan', run: async function (close) {
      await api('POST', '/admin/sa/hospitals/' + i.id + '/change-plan', { facility_type: pick.typeSel.value, plan_code: pick.planSel.value, doctors: Number(pick.docSel.value) });
      close(); say('Plan changed.'); reload();
    } }, CANCEL]);
  }

  function openExtend() {
    var i = current.data.info, box = h('div');
    var days = input('number', '7', 'Days'); days.min = 1; days.max = 366;
    var to = input('date', ''), reason = input('text', '', 'Why (for the audit log)');
    box.append(note('Pushes the ' + (i.is_trial ? 'trial' : 'plan') + ' end date later. Give the number of days, or pick a date.'), formRow(field('Extend by (days)', days), field('Or new end date', to)), field('Reason', reason));
    modal('Extend', box, [{ label: 'Extend', run: async function (close) {
      var body = to.value ? { to_date: to.value, reason: reason.value.trim() } : { days: Number(days.value), reason: reason.value.trim() };
      await api('POST', '/admin/sa/hospitals/' + i.id + '/extend', body);
      close(); say('Extended.'); reload();
    } }, CANCEL]);
  }

  async function openTopup() {
    var i = current.data.info, box = h('div'), res;
    try { res = await api('GET', '/credits/hospitals/' + i.id); } catch (e) { say(e.message, 'error'); return; }
    if (!res.packs.length) { say('This plan has no scribe.', 'error'); return; }
    var sel = select(res.packs.map(function (p) { return [p.size, p.size.charAt(0).toUpperCase() + p.size.slice(1) + ': ' + num(p.credits) + ' credits, Rs ' + num(p.price)]; }), res.packs[0].size);
    box.append(note('Top-up credits expire at the end of the plan year.'), field('Top-up size', sel));
    modal('Add top-up', box, [{ label: 'Add top-up', run: async function (close) {
      await api('POST', '/credits/hospitals/' + i.id + '/topups', { size: sel.value });
      close(); say('Top-up added.'); reload();
    } }, CANCEL]);
  }

  function personFields(box, withDoctor) {
    var title = select([['Dr.', 'Dr.'], ['Mr.', 'Mr.'], ['Ms.', 'Ms.']], 'Dr.'), name = input('text', '', 'Full name'), email = input('email', '', 'Email'), phone = input('tel', '', '10-digit mobile'); phone.maxLength = 13;
    box.append(formRow(field('Title', title), field('Full name', name)), field('Email', email), field('Phone', phone));
    var extra = { spec: input('text', '', 'e.g. General Medicine'), reg: input('text', '', 'Medical registration number'), room: input('text', '', 'Room (optional)'), fee: input('number', '', 'Consultation fee (optional)') };
    var doc = h('div', null, [formRow(field('Specialization', extra.spec), field('Registration number', extra.reg)), formRow(field('Room', extra.room), field('Consultation fee (Rs)', extra.fee))]);
    if (withDoctor) box.append(doc);
    return { title: title, name: name, email: email, phone: phone, extra: extra, doc: doc };
  }

  function openAddAdmin() {
    var i = current.data.info, box = h('div');
    box.append(note('The admin is the main doctor and counts as doctor 1. Only one active admin is allowed. A one-time temporary password is shown after creation.'));
    var f = personFields(box, false);
    modal('Add Admin', box, [{ label: 'Create admin', run: async function (close) {
      var r = await api('POST', '/admin/create-admin-jwt', { hospital_id: i.id, title: f.title.value, name: f.name.value.trim(), email: f.email.value.trim(), phone: f.phone.value.trim() });
      close(); say('Admin created.'); secretModal('Admin created', r.name + ' (' + r.email + '). Temporary password:', r.temporary_password); reload();
    } }, CANCEL]);
  }

  function openAddStaff() {
    var i = current.data.info, p = current.data.plan, box = h('div');
    var roles = ['doctor'].concat(p.creatable_roles.filter(function (r) { return r !== 'doctor'; }));
    var role = select(roles.map(function (r) { return [r, ROLE_LABEL[r] || r]; }), 'doctor');
    var f;
    box.append(note('Only roles included in this plan can be created. Extra doctors need a doctor slot on the plan.'), field('Role', role));
    f = personFields(box, true);
    function sync() { f.doc.style.display = role.value === 'doctor' ? '' : 'none'; f.title.value = role.value === 'doctor' ? 'Dr.' : 'Mr.'; }
    role.addEventListener('change', sync); sync();
    modal('Add Staff', box, [{ label: 'Create account', run: async function (close) {
      var body = { hospital_id: i.id, role: role.value, title: f.title.value, name: f.name.value.trim(), email: f.email.value.trim(), phone: f.phone.value.trim() };
      if (role.value === 'doctor') Object.assign(body, { specialization: f.extra.spec.value.trim(), registration_number: f.extra.reg.value.trim(), room_number: f.extra.room.value.trim(), consultation_fee: f.extra.fee.value === '' ? null : Number(f.extra.fee.value) });
      var r = await api('POST', '/admin/doctors', body);
      close(); say('Account created.'); secretModal('Account created', (r.name || body.name) + ' (' + body.email + '). Temporary password:', r.temporary_password); reload();
    } }, CANCEL]);
  }

  function openVoid(x) {
    var box = h('div'), reason = input('text', '', 'Reason');
    box.append(note('Voiding ' + x.number + ' issues a credit note for the same amount. The original is kept, marked void.'), field('Reason', reason));
    modal('Void ' + (DOC_KIND[x.kind] || 'bill'), box, [{ label: 'Void with credit note', run: async function (close) {
      var r = await api('POST', '/admin/sa/billing/documents/' + x.id + '/void', { reason: reason.value.trim() });
      close(); say('Credit note ' + r.credit_note.number + ' issued.'); reload();
    } }, CANCEL]);
  }

  // ---------------------------------------------------------------- Company & GST
  async function loadCompany() {
    var root = document.getElementById('section-company');
    if (!root) return;
    root.textContent = ''; root.append(skeleton(6));
    var s;
    try { s = await api('GET', '/admin/sa/billing/company-settings', null, false, true); } catch (e) { root.textContent = ''; root.append(errorBox(e.message, loadCompany)); return; }
    root.textContent = '';
    var f = {
      name: input('text', s.company_name, 'Company name'), address: input('text', s.company_address, 'Registered address'), state: select([['', 'Select state']].concat(STATES.map(function (x) { return [x, x]; })), s.company_state),
      pan: input('text', s.company_pan, 'ABCDE1234F'), email: input('email', s.company_email, 'billing@...'), phone: input('tel', s.company_phone, 'Phone'),
      gstin: input('text', s.gstin, '15 characters'), rate: input('number', s.gst_rate), sac: input('text', s.sac_code), prefix: input('text', s.doc_prefix)
    };
    var on = h('input'); on.type = 'checkbox'; on.checked = !!s.gst_registered;
    var onLabel = h('label', null, [on, ' GST registered']); onLabel.style.cssText = 'display:flex;gap:8px;align-items:center;font-weight:700;cursor:pointer';
    var state = h('div', 'sa-row-sub');
    function paintState() { state.textContent = on.checked ? 'New subscription documents will be Tax Invoices (GSTIN, SAC, CGST + SGST or IGST). Earlier bills stay as they are.' : 'New subscription documents will be a Bill of Supply: no GSTIN, no tax, and the line "Supplier is not registered under GST".'; }
    on.addEventListener('change', paintState); paintState();
    var err = h('div', 'err-msg');
    var save = btn('Save', 'btn btn-primary', async function () {
      err.textContent = '';
      try {
        await api('PUT', '/admin/sa/billing/company-settings', { company_name: f.name.value, company_address: f.address.value, company_state: f.state.value, company_pan: f.pan.value, company_email: f.email.value,
          company_phone: f.phone.value, gst_registered: on.checked, gstin: f.gstin.value, gst_rate: Number(f.rate.value), sac_code: f.sac.value, doc_prefix: f.prefix.value });
        say('Company settings saved.'); loadCompany();
      } catch (e) { err.textContent = e.message; }
    });
    var company = card('Company details', null, [note('Printed on every bill we issue to a hospital.'), field('Company name', f.name), field('Address', f.address), formRow(field('State', f.state), field('PAN', f.pan)), formRow(field('Email', f.email), field('Phone', f.phone))]);
    var gst = card('GST', null, [onLabel, state, formRow(field('GSTIN', f.gstin), field('GST rate (%)', f.rate)), formRow(field('SAC code', f.sac, 'Default 997331'), field('Bill number prefix', f.prefix, 'Up to 3 letters, e.g. SK')),
      note('Registration is needed only when turnover crosses Rs 20 lakh. Prices shown to customers are excluding GST.')]);
    root.append(h('div', 'page-header', [h('h1', null, 'Company & GST'), h('p', null, 'Our own details and the GST switch for subscription bills.')]));
    root.append(h('div', 'sa-grid-2', [company, gst]), err, h('div', null, [save]));
  }

  // ---------------------------------------------------------------- Platform analytics & revenue
  async function loadAnalytics() {
    var sec = document.getElementById('section-analytics');
    if (!sec) return;
    Array.prototype.forEach.call(sec.children, function (c) { if (c.id !== 'sa-analytics-root') c.style.display = 'none'; });
    var root = document.getElementById('sa-analytics-root');
    if (!root) { root = h('div'); root.id = 'sa-analytics-root'; sec.prepend(root); }
    killCharts(); root.textContent = ''; root.append(skeleton(6));
    var d;
    try { d = await api('GET', '/admin/sa/hospitals/analytics', null, false, true); } catch (e) { root.textContent = ''; root.append(errorBox(e.message, loadAnalytics)); return; }
    root.textContent = '';
    var t = d.totals, k = h('div', 'sa-kpis');
    k.append(kpi('Hospitals', t.hospitals, 'all types'), kpi('Collected (12 months)', inr(t.collected), t.bills + ' payments recorded in total'), kpi('Yearly run rate', inr(t.yearly_run_rate), 'running paid plans'));
    var grid = h('div', 'sa-charts');
    var m = function (r) { return r.month.slice(2); };
    chartBox(grid, 'Revenue collected by month (Rs, excluding GST)', { type: 'bar', data: { labels: d.revenue_by_month.map(m), datasets: [{ data: d.revenue_by_month.map(function (r) { return r.amount; }), backgroundColor: PALETTE[0] }] } });
    chartBox(grid, 'New hospitals by month', { type: 'bar', data: { labels: d.new_hospitals_by_month.map(m), datasets: [{ data: d.new_hospitals_by_month.map(function (r) { return r.count; }), backgroundColor: PALETTE[1] }] } });
    chartBox(grid, 'Scribe credits used by month', { type: 'line', data: { labels: d.credits_used_by_month.map(m), datasets: [{ data: d.credits_used_by_month.map(function (r) { return r.credits; }), borderColor: PALETTE[2], backgroundColor: PALETTE[2], tension: 0.3 }] } });
    var types = Object.keys(d.hospitals_by_type), plans = Object.keys(d.hospitals_by_plan), sts = Object.keys(d.hospitals_by_status);
    if (types.length) chartBox(grid, 'Active hospitals by type', { type: 'doughnut', data: { labels: types.map(function (x) { return TYPE[x] || x; }), datasets: [{ data: types.map(function (x) { return d.hospitals_by_type[x]; }), backgroundColor: PALETTE }] } });
    if (plans.length) chartBox(grid, 'Active hospitals by plan', { type: 'bar', options: { indexAxis: 'y', plugins: { legend: { display: false } } }, data: { labels: plans, datasets: [{ data: plans.map(function (x) { return d.hospitals_by_plan[x]; }), backgroundColor: PALETTE[3] }] } });
    if (sts.length) chartBox(grid, 'Hospitals by status', { type: 'doughnut', data: { labels: sts.map(function (x) { return (STATUS[x] || [x])[0]; }), datasets: [{ data: sts.map(function (x) { return d.hospitals_by_status[x]; }), backgroundColor: PALETTE }] } });
    root.append(h('div', 'page-header', [h('h1', null, 'Platform analytics & revenue'), h('p', null, 'Money, growth and credit use across all hospitals.')]), k, grid);
  }

  SA.home = { load: loadHome };
  SA.hospitalPage = { open: openPage };
  SA.company = { load: loadCompany };
  SA.analytics = { load: loadAnalytics };
})();